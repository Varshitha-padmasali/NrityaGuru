"""Responses for standalone video hand-landmark extraction."""
from typing import Literal

from pydantic import BaseModel, Field


class HandLandmarkPointOut(BaseModel):
    index: int = Field(ge=0, lt=21)
    x: float
    y: float
    z: float


class DetectedHandOut(BaseModel):
    side: Literal["Left", "Right"]
    confidence: float = Field(ge=0, le=1)
    landmarks: list[HandLandmarkPointOut] = Field(min_length=21, max_length=21)


class LandmarkFrameOut(BaseModel):
    frame_index: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    hands: list[DetectedHandOut] = Field(max_length=2)


class FrameMudraPredictionOut(BaseModel):
    frame_index: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    side: Literal["Left", "Right"]
    label: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    status: Literal["success", "low_confidence", "failed"]


class DtwEvaluationOut(BaseModel):
    status: Literal["available", "reference_unavailable", "no_landmarks", "model_unavailable", "not_requested"]
    distance: float | None = Field(default=None, ge=0)
    normalized_distance: float | None = Field(default=None, ge=0)
    threshold: float | None = Field(default=None, ge=0)
    within_threshold: bool | None = None
    reference_sequence_id: str | None = None
    compared_mudra: str | None = None
    reference_frames: int | None = Field(default=None, ge=0)
    learner_frames: int | None = Field(default=None, ge=0)
    alignment_path_length: int | None = Field(default=None, ge=0)
    message: str


class MudraClassPredictionOut(BaseModel):
    mudra_id: str
    name: str
    confidence: float = Field(ge=0, le=1)


class MlpEvaluationOut(BaseModel):
    status: Literal["available", "model_unavailable", "no_landmarks", "not_requested"]
    model_version: str | None = None
    predictions: list[FrameMudraPredictionOut] = Field(default_factory=list)
    expected_mudra: str | None = None
    predicted_mudra: str | None = None
    predicted_mudra_id: str | None = None
    top_predictions: list[MudraClassPredictionOut] = Field(default_factory=list)
    prediction_score: float | None = Field(default=None, ge=0, le=1)
    prediction_vote_share: float | None = Field(default=None, ge=0, le=1)
    expected_supported: bool | None = None
    matches_expected: bool | None = None
    valid_frames: int = Field(default=0, ge=0)
    confident_frames: int = Field(default=0, ge=0)
    uncertain_frames: int = Field(default=0, ge=0)
    unavailable_frames: int = Field(default=0, ge=0)
    message: str


class VideoEvaluationOut(BaseModel):
    mlp: MlpEvaluationOut
    dtw: DtwEvaluationOut


class VideoLandmarksOut(BaseModel):
    success: Literal[True] = True
    fps: float = Field(gt=0)
    duration_seconds: float = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    decoded_frames: int = Field(ge=0)
    sampled_frames: int = Field(ge=0)
    frames_with_hands: int = Field(ge=0)
    hand_detection_rate: float = Field(ge=0, le=1)
    frames: list[LandmarkFrameOut]


class ReferenceSequenceChoiceOut(BaseModel):
    id: str
    mudra_id: str
    mudra_name: str
    frame_count: int = Field(ge=1)


class LandmarkEvaluationRequest(BaseModel):
    method: Literal["mlp", "dtw", "both"]
    frames: list[LandmarkFrameOut] = Field(min_length=1, max_length=300)
    width: int = Field(gt=0, le=3840)
    height: int = Field(gt=0, le=2160)
    decoded_frames: int | None = Field(default=None, ge=1)
    source_fps: float | None = Field(default=None, gt=0)
    expected_mudra_id: str | None = None
    reference_sequence_id: str | None = None


class LandmarkEvaluationOut(BaseModel):
    success: Literal[True] = True
    method: Literal["mlp", "dtw", "both"]
    evaluation: VideoEvaluationOut
    session_id: int | None = None
    reference_id: int | None = None
