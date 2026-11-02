"""Official Groq SDK client for unmatched-concept mudra suggestions only."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from app.services.gemini_client import TextGenerator

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)


class GroqError(Exception):
    """Safe upstream error; excludes provider response bodies and secrets."""


class GroqNotConfiguredError(GroqError):
    pass


class GroqRateLimitError(GroqError):
    pass


class GroqTimeoutError(GroqError):
    pass


class GroqAuthOrModelError(GroqError):
    pass


class GroqRequestError(GroqError):
    pass


class GroqUnavailableError(GroqError):
    pass


def _safe_error(exc: BaseException) -> GroqError:
    status = getattr(exc, "status_code", None)
    names = {base.__name__ for base in type(exc).__mro__}
    if status == 429 or "RateLimitError" in names:
        return GroqRateLimitError("Groq rate limit reached.")
    if status in (401, 403) or "AuthenticationError" in names or "PermissionDeniedError" in names:
        return GroqAuthOrModelError("Groq could not authorize the configured key or model.")
    if status == 404 or "NotFoundError" in names:
        return GroqAuthOrModelError("Groq does not provide access to the configured model.")
    if status == 400 or "BadRequestError" in names:
        return GroqRequestError("Groq rejected the structured prediction request.")
    if "Timeout" in " ".join(names) or isinstance(exc, TimeoutError):
        return GroqTimeoutError("Groq prediction timed out.")
    return GroqUnavailableError("Groq prediction service is unavailable.")


class GroqTextGenerator(TextGenerator):
    """Minimal text generator. SDK retries are disabled so HTTP 429 is never replayed."""

    def __init__(self, *, api_key: str, model: str, timeout_seconds: float = 20, client: Any | None = None):
        if not api_key:
            raise GroqNotConfiguredError("GROQ_API_KEY is not set.")
        if not model:
            raise GroqNotConfiguredError("GROQ_MODEL is not set.")
        self._model = model
        if client is None:
            try:
                from groq import Groq
            except ImportError:
                raise GroqNotConfiguredError("The official groq Python package is not installed.") from None
            client = Groq(api_key=api_key, timeout=timeout_seconds, max_retries=0)
        self._client = client

    def generate(self, *, system_instruction: str, prompt: str) -> str:
        schema = {
            "name": "mudra_predictions",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "predictions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "concept": {"type": "string"},
                                "original_word": {"type": "string"},
                                "english_meaning": {"type": "string"},
                                "mudra_name": {"type": "string"},
                                "explanation": {"type": "string"},
                                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                                "prediction_source": {"type": "string", "enum": ["AI Prediction"]},
                            },
                            "required": [
                                "concept", "original_word", "english_meaning", "mudra_name",
                                "explanation", "confidence", "prediction_source",
                            ],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["predictions"],
                "additionalProperties": False,
            },
        }
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_schema", "json_schema": schema},
                temperature=0,
                max_completion_tokens=16384,
            )
        except Exception as exc:  # noqa: BLE001 - retain only a safe upstream category
            error = _safe_error(exc)
            logger.info("Groq mudra prediction failed: model=%s error_type=%s", self._model, type(error).__name__)
            raise error from None
        try:
            text = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError):
            text = None
        if not isinstance(text, str) or not text.strip():
            raise GroqRequestError("Groq returned an empty structured prediction.")
        return text


class GroqFeedbackTextGenerator(GroqTextGenerator):
    """Groq JSON generator for evidence-cited post-practice feedback."""

    def generate(self, *, system_instruction: str, prompt: str) -> str:
        schema = {
            "name": "practice_feedback",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "overall_summary": {"type": "string"},
                    "observations": {"type": "array", "items": {
                        "type": "object", "properties": {
                            "text": {"type": "string"},
                            "evidence_ids": {"type": "array", "items": {"type": "string"}},
                        }, "required": ["text", "evidence_ids"], "additionalProperties": False,
                    }},
                    "suggestions": {"type": "array", "items": {
                        "type": "object", "properties": {
                            "text": {"type": "string"},
                            "evidence_ids": {"type": "array", "items": {"type": "string"}},
                        }, "required": ["text", "evidence_ids"], "additionalProperties": False,
                    }},
                },
                "required": ["overall_summary", "observations", "suggestions"],
                "additionalProperties": False,
            },
        }
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_schema", "json_schema": schema},
                temperature=0,
                max_completion_tokens=2048,
            )
        except Exception as exc:  # noqa: BLE001 - retain only a safe provider category
            error = _safe_error(exc)
            logger.info("Groq feedback generation failed: model=%s error_type=%s", self._model, type(error).__name__)
            raise error from None
        try:
            text = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError):
            text = None
        if not isinstance(text, str) or not text.strip():
            raise GroqRequestError("Groq returned empty practice feedback.")
        return text


def build_groq_text_generator(settings: "Settings") -> GroqTextGenerator:
    if not settings.groq_configured:
        raise GroqNotConfiguredError("GROQ_API_KEY is not set.")
    if not settings.groq_model:
        raise GroqNotConfiguredError("GROQ_MODEL is not set.")
    return GroqTextGenerator(
        api_key=settings.groq_api_key.get_secret_value(),
        model=settings.groq_model,
        timeout_seconds=settings.groq_timeout_seconds,
    )


def build_groq_feedback_generator(settings: "Settings") -> GroqFeedbackTextGenerator:
    if not settings.groq_configured:
        raise GroqNotConfiguredError("GROQ_API_KEY is not set.")
    if not settings.groq_model:
        raise GroqNotConfiguredError("GROQ_MODEL is not set.")
    return GroqFeedbackTextGenerator(
        api_key=settings.groq_api_key.get_secret_value(),
        model=settings.groq_model,
        timeout_seconds=settings.groq_timeout_seconds,
    )
