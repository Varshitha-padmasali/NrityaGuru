import asyncio
import importlib.util

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers, UploadFile

from app.core.config import Settings, get_settings
from app.main import create_app
from app.api import landmarks
from vision.detectors.base import MockHandBackend
from vision.hand_detector import HandDetector
from vision.video_reader import create_synthetic_video


def test_uploaded_video_returns_ordered_21_point_hands(tmp_path, monkeypatch):
    if importlib.util.find_spec("multipart") is None:
        pytest.skip("python-multipart is required to exercise the HTTP multipart route")
    video_path = create_synthetic_video(tmp_path / "sample.mp4", num_frames=10, width=160, height=120, fps=10)
    model_path = tmp_path / "hand_landmarker.task"
    model_path.write_bytes(b"test model placeholder")
    settings = Settings(
        _env_file=None,
        app_env="testing",
        nrityaguru_hand_task=str(model_path),
        max_video_upload_mb=10,
        max_video_duration_seconds=10,
        max_video_decoded_frames=100,
    )
    monkeypatch.setattr(
        landmarks,
        "_create_hand_detector",
        lambda _: HandDetector(backend=MockHandBackend()),
    )
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client, video_path.open("rb") as source:
        response = client.post(
            "/api/vision/landmarks",
            files={"video": ("sample.mp4", source, "video/mp4")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["sampled_frames"] == 5
    assert body["frames_with_hands"] == 5
    assert body["hand_detection_rate"] == 1
    assert body["frames"][0]["frame_index"] == 0
    assert [hand["side"] for hand in body["frames"][0]["hands"]] == ["Left", "Right"]
    assert len(body["frames"][0]["hands"][0]["landmarks"]) == 21
    assert body["frames"][0]["hands"][0]["landmarks"][0] == {
        "index": 0,
        "x": 0.2,
        "y": 0.5,
        "z": -0.05,
    }
    assert "evaluation" not in body


@pytest.mark.parametrize("detect_hands,expected_count", [(True, 5), (False, 0)])
def test_extraction_contract_succeeds_with_and_without_hands(tmp_path, monkeypatch, detect_hands, expected_count):
    video_path = create_synthetic_video(tmp_path / "sample.mp4", num_frames=10, width=160, height=120, fps=10)
    model_path = tmp_path / "hand_landmarker.task"
    model_path.write_bytes(b"test model placeholder")
    settings = Settings(
        _env_file=None,
        app_env="testing",
        nrityaguru_hand_task=str(model_path),
        max_video_upload_mb=10,
        max_video_duration_seconds=10,
        max_video_decoded_frames=100,
    )
    monkeypatch.setattr(
        landmarks,
        "_create_hand_detector",
        lambda _: HandDetector(backend=MockHandBackend(detect_left=detect_hands, detect_right=detect_hands)),
    )
    with video_path.open("rb") as source:
        upload = UploadFile(filename="sample.mp4", file=source, headers=Headers({"content-type": "video/mp4"}))
        response = asyncio.run(landmarks.extract_video_landmarks(upload, settings))

    assert response.success is True
    assert response.frames_with_hands == expected_count
    assert len(response.frames) == response.sampled_frames == 5
    if detect_hands:
        assert len(response.frames[0].hands[0].landmarks) == 21
    else:
        assert all(frame.hands == [] for frame in response.frames)
