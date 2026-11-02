import json

from fastapi.testclient import TestClient

from app.api.deps import get_limiter, get_sequence_generator
from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowLimiter
from app.db.database import get_db
from app.db.seed import load_seed
from app.main import create_app


class QueueGenerator:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def generate(self, *, system_instruction, prompt):
        self.calls.append((system_instruction, prompt))
        if "Task: identify the input language" in system_instruction:
            source = prompt.split("The following JSON string is the exact original input: ", 1)[-1]
            text = json.loads(source)
            from app.services.multilingual_sequence import _english_fallback_analysis, _split_sentences
            return json.dumps(_english_fallback_analysis(text, _split_sentences(text)).model_dump(mode="python"), ensure_ascii=False)
        response = self.responses.pop(0) if self.responses else {}
        return json.dumps(response, ensure_ascii=False)


def _client(db_session, *, generator=None, allow_unverified=True):
    settings = Settings(
        _env_file=None,
        app_env="testing",
        allow_unverified_records=allow_unverified,
        tutor_rate_limit_per_minute=60,
    )
    app = create_app(settings)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_sequence_generator] = lambda: generator
    app.dependency_overrides[get_limiter] = lambda: SlidingWindowLimiter(60, 60)
    return TestClient(app)


def test_sequence_api_returns_only_meaningful_concepts(db_session):
    load_seed(db_session)
    text = "Peacock is dancing in the rain."
    client = _client(db_session, generator=None)
    response = client.post("/api/knowledge/sequence", json={"text": text})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "ai_assisted" and body["gemini_used"] is False
    assert body["sentence_translations"] == [{
        "position": 1,
        "original_sentence": text,
        "english_translation": None,
        "translated": False,
        "note": None,
    }]
    assert [event["phrase"] for event in body["events"]] == ["Peacock", "dancing", "rain"]
    assert [step["phrase"] for step in body["ordered_sequence"]] == ["Peacock", "dancing", "rain"]
    assert [step["mudra_id"] for step in body["ordered_sequence"]] == ["mudra_mayura", "mudra_allapadma", "mudra_pataka"]
    assert [step["selection_type"] for step in body["ordered_sequence"]] == [
        "source_supported", "source_supported", "knowledge_base_unverified"
    ]
    assert body["ordered_sequence"][0]["source_citations"][0]["claim_scope"] == (
        "The source is recorded for this concept-to-mudra association; it is not teacher-verified unless the status says verified."
    )


def test_sequence_api_sends_only_unmatched_concepts_to_groq(db_session):
    load_seed(db_session)
    generator = QueueGenerator({"selections": [
        {"event_order": 2, "mudra_ids": ["mudra_mayura"], "confidence": 0.7,
         "reason": "A catalogue suggestion for zephyr."},
    ]})
    client = _client(db_session, generator=generator)
    response = client.post("/api/knowledge/sequence", json={"text": "The river and zephyr."})

    assert response.status_code == 200
    body = response.json()
    assert [event["phrase"] for event in body["events"]] == ["river", "zephyr"]
    assert [step["phrase"] for step in body["ordered_sequence"]] == ["river", "zephyr"]
    assert [step["selection_type"] for step in body["ordered_sequence"]] == [
        "source_supported", "ai_inferred",
    ]
    groq_payload = json.loads(generator.calls[0][1])
    assert [event["phrase"] for event in groq_payload["events"]] == ["zephyr"]


def test_sequence_api_skips_translation_for_each_english_sentence(db_session):
    load_seed(db_session)
    client = _client(db_session)
    response = client.post("/api/knowledge/sequence", json={"text": "The river flows. A tree stands."})
    assert response.status_code == 200
    body = response.json()
    assert len(body["sentence_translations"]) == 2
    assert [item["original_sentence"] for item in body["sentence_translations"]] == ["The river flows.", "A tree stands."]
    assert all(item["translated"] is False and item["english_translation"] is None for item in body["sentence_translations"])
    assert body["gemini_used"] is False
    assert "word_predictions" not in body


def test_sequence_api_returns_csv_knowledge_matches_without_ai(db_session):
    load_seed(db_session)
    client = _client(db_session, generator=None)
    response = client.post("/api/knowledge/sequence", json={"text": "Krishna is singing"})
    assert response.status_code == 200
    body = response.json()
    assert [(step["phrase"], step["mudra_id"]) for step in body["ordered_sequence"]] == [
        ("Krishna", "mudra_mrigasirsha"),
        ("singing", "mudra_hamsasya"),
    ]
    assert all(step["selection_type"] == "knowledge_base_unverified" for step in body["ordered_sequence"])
    assert all(step["image_url"] for step in body["ordered_sequence"])
    assert body["unmapped_concepts"] == []


def test_sequence_api_respects_unverified_access_setting(db_session):
    load_seed(db_session)
    client = _client(db_session, allow_unverified=False)
    response = client.post("/api/knowledge/sequence", json={"text": "river", "include_unverified": True})
    assert response.status_code == 403
