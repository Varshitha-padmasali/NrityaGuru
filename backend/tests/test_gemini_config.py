"""Needs real pydantic-settings."""
import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _clean(monkeypatch):
    for k in (
        "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_TIMEOUT_SECONDS", "GEMINI_THINKING_LEVEL",
        "GEMINI_MAX_RETRIES", "GEMINI_RETRY_BASE_SECONDS",
    ):
        monkeypatch.delenv(k, raising=False)


def test_defaults(monkeypatch):
    _clean(monkeypatch)
    s = Settings(_env_file=None)
    assert s.gemini_model == "gemini-3.8-flash"
    assert s.gemini_timeout_seconds == 15
    assert s.gemini_max_retries == 1
    assert s.gemini_retry_base_seconds == 0.5
    assert s.gemini_thinking_level is None
    assert s.max_video_upload_mb == 20


def test_video_upload_limit_cannot_exceed_20_mb(monkeypatch):
    monkeypatch.setenv("MAX_VIDEO_UPLOAD_MB", "21")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_thinking_level_accepts_valid_values(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "LOW")
    assert Settings(_env_file=None).gemini_thinking_level == "LOW"


@pytest.mark.parametrize("bad", ["MINIMAL", "low-ish", "0"])
def test_invalid_thinking_level_is_rejected(monkeypatch, bad):
    _clean(monkeypatch)
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", bad)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("bad", ["0", "-5", "500"])
def test_invalid_timeout_is_rejected(monkeypatch, bad):
    _clean(monkeypatch)
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", bad)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(("name", "bad"), [
    ("GEMINI_MAX_RETRIES", "-1"),
    ("GEMINI_MAX_RETRIES", "2"),
    ("GEMINI_RETRY_BASE_SECONDS", "0"),
    ("GEMINI_RETRY_BASE_SECONDS", "6"),
])
def test_invalid_gemini_retry_settings_are_rejected(monkeypatch, name, bad):
    _clean(monkeypatch)
    monkeypatch.setenv(name, bad)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("bad", ["0", "-1", "601"])
def test_invalid_rate_limit_is_rejected(monkeypatch, bad):
    monkeypatch.setenv("TUTOR_RATE_LIMIT_PER_MINUTE", bad)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_rate_limit_default(monkeypatch):
    monkeypatch.delenv("TUTOR_RATE_LIMIT_PER_MINUTE", raising=False)
    assert Settings(_env_file=None).tutor_rate_limit_per_minute == 20


def test_mock_evaluation_is_off_by_default(monkeypatch):
    monkeypatch.delenv("USE_MOCK_EVALUATION", raising=False)
    assert Settings(_env_file=None).use_mock_evaluation is False
