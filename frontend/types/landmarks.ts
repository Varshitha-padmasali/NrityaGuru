export interface HandLandmarkPoint {
  index: number;
  x: number;
  y: number;
  z: number;
}

export interface DetectedHand {
  side: "Left" | "Right";
  confidence: number;
  landmarks: HandLandmarkPoint[];
}

export interface LandmarkFrame {
  frame_index: number;
  timestamp_ms: number;
  hands: DetectedHand[];
}

export interface FrameMudraPrediction {
  frame_index: number;
  timestamp_ms: number;
  side: "Left" | "Right";
  label: string | null;
  confidence: number | null;
  status: "success" | "low_confidence" | "failed";
}

export interface VideoEvaluation {
  mlp: {
    status: "available" | "model_unavailable" | "no_landmarks" | "not_requested";
    model_version: string | null;
    predictions: FrameMudraPrediction[];
    expected_mudra: string | null;
    predicted_mudra: string | null;
    predicted_mudra_id: string | null;
    top_predictions: { mudra_id: string; name: string; confidence: number }[];
    prediction_score: number | null;
    prediction_vote_share: number | null;
    expected_supported: boolean | null;
    matches_expected: boolean | null;
    valid_frames: number;
    confident_frames: number;
    uncertain_frames: number;
    unavailable_frames: number;
    message: string;
  };
  dtw: {
    status: "available" | "reference_unavailable" | "no_landmarks" | "model_unavailable" | "not_requested";
    distance: number | null;
    normalized_distance: number | null;
    threshold: number | null;
    within_threshold: boolean | null;
    reference_sequence_id: string | null;
    compared_mudra: string | null;
    reference_frames: number | null;
    learner_frames: number | null;
    alignment_path_length: number | null;
    message: string;
  };
}

export interface VideoLandmarksResponse {
  success: true;
  fps: number;
  duration_seconds: number;
  width: number;
  height: number;
  decoded_frames: number;
  sampled_frames: number;
  frames_with_hands: number;
  hand_detection_rate: number;
  frames: LandmarkFrame[];
}

export interface ReferenceSequenceChoice {
  id: string;
  mudra_id: string;
  mudra_name: string;
  frame_count: number;
}

export interface LandmarkEvaluationResponse {
  success: true;
  method: "mlp" | "dtw" | "both";
  evaluation: VideoEvaluation;
  session_id: number | null;
  reference_id: number | null;
}
