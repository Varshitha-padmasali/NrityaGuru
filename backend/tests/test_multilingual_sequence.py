import json

import pytest

from app.core.enums import VerificationStatus
from app.db.seed import load_seed
from app.schemas.multilingual_sequence import SequenceMode, SelectionType
from app.services.groq_client import GroqRateLimitError, GroqUnavailableError
from app.services.local_translation import LocalTranslationError
from app.services.multilingual_sequence import (
    _english_fallback_analysis,
    _local_translation_analysis,
    _split_sentences,
    generate_multilingual_sequence,
)


class QueueGenerator:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def generate(self, *, system_instruction, prompt):
        self.calls.append((system_instruction, prompt))
        if "Task: identify the input language" in system_instruction:
            if self.responses and "sentence_translations" in self.responses[0]:
                response = self.responses.pop(0)
            else:
                source = prompt.split("The following JSON string is the exact original input: ", 1)[-1]
                text = json.loads(source)
                response = _english_fallback_analysis(text, _split_sentences(text)).model_dump(mode="python")
            return json.dumps(response, ensure_ascii=False)
        response = self.responses.pop(0) if self.responses else {}
        return json.dumps(response, ensure_ascii=False)


class FailOnSecondCall:
    def __init__(self, first_response):
        self.first_response = first_response
        self.calls = 0

    def generate(self, *, system_instruction, prompt):
        self.calls += 1
        if self.calls == 1:
            return json.dumps(self.first_response, ensure_ascii=False)
        raise GroqUnavailableError("mock unavailable")


class FakeLocalTranslator:
    def translate(self, text, source_language):
        translations = {
            "ಕೃಷ್ಣನು ತೋಟದಲ್ಲಿ ನೃತ್ಯ ಮಾಡುತ್ತಾನೆ.": "Krishna dances in the garden.",
            "కృష్ణుడు తోటలో నృత్యం చేస్తున్నాడు.": "Krishna dances in the garden.",
            "கிருஷ்ணன் தோட்டத்தில் நடனமாடுகிறார்.": "Krishna dances in the garden.",
            "कृष्ण बगीचे में नाचता है।": "Krishna dances in the garden.",
        }
        if text not in translations:
            raise LocalTranslationError("mock local translation unavailable")
        return translations[text]

    def translate_batch(self, words, source_language):
        meanings = {
            # Fake context-sensitive examples. This mirrors a batch translation
            # result; production alignment must use these meanings, never positions.
            "ಕೃಷ್ಣನು": "Krishna", "ತೋಟದಲ್ಲಿ": "garden", "ನೃತ್ಯ": "dances", "ಮಾಡುತ್ತಾನೆ": "does",
            "కృష్ణుడు": "Krishna", "తోటలో": "garden", "నృత్యం": "dances", "చేస్తున్నాడు": "is",
            "கிருஷ்ணன்": "Krishna", "தோட்டத்தில்": "garden", "நடனமாடுகிறார்": "dances",
            "कृष्ण": "Krishna", "बगीचे": "garden", "में": "in", "नाचता": "dances", "है": "is",
            "నాకు": "I", "తెలుగు": "Telugu", "భాష": "language", "చాలా": "very",
            "ఇష్టం": "love", "రాముడు": "Ram", "పుస్తకం": "book", "చదువుతున్నాడు": "reading",
            "हम": "We", "दिवाली": "Diwali", "मनाते": "celebrate", "हैं": "are",
            "क्योंकि": "because", "राम": "Ram", "ने": "by", "रावण": "Ravana",
            "को": "to", "मारा": "killed", "था": "was",
        }
        return [meanings.get(word, "") for word in words]


class OrderedSelectionGenerator:
    def __init__(self, mudra_id="mudra_allapadma"):
        self.mudra_id = mudra_id
        self.calls = []

    def generate(self, *, system_instruction, prompt):
        self.calls.append((system_instruction, prompt))
        events = json.loads(prompt)["events"]
        return json.dumps({"selections": [
            {"event_order": row["order"], "mudra_ids": [self.mudra_id], "confidence": 0.5}
            for row in events
        ]})


class WordSelectionGenerator:
    def __init__(self, selections, default_id="mudra_pataka", confidence_map=None):
        self.selections = selections
        self.default_id = default_id
        self.confidence_map = confidence_map or {}
        self.calls = []

    def generate(self, *, system_instruction, prompt):
        self.calls.append((system_instruction, prompt))
        events = json.loads(prompt)["events"]
        return json.dumps({"selections": [
            {
                "event_order": row["order"],
                "mudra_ids": [self.selections.get(row["original_word"].casefold(), self.default_id)],
                "confidence": self.confidence_map.get(row["original_word"].casefold(), 0.4),
                "reason": "Mock prediction for every input word.",
            }
            for row in events
        ]})


def _analysis(text, code="en", name="English"):
    phrases = {
        "Krishna is dancing in the garden.": [
            ("Krishna", "entity", ["Krishna"]),
            ("dancing", "action", ["dance"]),
            ("garden", "location", ["garden"]),
        ],
        "The lotus blooms beside the river.": [
            ("lotus", "object", ["lotus"]),
            ("blooms", "action", ["bloom"]),
            ("river", "nature", ["river"]),
        ],
        "ಕೃಷ್ಣನು ತೋಟದಲ್ಲಿ ನೃತ್ಯ ಮಾಡುತ್ತಾನೆ.": [
            ("ಕೃಷ್ಣನು", "entity", ["Krishna"]),
            ("ತೋಟದಲ್ಲಿ", "location", ["garden"]),
            ("ನೃತ್ಯ ಮಾಡುತ್ತಾನೆ", "action", ["dance"]),
        ],
    }
    rows = phrases.get(text, [(text, "action", ["dance"])])
    return {
        "language_code": code,
        "language_name": name,
        "language_confidence": 0.92,
        "sentence_translations": [
            {"order": i, "translation": sentence if code == "en" else "Mock English translation."}
            for i, sentence in enumerate(_split_sentences(text), start=1)
        ],
        "events": [
            {"order": i, "phrase": phrase, "event_type": kind, "concepts": [phrase],
             "lookup_terms": terms, "negated": False, "context": ""}
            for i, (phrase, kind, terms) in enumerate(rows, start=1)
        ],
        "caveats": [],
    }


def _add_translations(analysis, text):
    analysis["sentence_translations"] = [
        {"order": i, "translation": sentence if all(ord(char) < 128 for char in sentence) else "Mock English translation."}
        for i, sentence in enumerate(_split_sentences(text), start=1)
    ]
    return analysis


def _decisions(rows):
    return {"selections": rows}


def test_english_sequence_omits_function_words_and_labels_groq_predictions(db_session):
    load_seed(db_session)
    text = "Krishna is dancing in the garden."
    generator = OrderedSelectionGenerator("mudra_shikhara")
    result = generate_multilingual_sequence(db_session, text, mode=SequenceMode.AI_ASSISTED, generator=generator, include_unverified=False)
    assert result.detected_language.code == "en" and result.gemini_used is True
    assert [step.phrase for step in result.ordered_sequence] == ["Krishna", "dancing", "garden"]
    assert [step.mudra_id for step in result.ordered_sequence] == [
        "mudra_shikhara", "mudra_allapadma", "mudra_shikhara",
    ]
    assert [step.selection_type for step in result.ordered_sequence] == [
        SelectionType.AI_INFERRED, SelectionType.SOURCE_SUPPORTED, SelectionType.AI_INFERRED,
    ]
    assert "does not support this AI-inferred association with the lyric concept" in result.ordered_sequence[0].source_citations[0].claim_scope
    assert all(step.original_text == text for step in result.ordered_sequence)
    assert len(generator.calls) == 1


def test_example_builds_groq_predictions_for_content_words_only(db_session):
    load_seed(db_session)
    text = "Krishna is singing and dancing in the garden."

    class PerWordPredictionGenerator:
        def __init__(self):
            self.calls = []

        def generate(self, *, system_instruction, prompt):
            self.calls.append((system_instruction, prompt))
            events = json.loads(prompt)["events"]
            selected = {"krishna": "Shikhara", "singing": "Hamsasya", "dancing": "Allapadma", "garden": "Mayura"}
            return json.dumps({"predictions": [{
                "concept": event["concept"],
                "original_word": event["original_word"],
                "english_meaning": event["english_meaning"],
                "mudra_name": selected.get(event["original_word"].casefold(), "Pataka"),
                "explanation": "Mock best guess for this word.",
                "confidence": 0.5,
                "prediction_source": "AI Prediction",
            } for event in events]})

    generator = PerWordPredictionGenerator()
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, include_unverified=False)
    expected_words = ["Krishna", "singing", "dancing", "garden"]
    assert [event.phrase for event in result.events] == expected_words
    assert [step.event_order for step in result.ordered_sequence] == list(range(1, len(expected_words) + 1))
    assert [step.phrase for step in result.ordered_sequence] == expected_words
    assert [word.original_word for word in result.word_alignments] == expected_words
    assert all(word.used_for_mudra_prediction for word in result.word_alignments)
    assert [step.mudra_name for step in result.ordered_sequence] == ["Shikhara", "Hamsasya", "Allapadma", "Mayura"]
    selection_payload = json.loads(generator.calls[0][1])
    assert [event["phrase"] for event in selection_payload["events"]] == ["Krishna", "garden"]
    assert "word_predictions" not in selection_payload and "words" not in selection_payload
    assert len(selection_payload["catalogue"]) == 52
    assert all({"id", "name", "description"} <= row.keys() for row in selection_payload["catalogue"])
    assert all({"description", "meaning", "usages"} <= row.keys() for row in selection_payload["catalogue"])
    assert "expert Bharatanatyam mudra recommendation assistant" in generator.calls[0][0]
    assert '"predictions"' in generator.calls[0][0] and "mudra_name" in generator.calls[0][0]
    assert [step.selection_type for step in result.ordered_sequence] == [
        SelectionType.AI_INFERRED, SelectionType.SOURCE_SUPPORTED,
        SelectionType.SOURCE_SUPPORTED, SelectionType.AI_INFERRED,
    ]


def test_source_supported_english_candidates_can_be_used_without_gemini(db_session):
    load_seed(db_session)
    text = "The river flows."
    result = generate_multilingual_sequence(db_session, text, mode=SequenceMode.KNOWLEDGE_BASE, generator=None, include_unverified=True)
    assert result.gemini_used is False
    assert [step.mudra_id for step in result.ordered_sequence] == ["mudra_pataka", "mudra_pataka"]
    assert all(step.selection_type == SelectionType.SOURCE_SUPPORTED for step in result.ordered_sequence)
    assert all(step.verification_status == VerificationStatus.SOURCE_CITED for step in result.ordered_sequence)
    assert [step.phrase for step in result.ordered_sequence] == ["river", "flows"]
    assert [step.event_orders for step in result.ordered_sequence] == [[1], [2]]


def test_step_image_comes_from_the_selected_database_record(db_session):
    load_seed(db_session)
    result = generate_multilingual_sequence(
        db_session, "The river flows.", mode=SequenceMode.KNOWLEDGE_BASE, include_unverified=True
    )
    assert result.ordered_sequence[0].mudra_id == "mudra_pataka"
    assert result.ordered_sequence[0].image_url == "/static/mudras/pataka.png"


def test_ai_mode_skips_groq_when_every_concept_has_a_database_match(db_session):
    load_seed(db_session)
    generator = QueueGenerator()
    result = generate_multilingual_sequence(
        db_session, "The river flows.", mode="ai_assisted", generator=generator, include_unverified=False
    )
    assert [step.mudra_id for step in result.ordered_sequence] == ["mudra_pataka", "mudra_pataka"]
    assert generator.calls == []
    assert result.gemini_used is False


def test_unverified_csv_matches_remain_visible_when_groq_is_unavailable(db_session):
    load_seed(db_session)
    generator = QueueGenerator()
    result = generate_multilingual_sequence(
        db_session,
        "Krishna is singing",
        mode=SequenceMode.AI_ASSISTED,
        generator=generator,
        include_unverified=True,
    )
    assert [step.phrase for step in result.ordered_sequence] == ["Krishna", "singing"]
    assert [step.mudra_id for step in result.ordered_sequence] == ["mudra_mrigasirsha", "mudra_hamsasya"]
    assert all(step.selection_type == SelectionType.KNOWLEDGE_BASE_UNVERIFIED for step in result.ordered_sequence)
    assert all(step.image_url for step in result.ordered_sequence)
    assert all("teacher-reviewed" in step.confidence_meaning for step in result.ordered_sequence)
    assert result.unmapped_concepts == []
    assert generator.calls == []


def test_english_adjective_can_match_an_existing_catalogue_mudra(db_session):
    load_seed(db_session)
    result = generate_multilingual_sequence(
        db_session,
        "The beautiful lotus blooms.",
        mode=SequenceMode.AI_ASSISTED,
        generator=QueueGenerator(),
        include_unverified=True,
    )
    adjective = next(step for step in result.ordered_sequence if step.phrase == "beautiful")
    assert adjective.mudra_id == "mudra_allapadma"
    assert adjective.selection_type == SelectionType.KNOWLEDGE_BASE_UNVERIFIED
    assert adjective.image_url == "/static/mudras/alapadma.png"


def test_english_pronoun_can_match_an_existing_catalogue_mudra(db_session):
    load_seed(db_session)
    result = generate_multilingual_sequence(
        db_session,
        "He dances",
        mode=SequenceMode.AI_ASSISTED,
        generator=QueueGenerator(),
        include_unverified=True,
    )
    pronoun = next(step for step in result.ordered_sequence if step.phrase == "He")
    assert pronoun.mudra_id == "mudra_suchi"
    assert pronoun.selection_type == SelectionType.KNOWLEDGE_BASE_UNVERIFIED
    assert pronoun.image_url == "/static/mudras/suchi.png"


def test_repeated_meaningful_word_occurrences_remain_individual_ordered_steps(db_session):
    load_seed(db_session)
    text = "The river passes a tree and then the river."
    result = generate_multilingual_sequence(
        db_session, text, mode=SequenceMode.KNOWLEDGE_BASE, include_unverified=True
    )
    river_events = [event for event in result.events if event.phrase.casefold() == "river"]
    river_steps = [step for step in result.ordered_sequence if step.phrase.casefold() == "river"]
    assert [event.order for event in river_events] == [1, 4]
    assert [step.event_order for step in river_steps] == [1, 4]
    assert [step.position for step in result.ordered_sequence] == [1, 2, 3]
    assert [step.mudra_id for step in result.ordered_sequence] == [
        "mudra_pataka", "mudra_tripataka", "mudra_pataka"
    ]


def test_repeated_mudra_after_another_event_keeps_temporal_position(db_session):
    load_seed(db_session)
    result = generate_multilingual_sequence(
        db_session, "A river, then a tree, then clouds.", mode="knowledge_base", include_unverified=True
    )
    assert [step.mudra_id for step in result.ordered_sequence] == [
        "mudra_pataka", "mudra_tripataka", "mudra_pataka"
    ]


@pytest.mark.parametrize(
    ("text", "expected_ids", "expected_unmapped"),
    [
        ("The lotus blooms beside the river.", ["mudra_allapadma", "mudra_pataka"], {"blooms"}),
        ("The mother lovingly holds her child.", [], {"mother", "lovingly", "holds", "child"}),
            ("The peacock spreads its feathers.", ["mudra_mayura"], {"spreads", "feathers"}),
        ("The lotus blooms by the river. Krishna is singing and dancing in the garden.",
         ["mudra_allapadma", "mudra_pataka", "mudra_allapadma"], {"Krishna", "singing", "garden"}),
        ("Pathaka and Tripathaka appear beside the clouds.", ["mudra_pataka", "mudra_tripataka", "mudra_pataka"], set()),
    ],
)
def test_requested_english_lyrics_examples_use_database_or_report_gaps(db_session, text, expected_ids, expected_unmapped):
    load_seed(db_session)
    result = generate_multilingual_sequence(db_session, text, mode="knowledge_base", include_unverified=True)
    assert [step.mudra_id for step in result.ordered_sequence] == expected_ids
    assert expected_unmapped <= {row.concept for row in result.unmapped_concepts}
    assert all(step.selection_type == SelectionType.SOURCE_SUPPORTED for step in result.ordered_sequence)


def test_invalid_ai_ids_are_discarded_and_do_not_invent_citations(db_session):
    load_seed(db_session)
    text = "A zephyr arrives."
    generator = WordSelectionGenerator({}, default_id="not_a_database_id")
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, include_unverified=False)
    assert result.ordered_sequence == []
    assert {item.concept for item in result.unmapped_concepts} == {"zephyr", "arrives"}
    assert any("52-mudra catalogue" in caveat for caveat in result.interpretation_caveats)


def test_negated_source_match_is_not_mislabelled_as_a_traditional_positive_usage(db_session):
    load_seed(db_session)
    text = "The river does not flow."
    generator = WordSelectionGenerator({"flow": "mudra_pataka"})
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, include_unverified=False)
    flow_step = next(step for step in result.ordered_sequence if step.phrase == "flow")
    assert flow_step.selection_type == SelectionType.AI_INFERRED
    assert "negated" in " ".join(flow_step.uncertainty_notes)
    assert all("does not support this AI-inferred association" in citation.claim_scope for citation in flow_step.source_citations)


def test_reusing_a_mudra_does_not_merge_ai_inference_into_a_source_supported_step(db_session):
    load_seed(db_session)
    text = "The river is near the garden."
    generator = WordSelectionGenerator({"garden": "mudra_pataka"})
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, include_unverified=False)
    assert [step.selection_type for step in result.ordered_sequence] == [
        SelectionType.SOURCE_SUPPORTED, SelectionType.AI_INFERRED,
    ]
    assert [step.phrase for step in result.ordered_sequence] == ["river", "garden"]


def test_eight_mudra_catalogue_never_substitutes_an_unrelated_gesture(db_session):
    load_seed(db_session)
    restricted = generate_multilingual_sequence(
        db_session, "The moon shines.", mode="knowledge_base", include_unverified=True, catalogue_mode="eight_mudra"
    )
    unrestricted = generate_multilingual_sequence(
        db_session, "The moon shines.", mode="knowledge_base", include_unverified=True
    )
    assert restricted.catalogue_mode == "eight_mudra"
    assert restricted.ordered_sequence == []
    assert {item.concept for item in restricted.unmapped_concepts} >= {"moon"}
    assert [step.mudra_id for step in unrestricted.ordered_sequence] == ["mudra_ardhachandra"]


def test_full_catalogue_is_default_and_ai_inference_still_uses_real_catalogue_ids(db_session):
    load_seed(db_session)
    text = "A zephyr appears."
    generator = OrderedSelectionGenerator("mudra_berunda")
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, include_unverified=False)
    assert result.catalogue_mode == "all"
    assert result.ordered_sequence[0].mudra_id == "mudra_berunda"
    assert result.ordered_sequence[0].selection_type == SelectionType.AI_INFERRED
    assert result.ordered_sequence[0].source_citations


@pytest.mark.parametrize(
    ("text", "expected_phrases", "negated_phrase"),
    [
        ("Krishna is singing and dancing in the garden.", ["Krishna", "singing", "dancing", "garden"], None),
        ("The lotus blooms by the river.", ["lotus", "blooms", "river"], None),
        ("The beautiful lotus blooms in the river.", ["beautiful", "lotus", "blooms", "river"], None),
        ("A peacock dances in the rain.", ["peacock", "dances", "rain"], None),
        ("The young girl is holding a flower.", ["young", "girl", "holding", "flower"], None),
        ("Krishna is not dancing.", ["Krishna", "dancing"], "dancing"),
        ("He is dancing in the garden.", ["He", "dancing", "garden"], None),
        ("The beautiful moon shines above the temple.", ["beautiful", "moon", "shines", "temple"], None),
    ],
)
def test_english_fallback_extracts_ordered_content_and_keeps_context(text, expected_phrases, negated_phrase):
    analysis = _english_fallback_analysis(text, _split_sentences(text))
    assert [event.phrase for event in analysis.events] == expected_phrases
    assert all(text.find(event.phrase) >= 0 for event in analysis.events)
    if "beautiful" in expected_phrases or "young" in expected_phrases:
        adjective = next(event for event in analysis.events if event.phrase in {"beautiful", "young"})
        assert adjective.event_type == "adjective"
    if "blooms" in expected_phrases:
        bloom = next(event for event in analysis.events if event.phrase == "blooms")
        assert bloom.event_type == "verb"
    if negated_phrase:
        negated = next(event for event in analysis.events if event.phrase == negated_phrase)
        assert negated.negated is True
        assert "not" in negated.context


def test_groq_receives_content_words_and_the_full_catalogue(db_session):
    load_seed(db_session)
    text = "The river flows by a zephyr."
    generator = OrderedSelectionGenerator("mudra_allapadma")
    result = generate_multilingual_sequence(
        db_session, text, mode=SequenceMode.AI_ASSISTED, generator=generator, include_unverified=True
    )
    assert [step.phrase for step in result.ordered_sequence] == ["river", "flows", "zephyr"]
    assert [step.selection_type for step in result.ordered_sequence] == [
        SelectionType.SOURCE_SUPPORTED, SelectionType.SOURCE_SUPPORTED, SelectionType.AI_INFERRED,
    ]
    payload = json.loads(generator.calls[0][1])
    assert [event["phrase"] for event in payload["events"]] == ["zephyr"]
    assert all("river flows" in event["context"] for event in payload["events"])
    assert set(payload["evidence_candidates"]) == {str(event["order"]) for event in payload["events"]}
    assert len(payload["catalogue"]) == 52


def test_selection_rejects_mudra_names_outside_the_catalogue(db_session):
    load_seed(db_session)
    text = "A zephyr appears."

    class InvalidNameGenerator:
        def __init__(self):
            self.calls = []

        def generate(self, *, system_instruction, prompt):
            self.calls.append((system_instruction, prompt))
            events = json.loads(prompt)["events"]
            return json.dumps({"predictions": [{
                "concept": event["concept"],
                "original_word": event["original_word"],
                "english_meaning": event["english_meaning"],
                "mudra_name": "InventedMudra",
                "explanation": "Not a real catalogue item.",
                "confidence": 0.55,
                "prediction_source": "AI Prediction",
            } for event in events]})

    generator = InvalidNameGenerator()
    result = generate_multilingual_sequence(
        db_session, text, mode="ai_assisted", generator=generator, include_unverified=False
    )
    assert len(generator.calls) == 1  # English content words are extracted locally.
    payload = json.loads(generator.calls[0][1])
    assert len(payload["catalogue"]) == 52
    assert result.ordered_sequence == []
    assert any("not in the 52-mudra catalogue" in item for item in result.interpretation_caveats)


def test_groq_handles_content_words_with_unmatched_concepts(db_session):
    load_seed(db_session)
    generator = WordSelectionGenerator({"krishna": "mudra_shikhara", "garden": "mudra_mayura"})
    result = generate_multilingual_sequence(
        db_session, "Krishna and garden.", mode="ai_assisted", generator=generator,
        include_unverified=False,
    )
    assert len(generator.calls) == 1
    assert [step.event_order for step in result.ordered_sequence] == [1, 2]
    assert all(step.selection_type == SelectionType.AI_INFERRED for step in result.ordered_sequence)
    assert result.unmapped_concepts == []


def test_groq_prompt_requires_a_best_guess_even_for_weak_matches(db_session):
    load_seed(db_session)
    generator = WordSelectionGenerator(
        {"zephyr": "mudra_pataka", "appears": "mudra_pataka"},
        confidence_map={"zephyr": 0.1, "appears": 0.05},
    )
    result = generate_multilingual_sequence(
        db_session, "A zephyr appears.", mode="ai_assisted", generator=generator,
        include_unverified=False,
    )
    assert len(generator.calls) == 1
    assert "Never return null" in generator.calls[0][0]
    assert "choose the closest available mudra even if the fit is poor" in generator.calls[0][0]
    assert len(result.ordered_sequence) == 2
    assert all(step.selection_type == SelectionType.AI_INFERRED for step in result.ordered_sequence)
    assert result.ordered_sequence[0].confidence == 0.1
    assert result.ordered_sequence[1].confidence == 0.05
    assert result.unmapped_concepts == []


def test_groq_null_prediction_is_rejected_instead_of_silently_accepting_no_guess(db_session):
    load_seed(db_session)
    generator = QueueGenerator({"predictions": [
        {"concept": "zephyr", "mudra_id": None},
        {"concept": "appears", "mudra_id": None},
    ]})
    result = generate_multilingual_sequence(
        db_session, "A zephyr appears.", mode="ai_assisted", generator=generator,
        include_unverified=False,
    )
    assert result.ordered_sequence == []
    assert any("invalid response" in item.casefold() for item in result.interpretation_caveats), result.interpretation_caveats


def test_groq_invalid_prediction_id_is_rejected(db_session):
    load_seed(db_session)
    generator = WordSelectionGenerator({}, default_id="invented_mudra")
    result = generate_multilingual_sequence(
        db_session, "A zephyr appears.", mode="ai_assisted", generator=generator,
        include_unverified=False,
    )
    assert result.ordered_sequence == []
    assert any("not in the 52-mudra catalogue" in item for item in result.interpretation_caveats)


def test_gemini_quota_error_keeps_database_matches_and_does_not_fabricate_ai_steps(db_session):
    class QuotaGenerator:
        def __init__(self):
            self.calls = 0

        def generate(self, *, system_instruction, prompt):
            self.calls += 1
            raise GroqRateLimitError("Groq rate limit reached.")

    load_seed(db_session)
    generator = QuotaGenerator()
    result = generate_multilingual_sequence(
        db_session, "Krishna is singing and dancing in the garden.",
        mode="ai_assisted", generator=generator, include_unverified=False,
    )
    assert generator.calls == 1
    assert [step.mudra_name for step in result.ordered_sequence] == ["Hamsasya", "Allapadma"]
    assert [step.selection_type for step in result.ordered_sequence] == [
        SelectionType.SOURCE_SUPPORTED, SelectionType.SOURCE_SUPPORTED,
    ]
    assert "rate or quota limit" in " ".join(result.interpretation_caveats)
    assert {item.concept for item in result.unmapped_concepts} == {"Krishna", "garden"}


def test_english_input_skips_translation_without_gemini(db_session):
    load_seed(db_session)
    result = generate_multilingual_sequence(db_session, "The river flows.", mode="ai_assisted", generator=None, include_unverified=False)
    assert result.gemini_used is False
    assert result.ordered_sequence[0].mudra_id == "mudra_pataka"
    assert result.detected_language.code == "en"
    assert result.sentence_translations[0].english_translation is None
    assert result.sentence_translations[0].translated is False


def test_english_input_skips_translation_for_every_sentence(db_session):
    load_seed(db_session)
    text = "The river flows. A tree stands."
    result = generate_multilingual_sequence(
        db_session, text, mode="ai_assisted", generator=None, include_unverified=False
    )
    assert result.gemini_used is False
    assert len(result.sentence_translations) == 2
    assert all(not item.translated and item.english_translation is None for item in result.sentence_translations)


def test_local_translation_failure_is_reported_for_telugu(db_session):
    load_seed(db_session)

    class BrokenGenerator:
        def generate(self, *, system_instruction, prompt):
            raise GroqUnavailableError("mock unavailable")

    text = "కృష్ణుడు నదిలో నడుస్తున్నాడు."
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=BrokenGenerator(), translator=FakeLocalTranslator(), include_unverified=False)
    assert result.gemini_used is False
    assert result.ordered_sequence == []
    assert result.events == []
    assert "mock local translation unavailable" in result.sentence_translations[0].note


def test_translated_concept_order_is_kept_across_reordered_indic_syntax():
    class Translator:
        def translate(self, text, source_language):
            return {
                "నాకు తెలుగు భాష చాలా ఇష్టం.": "I love the Telugu language.",
                "రాముడు పుస్తకం చదువుతున్నాడు.": "Ram is reading a book.",
            }[text]

        def translate_batch(self, words, source_language):
            meanings = {
                "నాకు": "I", "తెలుగు": "Telugu", "భాష": "language", "చాలా": "very",
                "ఇష్టం": "love", "రాముడు": "Ram", "పుస్తకం": "book", "చదువుతున్నాడు": "reading",
            }
            return [meanings.get(word, "") for word in words]

    text = "నాకు తెలుగు భాష చాలా ఇష్టం. రాముడు పుస్తకం చదువుతున్నాడు."
    analysis, _ = _local_translation_analysis(text, _split_sentences(text), Translator())
    assert [(event.phrase, event.translated_phrase) for event in analysis.events] == [
        ("నాకు", "I"), ("తెలుగు", "Telugu"), ("భాష", "language"), ("ఇష్టం", "love"),
        ("రాముడు", "Ram"), ("పుస్తకం", "book"), ("చదువుతున్నాడు", "reading"),
    ]


def test_hindi_sentence_words_align_by_meaning_not_token_position():
    class HindiSentenceTranslator:
        def translate(self, _text, source_language):
            assert source_language == "hi"
            return "We celebrate Diwali because Ram killed Ravana."

        def translate_batch(self, words, source_language):
            assert source_language == "hi"
            meanings = {
                "हम": "We", "दिवाली": "Diwali", "मनाते": "celebrate", "हैं": "are",
                "क्योंकि": "because", "राम": "Ram", "ने": "by", "रावण": "Ravana",
                "को": "to", "मारा": "killed", "था": "was",
            }
            return [meanings[word] for word in words]

    text = "हम दिवाली मनाते हैं क्योंकि राम ने रावण को मारा था।"
    analysis, _ = _local_translation_analysis(text, _split_sentences(text), HindiSentenceTranslator())
    aligned = [(event.phrase, event.translated_phrase) for event in analysis.events]
    assert aligned == [
        ("हम", "We"), ("दिवाली", "Diwali"), ("मनाते", "celebrate"),
        ("राम", "Ram"), ("रावण", "Ravana"), ("मारा", "killed"),
    ]
    assert all(event.phrase in text for event in analysis.events)
    assert all("Original sentence:" in event.context and "English translation:" in event.context for event in analysis.events)
    # Hindi auxiliaries/postpositions and their English grammatical equivalents
    # do not become independent expressive mudra concepts.
    assert {event.phrase for event in analysis.events}.isdisjoint({"हैं", "ने", "को", "था", "क्योंकि"})

    # The alignment objects retain grammatical words separately from mudra candidates.
    # Internal analysis exposes the same per-word result consumed by the response schema.
    aligned_words = {word.original_word: word for word in analysis.word_alignments}
    assert aligned_words["हम"].english_meaning == "We"
    assert aligned_words["हैं"].english_meaning == "are (auxiliary)"
    assert aligned_words["ने"].grammatical_role == "ergative postposition"
    assert aligned_words["को"].english_meaning == "object marker"
    assert aligned_words["था"].grammatical_role == "past auxiliary"
    assert aligned_words["क्योंकि"].english_meaning == "because"
    assert all(not aligned_words[word].used_for_mudra_prediction for word in ("हैं", "ने", "को", "था", "क्योंकि"))


def test_missing_word_translation_never_falls_back_to_positional_alignment():
    class UnalignedTranslator:
        def translate(self, _text, _source_language):
            return "We celebrate Diwali because Ram killed Ravana."

        def translate_batch(self, words, _source_language):
            return ["unrelated token" for _ in words]

    text = "हम दिवाली मनाते हैं क्योंकि राम ने रावण को मारा था।"
    analysis, _ = _local_translation_analysis(text, _split_sentences(text), UnalignedTranslator())
    assert analysis.events == []
    assert any("could not be aligned confidently" in caveat for caveat in analysis.caveats)


def test_groq_prompt_receives_aligned_hindi_word_meaning_and_bilingual_context(db_session):
    load_seed(db_session)

    class HindiWithUnknownHoliday:
        def translate(self, _text, _source_language):
            return "We celebrate Diwali."

        def translate_batch(self, words, _source_language):
            meanings = {"हम": "We", "दिवाली": "Diwali", "मनाते": "celebrate", "हैं": "are"}
            return [meanings[word] for word in words]

    class PredictionGenerator:
        def __init__(self):
            self.calls = []

        def generate(self, *, system_instruction, prompt):
            self.calls.append((system_instruction, prompt))
            payload = json.loads(prompt)
            rows = payload["events"]
            return json.dumps({"predictions": [{
                "concept": event["concept"],
                "original_word": event["original_word"],
                "english_meaning": event["english_meaning"],
                "mudra_name": "Pataka",
                "explanation": "Mock semantic match.",
                "confidence": 0.6,
                "prediction_source": "AI Prediction",
            } for event in rows]})

    generator = PredictionGenerator()
    result = generate_multilingual_sequence(
        db_session,
        "हम दिवाली मनाते हैं।",
        mode=SequenceMode.AI_ASSISTED,
        generator=generator,
        translator=HindiWithUnknownHoliday(),
        include_unverified=False,
    )
    prompt = json.loads(generator.calls[0][1])
    assert [event["original_word"] for event in prompt["events"]] == ["हम", "दिवाली", "मनाते"]
    diwali_alignment = next(word for word in result.word_alignments if word.original_word == "दिवाली")
    assert diwali_alignment.english_meaning == "Diwali"
    assert diwali_alignment.used_for_mudra_prediction is True
    prediction = next(event for event in prompt["events"] if event["original_word"] == "दिवाली")
    assert prediction["english_meaning"] == "Diwali"
    assert "Original sentence: हम दिवाली मनाते हैं।" in prediction["context"]
    assert "English translation: We celebrate Diwali." in prediction["context"]
    assert {word.original_word for word in result.word_alignments}.isdisjoint({"हैं"})
    assert any(step.phrase == "दिवाली" and step.selection_type == SelectionType.AI_INFERRED for step in result.ordered_sequence)


def test_gemini_selection_failure_retains_only_database_matches(db_session):
    load_seed(db_session)
    text = "A zephyr appears beside the river."
    analysis = {
        "language_code": "en", "language_name": "English", "language_confidence": 0.99,
        "events": [
            {"order": 1, "phrase": "zephyr", "event_type": "nature", "concepts": ["zephyr"],
             "lookup_terms": ["zephyr"], "negated": False, "context": ""},
            {"order": 2, "phrase": "river", "event_type": "nature", "concepts": ["river"],
             "lookup_terms": ["river"], "negated": False, "context": ""},
        ],
        "caveats": [],
    }
    _add_translations(analysis, text)
    class BrokenSelectionGenerator:
        def generate(self, *, system_instruction, prompt):
            raise GroqUnavailableError("mock unavailable")

    generator = BrokenSelectionGenerator()
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, include_unverified=False)
    assert result.gemini_used is True
    assert [step.mudra_id for step in result.ordered_sequence] == ["mudra_pataka"]
    assert all(step.selection_type == SelectionType.SOURCE_SUPPORTED for step in result.ordered_sequence)
    assert any("Showing available knowledge-base matches" in caveat for caveat in result.interpretation_caveats)


@pytest.mark.parametrize(
    ("text", "code", "name"),
    [
        ("ಕೃಷ್ಣನು ತೋಟದಲ್ಲಿ ನೃತ್ಯ ಮಾಡುತ್ತಾನೆ.", "kn", "Kannada"),
        ("కృష్ణుడు తోటలో నృత్యం చేస్తున్నాడు.", "te", "Telugu"),
        ("கிருஷ்ணன் தோட்டத்தில் நடனமாடுகிறார்.", "ta", "Tamil"),
        ("कृष्ण बगीचे में नाचता है।", "hi", "Hindi"),
    ],
)
def test_multilingual_analysis_preserves_script_and_returns_validated_sequence(db_session, text, code, name):
    load_seed(db_session)
    if code == "kn":
        selections = [
            {"event_order": 1, "mudra_ids": ["mudra_shikhara"], "reason": "AI suggestion", "confidence": 0.4, "uncertainty": []},
            {"event_order": 2, "mudra_ids": ["mudra_pataka"], "reason": "AI suggestion", "confidence": 0.3, "uncertainty": []},
            {"event_order": 3, "mudra_ids": ["mudra_allapadma"], "reason": "source candidate", "confidence": 0.8, "uncertainty": []},
        ]
    else:
        selections = [{"event_order": 1, "mudra_ids": ["mudra_allapadma"], "reason": "source candidate", "confidence": 0.8, "uncertainty": []}]
    generator = OrderedSelectionGenerator()
    translator = FakeLocalTranslator()
    result = generate_multilingual_sequence(db_session, text, mode="ai_assisted", generator=generator, translator=translator, include_unverified=False)
    assert result.original_input == text
    assert result.detected_language.code == code
    assert result.gemini_used is True
    assert result.sentence_translations[0].translated
    assert "Krishna" in result.sentence_translations[0].english_translation
    assert result.ordered_sequence


def test_devanagari_language_heuristic_does_not_confuse_hindi_and_sanskrit(db_session):
    load_seed(db_session)
    result = generate_multilingual_sequence(db_session, "कृष्णः उद्याने नृत्यति।", mode="knowledge_base", translator=FakeLocalTranslator(), include_unverified=True)
    assert result.detected_language.code == "und-Deva"
    assert "confidently identified" in result.sentence_translations[0].note
    assert result.gemini_used is False


def test_unsupported_multilingual_concept_is_reported_without_fabricating_association(db_session):
    load_seed(db_session)
    text = "அறியாத பொருள்"
    result = generate_multilingual_sequence(db_session, text, mode="knowledge_base", translator=FakeLocalTranslator(), include_unverified=True)
    assert result.detected_language.code == "ta"
    assert result.ordered_sequence == []
    assert "mock local translation unavailable" in result.sentence_translations[0].note
