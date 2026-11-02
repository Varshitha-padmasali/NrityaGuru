# Practice landmarks and evaluation

## Pipeline currently in the repository

`POST /api/vision/landmarks` accepts an MP4, WebM, or QuickTime multipart upload. It decodes the video with OpenCV and samples up to five frames per second. `vision/hand_detector.py` wraps MediaPipe Tasks `HandLandmarker`; it is not a YOLO pose model. MediaPipe locates the hand region and estimates 21 hand joints. The vision package also contains a separate pose detector and a 260-value pose-plus-two-hands representation, but the Practice route uses the 21-point hand result.

Landmarks are in MediaPipe image coordinates: x and y are normalized to the image, and z is wrist-relative depth. Each hand includes its handedness and detector confidence. Landmark order is:

| Indices | Anatomical points |
| --- | --- |
| 0 | Wrist |
| 1–4 | Thumb CMC, MCP, IP, tip |
| 5–8 | Index MCP, PIP, DIP, tip |
| 9–12 | Middle MCP, PIP, DIP, tip |
| 13–16 | Ring MCP, PIP, DIP, tip |
| 17–20 | Pinky MCP, PIP, DIP, tip |

The frontend displays an SVG skeleton and coordinate rows for the selected frame. Extraction runs first. After inspection, `POST /api/vision/evaluate` with `method: "mlp"` classifies the returned landmarks. The response includes per-frame results, an aggregated predicted mudra, its canonical database ID, and up to three class alternatives. The MLP uses the repository's shared 78-feature representation (63 wrist/scale-normalized coordinates, five tip-to-wrist distances, and ten pairwise fingertip distances). MLP scores are raw classifier scores, not calibrated probabilities or execution correctness. The existing endpoint also supports DTW methods, but MLP recognition does not require DTW or references.

The Learn sequence now links each mapped mudra to Practice with that mudra selected as the optional expected class. A successful MLP evaluation creates a `PracticeSession` and structured `EvaluationRecord` when a recognized catalogue mudra is available. The original upload and raw frame landmarks are not persisted. The Practice result view requests grounded feedback after evaluation; `GROQ_API_KEY` enables the Groq feedback generator. Without Groq configuration, the existing Gemini provider remains available; provider failures return deterministic evidence-only feedback. The saved session and feedback are included in `/api/progress`.

## Data and model availability

The checked-in crosswalk and image manifest describe 28,431 labeled still images across 50 source folders. The full image tree is present in the local Kaggle cache recorded in `backend/data/seed/dataset_mapping.json`. The single-hand folders contain 15,396 images, map to 27 canonical mudras (Katakamukha's three source variants are grouped; Samdamsha is absent). The two-hand folders contain 13,035 images across 21 classes. These are still images, not video landmark sequences or teacher-approved performance references. Running the landmark extraction pipeline over the images is required before they can train the current landmark MLP.

The local full-corpus extraction produced 28,431 rows (27,405 with detected hands). After filtering two-hand classes, three unreviewed Katakamukha variants, cross-label conflicts and exact duplicates, training used 9,927 single-hand samples across 26 canonical classes. The model is an sklearn MLP with a `[128, 64]` hidden-layer configuration, ReLU activations, and standardized features. It scored 90.9% test accuracy and 0.908 macro F1 on a 5-fold perceptual-hash grouped holdout (chance baseline 3.8%). The corpus has no performer IDs, so this does not establish generalization to new dancers. The trained bundle is stored locally at `artifacts/mudra_mlp.joblib` (ignored by git); runtime evaluation is enabled in the local root `.env` after verifying the bundle against the backend's pinned runtime.

The MediaPipe task model is present at `artifacts/hand_landmarker.task`. Native Apple Silicon inference cannot initialize its Metal/GL service in this environment, so the supported Linux/amd64 container is used. A Linux smoke run detected 1 hand from a real dataset image. The actual multipart route was also exercised with a short WebM/MP4 fixture: a hand video returned 200 with 21 points per hand, a no-hand video returned 200 with zero detections, and a corrupt file returned 422. These are runtime checks, not mocked detector results.

The active backend image must be rebuilt after API contract changes. Before rebuilding, the six-hour-old container returned HTTP 200 with the old nested `evaluation` field and no `success` flag, while the frontend expected the extraction-only schema. That mismatch caused the generic response-validation error; the same stale container also returned 404 for `/api/vision/references`.

There are no teacher-verified reference landmark sequences in the local SQLite database. The database schema supports them after Alembic revision `0002_practice_reference`; a sequence can be prepared with `evaluation_module/data_prep/prepare_reference_sequence.py` but remains a candidate until a qualified teacher reviews it and the reference ingest workflow marks it teacher-verified. No reference sequence or traditional execution definition should be inferred from a catalogue image alone.

## Source notes

- MediaPipe Hand Landmarker documentation defines image/world landmark outputs, handedness behavior, and the 21-keypoint model: <https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker>.
- The dataset repository README lists 28,431 images from 15 volunteers (15,396 single-hand and 13,035 double-hand) and the source class counts: <https://github.com/jisharajr/Bharatanatyam-Mudra-Dataset>. The repository advertises CC BY-SA 4.0; keep attribution and share-alike terms with derived dataset artifacts.
- Raj, Dharan, and Sunil (2023), “Dimensionality Reduction and Visualization of Bharatanatyam Mudras,” reports those same corpus totals and treats the material as images: https://doi.org/10.1142/S0219467823500018.
- None of those sources provides MediaPipe landmarks or teacher-approved time-series references. Landmark extraction from stills makes model features, not extra ground-truth annotations.

## Manual work still needed

1. The trained artifact and extracted CSV are local, ignored files. Retain them to use MLP in this checkout; retrain if the canonical dataset mapping or locked runtime changes.
2. Collect dancer-separated, consented and teacher-reviewed examples to measure generalization to new people. The current random-image-perceptual holdout cannot provide that measurement.
3. The single-hand MLP supports the 26 listed single-hand classes only. Two-hand classification needs an explicitly designed bilateral feature representation and labeled two-hand training data.
4. This classifier identifies a likely mudra. It does not judge whether the dancer executed it correctly; that requires teacher-labeled correctness examples and a separately validated model.

Example commands from the repository root after data and dependencies are available:

```bash
python -m evaluation_module.data_prep.extract_hand_landmarks --dataset "$NRITYAGURU_DATASET_DIR" --model artifacts/hand_landmarker.task --out evaluation_module/data/hand_landmarks.csv
python -m evaluation_module.mudra_mlp.train --csv evaluation_module/data/hand_landmarks.csv --out "$NRITYAGURU_MLP_OUTPUT_DIR"
```
