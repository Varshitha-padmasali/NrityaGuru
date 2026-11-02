"""Deterministic candidate-concept extraction (no AI model, no database).

Pipeline: validate -> tokenize -> drop stopwords -> classify -> merge repeats.

Classification order (first match wins):
  1. verb lexicon        -> ACTION  (reduced to base form: singing -> sing)
  2. entity-name lexicon -> ENTITY
  3. Capitalised word in the middle of a sentence -> ENTITY (heuristic)
  4. unknown word ending in -ing                  -> ACTION (heuristic)
  5. everything else                              -> OTHER

IMPORTANT: these lists are classification HINTS to separate names from actions from
other words. They contain no Bharatanatyam knowledge. What a concept maps to is decided
only by the curated knowledge base.
"""
from app.schemas.concepts import ConceptType, ExtractedConcept, ExtractionResult, Span
from app.services.text_processing import (
    Token,
    normalize_text,
    normalize_token,
    tokenize,
    validate_input,
)

METHOD = "deterministic_lexicon_v1"
MAX_CONCEPTS = 30

STOPWORDS = frozenset(
    """a an the and or but because if then so of in on at to from by with for about into over under
    up down out off as is are was were be been being am do does did done have has had having
    when where why how not no yes very just also too than there here can
    could will would shall should may might must let like all some any each every both more
    most other such only own same""".split()
)

# The broad stopword inventory is retained for consumers that need it, but
# extraction uses this grammatical subset. A POS-sensitive allow-list below is
# applied first so pronouns such as "this" and "that" are not lost merely
# because they can also act as determiners or conjunctions.
ARTICLES = frozenset("a an the".split())
CONJUNCTIONS = frozenset(
    "and or but because although though if unless while whereas after before since until when than then so as whether"
    .split()
)
PREPOSITIONS = frozenset(
    "of in on at to from by with for about into over under through across around above below between behind beside beyond toward towards"
    .split()
)
NEGATION_PARTICLES = frozenset("not no".split())
COPULAR_AUXILIARIES = frozenset("is am are was were be been being".split())
CONTEXTUAL_AUXILIARIES = frozenset(
    "has have had do does did can could will would shall should may might must ought need"
    .split()
)

# The imported word/mudra datasets contain explicit pronoun mappings; keep
# these tokens available for knowledge-base lookup rather than dropping them.
ENGLISH_PRONOUNS = frozenset(
    "i me my mine we us our ours you your yours he him his she her hers it its "
    "they them their theirs this that these those who whom what which "
    "all any anybody anyone anything both each either everybody everyone everything "
    "few many neither nobody none no-one one several somebody someone something".split()
)

# lemma -> inflected forms. Small on purpose; extend as needed.
VERB_FORMS: dict[str, tuple[str, ...]] = {
    "appear": ("appears", "appeared", "appearing"),
    "bloom": ("blooms", "bloomed", "blooming"),
    "sing": ("sings", "singing", "sang", "sung"),
    "dance": ("dances", "danced", "dancing"),
    "walk": ("walks", "walked", "walking"),
    "run": ("runs", "running", "ran"),
    "jump": ("jumps", "jumped", "jumping"),
    "play": ("plays", "played", "playing"),
    "eat": ("eats", "eating", "ate", "eaten"),
    "drink": ("drinks", "drinking", "drank", "drunk"),
    "sleep": ("sleeps", "sleeping", "slept"),
    "sit": ("sits", "sitting", "sat"),
    "stand": ("stands", "standing", "stood"),
    "look": ("looks", "looked", "looking"),
    "cry": ("cries", "cried", "crying"),
    "laugh": ("laughs", "laughed", "laughing"),
    "fly": ("flies", "flying", "flew", "flown"),
    "flow": ("flows", "flowed", "flowing"),
    "swim": ("swims", "swimming", "swam"),
    "pray": ("prays", "prayed", "praying"),
    "bow": ("bows", "bowed", "bowing"),
    "hold": ("holds", "holding", "held"),
    "carry": ("carries", "carried", "carrying"),
    "give": ("gives", "giving", "gave", "given"),
    "take": ("takes", "taking", "took", "taken"),
    "come": ("comes", "coming", "came"),
    "go": ("goes", "going", "went", "gone"),
    "speak": ("speaks", "speaking", "spoke", "spoken"),
    "call": ("calls", "called", "calling"),
    "love": ("loves", "loved", "loving"),
    "fight": ("fights", "fighting", "fought"),
    "bless": ("blesses", "blessed", "blessing"),
    "praise": ("praises", "praised", "praising"),
    "worship": ("worships", "worshipped", "worshipping"),
    "dream": ("dreams", "dreamed", "dreaming"),
    "think": ("thinks", "thinking", "thought"),
    "shine": ("shines", "shone", "shining"),
}

VERB_FORM_TO_LEMMA: dict[str, str] = {}
for _lemma, _forms in VERB_FORMS.items():
    VERB_FORM_TO_LEMMA[_lemma] = _lemma
    for _form in _forms:
        VERB_FORM_TO_LEMMA[_form] = _lemma

# Names used only to label a word as ENTITY. Not a claim about any tradition.
ENTITY_HINTS = frozenset(
    """krishna radha rama sita shiva parvati ganesha hanuman lakshmi saraswati vishnu
    durga brahma indra arjuna""".split()
)

# Lightweight adjective POS hints used to label extracted concepts. Unknown
# descriptive words are still retained as concepts; this list only improves the
# grammatical label and is not used to decide whether a word is meaningful.
ADJECTIVE_HINTS = frozenset(
    "beautiful big black blue bright calm dark gentle golden graceful green happy "
    "large little lovely old pretty red sad short small tall white young".split()
)

# Words ending in -ing that are normally nouns, so the -ing heuristic must not fire.
_ING_EXCEPTIONS = frozenset(
    """morning evening spring string thing something anything nothing everything wedding
    building ceiling feeling king ring wing""".split()
)


def _unique(items: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for item in items:
        if item and item not in seen:
            seen[item] = None
    return list(seen)


def _singular(word: str) -> str:
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "shes", "ches", "xes", "zes")):
        return word[:-2]
    if word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("s"):
        return word[:-1]
    return word


def _ing_stems(word: str) -> list[str]:
    stem = word[:-3]
    stems = [stem, stem + "e"]
    if len(stem) >= 2 and stem[-1] == stem[-2] and stem[-1] not in "aeiou":
        stems.insert(0, stem[:-1])  # running -> run
    return stems


def _is_title_case(text: str) -> bool:
    return text[0].isupper() and not text.isupper()


def _looks_like_verb(norm: str) -> bool:
    return (
        norm in VERB_FORM_TO_LEMMA
        or norm in COPULAR_AUXILIARIES
        or (norm.endswith("ing") and len(norm) > 4 and norm not in _ING_EXCEPTIONS)
        or (norm.endswith("ed") and len(norm) > 4)
    )


def _is_function_word(norm: str, following_norms: list[str]) -> bool:
    """Classify grammatical tokens without dropping content words by stopword alone.

    Articles, conjunctions, prepositions, and negation particles are not independent
    visual concepts. Copular forms are grammatical by themselves. Other auxiliary
    forms are filtered only when followed by a verb, preserving lexical uses such as
    "have a garden" and "do the dance" as meaningful actions.
    """
    if norm in ENGLISH_PRONOUNS:
        return False
    if norm in ARTICLES or norm in CONJUNCTIONS or norm in PREPOSITIONS or norm in NEGATION_PARTICLES:
        return True
    if norm in COPULAR_AUXILIARIES:
        return True
    if norm not in CONTEXTUAL_AUXILIARIES:
        return False
    for following in following_norms[:3]:
        if following in NEGATION_PARTICLES or following in COPULAR_AUXILIARIES:
            continue
        return _looks_like_verb(following)
    return False


def is_grammatical_function_word(word: str, following_words: list[str] | None = None) -> bool:
    """Classify a translated token with nearby context for cross-language filtering."""
    return _is_function_word(
        normalize_token(word),
        [normalize_token(value) for value in (following_words or [])],
    )


def _classify(token: Token, norm: str) -> tuple[ConceptType, str, list[str], str]:
    """Return (type, normalized, lookup_keys, reason)."""
    if norm in ENGLISH_PRONOUNS:
        normalized = _singular(norm)
        return ConceptType.OTHER, normalized, _unique([normalized, norm]), "pronoun_lexicon"
    lemma = VERB_FORM_TO_LEMMA.get(norm)
    if lemma is not None:
        return ConceptType.ACTION, lemma, _unique([lemma, norm]), "verb_lexicon"
    if norm in ENTITY_HINTS:
        return ConceptType.ENTITY, norm, [norm], "entity_lexicon"
    if _is_title_case(token.text) and not token.sentence_start:
        return ConceptType.ENTITY, norm, [norm], "capitalised_mid_sentence"
    if norm.endswith("ing") and len(norm) > 4 and norm not in _ING_EXCEPTIONS:
        return ConceptType.ACTION, norm, _unique([norm, *_ing_stems(norm)]), "ing_suffix_rule"
    singular = _singular(norm)
    return ConceptType.OTHER, singular, _unique([singular, norm]), "default_candidate"


def extract_concepts(text: str) -> ExtractionResult:
    """Extract candidate concepts. Raises InputValidationError for unusable input."""
    validate_input(text)

    merged: dict[str, ExtractedConcept] = {}
    tokens = tokenize(text)
    for index, token in enumerate(tokens):
        norm = normalize_token(token.text)
        following_norms = [normalize_token(item.text) for item in tokens[index + 1:index + 4]]
        if (len(norm) < 2 and norm != "i") or _is_function_word(norm, following_norms):
            continue
        ctype, normalized, keys, reason = _classify(token, norm)
        span = Span(start=token.start, end=token.end)
        if normalized in merged:
            merged[normalized].mentions.append(span)
        else:
            merged[normalized] = ExtractedConcept(
                text=token.text,
                normalized=normalized,
                concept_type=ctype,
                lookup_keys=keys,
                mentions=[span],
                reason=reason,
            )

    concepts = list(merged.values())
    warnings: list[str] = []
    if len(concepts) > MAX_CONCEPTS:
        concepts = concepts[:MAX_CONCEPTS]
        warnings.append(f"Only the first {MAX_CONCEPTS} concepts were kept.")
    if not concepts:
        warnings.append("No candidate concepts were found in the input.")

    return ExtractionResult(
        original_text=text,
        normalized_text=normalize_text(text),
        concepts=concepts,
        warnings=warnings,
        method=METHOD,
    )
