/** Video upload and hand-landmark extraction. */
import { uploadWithProgress } from "@/lib/api-client";
import { apiRequest } from "@/lib/api-client";
import { endpoints } from "@/lib/api-endpoints";
import { isLandmarkEvaluationResponse, isReferenceSequenceList, isVideoLandmarksResponse } from "@/lib/validators";
import type { LandmarkEvaluationResponse, LandmarkFrame, ReferenceSequenceChoice, VideoLandmarksResponse } from "@/types/landmarks";

export function extractVideoLandmarks(
  video: File,
  onProgress?: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<VideoLandmarksResponse> {
  const form = new FormData();
  form.append("video", video, video.name);
  return uploadWithProgress(endpoints.videoLandmarks(), form, {
    validate: isVideoLandmarksResponse,
    timeoutMs: 180_000,
    onProgress,
    signal,
  });
}

export function listLandmarkReferences(signal?: AbortSignal): Promise<ReferenceSequenceChoice[]> {
  return apiRequest(endpoints.landmarkReferences(), { validate: isReferenceSequenceList, signal });
}

export function evaluateLandmarks(input: {
  method: "mlp" | "dtw" | "both";
  frames: LandmarkFrame[];
  width: number;
  height: number;
  decoded_frames?: number;
  source_fps?: number;
  expected_mudra_id?: string | null;
  reference_sequence_id?: string | null;
}, signal?: AbortSignal): Promise<LandmarkEvaluationResponse> {
  return apiRequest(endpoints.evaluateLandmarks(), {
    method: "POST",
    json: input,
    validate: isLandmarkEvaluationResponse,
    timeoutMs: 120_000,
    signal,
  });
}
