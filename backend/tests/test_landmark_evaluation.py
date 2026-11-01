import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.landmarks import _evaluate_landmarks
from app.core.config import Settings
from app.db.models import Base, Mudra, ReferenceSequence
from app.schemas.landmarks import DetectedHandOut, HandLandmarkPointOut, LandmarkFrameOut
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
