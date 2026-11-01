"""Offline M2M100 translation used by the sequence endpoint.

The model is loaded only from a configured local Hugging Face cache path. This
module never downloads weights and never falls back to a remote translator.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)

SUPPORTED_LANGUAGES = {"kn": "Kannada", "te": "Telugu", "ta": "Tamil", "hi": "Hindi"}
NLLB_LANGUAGE_CODES = {"kn": "kan_Knda", "te": "tel_Telu", "ta": "tam_Taml", "hi": "hin_Deva"}
# NLLB-200 distilled smoke translations were reviewed for each supported language;
# Telugu was checked with three sentences. Keep M2M100 disabled: it lacks Telugu and
# produced unreliable output for the other Indic languages in the local cache.
VERIFIED_TRANSLATION_LANGUAGES: frozenset[str] = frozenset(SUPPORTED_LANGUAGES)
M2M100_VERIFIED_TRANSLATION_LANGUAGES: frozenset[str] = frozenset()
_HINDI_MARKERS = frozenset("में है हैं था थी थे और का की के को से नहीं पर एक यह वह".split())
_ENGLISH_MARKERS = frozenset("a an and are as at be been by for from had has have he her in is it of on or she the their them they to was we were with you your".split())


class LocalTranslationError(RuntimeError):
    """Translation could not be produced safely from the local model."""


@dataclass(frozen=True)
class LanguageDetection:
    code: str
    name: str
    confidence: float
    method: str
    note: str | None = None


class LocalTranslator(Protocol):
    def translate(self, text: str, source_language: str) -> str: ...


def detect_language(text: str) -> LanguageDetection:
    """Detect supported Indic scripts locally; Latin text defaults to English.

    Devanagari without common Hindi markers is left unresolved because Hindi and
    Sanskrit cannot be distinguished reliably from script alone.
    """
    counts = {code: 0 for code in (*SUPPORTED_LANGUAGES, "dev")}
    for char in text:
        point = ord(char)
        if 0x0C80 <= point <= 0x0CFF:
            counts["kn"] += 1
        elif 0x0C00 <= point <= 0x0C7F:
            counts["te"] += 1
        elif 0x0B80 <= point <= 0x0BFF:
            counts["ta"] += 1
        elif 0x0900 <= point <= 0x097F:
            counts["dev"] += 1
    script, count = max(counts.items(), key=lambda pair: pair[1])
    if count:
        if script == "dev":
            words = {word.rstrip("।॥") for word in re.findall(r"[\u0900-\u097F]+", text)}
            if words & _HINDI_MARKERS:
                return LanguageDetection("hi", "Hindi", 0.82, "Devanagari script and Hindi function-word heuristic")
            return LanguageDetection("und-Deva", "Unresolved Devanagari", 0.35,
                                     "Devanagari script; Hindi/Sanskrit is ambiguous",
                                     "This text could not be confidently identified as Hindi.")
        return LanguageDetection(script, SUPPORTED_LANGUAGES[script], 0.9, "Unicode script detection")
    if any(char.isalpha() for char in text) and text.isascii():
        words = set(re.findall(r"[a-z]+", text.casefold()))
        if words & _ENGLISH_MARKERS:
            return LanguageDetection("en", "English", 0.75, "Latin-script English function-word heuristic",
                                     "Latin-script transliteration cannot be reliably distinguished from English.")
        return LanguageDetection("und-Latn", "Unresolved Latin-script language", 0.35,
                                 "Latin script without a reliable English marker",
                                 "This Latin-script input could not be confidently identified as English or a supported local language.")
    return LanguageDetection("und", "Undetermined", 0.0, "No supported local language detector matched",
                             "Local translation is unavailable for this input language or script.")


def _resolve_model_path(path: str | None) -> Path | None:
    candidate = Path(path).expanduser() if path else Path.home() / ".cache/huggingface/hub/models--facebook--m2m100_418M"
    if not candidate.exists():
        return None
    if (candidate / "config.json").is_file():
        return candidate
    snapshots = candidate / "snapshots"
    if not snapshots.is_dir():
        return None
    for snapshot in sorted(snapshots.iterdir()):
        if all((snapshot / filename).is_file() for filename in ("config.json", "tokenizer_config.json", "sentencepiece.bpe.model")) and any(
            (snapshot / filename).is_file() for filename in ("pytorch_model.bin", "model.safetensors")
        ):
            return snapshot
    return None


class M2M100LocalTranslator:
    """Lazy CPU translator backed by an existing facebook/m2m100_418M cache."""

    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = model_path or os.getenv("M2M100_MODEL_PATH")
        self._load_lock = threading.Lock()
        self._inference_lock = threading.Lock()
        self._tokenizer = None
        self._model = None

    def _load(self) -> None:
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            path = _resolve_model_path(self.model_path)
            if path is None:
                raise LocalTranslationError("The local M2M100 model files are unavailable.")
            try:
                import torch
                from transformers import M2M100ForConditionalGeneration, M2M100Tokenizer
                tokenizer = M2M100Tokenizer.from_pretrained(str(path), local_files_only=True)
                model = M2M100ForConditionalGeneration.from_pretrained(str(path), local_files_only=True)
            except (ImportError, OSError, ValueError) as exc:
                logger.warning("Local M2M100 could not be loaded (%s).", type(exc).__name__)
                raise LocalTranslationError("The local M2M100 runtime or model could not be loaded.") from None
            model.to(torch.device("cpu"))
            model.train(False)
            self._tokenizer = tokenizer
            self._model = model

    def translate(self, text: str, source_language: str) -> str:
        return self.translate_batch([text], source_language)[0]

    def translate_batch(self, texts: list[str], source_language: str) -> list[str]:
        if source_language not in SUPPORTED_LANGUAGES:
            raise LocalTranslationError("The detected language is not supported by the local M2M100 workflow.")
        if source_language not in M2M100_VERIFIED_TRANSLATION_LANGUAGES:
            raise LocalTranslationError(
                f"Local {SUPPORTED_LANGUAGES[source_language]} translation quality has not been verified; no translation or sequence was generated."
            )
        if not texts:
            return []
        self._load()
        try:
            import torch
            with self._inference_lock, torch.inference_mode():
                tokenizer = self._tokenizer
                tokenizer.src_lang = source_language
                encoded = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=1024)
                output = self._model.generate(
                    **encoded,
                    forced_bos_token_id=tokenizer.get_lang_id("en"),
                    num_beams=4,
                    max_new_tokens=256,
                )
                translated = [item.strip() for item in tokenizer.batch_decode(output, skip_special_tokens=True)]
        except Exception as exc:  # noqa: BLE001 - model/library errors must fail closed
            logger.warning("Local M2M100 translation failed (%s).", type(exc).__name__)
            raise LocalTranslationError("The local translation model could not translate this sentence.") from None
        if any(not item or not any(c.isascii() and c.isalpha() for c in item) for item in translated[:len(texts)]):
            raise LocalTranslationError("The local model did not produce a usable English translation.")
        return translated


class NLLBLocalTranslator:
    """Offline NLLB-200 translation with explicit source and English target codes."""

    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = model_path or os.getenv("NLLB_MODEL_PATH") or str(
            Path.home() / ".cache/huggingface/hub/models--facebook--nllb-200-distilled-600M"
        )
        self._load_lock = threading.Lock()
        self._inference_lock = threading.Lock()
        self._tokenizer = None
        self._model = None

    def _load(self) -> None:
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            path = _resolve_model_path(self.model_path)
            if path is None:
                raise LocalTranslationError("The local NLLB model files are unavailable.")
            try:
                import torch
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
                tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
                model = AutoModelForSeq2SeqLM.from_pretrained(str(path), local_files_only=True)
            except (ImportError, OSError, ValueError) as exc:
                logger.warning("Local NLLB could not be loaded (%s).", type(exc).__name__)
                raise LocalTranslationError("The local NLLB runtime or model could not be loaded.") from None
            model.to(torch.device("cpu"))
            model.train(False)
            self._tokenizer = tokenizer
            self._model = model

    def translate(self, text: str, source_language: str) -> str:
        return self.translate_batch([text], source_language)[0]

    def translate_batch(self, texts: list[str], source_language: str) -> list[str]:
        if source_language not in NLLB_LANGUAGE_CODES:
            raise LocalTranslationError("The detected language is not supported by the local NLLB workflow.")
        if source_language not in VERIFIED_TRANSLATION_LANGUAGES:
            raise LocalTranslationError(
                f"Local {SUPPORTED_LANGUAGES[source_language]} translation quality has not been verified; no translation or sequence was generated."
            )
        if not texts:
            return []
        self._load()
        try:
            import torch
            with self._inference_lock, torch.inference_mode():
                tokenizer = self._tokenizer
                tokenizer.src_lang = NLLB_LANGUAGE_CODES[source_language]
                encoded = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=1024)
                target_id = tokenizer.convert_tokens_to_ids("eng_Latn")
                output = self._model.generate(
                    **encoded,
                    forced_bos_token_id=target_id,
                    num_beams=4,
                    max_new_tokens=256,
                )
                translated = [item.strip() for item in tokenizer.batch_decode(output, skip_special_tokens=True)]
        except Exception as exc:  # noqa: BLE001 - local model errors fail closed
            logger.warning("Local NLLB translation failed (%s).", type(exc).__name__)
            raise LocalTranslationError("The local translation model could not translate this sentence.") from None
        if len(translated) != len(texts) or any(
            not item or not any(char.isascii() and char.isalpha() for char in item) for item in translated
        ):
            raise LocalTranslationError("The local model did not produce a usable English translation.")
        return translated


def build_local_translator(
    *, nllb_model_path: str | None = None, m2m100_model_path: str | None = None
) -> LocalTranslator:
    default_nllb_path = str(
        Path.home() / ".cache/huggingface/hub/models--facebook--nllb-200-distilled-600M"
    )
    nllb_path = nllb_model_path or os.getenv("NLLB_MODEL_PATH")
    if nllb_path or _resolve_model_path(default_nllb_path):
        return NLLBLocalTranslator(nllb_path or default_nllb_path)
    return M2M100LocalTranslator(m2m100_model_path or os.getenv("M2M100_MODEL_PATH"))
