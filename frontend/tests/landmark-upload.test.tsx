import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LandmarkUpload } from "@/components/practice/LandmarkUpload";
import { evaluateLandmarks, extractVideoLandmarks, listLandmarkReferences } from "@/services/landmark-service";
import { listMudras } from "@/services/knowledge-service";
import { isVideoLandmarksResponse } from "@/lib/validators";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/services/landmark-service", () => ({ extractVideoLandmarks: vi.fn(), evaluateLandmarks: vi.fn(), listLandmarkReferences: vi.fn() }));
vi.mock("@/services/knowledge-service", () => ({ listMudras: vi.fn() }));

const landmarkResponse = {
  success: true as const,
  fps: 30,
  duration_seconds: 1,
  width: 640,
  height: 480,
  decoded_frames: 30,
  sampled_frames: 5,
  frames_with_hands: 1,
  hand_detection_rate: 0.2,
  frames: [{
    frame_index: 6,
    timestamp_ms: 200,
    hands: [{
      side: "Right" as const,
      confidence: 0.9,
      landmarks: Array.from({ length: 21 }, (_, index) => ({ index, x: 0.25, y: 0.5, z: -0.01 })),
    }],
  }],
};

describe("LandmarkUpload", () => {
  beforeEach(() => vi.clearAllMocks());

  it("offers video upload and then extracts and displays normalized hand points", async () => {
    vi.mocked(extractVideoLandmarks).mockResolvedValue(landmarkResponse);
    vi.mocked(listLandmarkReferences).mockResolvedValue([]);
    vi.mocked(listMudras).mockResolvedValue([]);
    expect(isVideoLandmarksResponse(landmarkResponse)).toBe(true);
    render(<LandmarkUpload />);

    expect(screen.getByRole("button", { name: "Upload a video" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Choose a video to extract hand landmarks"), {
      target: { files: [new File(["video"], "dance.mp4", { type: "video/mp4" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Extract Hand Landmarks" }));

    expect(await screen.findByText("2. Inspect extracted landmarks")).toBeInTheDocument();
    expect(await screen.findByText(/1 of 5 sampled frames with hands · 4 without hands/)).toBeInTheDocument();
    const row = screen.getByRole("row", { name: /20 0\.2500 0\.5000 -0\.0100/ });
    expect(within(row).getByText("20")).toBeInTheDocument();
    await waitFor(() => expect(extractVideoLandmarks).toHaveBeenCalledOnce());
    expect(screen.getByRole("button", { name: "Evaluate using MLP" })).toBeInTheDocument();
    expect(evaluateLandmarks).not.toHaveBeenCalled();
  });

  it("does not evaluate on extraction and requests only the selected MLP method", async () => {
    vi.mocked(extractVideoLandmarks).mockResolvedValue(landmarkResponse);
    vi.mocked(listLandmarkReferences).mockResolvedValue([]);
    vi.mocked(listMudras).mockResolvedValue([{ id: 12, canonical_id: "mudra_patka", name: "Pataka", hasta_type: "asamyuta", meaning: null, image_url: null }]);
    vi.mocked(evaluateLandmarks).mockResolvedValue({ success: true, method: "mlp", session_id: null, reference_id: null, evaluation: {
      mlp: { status: "model_unavailable", model_version: null, predictions: [], expected_mudra: null, predicted_mudra: null, predicted_mudra_id: null, top_predictions: [], prediction_score: null, prediction_vote_share: null, expected_supported: null, matches_expected: null, valid_frames: 1, confident_frames: 0, uncertain_frames: 0, unavailable_frames: 0, message: "Model is not installed." },
      dtw: { status: "not_requested", distance: null, normalized_distance: null, threshold: null, within_threshold: null, reference_sequence_id: null, compared_mudra: null, reference_frames: null, learner_frames: null, alignment_path_length: null, message: "DTW was not requested." },
    } });
    render(<LandmarkUpload />);
    fireEvent.change(screen.getByLabelText("Choose a video to extract hand landmarks"), {
      target: { files: [new File(["video"], "dance.mp4", { type: "video/mp4" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Extract Hand Landmarks" }));
    await screen.findByRole("button", { name: "Evaluate using MLP" });
    expect(evaluateLandmarks).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Evaluate using MLP" }));
    await screen.findByText("Model is not installed.");
    expect(evaluateLandmarks).toHaveBeenCalledWith(expect.objectContaining({ method: "mlp", expected_mudra_id: null, reference_sequence_id: null }), expect.any(AbortSignal));
  });

  it("opens saved results after MLP creates a progress session", async () => {
    vi.mocked(extractVideoLandmarks).mockResolvedValue(landmarkResponse);
    vi.mocked(listLandmarkReferences).mockResolvedValue([]);
    vi.mocked(listMudras).mockResolvedValue([]);
    vi.mocked(evaluateLandmarks).mockResolvedValue({
      success: true, method: "mlp", session_id: 4321, reference_id: 123,
      evaluation: {
        mlp: { status: "available", model_version: "test", predictions: [], expected_mudra: null,
          predicted_mudra: "Pataka", predicted_mudra_id: "mudra_pataka", top_predictions: [],
          prediction_score: 0.9, prediction_vote_share: 1, expected_supported: null, matches_expected: null,
          valid_frames: 1, confident_frames: 1, uncertain_frames: 0, unavailable_frames: 0, message: "ok" },
        dtw: { status: "not_requested", distance: null, normalized_distance: null, threshold: null,
          within_threshold: null, reference_sequence_id: null, compared_mudra: null, reference_frames: null,
          learner_frames: null, alignment_path_length: null, message: "not requested" },
      },
    });
    render(<LandmarkUpload />);
    fireEvent.change(screen.getByLabelText("Choose a video to extract hand landmarks"), {
      target: { files: [new File(["video"], "dance.mp4", { type: "video/mp4" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Extract Hand Landmarks" }));
    fireEvent.click(await screen.findByRole("button", { name: "Evaluate using MLP" }));

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/results/4321"));
  });
});
