import pytest

from app.core.enums import TutorFallbackReason as R
from app.services.gemini_client import (
    GeminiAuthOrModelError,
    GeminiNotConfiguredError,
    GeminiRateLimitError,
    GeminiRequestError,
    GeminiTextGenerator,
    GeminiTimeoutError,
    GeminiUnavailableError,
    classify_error,
)


class _Err(Exception):
    def __init__(self, code=None, status=None, retry_after=None):
        super().__init__("upstream text that must never be kept: key=SECRET123")
        self.code = code
        self.status = status
        self.response = type("Response", (), {
            "status_code": code,
            "headers": {"Retry-After": str(retry_after)} if retry_after is not None else {},
        })()


class ReadTimeout(Exception):  # name-based detection, like httpx.ReadTimeout
    pass


class ConnectError(Exception):
    pass


@pytest.mark.parametrize(
    "code,expected",
    [
        (429, GeminiRateLimitError),
        (401, GeminiAuthOrModelError),
        (403, GeminiAuthOrModelError),
        (404, GeminiAuthOrModelError),
        (408, GeminiTimeoutError),
        (504, GeminiTimeoutError),
        (500, GeminiUnavailableError),
        (503, GeminiUnavailableError),
        (400, GeminiRequestError),
        (422, GeminiRequestError),
    ],
)
def test_http_codes_are_classified(code, expected):
    assert isinstance(classify_error(_Err(code=code)), expected)


@pytest.mark.parametrize(
    "status,expected",
    [
        ("RESOURCE_EXHAUSTED", GeminiRateLimitError),
        ("DEADLINE_EXCEEDED", GeminiTimeoutError),
        ("NOT_FOUND", GeminiAuthOrModelError),
        ("UNAVAILABLE", GeminiUnavailableError),
    ],
)
def test_status_strings_are_classified_when_code_missing(status, expected):
    assert isinstance(classify_error(_Err(status=status)), expected)


def test_timeout_by_exception_name():
    assert isinstance(classify_error(ReadTimeout("x")), GeminiTimeoutError)


def test_timeout_and_network_errors_are_classified():
    assert isinstance(classify_error(TimeoutError("x")), GeminiTimeoutError)
    assert isinstance(classify_error(ConnectError("x")), GeminiUnavailableError)


def test_unknown_exception_becomes_unavailable():
    assert isinstance(classify_error(RuntimeError("boom")), GeminiUnavailableError)


def test_classified_error_never_contains_upstream_text():
    assert "SECRET123" not in str(classify_error(_Err(code=500)))


def test_reasons_map_to_fallback_enum():
    assert classify_error(_Err(code=429)).reason == R.RATE_LIMITED
    assert classify_error(_Err(code=404)).reason == R.AUTH_OR_MODEL_ERROR


def test_missing_api_key_is_a_configuration_error():
    with pytest.raises(GeminiNotConfiguredError):
        GeminiTextGenerator(api_key="", model="m")


class _Response:
    text = '{"ok":true}'


class _Models:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.requested_models = []

    def generate_content(self, **kwargs):
        self.calls += 1
        self.requested_models.append(kwargs.get("model"))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _Client:
    def __init__(self, outcomes):
        self.models = _Models(outcomes)


def test_transient_gateway_timeout_is_retried_once(monkeypatch):
    client = _Client([_Err(code=504), _Response()])
    generator = GeminiTextGenerator(api_key="fake-test-key", model="m", client=client)
    monkeypatch.setattr(generator, "_build_config", lambda _: object())
    monkeypatch.setattr("app.services.gemini_client.time.sleep", lambda _: None)

    assert generator.generate(system_instruction="system", prompt="prompt") == '{"ok":true}'
    assert client.models.calls == 2


def test_project_rate_limit_does_not_call_fallback_model(monkeypatch):
    client = _Client([_Err(code=429), _Response()])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary-flash", fallback_model="fallback-flash", client=client
    )
    generator._build_config = lambda _: object()
    monkeypatch.setattr("app.services.gemini_client.time.sleep", lambda _: None)

    with pytest.raises(GeminiRateLimitError):
        generator.generate(system_instruction="system", prompt="prompt")
    assert client.models.requested_models == ["primary-flash"]


def test_primary_transient_failure_retries_then_succeeds(monkeypatch):
    client = _Client([_Err(code=503), _Response()])
    generator = GeminiTextGenerator(api_key="fake-test-key", model="primary", client=client)
    generator._build_config = lambda _: object()
    sleeps = []
    monkeypatch.setattr("app.services.gemini_client.random.uniform", lambda low, high: high)
    monkeypatch.setattr("app.services.gemini_client.time.sleep", sleeps.append)

    assert generator.generate(system_instruction="s", prompt="p") == '{"ok":true}'
    assert client.models.requested_models == ["primary", "primary"]
    assert sleeps == [0.5]


def test_primary_exhaustion_then_fallback_success(monkeypatch):
    client = _Client([_Err(code=503), _Err(code=504), _Response()])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary", fallback_model="fallback", client=client
    )
    generator._build_config = lambda _: object()
    monkeypatch.setattr("app.services.gemini_client.time.sleep", lambda _: None)

    assert generator.generate(system_instruction="s", prompt="p") == '{"ok":true}'
    assert client.models.requested_models == ["primary", "primary", "fallback"]


def test_both_models_fail_with_bounded_attempts(monkeypatch):
    client = _Client([_Err(code=503), _Err(code=504), _Err(code=503)])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary", fallback_model="fallback", client=client
    )
    generator._build_config = lambda _: object()
    monkeypatch.setattr("app.services.gemini_client.time.sleep", lambda _: None)

    with pytest.raises(GeminiUnavailableError):
        generator.generate(system_instruction="s", prompt="p")
    assert client.models.requested_models == ["primary", "primary", "fallback"]


@pytest.mark.parametrize("code", [401, 403, 404])
def test_permanent_errors_are_never_retried_or_fallback(code):
    client = _Client([_Err(code=code), _Response()])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary", fallback_model="fallback", client=client
    )
    generator._build_config = lambda _: object()

    with pytest.raises(GeminiAuthOrModelError):
        generator.generate(system_instruction="s", prompt="p")
    assert client.models.calls == 1


def test_retry_after_is_honoured_before_transient_retry(monkeypatch):
    client = _Client([_Err(code=503, retry_after=2), _Response()])
    generator = GeminiTextGenerator(api_key="fake-test-key", model="primary", client=client)
    generator._build_config = lambda _: object()
    sleeps = []
    monkeypatch.setattr("app.services.gemini_client.time.sleep", sleeps.append)

    assert generator.generate(system_instruction="s", prompt="p") == '{"ok":true}'
    assert sleeps == [2.0]


def test_long_retry_after_stops_automatic_retries_and_fallback():
    client = _Client([_Err(code=503, retry_after=60), _Response()])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary", fallback_model="fallback", client=client
    )
    generator._build_config = lambda _: object()

    with pytest.raises(GeminiUnavailableError):
        generator.generate(system_instruction="s", prompt="p")
    assert client.models.calls == 1


def test_rate_limit_respects_retry_after_without_calling_fallback(monkeypatch):
    client = _Client([_Err(code=429, retry_after=2), _Response()])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary", fallback_model="fallback", client=client
    )
    generator._build_config = lambda _: object()
    sleeps = []
    monkeypatch.setattr("app.services.gemini_client.time.sleep", sleeps.append)

    with pytest.raises(GeminiRateLimitError):
        generator.generate(system_instruction="s", prompt="p")
    assert client.models.requested_models == ["primary"]
    assert sleeps == []


def test_empty_response_is_not_retried_or_sent_to_fallback():
    client = _Client([type("Empty", (), {"text": " "})(), _Response()])
    generator = GeminiTextGenerator(
        api_key="fake-test-key", model="primary", fallback_model="fallback", client=client
    )
    generator._build_config = lambda _: object()

    from app.services.gemini_client import GeminiEmptyResponseError
    with pytest.raises(GeminiEmptyResponseError):
        generator.generate(system_instruction="s", prompt="p")
    assert client.models.calls == 1


def test_auth_error_is_not_retried():
    client = _Client([_Err(code=403), _Response()])
    generator = GeminiTextGenerator(api_key="fake-test-key", model="m", client=client)

    with pytest.raises(GeminiAuthOrModelError):
        generator.generate(system_instruction="system", prompt="prompt")
    assert client.models.calls == 1
