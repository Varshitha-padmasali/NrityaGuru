import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.landmarks import _evaluate_landmarks, _persist_mlp_progress
from app.core.config import Settings
from app.db.models import Base, EvaluationRecord, Mudra, PracticeSession, ReferenceSequence
from app.schemas.landmarks import (DetectedHandOut, FrameMudraPredictionOut, HandLandmarkPointOut,
                                   LandmarkEvaluationRequest, LandmarkFrameOut, MlpEvaluationOut,
                                   VideoEvaluationOut)
from evaluation_module.mudra_mlp.features import FEATURE_SCHEMA_VERSION, hand_features


def _frame():
    points = [
        HandLandmarkPointOut(index=i, x=0.25 + (i % 5) * 0.04, y=0.2 + (i // 5) * 0.1, z=0.0)
        for i in range(21)
    ]
    hand = DetectedHandOut(side="Right", confidence=0.9, landmarks=points)
    return LandmarkFrameOut(frame_index=0, timestamp_ms=0, hands=[hand])


def test_dtw_compares_selected_teacher_reference_without_mlp_bundle():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    frame = _frame()
    coords = np.asarray([[p.x * 100, p.y * 100, p.z * 100] for p in frame.hands[0].landmarks])
    with Session(engine) as db:
        db.add(Mudra(id="mudra_pataka", name="Pataka", category="Asamyuta Hasta", alternate_names=[], usage=[]))
        db.add(ReferenceSequence(
            id="pataka-teacher-1", mudra_id="mudra_pataka", movement_id=None,
            schema_version=1, feature_schema=FEATURE_SCHEMA_VERSION, evaluator_version="0.2-prototype",
            normalization="wrist_relative_hand_scale", frames=[hand_features(coords).tolist()],
            feature_dimensions=78, source="consented teacher demonstration",
            performer_consent_reference="test-consent", review_status="teacher_verified",
            reviewer_identity="test-reviewer", threshold=0.01,
        ))
        db.commit()
        result = _evaluate_landmarks([frame], 100, 100, db, Settings(_env_file=None), "dtw", reference_sequence_id="pataka-teacher-1")

    assert result.mlp.status == "not_requested"
    assert result.dtw.status == "available"
    assert result.dtw.compared_mudra == "Pataka"
    assert result.dtw.distance == 0
    assert result.dtw.normalized_distance == 0


def test_mlp_mode_does_not_run_dtw():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        result = _evaluate_landmarks([_frame()], 100, 100, db, Settings(_env_file=None), "mlp")

    assert result.mlp.status == "model_unavailable"
    assert result.dtw.status == "not_requested"


def test_mlp_classification_is_saved_to_practice_progress_without_video_or_raw_landmarks(db_session):
    mudra = Mudra(id="mudra_pataka", name="Pataka", category="Asamyuta Hasta", alternate_names=[], usage=[])
    db_session.add(mudra)
    db_session.commit()
    body = LandmarkEvaluationRequest(method="mlp", frames=[_frame()], width=100, height=100,
                                     decoded_frames=30, source_fps=30)
    evaluation = VideoEvaluationOut(
        mlp=MlpEvaluationOut(status="available", model_version="test-model", predictions=[
            FrameMudraPredictionOut(frame_index=0, timestamp_ms=0, side="Right", label="Pataka",
                                    confidence=0.93, status="success"),
        ], predicted_mudra="Pataka", predicted_mudra_id="mudra_pataka", prediction_score=0.93,
            expected_supported=None, expected_mudra=None, valid_frames=1, confident_frames=1,
            uncertain_frames=0, unavailable_frames=0, message="Classification only."),
        dtw={"status": "not_requested", "message": "not requested"},
    )

    session_id, reference_id = _persist_mlp_progress(body, evaluation, Settings(_env_file=None), db_session)

    assert session_id is not None and reference_id is not None
    session = db_session.get(PracticeSession, str(session_id))
    assert session and session.status == "evaluated" and session.mudra_id == "mudra_pataka"
    saved = db_session.query(EvaluationRecord).one()
    assert saved.result_json["expected_labels"] == []
    assert saved.result_json["predicted_labels"][0]["label"] == "Pataka"
    assert saved.result_json["landmark_quality"]["frames_total"] == 30
