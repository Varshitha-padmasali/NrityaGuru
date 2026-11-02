"""Standalone hand-landmark extraction from an uploaded video."""
import math
import logging
import secrets
import tempfile
from pathlib import Path

import cv2
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.database import get_db
from app.db.models import Mudra, PracticeSession, ReferenceSequence
from app.schemas.evaluation import EvaluationResult, FrameInterval, LandmarkQuality, PredictedLabel
from app.schemas.landmarks import (
    DetectedHandOut,
    HandLandmarkPointOut,
    LandmarkFrameOut,
    VideoEvaluationOut,
    MlpEvaluationOut,
    DtwEvaluationOut,
    VideoLandmarksOut,
    ReferenceSequenceChoiceOut,
    LandmarkEvaluationRequest,
    LandmarkEvaluationOut,
)
from app.repositories.session_repository import save_evaluation_result
from app.services.frontend_contract import external_id, external_session_id

router = APIRouter(prefix="/api/vision", tags=["vision"])
logger = logging.getLogger(__name__)
SAMPLE_FPS = 5
ALLOWED_CONTENT_TYPES = {"video/mp4", "video/webm", "video/quicktime"}


def _create_hand_detector(settings: Settings):
    if not settings.nrityaguru_hand_task or not Path(settings.nrityaguru_hand_task).is_file():
        raise HTTPException(
            status_code=503,
            detail={
                "code": "hand_detector_unavailable",
                "message": "Hand-landmark extraction is unavailable because the MediaPipe hand model is not installed.",
            },
        )
    try:
        from vision.hand_detector import HandDetector

        return HandDetector(model_path=settings.nrityaguru_hand_task)
    except Exception as exc:  # noqa: BLE001 - native runtime/model errors vary by platform
        raise HTTPException(
            status_code=503,
            detail={
                "code": "hand_detector_unavailable",
                "message": "The hand detector could not be initialized in this runtime.",
            },
        ) from exc


def _hand_payload(hand) -> DetectedHandOut | None:
    if not hand.is_detected or len(hand.landmarks) != 21:
        return None
    return DetectedHandOut(
        side=hand.side,
        confidence=hand.confidence,
        landmarks=[
            HandLandmarkPointOut(index=index, x=point.x, y=point.y, z=point.z)
            for index, point in enumerate(hand.landmarks)
        ],
    )


def _evaluate_landmarks(frames, width: int, height: int, db: Session, settings: Settings, method: str,
                        expected_mudra_id: str | None = None, reference_sequence_id: str | None = None) -> VideoEvaluationOut:
    """Evaluate only requested methods; DTW works without an MLP model."""
    import numpy as np
    from collections import Counter
    from evaluation_module.mudra_mlp.features import FEATURE_SCHEMA_VERSION, hand_features
    from evaluation_module.sequence.dtw import dtw

    expected = db.get(Mudra, expected_mudra_id) if expected_mudra_id else None
    bundle = None
    model_unavailable = False
    predictor = None
    if method in {"mlp", "both"}:
        bundle_path = Path(settings.nrityaguru_mlp_bundle or "")
        model_unavailable = not settings.evaluation_runtime_verified or not settings.nrityaguru_mlp_bundle or not bundle_path.is_file()
        if not model_unavailable:
            try:
                from evaluation_module.mudra_mlp.predict import load_bundle, predict_hand
                bundle = load_bundle(bundle_path)
                predictor = predict_hand
            except Exception:  # noqa: BLE001 - do not expose local model/runtime details
                model_unavailable = True

    predictions = []
    class_score_totals = Counter()
    class_score_counts = Counter()
    learner_features = []
    for frame in frames:
        if not frame.hands:
            continue
        hand = max(frame.hands, key=lambda item: item.confidence)
        coords = np.asarray([[p.x * width, p.y * height, p.z * width] for p in hand.landmarks], dtype=float)
        try:
            learner_features.append((frame.frame_index, hand_features(coords).tolist()))
        except ValueError:
            continue
        if method in {"mlp", "both"} and predictor and bundle:
            outcome = predictor(bundle, coords, top_k=len(bundle["metadata"].get("classes", [])) or 3)
            status = outcome.get("status")
            for candidate in outcome.get("top", []):
                candidate_name = str(candidate.get("label", ""))
                candidate_score = candidate.get("score")
                if candidate_name and isinstance(candidate_score, (int, float)):
                    class_score_totals[candidate_name] += float(candidate_score)
                    class_score_counts[candidate_name] += 1
            predictions.append({
                "frame_index": frame.frame_index, "timestamp_ms": frame.timestamp_ms, "side": hand.side,
                "label": outcome.get("predicted_label"), "confidence": outcome.get("confidence"),
                "status": status if status in {"success", "low_confidence"} else "failed",
            })

    version = str(bundle["metadata"].get("model_version", "unknown")) if bundle else None
    confident = [item for item in predictions if item["status"] == "success" and item["label"]]
    uncertain = [item for item in predictions if item["status"] == "low_confidence"]
    missing_frames = sum(1 for frame in frames if not frame.hands)
    mlp_result: MlpEvaluationOut
    if method == "dtw":
        mlp_result = MlpEvaluationOut(status="not_requested", expected_mudra=expected.name if expected else None, message="MLP was not requested.")
    elif not learner_features:
        mlp_result = MlpEvaluationOut(status="no_landmarks", expected_mudra=expected.name if expected else None, message="No usable hand landmarks were available for classification.")
    elif model_unavailable or bundle is None:
        mlp_result = MlpEvaluationOut(status="model_unavailable", expected_mudra=expected.name if expected else None,
            valid_frames=len(learner_features), unavailable_frames=missing_frames,
            message="The MLP classifier is unavailable: a compatible verified model bundle is not installed.")
    else:
        votes = Counter(item["label"] for item in confident)
        label, vote_count = votes.most_common(1)[0] if votes else (None, 0)
        winning_scores = [item["confidence"] for item in confident if item["label"] == label and item["confidence"] is not None]
        classes = {str(name).casefold() for name in bundle["metadata"].get("classes", [])}
        class_mapping = bundle["metadata"].get("class_mapping", {})
        top_predictions = [
            {"mudra_id": str(class_mapping[name]["mudra_id"]), "name": name,
             "confidence": round(class_score_totals[name] / class_score_counts[name], 4)}
            for name in sorted(class_score_counts, key=lambda item: class_score_totals[item] / class_score_counts[item], reverse=True)
            if isinstance(class_mapping.get(name), dict) and class_mapping[name].get("mudra_id")
        ][:3]
        expected_supported = expected.name.casefold() in classes if expected else None
        mlp_result = MlpEvaluationOut(
            status="available", model_version=version, predictions=predictions,
            expected_mudra=expected.name if expected else None, predicted_mudra=label,
            predicted_mudra_id=(str(class_mapping[label]["mudra_id"])
                                if label and isinstance(class_mapping.get(label), dict)
                                and class_mapping[label].get("mudra_id") else None),
            top_predictions=top_predictions,
            prediction_score=round(sum(winning_scores) / len(winning_scores), 4) if winning_scores else None,
            prediction_vote_share=round(vote_count / len(confident), 4) if confident else None,
            expected_supported=expected_supported,
            matches_expected=(label.casefold() == expected.name.casefold()) if label and expected and expected_supported else None,
            valid_frames=len(learner_features), confident_frames=len(confident), uncertain_frames=len(uncertain),
            unavailable_frames=missing_frames + sum(item["status"] == "failed" for item in predictions),
            message="Majority of confident frame predictions. Mean class score is uncalibrated and is not physical execution accuracy." if confident else "The classifier ran, but no frame passed its confidence threshold.",
        )

    if method == "mlp":
        dtw_result = DtwEvaluationOut(status="not_requested", message="DTW was not requested.")
    elif not learner_features:
        dtw_result = DtwEvaluationOut(status="no_landmarks", message="DTW could not run because no valid hand-feature frames were produced.")
    else:
        reference = db.get(ReferenceSequence, reference_sequence_id) if reference_sequence_id else None
        if not reference or reference.review_status != "teacher_verified" or reference.feature_schema != FEATURE_SCHEMA_VERSION or reference.feature_dimensions != 78:
            dtw_result = DtwEvaluationOut(status="reference_unavailable", message="Select a compatible teacher-verified reference sequence to run DTW.")
        else:
            try:
                outcome = dtw(reference.frames, [values for _, values in learner_features])
                mudra = db.get(Mudra, reference.mudra_id) if reference.mudra_id else None
                dtw_result = DtwEvaluationOut(status="available", distance=outcome.raw_cost,
                    normalized_distance=outcome.normalized_cost, threshold=reference.threshold,
                    within_threshold=(outcome.normalized_cost <= reference.threshold) if reference.threshold is not None else None,
                    reference_sequence_id=reference.id, compared_mudra=mudra.name if mudra else None,
                    reference_frames=outcome.reference_length, learner_frames=outcome.learner_length,
                    alignment_path_length=len(outcome.path),
                    message=f"Compared {len(learner_features)} learner frames with {outcome.reference_length} reference frames. Mean alignment path cost is a distance, not a percentage score.")
            except ValueError:
                dtw_result = DtwEvaluationOut(status="reference_unavailable", message="The selected reference contains invalid feature data and could not be compared.")
    return VideoEvaluationOut(mlp=mlp_result, dtw=dtw_result)


async def extract_video_landmarks(
    video: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
) -> VideoLandmarksOut:
    """Return normalized 21-point hand landmarks at up to five sampled frames/second."""
    if video.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail={
            "code": "unsupported_video_type",
            "message": "Upload an MP4, WebM, or QuickTime video.",
        })
    if not settings.nrityaguru_hand_task or not Path(settings.nrityaguru_hand_task).is_file():
        raise HTTPException(status_code=503, detail={
            "code": "hand_detector_unavailable",
            "message": "Hand-landmark extraction is unavailable because the MediaPipe hand model is not installed.",
        })

    max_bytes = settings.max_video_upload_mb * 1024 * 1024
    size = 0
    prefix = b""
    capture = None
    detector = None
    try:
        with tempfile.TemporaryDirectory(prefix="nrityaguru-landmarks-") as temp_dir:
            path = Path(temp_dir) / "uploaded-video"
            with path.open("wb") as output:
                while chunk := await video.read(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise HTTPException(status_code=413, detail={
                            "code": "upload_size_limit",
                            "message": f"Video uploads are limited to {settings.max_video_upload_mb} MB.",
                        })
                    if len(prefix) < 16:
                        prefix += chunk[:16 - len(prefix)]
                    output.write(chunk)

            is_mp4 = len(prefix) >= 12 and prefix[4:8] == b"ftyp"
            is_webm = prefix.startswith(b"\x1aE\xdf\xa3")
            if not size or not (is_mp4 or is_webm):
                raise HTTPException(status_code=422, detail={
                    "code": "invalid_video_container",
                    "message": "The uploaded file is empty or is not a supported MP4/WebM video.",
                })

            capture = cv2.VideoCapture(str(path))
            if not capture.isOpened():
                raise HTTPException(status_code=422, detail={
                    "code": "invalid_video",
                    "message": "The video could not be opened by the supported decoder.",
                })
            fps = float(capture.get(cv2.CAP_PROP_FPS))
            declared_frames = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            if not math.isfinite(fps) or fps <= 0 or not math.isfinite(declared_frames) or declared_frames <= 0:
                raise HTTPException(status_code=422, detail={
                    "code": "invalid_video_metadata",
                    "message": "The video must report a valid frame rate and frame count.",
                })
            if width <= 0 or height <= 0 or width * height > settings.max_video_frame_pixels:
                raise HTTPException(status_code=413, detail={
                    "code": "video_resolution_limit",
                    "message": "Video frames exceed the configured resolution limit.",
                })
            duration = declared_frames / fps
            if duration > settings.max_video_duration_seconds:
                raise HTTPException(status_code=413, detail={
                    "code": "video_duration_limit",
                    "message": f"Video duration must not exceed {settings.max_video_duration_seconds} seconds.",
                })
            if declared_frames > settings.max_video_decoded_frames:
                raise HTTPException(status_code=413, detail={
                    "code": "video_frame_limit",
                    "message": "The video contains too many frames to analyze.",
                })

            detector = _create_hand_detector(settings)
            from vision.schemas import FrameData

            sample_interval = max(1, round(fps / SAMPLE_FPS))
            decoded = 0
            sampled = 0
            frames_with_hands = 0
            frames: list[LandmarkFrameOut] = []
            while True:
                ok, image = capture.read()
                if not ok:
                    break
                source_index = decoded
                decoded += 1
                if decoded > settings.max_video_decoded_frames:
                    raise HTTPException(status_code=413, detail={
                        "code": "video_frame_limit",
                        "message": "The video contains too many decoded frames.",
                    })
                if source_index % sample_interval:
                    continue
                sampled += 1
                timestamp_ms = int(source_index * 1000 / fps)
                frame_data = FrameData(
                    frame_idx=source_index,
                    timestamp_ms=timestamp_ms,
                    timestamp_s=timestamp_ms / 1000,
                    image=image,
                    width=width,
                    height=height,
                )
                result = detector.detect(frame_data)
                hands = [
                    hand_payload for hand in (result.left_hand, result.right_hand)
                    if (hand_payload := _hand_payload(hand)) is not None
                ]
                if hands:
                    frames_with_hands += 1
                frames.append(LandmarkFrameOut(
                    frame_index=source_index,
                    timestamp_ms=timestamp_ms,
                    hands=hands,
                ))
            if decoded == 0 or sampled == 0:
                raise HTTPException(status_code=422, detail={
                    "code": "empty_video",
                    "message": "The video contains no decodable frames.",
                })
            return VideoLandmarksOut(
                fps=fps,
                duration_seconds=duration,
                width=width,
                height=height,
                decoded_frames=decoded,
                sampled_frames=sampled,
                frames_with_hands=frames_with_hands,
                hand_detection_rate=round(frames_with_hands / sampled, 4),
                frames=frames,
            )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - keep diagnostics out of client and logs
        logger.error("Video landmark extraction failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail={
            "code": "landmark_extraction_failed",
            "message": "The video could not be processed. Check that it is a supported, decodable video and try again.",
        }) from exc
    finally:
        if capture is not None:
            capture.release()
        if detector is not None:
            detector.close()
        await video.close()


try:
    import multipart  # noqa: F401
except ImportError:
    async def upload_without_multipart() -> None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "multipart_dependency_missing",
                "message": "Install backend requirements to enable video landmark uploads.",
            },
        )

    router.add_api_route("/landmarks", upload_without_multipart, methods=["POST"])
else:
    router.add_api_route(
        "/landmarks",
        extract_video_landmarks,
        methods=["POST"],
        response_model=VideoLandmarksOut,
    )


@router.get("/references", response_model=list[ReferenceSequenceChoiceOut])
def list_landmark_references(db: Session = Depends(get_db)):
    """Only expose teacher-verified sequences compatible with the hand-v1 evaluator."""
    from evaluation_module.mudra_mlp.features import FEATURE_SCHEMA_VERSION

    rows = db.scalars(select(ReferenceSequence).where(
        ReferenceSequence.review_status == "teacher_verified",
        ReferenceSequence.feature_schema == FEATURE_SCHEMA_VERSION,
        ReferenceSequence.feature_dimensions == 78,
        ReferenceSequence.mudra_id.is_not(None),
    ).order_by(ReferenceSequence.created_at, ReferenceSequence.id)).all()
    output = []
    for row in rows:
        mudra = db.get(Mudra, row.mudra_id)
        if mudra:
            output.append(ReferenceSequenceChoiceOut(id=row.id, mudra_id=mudra.id, mudra_name=mudra.name, frame_count=len(row.frames)))
    return output


def _persist_mlp_progress(body: LandmarkEvaluationRequest, evaluation: VideoEvaluationOut,
                          settings: Settings, db: Session) -> tuple[int | None, int | None]:
    """Save structured classifier results, never the uploaded video or raw landmarks."""
    mlp = evaluation.mlp
    if mlp.status != "available" or not mlp.predicted_mudra:
        return None, None
    # A learner-selected target is preferred. Without one, anchor the history item
    # to the top recognized catalogue mudra and explicitly leave expected_labels empty.
    mudra_id = body.expected_mudra_id or mlp.predicted_mudra_id
    mudra = db.get(Mudra, mudra_id) if mudra_id else None
    if mudra is None:
        return None, None

    valid = sorted((item for item in mlp.predictions
                    if item.status == "success" and item.label and item.confidence is not None),
                   key=lambda item: item.frame_index)
    segments: list[PredictedLabel] = []
    if valid:
        start = previous = valid[0].frame_index
        label = valid[0].label
        scores = [valid[0].confidence]
        for item in valid[1:]:
            if item.label != label:
                segments.append(PredictedLabel(label=label, confidence=float(sum(scores) / len(scores)),
                    interval=FrameInterval(start_frame=start, end_frame=previous)))
                start, label, scores = item.frame_index, item.label, [item.confidence]
            else:
                scores.append(item.confidence)
            previous = item.frame_index
        segments.append(PredictedLabel(label=label, confidence=float(sum(scores) / len(scores)),
            interval=FrameInterval(start_frame=start, end_frame=previous)))

    hand_frames = sum(bool(frame.hands) for frame in body.frames)
    total_frames = body.decoded_frames or max((frame.frame_index for frame in body.frames), default=-1) + 1
    session_id = str(secrets.randbelow((1 << 48) - 1) + 1)
    while db.get(PracticeSession, session_id) is not None:
        session_id = str(secrets.randbelow((1 << 48) - 1) + 1)
    session = PracticeSession(id=session_id, mudra_id=mudra.id, status="evaluated")
    db.add(session)
    db.flush()
    result = EvaluationResult(
        schema_version="1.0", session_id=session_id, reference_mudra_id=mudra.id,
        expected_labels=[mudra.name] if body.expected_mudra_id else [],
        predicted_labels=segments, dtw=None, deviations=[],
        landmark_quality=LandmarkQuality(
            hand_detection_rate=hand_frames / len(body.frames) if body.frames else 0,
            frames_total=total_frames, frames_analysed=len(body.frames), frames_with_landmarks=hand_frames,
            reliable=bool(hand_frames), notes=["MLP classification from inspected hand landmarks."],
        ), warnings=([] if body.expected_mudra_id else ["No expected mudra was selected; this saved session records classifier recognition only."]),
        mlp_model_version=mlp.model_version, source_fps=body.source_fps,
    )
    try:
        save_evaluation_result(db, result)
    except Exception as exc:
        db.rollback()
        logger.error("Saving MLP practice progress failed (%s)", type(exc).__name__)
        return None, None
    return external_session_id(session.id), external_id("mudra", mudra.id)


@router.post("/evaluate", response_model=LandmarkEvaluationOut)
def evaluate_extracted_landmarks(body: LandmarkEvaluationRequest, settings: Settings = Depends(get_settings), db: Session = Depends(get_db)):
    if body.expected_mudra_id and db.get(Mudra, body.expected_mudra_id) is None:
        raise HTTPException(status_code=422, detail={"code": "invalid_expected_mudra", "message": "Select an existing catalogue mudra."})
    if body.method in {"dtw", "both"} and not body.reference_sequence_id:
        raise HTTPException(status_code=422, detail={"code": "reference_required", "message": "Select a teacher-verified reference sequence for DTW."})
    if body.reference_sequence_id:
        reference = db.get(ReferenceSequence, body.reference_sequence_id)
        if (not reference or reference.review_status != "teacher_verified"
                or reference.mudra_id is None
                or reference.feature_schema != "hand-v1"
                or reference.feature_dimensions != 78):
            raise HTTPException(status_code=404, detail={"code": "reference_unavailable", "message": "The selected teacher-verified reference is unavailable."})
    evaluation = _evaluate_landmarks(body.frames, body.width, body.height, db, settings, body.method, body.expected_mudra_id, body.reference_sequence_id)
    session_id = reference_id = None
    if body.method in {"mlp", "both"}:
        session_id, reference_id = _persist_mlp_progress(body, evaluation, settings, db)
    return LandmarkEvaluationOut(method=body.method, evaluation=evaluation, session_id=session_id, reference_id=reference_id)
