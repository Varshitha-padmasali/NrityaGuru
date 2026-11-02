import logging

import pytest

from app.services.groq_client import (
    GroqAuthOrModelError,
    GroqRateLimitError,
    GroqFeedbackTextGenerator,
    GroqTextGenerator,
    GroqTimeoutError,
    _safe_error,
)


class _CompletionResponse:
    def __init__(self, content):
        self.choices = [type("Choice", (), {"message": type("Message", (), {"content": content})()})()]


class _Completions:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


def _client(content="{\"predictions\":[]}", error=None):
    completions = _Completions(_CompletionResponse(content), error)
    return type("Client", (), {"chat": type("Chat", (), {"completions": completions})()})(), completions


def test_uses_strict_structured_json_and_configured_model():
    client, completions = _client()
    generator = GroqTextGenerator(api_key="test-only", model="openai/gpt-oss-120b", client=client)

    assert generator.generate(system_instruction="system", prompt="prompt") == '{"predictions":[]}'
    sent = completions.calls[0]
    assert sent["model"] == "openai/gpt-oss-120b"
    assert sent["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "prompt"},
    ]
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["strict"] is True
    prediction_schema = sent["response_format"]["json_schema"]["schema"]["properties"]["predictions"]["items"]
    assert {"original_word", "english_meaning", "mudra_name", "explanation", "confidence", "prediction_source"} <= set(prediction_schema["properties"])
    assert prediction_schema["properties"]["mudra_name"] == {"type": "string"}


def test_feedback_generator_uses_evidence_citation_json_schema():
    content = '{"overall_summary":"Supported summary.","observations":[],"suggestions":[]}'
    client, completions = _client(content)
    generator = GroqFeedbackTextGenerator(api_key="test-only", model="test-feedback", client=client)

    assert generator.generate(system_instruction="system", prompt="trusted evidence") == content
    schema = completions.calls[0]["response_format"]["json_schema"]["schema"]
    assert set(schema["required"]) == {"overall_summary", "observations", "suggestions"}
    assert "evidence_ids" in schema["properties"]["observations"]["items"]["properties"]


def test_groq_429_is_classified_without_retry():
    error = type("RateLimitError", (Exception,), {"status_code": 429})("secret body")
    client, completions = _client(error=error)
    generator = GroqTextGenerator(api_key="test-only", model="test", client=client)

    with pytest.raises(GroqRateLimitError):
        generator.generate(system_instruction="s", prompt="p")
    assert len(completions.calls) == 1


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, GroqAuthOrModelError), (403, GroqAuthOrModelError), (404, GroqAuthOrModelError), (429, GroqRateLimitError)],
)
def test_api_statuses_are_mapped_to_safe_errors(status, expected):
    error = type("APIStatusError", (Exception,), {"status_code": status})("credential must not leak")
    assert isinstance(_safe_error(error), expected)


def test_timeout_is_classified_safely():
    error = type("APITimeoutError", (Exception,), {})("secret timeout details")
    assert isinstance(_safe_error(error), GroqTimeoutError)


def test_error_logging_never_includes_provider_body(caplog):
    secret = "do-not-log-this-secret"
    error = type("RateLimitError", (Exception,), {"status_code": 429})(secret)
    client, _ = _client(error=error)
    generator = GroqTextGenerator(api_key=secret, model="test", client=client)
    caplog.set_level(logging.INFO)

    with pytest.raises(GroqRateLimitError):
        generator.generate(system_instruction="s", prompt="p")
    assert secret not in caplog.text
