
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.core.config import Settings, get_settings
from app.api.deps import require_development_session_access
from app.api.practice import _decode_video
from app.services.video_recognition import recognize_video
from app.services.practice_evaluator import PracticeEvaluationUnavailable

router = APIRouter(prefix="/api", tags=["video-analysis"])


@router.post(
    "/video-analysis",
    dependencies=[Depends(require_development_session_access)]
)
def analyze_video(
    video: UploadFile = File(...),
    settings: Settings = Depends(get_settings)
):
    try:
        allowed = {
            "video/mp4",
            "video/webm",
            "video/quicktime"
        }

        mime = (video.content_type or "").split(";")[0].strip().lower()

        if mime not in allowed:
            raise HTTPException(415, "Upload MP4, MOV or WebM video")

        if not settings.evaluation_runtime_verified:
            raise HTTPException(503, "Evaluation runtime is not verified")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "upload"
            size = 0
            limit = settings.max_video_upload_mb * 1024 * 1024

            with path.open("wb") as output:
                while chunk := video.file.read(1024 * 1024):
                    size += len(chunk)

                    if size > limit:
                        raise HTTPException(413, "Video exceeds upload limit")

                    output.write(chunk)

            with path.open("rb") as source:
                header = source.read(16)

            is_webm = header.startswith(b"\x1aE\xdf\xa3")
            is_mp4 = len(header) >= 12 and header[4:8] == b"ftyp"

            if not (is_mp4 or is_webm):
                raise HTTPException(422, "Invalid video container")

            _, fps = _decode_video(
                path, settings, is_webm=is_webm
            )

            try:
                return recognize_video(path, settings, fps)

            except PracticeEvaluationUnavailable:
                raise HTTPException(
                    503, "Video recognition is unavailable"
                )

    finally:
        video.file.close()

