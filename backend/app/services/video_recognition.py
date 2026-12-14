
from pathlib import Path
import cv2
import numpy as np

from app.services.practice_evaluator import (
    _make_landmarker,
    _load_bundle_cached,
    _trusted_evaluation_modules,
    two_hand_bundle,
    PracticeEvaluationUnavailable,
    loaded_model_info,
)


def recognize_video(path, settings, fps):
    classes, version = loaded_model_info(settings)

    if not classes:
        raise PracticeEvaluationUnavailable("evaluator_unavailable")

    model_path = Path(settings.nrityaguru_mlp_bundle).resolve()

    bundle = _load_bundle_cached(
        str(model_path), model_path.stat().st_mtime_ns
    )

    _, _, _, predict_hand, _ = _trusted_evaluation_modules()

    double = two_hand_bundle(settings)

    from evaluation_module.mudra_mlp.two_hand import predict as predict_two

    mp, _, landmarker = _make_landmarker(
        str(Path(settings.nrityaguru_hand_task).resolve())
    )

    cap = cv2.VideoCapture(str(path))
    interval = max(1, round(fps / 5))

    frames = []
    index = 0

    try:
        if not cap.isOpened():
            raise PracticeEvaluationUnavailable("video_decode_failed")

        while True:
            ok, frame = cap.read()

            if not ok:
                break

            current = index
            index += 1

            if current % interval:
                continue

            rgb = np.ascontiguousarray(
                cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            )

            result = landmarker.detect_for_video(
                mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb
                ),
                int(current * 1000 / fps)
            )

            hands = [
                np.array([
                    [
                        lm.x * frame.shape[1],
                        lm.y * frame.shape[0],
                        lm.z * frame.shape[1]
                    ]
                    for lm in landmarks
                ])
                for landmarks in result.hand_landmarks
            ]

            predictions = []

            if len(hands) == 2 and double is not None:
                try:
                    label, score = predict_two(double, hands)

                    if label:
                        predictions.append({
                            "label": label,
                            "confidence": float(score),
                            "type": "two-hand candidate"
                        })
                except ValueError:
                    pass

            for hand in hands:
                prediction = predict_hand(bundle, hand)

                if prediction.get("status") == "success":
                    predictions.append({
                        "label": prediction["predicted_label"],
                        "confidence": prediction["confidence"],
                        "type": "single-hand candidate"
                    })

            frames.append({
                "frame": current,
                "timestamp": round(current / fps, 2),
                "hands_detected": len(hands),
                "predictions": predictions,
                "status": (
                    "recognized" if predictions else
                    "uncertain" if hands else "no_hand"
                )
            })

    finally:
        cap.release()
        landmarker.close()

    return {
        "duration": round(index / fps, 2),
        "source_fps": fps,
        "frames_total": index,
        "frames_analyzed": len(frames),
        "mudras_detected": sorted({
            p["label"]
            for f in frames
            for p in f["predictions"]
        }),
        "frames": frames,
        "model_version": version,
        "two_hand_model_version": (
            double["metadata"]["model_version"]
            if double is not None else None
        ),
        "warnings": [
            "Confidence values are raw model scores.",
            "Accuracy on continuous dance videos is unverified.",
            "Single-hand and two-hand candidates may overlap."
        ]
    }

