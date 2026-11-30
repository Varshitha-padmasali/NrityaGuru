/**
 * Lightweight runtime checks for backend responses.
 *
 * TypeScript types disappear at runtime, so a backend that sends the wrong
 * shape would otherwise crash a component deep in the tree. These guards check
 * the fields the UI depends on and let the API client raise a clear
 * "malformed response" error instead. They are intentionally small — no extra
 * validation library is needed.
 */
import type { HealthResponse } from "@/types/api";
import type { MudraDetail, MudraSummary, RetrieveResponse, ExplainResponse, SequenceResponse, AudioTranscriptionResponse } from "@/types/knowledge";
import type { PracticeReference, PracticeSession } from "@/types/practice";
import type { EvaluateResponse, EvaluationResult, Feedback, SessionResults } from "@/types/evaluation";
import type { ProgressResponse } from "@/types/progress";
import type { LandmarkEvaluationResponse, ReferenceSequenceChoice, VideoLandmarksResponse } from "@/types/landmarks";

export type Validator<T> = (value: unknown) => value is T;

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isStr = (v: unknown): v is string => typeof v === "string";
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isNullable = <T>(guard: (v: unknown) => v is T) => (v: unknown): v is T | null => v === null || guard(v);
const isArrOf = <T>(guard: (v: unknown) => boolean) => (v: unknown): v is T[] => Array.isArray(v) && v.every(guard);

export const isHealth: Validator<HealthResponse> = (v): v is HealthResponse => isObj(v) && isStr(v.status);

export const isMudraSummary: Validator<MudraSummary> = (v): v is MudraSummary =>
  isObj(v) && isNum(v.id) && (v.canonical_id === undefined || isStr(v.canonical_id)) && isStr(v.name) && isNullable(isStr)(v.meaning ?? null) && isNullable(isStr)(v.image_url ?? null);

export const isMudraList: Validator<MudraSummary[]> = (v): v is MudraSummary[] => isArrOf<MudraSummary>(isMudraSummary)(v);

export const isMudraDetail: Validator<MudraDetail> = (v): v is MudraDetail =>
  isMudraSummary(v) &&
  isObj(v) &&
  Array.isArray(v.alt_names) &&
  isStr(v.verification_status) &&
  isNullable(isNum)(v.practice_reference_id ?? null);

export const isRetrieveResponse: Validator<RetrieveResponse> = (v): v is RetrieveResponse =>
  isObj(v) &&
  Array.isArray(v.concepts) &&
  v.concepts.every((c) => isObj(c) && isStr(c.concept) && typeof c.supported === "boolean" && isArrOf(isMudraSummary)(c.matches));

export const isExplainResponse: Validator<ExplainResponse> = (v): v is ExplainResponse =>
  isObj(v) && isStr(v.explanation) && Array.isArray(v.used_mudra_ids) && Array.isArray(v.unsupported_concepts);

const isSequenceEvent = (e: unknown): boolean => isObj(e) && isNum(e.order) && isStr(e.phrase) &&
  isNullable(isStr)(e.translated_phrase) && isStr(e.event_type) && Array.isArray(e.concepts) && e.concepts.every(isStr) &&
  Array.isArray(e.lookup_terms) && e.lookup_terms.every(isStr) && typeof e.negated === "boolean" && isStr(e.tense) &&
  Array.isArray(e.relations) && e.relations.every(isStr) && isStr(e.context);

export const isSequenceResponse: Validator<SequenceResponse> = (v): v is SequenceResponse =>
  isObj(v) &&
  isStr(v.original_input) && isObj(v.detected_language) && isStr(v.detected_language.code) && isStr(v.detected_language.name) &&
  Array.isArray(v.sentence_translations) && v.sentence_translations.every((t) => isObj(t) && isNum(t.position) && isStr(t.original_sentence) && isNullable(isStr)(t.english_translation) && typeof t.translated === "boolean") &&
  Array.isArray(v.events) && v.events.every(isSequenceEvent) &&
  Array.isArray(v.ordered_sequence) && v.ordered_sequence.every((s) => isObj(s) && isNum(s.position) && isStr(s.mudra_id) && isStr(s.mudra_name) && isStr(s.phrase) && isStr(s.selection_reason) && ["teacher_verified", "source_supported", "knowledge_base_unverified", "ai_inferred"].includes(String(s.selection_type)) && isNum(s.confidence) && Array.isArray(s.source_citations) && s.source_citations.every((c) => isObj(c) && isStr(c.title))) &&
  Array.isArray(v.unmapped_concepts) && v.unmapped_concepts.every((c) => isObj(c) && isStr(c.concept) && isStr(c.reason)) &&
  Array.isArray(v.interpretation_caveats) && v.interpretation_caveats.every(isStr) && typeof v.gemini_used === "boolean" && isStr(v.disclaimer);

export const isAudioTranscriptionResponse: Validator<AudioTranscriptionResponse> = (v): v is AudioTranscriptionResponse =>
  isObj(v) && isStr(v.transcript) && v.transcript.trim().length > 0 && isStr(v.english_translation) && v.english_translation.trim().length > 0 && isStr(v.source_language) && isStr(v.mime_type) && isStr(v.note);

export const isPracticeReference: Validator<PracticeReference> = (v): v is PracticeReference =>
  isObj(v) && isNum(v.id) && isStr(v.name) && (v.reference_type === "mudra" || v.reference_type === "sequence") && Array.isArray(v.mudra_ids);

export const isPracticeReferenceList: Validator<PracticeReference[]> = (v): v is PracticeReference[] =>
  isArrOf<PracticeReference>(isPracticeReference)(v);

export const isPracticeSession: Validator<PracticeSession> = (v): v is PracticeSession =>
  isObj(v) && isNum(v.session_id) && isNum(v.reference_id) && isStr(v.status);

export const isEvaluationResult: Validator<EvaluationResult> = (v): v is EvaluationResult =>
  isObj(v) &&
  isObj(v.reference) &&
  Array.isArray(v.predictions) &&
  Array.isArray(v.deviations) &&
  Array.isArray(v.warnings) &&
  isNum(v.frames_total) &&
  isNum(v.frames_with_landmarks) &&
  (v.dtw === null || (isObj(v.dtw) && isNum(v.dtw.distance)));

export const isEvaluateResponse: Validator<EvaluateResponse> = (v): v is EvaluateResponse =>
  isObj(v) &&
  isNum(v.session_id) &&
  (v.status === "evaluated" || v.status === "processing" || v.status === "failed") &&
  (v.result === null || v.result === undefined || isEvaluationResult(v.result));

export const isFeedback: Validator<Feedback> = (v): v is Feedback => isObj(v) && isStr(v.text);

export const isSessionResults: Validator<SessionResults> = (v): v is SessionResults =>
  isObj(v) &&
  isPracticeSession(v.session) &&
  (v.result === null || v.result === undefined || isEvaluationResult(v.result)) &&
  (v.feedback === null || v.feedback === undefined || isFeedback(v.feedback));

export const isProgressResponse: Validator<ProgressResponse> = (v): v is ProgressResponse =>
  isObj(v) && Array.isArray(v.sessions) && v.sessions.every((s) => isObj(s) && isNum(s.session_id) && isStr(s.reference_name) && isStr(s.created_at));

export const isVideoLandmarksResponse: Validator<VideoLandmarksResponse> = (v): v is VideoLandmarksResponse =>
  isObj(v) && v.success === true && isNum(v.fps) && isNum(v.duration_seconds) && isNum(v.width) && isNum(v.height) &&
  isNum(v.decoded_frames) && isNum(v.sampled_frames) && isNum(v.frames_with_hands) && isNum(v.hand_detection_rate) &&
  Array.isArray(v.frames) && v.frames.every((frame) => isObj(frame) && isNum(frame.frame_index) &&
    isNum(frame.timestamp_ms) && Array.isArray(frame.hands) && frame.hands.length <= 2 &&
    frame.hands.every((hand) => isObj(hand) && (hand.side === "Left" || hand.side === "Right") &&
      isNum(hand.confidence) && Array.isArray(hand.landmarks) && hand.landmarks.length === 21 &&
      hand.landmarks.every((point) => isObj(point) && isNum(point.index) && isNum(point.x) && isNum(point.y) && isNum(point.z))));

export const isReferenceSequenceChoice: Validator<ReferenceSequenceChoice> = (v): v is ReferenceSequenceChoice =>
  isObj(v) && isStr(v.id) && isStr(v.mudra_id) && isStr(v.mudra_name) && isNum(v.frame_count);

export const isReferenceSequenceList: Validator<ReferenceSequenceChoice[]> = (v): v is ReferenceSequenceChoice[] =>
  Array.isArray(v) && v.every(isReferenceSequenceChoice);

export const isLandmarkEvaluationResponse: Validator<LandmarkEvaluationResponse> = (v): v is LandmarkEvaluationResponse =>
  isObj(v) && v.success === true && ["mlp", "dtw", "both"].includes(String(v.method)) &&
  (v.session_id === null || isNum(v.session_id)) && (v.reference_id === null || isNum(v.reference_id)) && isObj(v.evaluation) &&
  isObj(v.evaluation.mlp) &&
  ["available", "model_unavailable", "no_landmarks", "not_requested"].includes(String(v.evaluation.mlp.status)) &&
  isNullable(isStr)(v.evaluation.mlp.model_version) && isNullable(isStr)(v.evaluation.mlp.expected_mudra) &&
  isNullable(isStr)(v.evaluation.mlp.predicted_mudra) && isNullable(isNum)(v.evaluation.mlp.prediction_score) &&
  isNullable(isStr)(v.evaluation.mlp.predicted_mudra_id) && Array.isArray(v.evaluation.mlp.top_predictions) &&
  v.evaluation.mlp.top_predictions.every((item) => isObj(item) && isStr(item.mudra_id) && isStr(item.name) && isNum(item.confidence)) &&
  isNullable(isNum)(v.evaluation.mlp.prediction_vote_share) && isNum(v.evaluation.mlp.valid_frames) &&
  (v.evaluation.mlp.expected_supported === null || typeof v.evaluation.mlp.expected_supported === "boolean") &&
  (v.evaluation.mlp.matches_expected === null || typeof v.evaluation.mlp.matches_expected === "boolean") &&
  isNum(v.evaluation.mlp.confident_frames) && isNum(v.evaluation.mlp.uncertain_frames) && isNum(v.evaluation.mlp.unavailable_frames) &&
  isStr(v.evaluation.mlp.message) && Array.isArray(v.evaluation.mlp.predictions) &&
  v.evaluation.mlp.predictions.every((p) => isObj(p) && isNum(p.frame_index) && isNum(p.timestamp_ms) &&
    (p.side === "Left" || p.side === "Right") && isNullable(isStr)(p.label) && isNullable(isNum)(p.confidence) &&
    ["success", "low_confidence", "failed"].includes(String(p.status))) &&
  isObj(v.evaluation.dtw) && ["available", "reference_unavailable", "no_landmarks", "model_unavailable", "not_requested"].includes(String(v.evaluation.dtw.status)) &&
  isNullable(isNum)(v.evaluation.dtw.distance) && isNullable(isNum)(v.evaluation.dtw.normalized_distance) &&
  isNullable(isNum)(v.evaluation.dtw.threshold) && (v.evaluation.dtw.within_threshold === null || typeof v.evaluation.dtw.within_threshold === "boolean") &&
  isNullable(isStr)(v.evaluation.dtw.reference_sequence_id) && isNullable(isStr)(v.evaluation.dtw.compared_mudra) &&
  isNullable(isNum)(v.evaluation.dtw.reference_frames) && isNullable(isNum)(v.evaluation.dtw.learner_frames) && isNullable(isNum)(v.evaluation.dtw.alignment_path_length) && isStr(v.evaluation.dtw.message) &&
  true;
