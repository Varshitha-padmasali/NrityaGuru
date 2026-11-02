"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Notice } from "@/components/ui/StatusStates";
import { Spinner } from "@/components/ui/Spinner";
import { config } from "@/lib/config";
import { formatBytes } from "@/lib/media";
import { evaluateLandmarks, extractVideoLandmarks, listLandmarkReferences } from "@/services/landmark-service";
import { listMudras } from "@/services/knowledge-service";
import { ApiError, describeError } from "@/types/api";
import type { LandmarkEvaluationResponse, LandmarkFrame, ReferenceSequenceChoice, VideoLandmarksResponse } from "@/types/landmarks";
import type { MudraSummary } from "@/types/knowledge";

const ACCEPTED_TYPES = ["video/mp4", "video/webm", "video/quicktime"];

export function LandmarkUpload({ initialExpectedMudraId = "" }: { initialExpectedMudraId?: string }) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [result, setResult] = useState<VideoLandmarksResponse | null>(null);
  const [selectedFrame, setSelectedFrame] = useState<number | null>(null);
  const [progress, setProgress] = useState(0);
  const [busy, setBusy] = useState(false);
  const [evaluationBusy, setEvaluationBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [mudras, setMudras] = useState<MudraSummary[]>([]);
  const [references, setReferences] = useState<ReferenceSequenceChoice[]>([]);
  const [referenceError, setReferenceError] = useState<string | null>(null);
  const [expectedMudraId, setExpectedMudraId] = useState(initialExpectedMudraId);
  const [referenceId, setReferenceId] = useState("");
  const [evaluation, setEvaluation] = useState<LandmarkEvaluationResponse | null>(null);
  const extractionController = useRef<AbortController | null>(null);
  const evaluationController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listMudras(controller.signal).then(setMudras).catch(() => setMudras([]));
    listLandmarkReferences(controller.signal).then(setReferences).catch((cause) => {
      if (!(cause instanceof ApiError && cause.kind === "aborted")) setReferenceError(describeError(cause));
    });
    return () => controller.abort();
  }, []);
  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    extractionController.current?.abort();
    evaluationController.current?.abort();
  }, [previewUrl]);

  const chooseFile = (candidate?: File) => {
    if (!candidate) return;
    setResult(null);
    setEvaluation(null);
    setReferenceId("");
    setSelectedFrame(null);
    setError(null);
    setEvalError(null);
    evaluationController.current?.abort();
    if (!ACCEPTED_TYPES.includes(candidate.type)) {
      setFile(null);
      setPreviewUrl(null);
      setError("Choose an MP4, WebM, or QuickTime video.");
      return;
    }
    if (candidate.size > config.maxUploadMb * 1024 * 1024) {
      setFile(null);
      setPreviewUrl(null);
      setError(`Choose a video smaller than ${config.maxUploadMb} MB.`);
      return;
    }
    setFile(candidate);
    setPreviewUrl(URL.createObjectURL(candidate));
  };

  const extract = async () => {
    if (!file || busy) return;
    const controller = new AbortController();
    extractionController.current = controller;
    setBusy(true);
    setProgress(0);
    setError(null);
    setEvaluation(null);
    try {
      const response = await extractVideoLandmarks(file, setProgress, controller.signal);
      setResult(response);
      setSelectedFrame(response.frames.find((frame) => frame.hands.length > 0)?.frame_index ?? response.frames[0]?.frame_index ?? null);
    } catch (cause) {
      if (!(cause instanceof ApiError && cause.kind === "aborted")) setError(describeError(cause));
    } finally {
      setBusy(false);
      extractionController.current = null;
    }
  };

  const evaluate = async (method: "mlp" | "dtw" | "both") => {
    if (!result || evaluationBusy) return;
    if (method !== "mlp" && !referenceId) {
      setEvalError("Choose a teacher-verified reference sequence before running DTW.");
      return;
    }
    evaluationController.current?.abort();
    const controller = new AbortController();
    evaluationController.current = controller;
    setEvaluationBusy(true);
    setEvalError(null);
    setEvaluation(null);
    try {
      const response = await evaluateLandmarks({
        method,
        frames: result.frames,
        width: result.width,
        height: result.height,
        decoded_frames: result.decoded_frames,
        source_fps: result.fps,
        expected_mudra_id: expectedMudraId || null,
        reference_sequence_id: method === "mlp" ? null : referenceId,
      }, controller.signal);
      setEvaluation(response);
      if (response.session_id !== null) router.push(`/results/${response.session_id}`);
    } catch (cause) {
      if (!(cause instanceof ApiError && cause.kind === "aborted")) setEvalError(describeError(cause));
    } finally {
      setEvaluationBusy(false);
      evaluationController.current = null;
    }
  };

  const detectedFrames = result?.frames.filter((frame) => frame.hands.length > 0) ?? [];
  const activeFrame = result?.frames.find((frame) => frame.frame_index === selectedFrame) ?? null;
  const detectedHands = result?.frames.reduce((sum, frame) => sum + frame.hands.length, 0) ?? 0;

  return (
    <div className="mx-auto w-full max-w-4xl space-y-5 text-left">
      <Card className="space-y-4 p-5 sm:p-6">
        <div>
          <h2 className="font-display text-2xl font-semibold text-maroon-dark">1. Upload video and extract hand landmarks</h2>
          <p className="mt-1 text-sm text-ink-muted">Extraction runs first. MLP and DTW are only requested after you inspect the detected landmarks.</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <input ref={inputRef} type="file" accept="video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov" className="sr-only" aria-label="Choose a video to extract hand landmarks" onChange={(event) => { chooseFile(event.currentTarget.files?.[0]); event.currentTarget.value = ""; }} />
          <Button variant="secondary" onClick={() => inputRef.current?.click()} disabled={busy}>{file ? "Choose another video" : "Upload a video"}</Button>
          {file ? <span className="text-sm text-ink-muted">{file.name} · {formatBytes(file.size)}</span> : null}
          {file ? <Button onClick={() => void extract()} loading={busy}>Extract Hand Landmarks</Button> : null}
        </div>
        {previewUrl ? <video className="max-h-96 w-full rounded-xl bg-black" src={previewUrl} controls aria-label="Selected video preview" /> : null}
        {busy ? <div role="status" className="flex items-center gap-3 text-sm text-maroon"><Spinner /> Extracting hand landmarks… {Math.round(progress * 100)}%<progress className="h-2 flex-1 accent-gold" max={1} value={progress} /></div> : null}
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      </Card>

      {result ? <>
        <Card className="space-y-4 p-5 sm:p-6">
          <div>
            <h2 className="font-display text-2xl font-semibold text-maroon-dark">2. Inspect extracted landmarks</h2>
            <p className="mt-1 text-sm text-ink-muted">{result.frames_with_hands} of {result.sampled_frames} sampled frames with hands · {result.sampled_frames - result.frames_with_hands} without hands · {detectedHands} hands detected · {result.decoded_frames} decoded frames.</p>
            <p className="mt-1 text-xs text-ink-muted">{result.width} × {result.height} · {result.fps.toFixed(1)} FPS · {result.duration_seconds.toFixed(1)} seconds · 21 normalized MediaPipe landmarks per hand.</p>
          </div>
          {!detectedFrames.length ? <Notice tone="warning">No hands were detected. Check the video lighting and hand visibility before evaluating.</Notice> : null}
          {result.frames.length ? <label className="block text-sm font-semibold text-maroon" htmlFor="landmark-frame">Frame
            <select id="landmark-frame" value={selectedFrame ?? ""} onChange={(event) => setSelectedFrame(Number(event.currentTarget.value))} className="ml-3 rounded-lg border border-line bg-paper px-3 py-2 font-normal text-ink">
              {result.frames.map((frame) => <option key={frame.frame_index} value={frame.frame_index}>#{frame.frame_index} · {(frame.timestamp_ms / 1000).toFixed(2)} s · {frame.hands.length} hands</option>)}
            </select>
          </label> : null}
          {activeFrame?.hands.length ? <LandmarkFrameResult frame={activeFrame} /> : activeFrame ? <p className="rounded-lg bg-ivory-deep p-4 text-sm text-ink-muted">No hands found in frame {activeFrame.frame_index} at {(activeFrame.timestamp_ms / 1000).toFixed(2)} seconds.</p> : null}
          {result.frames.length > 0 ? <details className="text-sm"><summary className="cursor-pointer font-medium text-maroon">View all frame landmark data as JSON</summary><pre className="mt-3 max-h-80 overflow-auto rounded-lg bg-ivory-deep p-3 text-xs">{JSON.stringify(result.frames, null, 2)}</pre></details> : null}
        </Card>

        <Card className="space-y-4 p-5 sm:p-6">
          <div>
            <h2 className="font-display text-2xl font-semibold text-maroon-dark">3. Choose an evaluation method</h2>
            <p className="mt-1 text-sm text-ink-muted">MLP identifies a mudra. DTW compares sequence shape with a teacher-verified reference. Their values are reported separately.</p>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <label className="text-sm font-medium text-maroon">Expected mudra <span className="font-normal text-ink-muted">(optional)</span>
              <select value={expectedMudraId} onChange={(event) => setExpectedMudraId(event.target.value)} disabled={!mudras.length} className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-ink"><option value="">No expected mudra</option>{mudras.map((mudra) => <option key={mudra.id} value={mudra.canonical_id ?? String(mudra.id)}>{mudra.name}</option>)}</select>
            </label>
            <label className="text-sm font-medium text-maroon">DTW reference
              <select value={referenceId} onChange={(event) => setReferenceId(event.target.value)} disabled={!references.length} className="mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-ink"><option value="">Choose a teacher-verified reference</option>{references.map((item) => <option key={item.id} value={item.id}>{item.mudra_name} · {item.frame_count} frames</option>)}</select>
            </label>
          </div>
          {referenceError ? <p role="alert" className="text-xs text-danger">Could not load teacher-verified references: {referenceError}</p> : !references.length ? <p className="text-xs text-ink-muted">No compatible teacher-verified landmark references are installed. DTW requires a teacher-reviewed reference sequence.</p> : null}
          <div className="flex flex-wrap gap-3">
            <Button onClick={() => void evaluate("mlp")} disabled={evaluationBusy || !detectedHands} loading={evaluationBusy}>Evaluate using MLP</Button>
            <Button variant="secondary" onClick={() => void evaluate("dtw")} disabled={evaluationBusy || !detectedHands || !referenceId}>Evaluate using DTW</Button>
            <Button variant="secondary" onClick={() => void evaluate("both")} disabled={evaluationBusy || !detectedHands || !referenceId}>Run MLP + DTW</Button>
          </div>
          {evaluationBusy ? <p role="status" className="flex items-center gap-2 text-sm text-maroon"><Spinner /> Evaluating selected method…</p> : null}
          {evalError ? <p role="alert" className="text-sm text-danger">{evalError}</p> : null}
        </Card>

      {evaluation ? <>
        <EvaluationResults result={evaluation} />
        {evaluation.session_id !== null ? <p className="text-sm text-ink-muted">Your analysis was saved to Progress. <button type="button" className="font-semibold text-maroon underline" onClick={() => router.push(`/results/${evaluation.session_id}`)}>View results and feedback</button></p> : null}
      </> : null}
      </> : null}
    </div>
  );
}

function LandmarkFrameResult({ frame }: { frame: LandmarkFrame }) {
  return <div className="grid gap-4 md:grid-cols-2">{frame.hands.map((hand) => <div key={hand.side} className="overflow-hidden rounded-xl border border-line">
    <div className="flex items-center justify-between bg-ivory/70 px-3 py-2"><h3 className="font-semibold text-maroon-dark">{hand.side} hand</h3><span className="text-xs text-ink-muted">Detection {Math.round(hand.confidence * 100)}%</span></div>
    <HandSkeleton landmarks={hand.landmarks} />
    <div className="max-h-72 overflow-auto"><table className="w-full text-left text-xs"><thead className="sticky top-0 bg-paper text-ink-muted"><tr><th className="px-3 py-2">Index</th><th className="px-2 py-2">x</th><th className="px-2 py-2">y</th><th className="px-2 py-2">z</th></tr></thead><tbody>{hand.landmarks.map((point) => <tr key={point.index} className="border-t border-line/70"><th scope="row" className="px-3 py-1.5 font-medium text-ink">{point.index}</th><td className="px-2 py-1.5 tabular-nums">{point.x.toFixed(4)}</td><td className="px-2 py-1.5 tabular-nums">{point.y.toFixed(4)}</td><td className="px-2 py-1.5 tabular-nums">{point.z.toFixed(4)}</td></tr>)}</tbody></table></div>
  </div>)}</div>;
}

function HandSkeleton({ landmarks }: { landmarks: LandmarkFrame["hands"][number]["landmarks"] }) {
  const chains = [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [0, 9, 10, 11, 12], [0, 13, 14, 15, 16], [0, 17, 18, 19, 20]];
  const byIndex = new Map(landmarks.map((point) => [point.index, point]));
  return <svg viewBox="0 0 1 1" className="mx-auto my-3 h-48 w-full" role="img" aria-label="Hand landmark skeleton">
    {chains.map((chain) => <polyline key={chain[1]} points={chain.map((index) => { const point = byIndex.get(index); return point ? `${point.x},${point.y}` : ""; }).join(" ")} fill="none" stroke="#8c4b43" strokeWidth="0.008" strokeLinecap="round" strokeLinejoin="round" />)}
    {landmarks.map((point) => <circle key={point.index} cx={point.x} cy={point.y} r="0.012" fill={point.index === 0 ? "#bb8b3f" : "#5c1826"}><title>{`Landmark ${point.index}`}</title></circle>)}
  </svg>;
}

function EvaluationResults({ result }: { result: LandmarkEvaluationResponse }) {
  const { mlp, dtw } = result.evaluation;
  return <Card className="space-y-4 p-5 sm:p-6"><h2 className="font-display text-2xl font-semibold text-maroon-dark">4. Evaluation results</h2>
    {result.method !== "dtw" ? <section className="rounded-xl border border-line p-4"><h3 className="font-semibold text-maroon">MLP mudra identification</h3><p className="mt-1 text-sm text-ink-muted">{mlp.message}</p>
      {mlp.predicted_mudra ? <p className="mt-2 text-sm">Predicted mudra: <strong className="text-maroon-dark">{mlp.predicted_mudra}</strong></p> : null}
      {mlp.top_predictions.length ? <ol className="mt-2 list-inside list-decimal text-sm text-ink-muted" aria-label="Top mudra predictions">{mlp.top_predictions.map((item) => <li key={item.mudra_id}>{item.name} · {(item.confidence * 100).toFixed(1)}%</li>)}</ol> : null}
      {mlp.expected_mudra ? <p className="text-sm">Expected: {mlp.expected_mudra}{mlp.matches_expected !== null ? ` · ${mlp.matches_expected ? "matches" : "does not match"}` : mlp.expected_supported === false ? " · this model does not support that class" : ""}</p> : null}
      <p className="text-sm text-ink-muted">{mlp.valid_frames} valid frames · {mlp.uncertain_frames} uncertain · {mlp.unavailable_frames} unavailable</p>
      {mlp.prediction_score !== null ? <p className="text-xs text-ink-muted">Mean winning-class score: {(mlp.prediction_score * 100).toFixed(1)}% (raw model score, not physical execution accuracy). Vote share: {mlp.prediction_vote_share === null ? "—" : `${(mlp.prediction_vote_share * 100).toFixed(1)}%`}.</p> : null}
      {mlp.predictions.length ? <details className="mt-2 text-sm"><summary className="cursor-pointer text-maroon">Frame-wise predictions ({mlp.predictions.length})</summary><ul className="mt-2 space-y-1">{mlp.predictions.map((item) => <li key={`${item.frame_index}-${item.side}`}>Frame {item.frame_index} · {item.side}: {item.label ?? (item.status === "low_confidence" ? "uncertain" : "unavailable")}{item.confidence === null ? "" : ` · raw ${Math.round(item.confidence * 100)}%`}</li>)}</ul></details> : null}
    </section> : null}
    {result.method !== "mlp" ? <section className="rounded-xl border border-line p-4"><h3 className="font-semibold text-maroon">DTW reference comparison</h3><p className="mt-1 text-sm text-ink-muted">{dtw.message}</p>
      {dtw.status === "available" ? <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2"><p>Reference mudra: <strong className="text-maroon-dark">{dtw.compared_mudra}</strong></p><p>DTW distance: <strong className="text-maroon-dark">{dtw.distance?.toFixed(4)}</strong></p><p>Mean path cost: <strong className="text-maroon-dark">{dtw.normalized_distance?.toFixed(4)}</strong></p><p>Frames: {dtw.learner_frames} learner · {dtw.reference_frames} reference · {dtw.alignment_path_length} aligned pairs</p>{dtw.threshold !== null ? <p>Teacher-reviewed threshold: {dtw.threshold.toFixed(4)}{dtw.within_threshold === null ? "" : dtw.within_threshold ? " · within threshold" : " · outside threshold"}</p> : null}</div> : null}
      <p className="mt-2 text-xs text-ink-muted">DTW distance is an alignment cost, not a percentage or execution accuracy.</p>
    </section> : null}
  </Card>;
}
