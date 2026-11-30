/** Knowledge-base and AI requests; provider credentials and calls stay on the backend. */
import { apiRequest, uploadWithProgress } from "@/lib/api-client";
import { endpoints } from "@/lib/api-endpoints";
import { isAudioTranscriptionResponse, isExplainResponse, isHealth, isMudraDetail, isMudraList, isRetrieveResponse, isSequenceResponse } from "@/lib/validators";
import { config } from "@/lib/config";
import type { HealthResponse } from "@/types/api";
import type { AudioTranscriptionResponse, ExplainResponse, MudraDetail, MudraSummary, RetrieveResponse, SequenceResponse } from "@/types/knowledge";

export const MIN_QUERY_LENGTH = 3;
export const MAX_QUERY_LENGTH = 1000;

/** Returns an error message, or null if the text is acceptable. */
export function validateLearningQuery(text: string): string | null {
  const trimmed = text.trim();
  if (trimmed.length === 0) return "Enter a sentence, a line of lyrics or a concept to explore.";
  if (trimmed.length < MIN_QUERY_LENGTH) return `Please enter at least ${MIN_QUERY_LENGTH} characters.`;
  if (trimmed.length > MAX_QUERY_LENGTH) return `Please keep it under ${MAX_QUERY_LENGTH} characters.`;
  return null;
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiRequest(endpoints.health(), { validate: isHealth, timeoutMs: 5_000, signal });
}

export function retrieveKnowledge(text: string, signal?: AbortSignal): Promise<RetrieveResponse> {
  return apiRequest(endpoints.retrieve(), { method: "POST", json: { text: text.trim() }, validate: isRetrieveResponse, signal });
}

export function generateMudraSequence(text: string, signal?: AbortSignal): Promise<SequenceResponse> {
  return apiRequest(endpoints.sequence(), {
    method: "POST",
    json: { text: text.trim(), mode: "ai_assisted", catalogue_mode: "all" },
    validate: isSequenceResponse,
    timeoutMs: config.longRequestTimeoutMs,
    signal,
  });
}

export function transcribeSong(file: File, signal?: AbortSignal, onProgress?: (progress: number) => void, language = "auto"): Promise<AudioTranscriptionResponse> {
  const form = new FormData();
  form.append("audio", file);
  form.append("language", language);
  return uploadWithProgress(endpoints.transcribeLyrics(), form, {
    validate: isAudioTranscriptionResponse,
    // First use may download the local Whisper weights; CPU transcription also takes longer than a JSON request.
    timeoutMs: Math.max(config.longRequestTimeoutMs, 1_200_000),
    signal,
    onProgress,
  });
}

export function listMudras(signal?: AbortSignal): Promise<MudraSummary[]> {
  return apiRequest(endpoints.mudras(), { validate: isMudraList, signal });
}

export function getMudra(id: number | string, signal?: AbortSignal): Promise<MudraDetail> {
  return apiRequest(endpoints.mudra(id), { validate: isMudraDetail, signal });
}

export function uploadMudraImage(
  id: number | string,
  image: File,
  reviewerToken: string,
  signal?: AbortSignal,
): Promise<{ mudra_id: string; image_url: string }> {
  const form = new FormData();
  form.append("image", image);
  return uploadWithProgress(endpoints.mudraImage(id), form, {
    headers: { "X-Reference-Review-Token": reviewerToken },
    signal,
    validate: (value): value is { mudra_id: string; image_url: string } =>
      Boolean(value && typeof value === "object" && typeof (value as { mudra_id?: unknown }).mudra_id === "string" && typeof (value as { image_url?: unknown }).image_url === "string"),
  });
}

export function explainConcepts(text: string, mudraIds: number[], signal?: AbortSignal): Promise<ExplainResponse> {
  return apiRequest(endpoints.explain(), {
    method: "POST",
    json: { text: text.trim(), mudra_ids: mudraIds },
    validate: isExplainResponse,
    timeoutMs: config.longRequestTimeoutMs, // LLM calls can be slow
    signal,
  });
}
