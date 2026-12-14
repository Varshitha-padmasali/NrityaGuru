
"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { config } from "@/lib/config";
import { MudraImage } from "@/components/mudras/MudraImage";
import { listPracticeReferences } from "@/services/practice-service";
import { useApiQuery } from "@/hooks/useApiQuery";

type Prediction = {
  label: string;
  confidence: number;
  type: string;
};

type Frame = {
  frame: number;
  timestamp: number;
  hands_detected: number;
  predictions: Prediction[];
  status: string;
};

type Result = {
  duration: number;
  frames_total: number;
  frames_analyzed: number;
  mudras_detected: string[];
  frames: Frame[];
  warnings: string[];
};

export default function VideoAnalysisPage() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const videoRef = useRef<HTMLVideoElement>(null);
  const [currentTime, setCurrentTime] = useState(0);

  const references = useApiQuery(
    (signal) => listPracticeReferences(signal), []
  );

  function mudraImage(label: string) {
    return references.data?.find(
      r => r.name.toLowerCase() === label.toLowerCase()
    )?.image_url ?? null;
  }

  const activeFrame = result?.frames
    .filter(f => f.timestamp <= currentTime)
    .at(-1);

  function jumpTo(time: number) {
    if (videoRef.current) {
      videoRef.current.currentTime = time;
      setCurrentTime(time);
    }
  }

  useEffect(() => {
    if (!file) return;

    const url = URL.createObjectURL(file);
    setPreview(url);

    return () => URL.revokeObjectURL(url);
  }, [file]);

  function downloadReport() {
    if (!result) return;

    const rows = [
      ["Frame", "Timestamp (s)", "Hands Detected",
       "Mudra Candidate", "Raw Score (%)", "Type", "Status"]
    ];

    for (const frame of result.frames) {
      if (frame.predictions.length === 0) {
        rows.push([
          String(frame.frame),
          String(frame.timestamp),
          String(frame.hands_detected),
          "", "", "", frame.status
        ]);
      }

      for (const prediction of frame.predictions) {
        rows.push([
          String(frame.frame),
          String(frame.timestamp),
          String(frame.hands_detected),
          prediction.label,
          (prediction.confidence * 100).toFixed(2),
          prediction.type,
          frame.status
        ]);
      }
    }

    const csv = rows.map(row =>
      row.map(value =>
        '"' + value.replace(/"/g, '""') + '"'
      ).join(",")
    ).join("\\n");

    const blob = new Blob([csv], {
      type: "text/csv;charset=utf-8;"
    });

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = "NrityaGuru_Video_Analysis.csv";
    link.click();

    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function analyze() {
    if (!file || loading) return;

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const form = new FormData();
      form.append("video", file);

      const response = await fetch(
        `${config.apiBaseUrl.replace(/\/$/, "")}/api/video-analysis`,
        {
          method: "POST",
          body: form,
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : data.detail?.message || "Video analysis failed"
        );
      }

      setResult(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Analysis failed"
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl space-y-6 py-6">

      <Link href="/practice"
        className="text-sm font-semibold text-maroon">
        ← Back to Practice
      </Link>

      <h1 className="font-display text-4xl font-semibold text-maroon-dark">
        Video Mudra Analysis
      </h1>

      <p className="text-ink-muted">
        Upload a Bharatanatyam video to identify mudras
        using computer vision and machine learning.
      </p>

      <section className="rounded-2xl border border-line bg-paper p-6">

        <label className="block rounded-xl border-2 border-dashed border-gold p-8 text-center">
          <p className="text-xl font-semibold text-maroon">
            Upload your dance video
          </p>

          <p className="my-3 text-sm text-ink-muted">
            Supported formats: MP4, MOV and WebM
          </p>

          <input
            type="file"
            accept="video/mp4,video/quicktime,video/webm"
            disabled={loading}
            onChange={(e) => {
              setFile(e.target.files?.[0] || null);
              setCurrentTime(0);
              setPreview("");
              setResult(null);
              setError("");
            }}
          />
        </label>

        {preview && (
          <video
            ref={videoRef}
            onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
            src={preview}
            controls
            className="mx-auto mt-6 max-h-96 w-full rounded-xl bg-black"
          />
        )}

        {result && (
          <div className="mt-5 space-y-4">

            <div className="rounded-xl bg-maroon p-5 text-white">
              <p className="text-sm opacity-80">
                Current Mudra Candidates
              </p>

              <p className="mt-1 text-sm">
                Time: {currentTime.toFixed(2)}s
              </p>

              {activeFrame?.predictions.length ? (
                activeFrame.predictions.map((prediction, i) => (
                  <div key={i} className="mt-3 flex items-center gap-4">
                    <MudraImage
                      src={mudraImage(prediction.label)}
                      name={prediction.label}
                      className="h-28 w-28 shrink-0 rounded-xl bg-white object-contain"
                    />
                    <div>
                    <p className="text-2xl font-bold">
                      {prediction.label}
                    </p>
                    <p className="text-sm">
                      Raw score: {(prediction.confidence * 100).toFixed(1)}%
                      {" · "}{prediction.type}
                    </p>
                    </div>
                  </div>
                ))
              ) : (
                <p className="mt-2 text-xl">
                  {activeFrame?.status === "no_hand"
                    ? "No hand detected"
                    : "No confident prediction"}
                </p>
              )}
            </div>

            <div className="rounded-xl border border-line bg-paper p-4">
              <h3 className="mb-3 font-semibold text-maroon">
                Mudra Timeline
              </h3>

              <div className="flex h-10 overflow-hidden rounded-lg">
                {result.frames.map((frame, i) => {
                  const next = result.frames[i + 1];
                  const duration = Math.max(
                    0,
                    (next?.timestamp ?? result.duration) - frame.timestamp
                  );
                  const label = frame.predictions[0]?.label;
                  const colors = [
                    "#852C40", "#B58B46", "#548577",
                    "#8274AA", "#457B9D", "#C87941"
                  ];
                  const color = label
                    ? colors[result.mudras_detected.indexOf(label) % colors.length]
                    : "#BDBDBD";

                  return (
                    <button
                      key={frame.frame}
                      title={`${frame.timestamp}s: ${frame.predictions.map(p => p.label).join(", ") || frame.status}`}
                      aria-label={`Jump to ${frame.timestamp} seconds`}
                      onClick={() => jumpTo(frame.timestamp)}
                      style={{
                        flexGrow: duration,
                        flexBasis: 0,
                        backgroundColor: color
                      }}
                      className={activeFrame?.frame === frame.frame
                        ? "border-2 border-black"
                        : "hover:opacity-70"}
                    />
                  );
                })}
              </div>

              <div className="mt-2 flex justify-between text-xs text-ink-muted">
                <span>0s</span>
                <span>{currentTime.toFixed(2)}s</span>
                <span>{result.duration}s</span>
              </div>

              <p className="mt-3 text-xs text-ink-muted">
                Click any segment to jump to that moment.
                Colours represent the first candidate;
                grey represents no confident prediction.
              </p>
            </div>

          </div>
        )}

        <button
          onClick={analyze}
          disabled={!file || loading}
          className="mt-5 rounded-xl bg-maroon px-6 py-3 font-semibold text-white disabled:opacity-50"
        >
          {loading ? "Analyzing video..." : "Analyze Video"}
        </button>

        {loading && (
          <p className="mt-3 text-maroon">
            Extracting frames and detecting mudras.
            Please wait...
          </p>
        )}

        {error && (
          <p role="alert" className="mt-4 text-red-600">
            {error}
          </p>
        )}

      </section>

      {result && (
        <section className="space-y-6">

          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-display text-3xl text-maroon-dark">
              Recognition Results
            </h2>

            <button
              onClick={downloadReport}
              className="rounded-xl bg-maroon px-5 py-3 font-semibold text-white"
            >
              Download CSV Report
            </button>
          </div>

          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            {[
              ["Duration", `${result.duration}s`],
              ["Total Frames", result.frames_total],
              ["Analyzed Frames", result.frames_analyzed],
              ["Mudra Candidates", result.mudras_detected.length],
            ].map(([label, value]) => (
              <div key={label}
                className="rounded-xl border border-line bg-paper p-5">
                <p className="text-sm text-ink-muted">{label}</p>
                <p className="mt-2 text-3xl font-bold text-maroon">
                  {value}
                </p>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-line bg-paper p-5">
            <h3 className="mb-4 text-xl font-semibold text-maroon">
              Detected Mudra Candidates
            </h3>

            <div className="flex flex-wrap gap-3">
              {result.mudras_detected.map((mudra) => (
                <span key={mudra}
                  className="rounded-full bg-gold-soft px-4 py-2 text-maroon">
                  {mudra}
                </span>
              ))}

              {!result.mudras_detected.length && (
                <p>No confident mudra candidates detected.</p>
              )}
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-line bg-paper p-5">

            <h3 className="mb-4 text-xl font-semibold text-maroon">
              Frame-wise Recognition
            </h3>

            <table className="w-full text-left text-sm">
              <thead className="bg-maroon text-white">
                <tr>
                  {["Frame", "Time", "Hands", "Mudra", "Confidence"].map(
                    (heading) => (
                      <th key={heading} className="p-3">{heading}</th>
                    )
                  )}
                </tr>
              </thead>

              <tbody>
                {result.frames.map((frame) => (
                  <tr key={frame.frame} className="border-b border-line">
                    <td className="p-3">{frame.frame}</td>
                    <td className="p-3">
      <button
        onClick={() => jumpTo(frame.timestamp)}
        className="font-semibold text-maroon underline"
      >
        {frame.timestamp.toFixed(2)}s
      </button>
    </td>
                    <td className="p-3">{frame.hands_detected}</td>

                    <td className="p-3">
                      {frame.predictions.length
                        ? frame.predictions.map((p, i) => (
                            <div key={i}>
                              {p.label}
                              <small className="block text-ink-muted">
                                {p.type}
                              </small>
                            </div>
                          ))
                        : frame.status === "no_hand"
                          ? "No hand detected"
                          : "Uncertain"}
                    </td>

                    <td className="p-3">
                      {frame.predictions.map((p, i) => (
                        <div key={i}>
                          {(p.confidence * 100).toFixed(1)}%
                        </div>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="rounded-xl bg-gold-soft p-4 text-sm text-maroon">
            {result.warnings.map((warning, i) => (
              <p key={i}>{warning}</p>
            ))}
          </div>

        </section>
      )}

    </main>
  );
}

