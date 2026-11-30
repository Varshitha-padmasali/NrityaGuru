"""On-device Whisper transcription and English translation for short audio uploads."""
from __future__ import annotations

import logging
import shutil
import subprocess
import threading

import numpy as np

logger = logging.getLogger(__name__)


class LocalTranscriptionError(Exception):
    """Safe error raised by local audio decoding or Whisper inference."""


class AudioDecodeError(LocalTranscriptionError):
    pass


class SpeechModelUnavailableError(LocalTranscriptionError):
    pass


class NoSpeechDetectedError(LocalTranscriptionError):
    pass


class AudioTranscriber:
    """Decode once, then use local Whisper for original lyrics and English translation."""

    def __init__(self, *, model_id: str = "openai/whisper-small", cache_dir: str = "/models/whisper-cache") -> None:
        self.model_id = model_id
        self.cache_dir = cache_dir
        self._pipeline = None
        self._model_lock = threading.Lock()

    def _get_pipeline(self):
        if self._pipeline is not None:
            return self._pipeline
        with self._model_lock:
            if self._pipeline is None:
                try:
                    from transformers import pipeline

                    self._pipeline = pipeline(
                        "automatic-speech-recognition",
                        model=self.model_id,
                        device=-1,
                        model_kwargs={"cache_dir": self.cache_dir},
                        tokenizer=self.model_id,
                        feature_extractor=self.model_id,
                        chunk_length_s=30,
                        stride_length_s=(5, 3),
                    )
                except Exception as exc:  # noqa: BLE001 - do not leak local paths or hub details
                    logger.warning("Local Whisper model could not be loaded (%s).", type(exc).__name__)
                    raise SpeechModelUnavailableError(
                        "The local speech-to-text model is unavailable. Check the backend's model download/network access and retry."
                    ) from None
        return self._pipeline

    @staticmethod
    def _decode(audio: bytes) -> np.ndarray:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise SpeechModelUnavailableError("Audio decoding is unavailable because FFmpeg is missing from the backend image.")
        try:
            decoded = subprocess.run(
                [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-t", "600", "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
                input=audio,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=90,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise AudioDecodeError("Audio decoding took too long. Try a shorter song clip.") from None
        if decoded.returncode != 0 or not decoded.stdout:
            raise AudioDecodeError("This audio could not be decoded. Try exporting it as MP3 or WAV.")
        samples = np.frombuffer(decoded.stdout, dtype=np.float32)
        if not samples.size or not np.isfinite(samples).all():
            raise AudioDecodeError("This audio does not contain a usable speech signal.")
        return samples

    def transcribe_and_translate(self, *, audio: bytes, mime_type: str, language: str | None = None) -> tuple[str, str]:
        del mime_type  # FFmpeg detects the container from the in-memory stream.
        samples = self._decode(audio)
        try:
            # Music can make Whisper loop on imagined tokens; cap each chunk so a
            # 30-second lyric segment returns promptly instead of hitting 448 tokens.
            shared_kwargs = {
                "max_new_tokens": 128,
                "no_repeat_ngram_size": 3,
                "condition_on_prev_tokens": False,
            }
            if language:
                shared_kwargs["language"] = language
            speech_pipeline = self._get_pipeline()
            audio_input = {"raw": samples, "sampling_rate": 16000}
            original_result = speech_pipeline(
                audio_input, generate_kwargs={**shared_kwargs, "task": "transcribe"}
            )
            english_result = speech_pipeline(
                audio_input, generate_kwargs={**shared_kwargs, "task": "translate"}
            )
        except SpeechModelUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalize model/runtime failures
            logger.warning("Local Whisper transcription failed (%s).", type(exc).__name__)
            raise SpeechModelUnavailableError("Local speech-to-text could not process this clip. Try a shorter or clearer recording.") from None
        transcript = (original_result.get("text") or "").strip()
        english_translation = (english_result.get("text") or "").strip()
        if not transcript or not english_translation:
            raise NoSpeechDetectedError("No intelligible speech or lyrics were detected in this audio.")
        return transcript, english_translation
