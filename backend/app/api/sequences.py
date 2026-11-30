"""Multilingual lyric-to-mudra sequence endpoint (additive; legacy routes unchanged)."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.deps import check_unverified_allowed, enforce_tutor_rate_limit, get_audio_transcriber, get_local_translator, get_sequence_generator
from app.core.config import Settings, get_settings
from app.db.database import get_db
from app.schemas.multilingual_sequence import (
    MultilingualSequenceRequest,
    MultilingualSequenceResponse,
    AudioTranscriptionResponse,
)
from app.services.gemini_client import TextGenerator
from app.services.local_audio_transcription import AudioDecodeError, AudioTranscriber, NoSpeechDetectedError, SpeechModelUnavailableError
from app.services.local_translation import LocalTranslator
from app.services.text_processing import MAX_INPUT_CHARS
from app.services.multilingual_sequence import generate_multilingual_sequence

router = APIRouter(prefix="/api/knowledge", tags=["knowledge sequence"])

# Bound uploaded audio before the local decoder and Whisper model process it.
MAX_AUDIO_BYTES = 14 * 1024 * 1024
WHISPER_LANGUAGES = {
    "auto": None,
    "en": "english",
    "te": "telugu",
    "ta": "tamil",
    "kn": "kannada",
    "hi": "hindi",
    "ml": "malayalam",
    "sa": "sanskrit",
    "bn": "bengali",
    "mr": "marathi",
    "gu": "gujarati",
    "pa": "punjabi",
}
_AUDIO_FORMATS = {
    ".mp3": ("audio/mpeg", "audio/mp3", "audio/mpeg3", "audio/x-mpeg-3"),
    ".wav": ("audio/wav", "audio/x-wav", "audio/wave"),
    ".m4a": ("audio/mp4", "audio/x-m4a"),
    ".mp4": ("audio/mp4",),
    ".aac": ("audio/aac", "audio/x-aac", "audio/aacp"),
    ".flac": ("audio/flac", "audio/x-flac"),
    ".ogg": ("audio/ogg", "application/ogg"),
    ".opus": ("audio/ogg", "audio/opus"),
    ".webm": ("audio/webm",),
}


def _audio_mime(filename: str | None, content_type: str | None, data: bytes) -> str:
    from pathlib import PurePath

    suffix = PurePath(filename or "").suffix.lower()
    accepted = _AUDIO_FORMATS.get(suffix)
    if accepted is None:
        raise HTTPException(status_code=415, detail={"code": "unsupported_audio", "message": "Upload an MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, or WebM audio file."})
    mime = accepted[0]
    valid_container = (
        (suffix == ".wav" and data.startswith(b"RIFF") and data[8:12] == b"WAVE")
        or (suffix in {".m4a", ".mp4"} and b"ftyp" in data[:32])
        or (suffix in {".ogg", ".opus"} and data.startswith(b"OggS"))
        or (suffix == ".flac" and data.startswith(b"fLaC"))
        or (suffix == ".webm" and data.startswith(b"\x1aE\xdf\xa3"))
        or (suffix == ".aac" and len(data) > 2 and data[0] == 0xFF and data[1] & 0xF6 == 0xF0)
        or (suffix == ".mp3" and (data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)))
    )
    if not valid_container:
        raise HTTPException(status_code=422, detail={"code": "invalid_audio", "message": "The uploaded file does not match a supported audio format."})
    if content_type and content_type not in accepted and content_type != "application/octet-stream":
        raise HTTPException(status_code=422, detail={"code": "audio_type_mismatch", "message": "The audio file type does not match its filename."})
    return mime


@router.post(
    "/transcribe",
    response_model=AudioTranscriptionResponse,
    dependencies=[Depends(enforce_tutor_rate_limit)],
)
async def transcribe_lyrics(
    audio: UploadFile = File(...),
    language: str = Form(default="auto"),
    transcriber: AudioTranscriber = Depends(get_audio_transcriber),
) -> AudioTranscriptionResponse:
    """Transcribe a short song clip locally; the endpoint does not write it to storage."""
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail={"code": "empty_audio", "message": "Choose a non-empty audio file."})
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail={"code": "audio_too_large", "message": "Song uploads are limited to 14 MB."})
    mime_type = _audio_mime(audio.filename, audio.content_type, data)
    source_language = language.lower()
    whisper_language = WHISPER_LANGUAGES.get(source_language, "invalid")
    if whisper_language == "invalid":
        raise HTTPException(status_code=422, detail={"code": "unsupported_language", "message": "Choose Auto, English, Telugu, Tamil, Kannada, Hindi, Malayalam, Sanskrit, Bengali, Marathi, Gujarati or Punjabi."})
    try:
        transcript, english_translation = await run_in_threadpool(
            transcriber.transcribe_and_translate,
            audio=data,
            mime_type=mime_type,
            language=whisper_language,
        )
    except AudioDecodeError as exc:
        raise HTTPException(status_code=422, detail={"code": "audio_decode_failed", "message": str(exc)}) from None
    except NoSpeechDetectedError as exc:
        raise HTTPException(status_code=422, detail={"code": "no_speech_detected", "message": str(exc)}) from None
    except SpeechModelUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": "speech_model_unavailable", "message": str(exc)}) from None
    if max(len(transcript), len(english_translation)) > MAX_INPUT_CHARS:
        raise HTTPException(status_code=422, detail={"code": "transcript_too_long", "message": "This song clip produced more than 1,000 lyric characters. Upload a shorter verse or chorus."})
    return AudioTranscriptionResponse(
        transcript=transcript,
        english_translation=english_translation,
        source_language=source_language,
        mime_type=mime_type,
    )


@router.post(
    "/sequence",
    response_model=MultilingualSequenceResponse,
    dependencies=[Depends(enforce_tutor_rate_limit)],
)
def create_sequence(
    body: MultilingualSequenceRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    generator: TextGenerator | None = Depends(get_sequence_generator),
    translator: LocalTranslator = Depends(get_local_translator),
) -> MultilingualSequenceResponse:
    include_unverified = body.include_unverified or (
        settings.app_env != "production" and settings.allow_unverified_records
    )
    check_unverified_allowed(include_unverified, settings)
    return generate_multilingual_sequence(
        db,
        body.text,
        mode=body.mode,
        generator=generator,
        translator=translator,
        include_unverified=include_unverified,
        catalogue_mode=body.catalogue_mode,
    )
