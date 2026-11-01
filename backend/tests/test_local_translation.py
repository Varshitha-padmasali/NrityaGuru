import pytest
import importlib.util
from pathlib import Path

from app.services.local_translation import (
    LocalTranslationError,
    M2M100LocalTranslator,
    NLLBLocalTranslator,
    VERIFIED_TRANSLATION_LANGUAGES,
    M2M100_VERIFIED_TRANSLATION_LANGUAGES,
    build_local_translator,
    detect_language,
)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("ಕೃಷ್ಣನು ತೋಟದಲ್ಲಿ ನೃತ್ಯ ಮಾಡುತ್ತಾನೆ.", "kn"),
        ("కృష్ణుడు తోటలో నృత్యం చేస్తున్నాడు.", "te"),
        ("கிருஷ்ணன் தோட்டத்தில் நடனமாடுகிறார்.", "ta"),
        ("कृष्ण बगीचे में नाचता है।", "hi"),
    ],
)
def test_m2m100_fails_closed_even_when_language_script_is_detected(text, code):
    assert detect_language(text).code == code
    assert code in VERIFIED_TRANSLATION_LANGUAGES
    assert code not in M2M100_VERIFIED_TRANSLATION_LANGUAGES
    with pytest.raises(LocalTranslationError, match="quality has not been verified"):
        M2M100LocalTranslator("/not-loaded-because-quality-is-unverified").translate(text, code)


def test_english_is_detected_without_invoking_local_translation():
    assert detect_language("Krishna is singing in the garden.").code == "en"


def test_builder_prefers_explicit_nllb_model_path(monkeypatch):
    monkeypatch.delenv("NLLB_MODEL_PATH", raising=False)
    translator = build_local_translator(nllb_model_path="/local/nllb", m2m100_model_path="/local/m2m")
    assert isinstance(translator, NLLBLocalTranslator)
    assert translator.model_path == "/local/nllb"


_NLLB_CACHE = Path.home() / ".cache/huggingface/hub/models--facebook--nllb-200-distilled-600M"


@pytest.mark.skipif(
    not importlib.util.find_spec("torch") or not _NLLB_CACHE.exists(),
    reason="Requires the locally cached NLLB model and PyTorch runtime.",
)
def test_cached_nllb_translation_quality_for_telugu_and_other_indic_languages():
    translator = NLLBLocalTranslator(str(_NLLB_CACHE))
    telugu = translator.translate_batch([
        "కృష్ణుడు తోటలో నృత్యం చేస్తున్నాడు.",
        "నాకు తెలుగు భాష చాలా ఇష్టం.",
        "రాముడు పుస్తకం చదువుతున్నాడు.",
    ], "te")
    assert telugu == [
        "Krishna is dancing in the garden.",
        "I love the Telugu language.",
        "Ram is reading a book.",
    ]
    assert translator.translate("ಕೃಷ್ಣನು ತೋಟದಲ್ಲಿ ನೃತ್ಯ ಮಾಡುತ್ತಾನೆ.", "kn") == "Krishna dances in the garden."
    assert translator.translate("கிருஷ்ணன் தோட்டத்தில் நடனமாடுகிறார்.", "ta") == "Krishna is dancing in the garden."
    assert translator.translate("कृष्ण बगीचे में नाचता है।", "hi") == "Krishna dances in the garden."
