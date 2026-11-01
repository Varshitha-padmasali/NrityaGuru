"""Thin wrapper around the official Google Gen AI SDK (`google-genai`).

This is the ONLY module that talks to Gemini. It never logs prompts, responses or keys,
and it turns every failure into a small set of safe exceptions.

SDK facts used (verified against Google's current docs/release notes, Oct 2026):
  - package `google-genai`; `genai.Client(api_key=..., http_options=types.HttpOptions(timeout=ms))`
  - `client.models.generate_content(model=..., contents=..., config=types.GenerateContentConfig(...))`
  - `system_instruction` and `response_mime_type="application/json"` in the config
  - `thinking_config=types.ThinkingConfig(thinking_level="LOW"|"MEDIUM"|"HIGH")`
  - temperature / top_p / top_k are deprecated and ignored on current models: NOT sent
  - errors: google.genai.errors.APIError (.code, .status), ClientError (4xx), ServerError (5xx)
Not verified by execution: this environment had no network access or API key.
"""
import logging
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, Protocol

from app.core.enums import TutorFallbackReason

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)


class GeminiError(Exception):
    reason: TutorFallbackReason = TutorFallbackReason.UNAVAILABLE


class GeminiNotConfiguredError(GeminiError):
    reason = TutorFallbackReason.NOT_CONFIGURED


class GeminiTimeoutError(GeminiError):
    reason = TutorFallbackReason.TIMEOUT


class GeminiRateLimitError(GeminiError):
    reason = TutorFallbackReason.RATE_LIMITED


class GeminiUnavailableError(GeminiError):
    reason = TutorFallbackReason.UNAVAILABLE


class GeminiAuthOrModelError(GeminiError):
    reason = TutorFallbackReason.AUTH_OR_MODEL_ERROR


class GeminiRequestError(GeminiError):
    reason = TutorFallbackReason.REQUEST_ERROR


class GeminiEmptyResponseError(GeminiError):
    reason = TutorFallbackReason.EMPTY_RESPONSE


class TextGenerator(Protocol):
    def generate(self, *, system_instruction: str, prompt: str) -> str: ...


_STATUS_TO_ERROR = {
    "RESOURCE_EXHAUSTED": GeminiRateLimitError,
    "UNAVAILABLE": GeminiUnavailableError,
    "INTERNAL": GeminiUnavailableError,
    "DEADLINE_EXCEEDED": GeminiTimeoutError,
    "NOT_FOUND": GeminiAuthOrModelError,
    "PERMISSION_DENIED": GeminiAuthOrModelError,
    "UNAUTHENTICATED": GeminiAuthOrModelError,
    "INVALID_ARGUMENT": GeminiRequestError,
}

_MAX_AUTOMATIC_RETRY_AFTER_SECONDS = 5.0


def classify_error(exc: BaseException) -> GeminiError:
    """Map any exception from the SDK/network to a safe GeminiError (no upstream text kept)."""
    names = {cls.__name__ for cls in type(exc).__mro__}
    code = getattr(exc, "code", None)
    if not isinstance(code, int):
        response_code = getattr(getattr(exc, "response", None), "status_code", None)
        if isinstance(response_code, int):
            code = response_code

    if isinstance(code, int):
        if code == 429:
            return GeminiRateLimitError("Gemini rate limit reached.")
        if code in (401, 403, 404):
            return GeminiAuthOrModelError("Gemini rejected the API key or model name.")
        if code in (408, 504):
            return GeminiTimeoutError("Gemini request timed out.")
        if 500 <= code < 600:
            return GeminiUnavailableError("Gemini is temporarily unavailable.")
        if 400 <= code < 500:
            return GeminiRequestError("Gemini rejected the request.")

    status = getattr(exc, "status", None)
    if isinstance(status, str) and status in _STATUS_TO_ERROR:
        return _STATUS_TO_ERROR[status]("Gemini returned an error.")

    if any("Timeout" in n for n in names) or isinstance(exc, TimeoutError):
        return GeminiTimeoutError("Gemini request timed out.")
    if any(token in name for name in names for token in ("ConnectError", "NetworkError", "ProtocolError")):
        return GeminiUnavailableError("Gemini could not be reached.")
    return GeminiUnavailableError("Gemini could not be reached.")


def _retry_after_seconds(exc: BaseException) -> float | None:
    """Read only the standard Retry-After header; never inspect provider body text."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    try:
        value = headers.get("Retry-After") or headers.get("retry-after")
    except Exception:  # noqa: BLE001 - response/header implementations vary by SDK transport
        return None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value.strip())
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _backoff_seconds(exc: BaseException, attempt: int, base_seconds: float) -> float | None:
    """Full-jitter exponential backoff; None means the provider asked for a longer wait."""
    retry_after = _retry_after_seconds(exc)
    if retry_after is not None:
        return retry_after if retry_after <= _MAX_AUTOMATIC_RETRY_AFTER_SECONDS else None
    ceiling = min(base_seconds * (2**attempt), _MAX_AUTOMATIC_RETRY_AFTER_SECONDS)
    return random.uniform(0.0, ceiling)


class GeminiTextGenerator:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        fallback_model: str | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        retry_base_seconds: float = 0.5,
        thinking_level: str | None = None,
        client: Any | None = None,
    ) -> None:
        if not api_key:
            raise GeminiNotConfiguredError("GEMINI_API_KEY is not set.")
        self._model = model
        self._fallback_model = fallback_model if fallback_model and fallback_model != model else None
        self._max_retries = max_retries
        self._retry_base_seconds = retry_base_seconds
        self._thinking_level = thinking_level
        if client is None:
            try:
                from google import genai
                from google.genai import types
            except ImportError:
                raise GeminiNotConfiguredError("The google-genai package is not installed.") from None
            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
            )
        self._client = client

    def _build_config(self, system_instruction: str) -> Any:
        try:
            from google.genai import types
        except ImportError:
            raise GeminiNotConfiguredError("The google-genai package is not installed.") from None
        kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
        }
        if self._thinking_level:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=self._thinking_level)
        return types.GenerateContentConfig(**kwargs)

    def generate(self, *, system_instruction: str, prompt: str) -> str:
        config = self._build_config(system_instruction)
        models = [self._model]
        if self._fallback_model:
            models.append(self._fallback_model)

        last_error: GeminiError | None = None
        for model_index, model in enumerate(models):
            # Retry the primary once by default, but keep the fallback to one attempt
            # so translation + selection can complete within the frontend's long timeout.
            max_attempts = self._max_retries + 1 if model_index == 0 else 1
            for attempt in range(max_attempts):
                try:
                    response = self._client.models.generate_content(
                        model=model, contents=prompt, config=config
                    )
                    try:
                        text = response.text
                    except Exception:  # noqa: BLE001 - blocked response varies by SDK version
                        text = None
                    if not text or not text.strip():
                        raise GeminiEmptyResponseError("Gemini returned no text.")
                    logger.info("Gemini request succeeded using configured model %s.", model)
                    return text
                except GeminiEmptyResponseError:
                    raise
                except GeminiError:
                    raise
                except Exception as exc:  # noqa: BLE001 - never retain provider response text
                    error = classify_error(exc)
                    if isinstance(error, GeminiRateLimitError):
                        # Keep only the standard header as safe metadata for the caller/UI.
                        error.retry_after_seconds = _retry_after_seconds(exc)
                    retryable = isinstance(error, (GeminiTimeoutError, GeminiUnavailableError))
                    if isinstance(error, GeminiRateLimitError):
                        logger.error(
                            "Gemini project quota/rate limit exhausted; stopping retries and fallback: model=%s retry_after_seconds=%s",
                            model, getattr(error, "retry_after_seconds", None),
                        )
                    else:
                        logger.warning(
                            "Gemini call failed: model=%s error_type=%s code=%s attempt=%s",
                            model, type(exc).__name__, getattr(exc, "code", None), attempt + 1,
                        )
                    last_error = error
                    if retryable and attempt < max_attempts - 1:
                        delay = _backoff_seconds(exc, attempt, self._retry_base_seconds)
                        if delay is not None:
                            logger.info("Retrying Gemini model %s after %.2f seconds.", model, delay)
                            time.sleep(delay)
                            continue
                        logger.info("Skipping retry because Retry-After exceeds the automatic wait limit.")
                    if model_index == 0 and self._fallback_model and retryable:
                        retry_after = _retry_after_seconds(exc)
                        if retry_after is not None and retry_after > _MAX_AUTOMATIC_RETRY_AFTER_SECONDS:
                            raise error from None
                        if attempt == max_attempts - 1 and retry_after:
                            time.sleep(retry_after)
                        logger.info("Trying configured Gemini fallback model %s.", self._fallback_model)
                        break
                    raise error from None

        if last_error:
            raise last_error
        raise GeminiUnavailableError("Gemini could not be reached.")


def build_text_generator(settings: "Settings") -> GeminiTextGenerator:
    """Raises GeminiNotConfiguredError if the key or SDK is missing."""
    if not settings.gemini_configured:
        raise GeminiNotConfiguredError("GEMINI_API_KEY is not set.")
    return GeminiTextGenerator(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        fallback_model=settings.gemini_fallback_model,
        timeout_seconds=settings.gemini_timeout_seconds,
        max_retries=settings.gemini_max_retries,
        retry_base_seconds=settings.gemini_retry_base_seconds,
        thinking_level=settings.gemini_thinking_level,
    )
