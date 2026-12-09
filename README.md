# NrityaGuru

AI-assisted Bharatanatyam learning and practice platform (college mini-project).

| Folder | Owner | Status |
|---|---|---|
| `backend/` | Knowledge base, tutor, practice sessions, upload/decode, feedback | 52 source-cited catalogue entries; no verified model or movement references |
| `frontend/` | Next.js frontend | Mudra catalogue, details, retrieval and tutor use the backend schemas |
| `evaluation_module/` | Landmark extraction, MLP and DTW | Reproducible data/training/reference preparation; model and task assets are not included |
| `vision/` | Video, hand/pose landmarks and Member 4 adapter | Existing vision pipeline and tests |
| `evaluation_stub/` | Evaluation examples | Clearly labelled mock documentation/data only |
| `docker-compose.yml` | - | local PostgreSQL, FastAPI and Next.js services |

Start with `backend/README.md`.
See `backend/docs/mudra_catalogue.md` for catalogue provenance, dataset validation, and
the distinction between 52 knowledge records, 50 dataset folders/48 mapped IDs, and the absent
loaded model.
See `backend/docs/project_audit.md` for verified status and remaining external dependencies.
For MacBook Air M1 startup, dataset preparation, evaluator setup, and reviewer-managed reference
intake, follow [the M1 runbook](backend/docs/mac_m1_runbook.md).

With Docker Desktop running, start the local stack using `docker compose up --build`. The backend
can create practice sessions and safely decode bounded uploads; real landmark inference remains
disabled until a compatible MediaPipe task, trained model bundle, reviewed sequence references,
and a successful isolated runtime smoke test are available. Development progress is shared and
production session endpoints remain disabled until authentication/ownership is implemented.

## Quick start on Windows (no Docker)
1. `cd backend; py -3.12 -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt pandas==2.2.3`
2. `cd frontend; npm ci`
3. Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env.local`.
   Use `DATABASE_URL=sqlite:///./local.db`, `NEXT_PUBLIC_API_BASE_URL=http://localhost:8010`, and add `GEMINI_API_KEY` if you have one.
4. Run `powershell -ExecutionPolicy Bypass -File .\start.ps1` (website `http://localhost:3001`, API docs `http://127.0.0.1:8010/docs`).

### Mudra recognition (practice) needs trained models
The trained models are committed in `artifacts/` (they only load with numpy 1.26.4 and scikit-learn 1.5.2 from `requirements.txt`).
The extracted landmarks (`artifacts/hand_landmarks.csv`, derived from the CC BY-SA 4.0 dataset) are also committed, so you can skip step 1 and retrain directly.
To rebuild everything from the Kaggle dataset:
```
python -m evaluation_module.data_prep.extract_hand_landmarks --dataset <dataset dir> --model artifacts/hand_landmarker.task --out artifacts/hand_landmarks.csv
python -m evaluation_module.mudra_mlp.train --csv artifacts/hand_landmarks.csv --out artifacts --include-variants
python -m evaluation_module.mudra_mlp.two_hand --csv artifacts/hand_landmarks.csv --out artifacts
```
`hand_landmarker.task` is Google's MediaPipe hand model. Then set `NRITYAGURU_HAND_TASK=../artifacts/hand_landmarker.task`,
`NRITYAGURU_MLP_BUNDLE=../artifacts/mudra_mlp.joblib`, run `python -m scripts.smoke_evaluator --sample-image <photo>`,
and only then set `EVALUATION_RUNTIME_VERIFIED=true`.

Reference photos in `backend/data/assets/reference/` are resized dataset frames (CC BY-SA 4.0, see `ATTRIBUTION.md`).
Mudra meanings and usages come from Wikipedia's "List of mudras (dance)" and are **not teacher-verified**.
Four mudras (Samdamsha, Dola, Utsanga, Avahitta) have no photos or recognition yet.
