# NrityaGuru Project File Guide

This guide describes the files in the NrityaGuru project root in plain language. Generated folders such as `node_modules`, `.next`, Python caches and virtual environments are left out because they are recreated automatically. Image files are grouped by their shared purpose; every image name is listed.

## Project root

- `README.md` — first overview and instructions for running the whole project.
- `docker-compose.yml` — starts the web app, API and PostgreSQL database together in Docker.
- `PROJECT_FILE_GUIDE.md` — this guide.
- `.gitignore` — tells Git which local/generated files should not be committed.
- `.dockerignore` — keeps unnecessary files out of Docker build contexts.

## Backend (`backend/`)

### Running and configuration

- `Dockerfile` — instructions for building the backend container.
- `README.md` — backend setup, environment and run instructions.
- `requirements.txt` — Python packages the API and services need.
- `.env.example` — example backend environment settings; copy it to `.env` and provide local secrets/configuration there.
- `.dockerignore` — excludes files that are not needed inside the backend Docker image.
- `alembic.ini` — settings for database schema migrations.
- `pytest.ini` — settings used by the backend test runner.
- `nrityaguru.db` — a local SQLite database file. The normal Docker setup uses PostgreSQL instead.
- `app/__init__.py`, `app/api/__init__.py`, `app/core/__init__.py`, `app/db/__init__.py`, `app/integrations/__init__.py`, `app/repositories/__init__.py`, `app/schemas/__init__.py`, `app/services/__init__.py` — mark these folders as Python packages so Python can import their code.
- `app/main.py` — creates the FastAPI web server, serves reference images, sets browser access rules, and connects the API routes.

### Backend API routes (`backend/app/api/`)

- `deps.py` — shared request helpers, such as access checks and reusable services.
- `feedback.py` — routes that receive practice feedback and return coaching feedback.
- `health.py` — health checks that tell the frontend whether the API is running.
- `knowledge.py` — routes for the mudra catalogue, meanings, concept lookup and reviewer image uploads.
- `landmarks.py` — accepts a video and returns detected hand landmark data.
- `practice.py` — creates practice sessions, accepts practice videos and returns evaluation results.
- `sequences.py` — turns sentences into ordered mudra sequences.
- `tutor.py` — routes for asking the AI tutor to explain mudras or concepts.

### Shared backend rules (`backend/app/core/`)

- `config.py` — reads settings and secret keys from environment variables and `.env`.
- `enums.py` — shared fixed choices, such as record status labels.
- `errors.py` — turns internal errors into consistent API responses.
- `logging.py` — configures application logs while avoiding sensitive information.
- `rate_limit.py` — limits how often selected requests can be made.
- `reviewer_auth.py` — checks the private reviewer token used for trusted uploads.

### Database (`backend/app/db/`)

- `database.py` — creates database connections and request sessions.
- `init_db.py` — initializes database tables for local use.
- `models.py` — defines database tables for mudras, sources, mappings, practice sessions and related records.
- `seed.py` — validates the JSON knowledge files and loads them into the database. It also keeps valid reviewer-uploaded image paths during later seed runs.

### Database access (`backend/app/repositories/`)

- `errors.py` — database and repository error types.
- `feedback_repository.py` — saves and reads learner feedback.
- `knowledge_repository.py` — reads and writes mudras, sources and word-to-mudra mappings.
- `session_repository.py` — saves and reads practice sessions and results.

### Request and response shapes (`backend/app/schemas/`)

- `concepts.py` — data shapes for extracted words and concepts.
- `evaluation.py` — data shapes for model and video evaluation results.
- `feedback.py` — data shapes for learner feedback and generated coaching.
- `frontend.py` — API response shapes designed for the current frontend.
- `knowledge.py` — data shapes for mudras, mappings and knowledge lookup.
- `landmarks.py` — data shapes for hands and their landmark points.
- `multilingual_sequence.py` — data shapes for translated sentences and mudra sequences.
- `practice.py` — data shapes for practice sessions and reference clips.
- `rag.py` — data shapes for retrieval-augmented generation (finding source material before generating an answer).
- `references.py` — data shapes for reference videos and movement records.
- `tutor.py` — data shapes for AI tutor requests and answers.
- `schemas/__init__.py` — package marker for these schema files.

### Backend services (`backend/app/services/`)

- `concept_extraction.py` — finds meaningful words in a sentence and filters grammatical filler words.
- `concept_resolution.py` — connects extracted words to matching knowledge-base entries.
- `evaluation_assessment.py` — turns raw model scores into an understandable assessment.
- `evaluation_errors.py` — describes common evaluation failures in user-friendly terms.
- `evaluation_evidence.py` — gathers evidence and results used by evaluation.
- `feedback_evidence.py` — gathers facts that coaching feedback is allowed to use.
- `feedback_fallback.py` — creates a safe basic feedback response when the AI is unavailable.
- `feedback_prompt.py` — builds the instructions sent to the feedback model.
- `feedback_service.py` — coordinates AI-assisted practice feedback.
- `feedback_validation.py` — checks that generated feedback is complete and safe to show.
- `feedback_workflow.py` — connects feedback gathering, AI generation, validation and storage.
- `frontend_contract.py` — converts internal database records into the IDs and labels expected by the frontend.
- `gemini_client.py` — communicates with Google Gemini from the backend.
- `groq_client.py` — communicates with Groq for AI suggestions, including suggestions for words without a database match.
- `knowledge_matching.py` — compares a learner's words with stored concepts and mudras.
- `knowledge_retrieval.py` — retrieves mudras and source information from the database.
- `local_translation.py` — runs local translation models when they are installed.
- `multilingual_sequence.py` — handles sentence translation and multilingual mudra sequence generation.
- `practice_evaluator.py` — coordinates evaluation of a learner's practice video.
- `rag_evaluation.py` — checks the quality of the retrieval-augmented generation system.
- `rag_pipeline.py` — finds relevant source information and prepares grounded answers.
- `reference_lookup.py` — finds available reference movements and videos.
- `sequence_generation.py` — builds the ordered mudra sequence returned for a sentence.
- `text_processing.py` — shared text cleanup and language-processing helpers.
- `tutor_fallback.py` — makes a basic tutor answer when the AI service is unavailable.
- `tutor_prompt.py` — prepares tutor instructions and context for the AI model.
- `tutor_service.py` — coordinates tutor requests and AI responses.
- `tutor_validation.py` — checks tutor responses before returning them.

### Backend knowledge and images (`backend/data/`)

- `data/seed/mudras.json` — the catalogue of mudra names, descriptions, categories and image paths.
- `data/seed/mappings.json` — the concepts and words connected to mudras.
- `data/seed/sources.json` — information about the sources for catalogue and mapping data.
- `data/seed/movements.json` — reference movement records used for practice evaluation.
- `data/seed/dataset_mapping.json` — connects machine-learning dataset folder names to catalogue mudras.
- `data/eval/rag_queries.json` — sample questions used to measure knowledge retrieval.
- `data/seed/imports/Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.csv` — CSV copy used to import adjective and pronoun mappings.
- `data/seed/imports/Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.xlsx` — original adjective/pronoun workbook.
- `data/seed/imports/Bharatanatyam_Verbs_Word_Mudra_Database_1000.csv` — verb-to-mudra import data.
- `data/seed/imports/Bharatanatyam_Word_Mudra_Database_1000.csv` — general word-to-mudra import data.
- `data/seed/imports/bharatanatyam_5000_additional_words.xlsx` — additional word-to-mudra workbook imported into the seed data.
- `data/seed/imports/cc.csv` — another supplied word-to-mudra data source.
- `data/assets/mudras/attributions.json` — notes about the source and attribution for the bundled mudra pictures.
- `data/assets/.gitkeep` — makes sure Git keeps this otherwise-empty asset folder.
- `data/assets/mudras/uploads/.gitkeep` — keeps the otherwise empty upload-storage folder in version control. Uploaded images are placed here at runtime.
- `data/assets/mudras/<name>.png` — one reference image for each named mudra. Files are: `alapadma.png`, `anjali.png`, `arala.png`, `ardhachandra.png`, `ardhapataka.png`, `avahitta.png`, `bherunda.png`, `bhramara.png`, `chakra.png`, `chandrakala.png`, `chatura.png`, `dola.png`, `garuda.png`, `hamsapaksha.png`, `hamsasya.png`, `kangula.png`, `kapittha.png`, `kapota.png`, `karkata.png`, `kartarimukha.png`, `kartarisvastika.png`, `katakamukha.png`, `katakavardhana.png`, `katva.png`, `kilaka.png`, `kurma.png`, `matsya.png`, `mayura.png`, `mrigashirsha.png`, `mukula.png`, `mushti.png`, `nagabandha.png`, `padmakosha.png`, `pasa.png`, `pataka.png`, `puspaputa.png`, `sakata.png`, `samdamsha.png`, `samputa.png`, `sankha.png`, `sarpashirsa.png`, `shikhara.png`, `shukatunda.png`, `simhamukha.png`, `sivalinga.png`, `suchi.png`, `svastika.png`, `tamrachuda.png`, `tripataka.png`, `trishula.png`, `utsanga.png`, and `varaha.png`.

### Database migrations (`backend/migrations/`)

- `env.py` — tells Alembic which database and model definitions to use during migrations.
- `versions/0001_schema_baseline.py` — creates the original knowledge-base database tables.
- `versions/0002_practice_and_reference_sequences.py` — adds practice sessions and reference-sequence tables.

### Backend scripts (`backend/scripts/`)

- `build_word_mudra_csv_seed.py` — reads supplied CSV and Excel files, resolves mudra spellings to catalogue IDs, removes duplicate pairs and updates seed JSON.
- `evaluate_rag.py` — runs the retrieval quality evaluation.
- `export_contract_schema.py` — exports the API schema so frontend/backend contracts can be inspected.
- `smoke_evaluator.py` — quickly checks that the video evaluation setup can run.
- `smoke_gemini.py` — quickly checks Gemini configuration and connectivity.
- `static_checks.py` — checks project conventions and static rules without starting the app.
- `scripts/__init__.py` — package marker for the scripts folder.

### Backend documentation (`backend/docs/`)

- `52_mudra_audit.md` — records which catalogue entries and image references have been reviewed.
- `api_knowledge.md` — explains the knowledge lookup API.
- `api_reference.md` — lists the backend API routes and their purpose.
- `architecture.md` — describes how backend parts fit together.
- `concept_extraction.md` — explains how meaningful concepts are extracted from sentences.
- `evaluation_contract.md` — defines the input and output expected by video evaluation.
- `feedback.md` — explains how practice feedback is produced.
- `frontend_integration.md` — notes how the frontend connects to backend services.
- `gemini_tutor.md` — describes the Gemini-powered tutor.
- `implementation_status.md` — tracks implemented backend features and known gaps.
- `integration_report_2026-10-31.md` — summarizes an earlier integration review.
- `mac_m1_runbook.md` — setup and troubleshooting notes for Apple Silicon Macs.
- `mudra_catalogue.md` — explains catalogue labels, meanings and evidence.
- `multilingual_sequence.md` — explains sentence translation and multilingual sequence creation.
- `practice_landmarks.md` — explains landmark extraction and practice evaluation.
- `project_audit.md` — records broader project review findings.
- `rag_pipeline.md` — explains retrieval-augmented generation and its source grounding.
- `reference_workflow.md` — explains how trusted reference data is reviewed and added.
- `schema.md` — describes the database tables.
- `security_checklist.md` — security settings and things to review before deployment.
- `viva_preparation.md` — simple project questions and answers for a presentation or viva.

### Backend tests (`backend/tests/`)

These files contain automated checks for the named backend feature. `conftest.py` provides shared test setup; `factories.py` builds sample database records.

- `test_concept_extraction.py` — sentence word extraction.
- `test_concept_resolution.py` — matching extracted concepts to knowledge.
- `test_config.py` — environment and configuration settings.
- `test_evaluation_assessment.py` — interpreting evaluation scores.
- `test_evaluation_evidence.py` — evaluation evidence collection.
- `test_evaluation_schema_pydantic.py` — evaluation input/output validation.
- `test_feedback_api.py` — feedback web routes.
- `test_feedback_evidence.py` — evidence available to coaching.
- `test_feedback_prompt.py` — feedback model instructions.
- `test_feedback_repository.py` — feedback database storage.
- `test_feedback_schema_pydantic.py` — feedback data validation.
- `test_feedback_service.py` — AI feedback behavior.
- `test_feedback_validation.py` — checks generated feedback.
- `test_feedback_workflow.py` — the full feedback process.
- `test_gemini_client.py`, `test_gemini_client_sdk.py` — Gemini client behavior and SDK connection.
- `test_gemini_config.py` — Gemini settings.
- `test_gemini_live.py` — optional real-service Gemini check.
- `test_groq_client.py` — Groq requests and error handling.
- `test_health.py` — server health endpoints.
- `test_integration_flows.py` — features working together.
- `test_knowledge_api.py` — knowledge API responses.
- `test_knowledge_matching.py` — word-to-mudra matching behavior.
- `test_knowledge_repository.py` — knowledge database access.
- `test_knowledge_retrieval.py` — retrieval and source behavior.
- `test_landmark_evaluation.py` — landmark-based practice scoring.
- `test_landmarks_api.py` — video upload and landmark API.
- `test_local_translation.py` — local translation behavior.
- `test_multilingual_sequence.py` — multilingual sequence output.
- `test_persistence_api.py` — saved practice data and API behavior.
- `test_practice_api.py` — practice session API.
- `test_privacy_logging.py` — confirms private data is not written to logs.
- `test_rag_eval_set.py`, `test_rag_evaluation_checks.py` — retrieval evaluation data and checks.
- `test_rag_pipeline.py` — grounded information retrieval.
- `test_rate_limit.py` — request rate limits.
- `test_reference_lookup.py` — finding practice references.
- `test_seed.py` — seed data validation and database loading.
- `test_sequence_api.py` — sentence-to-sequence API.
- `test_sequence_generation.py` — sequence construction rules.
- `test_session_repository.py` — practice session database access.
- `test_settings_part9.py` — configuration behavior for a later implementation section.
- `test_static_checks.py` — project static rules.
- `test_text_processing.py` — text cleanup helpers.
- `test_tutor_api.py` — tutor endpoints.
- `test_tutor_grounding.py` — tutor answer grounding.
- `test_tutor_prompt.py` — tutor model instructions.
- `test_tutor_service.py` — tutor behavior.
- `test_tutor_validation_pydantic.py` — tutor data validation.
- `test_video_upload_limits.py` — upload size and video limits.

## Evaluation module (`evaluation_module/`)

- `Dockerfile` — builds the isolated model/evaluation container.
- `MEMBER4_README.md` — setup notes for the evaluation module contributor/team section.
- `requirements.txt` — Python libraries used by evaluation and model code.
- `.gitignore` — hides local datasets, model artifacts or generated files that should not be committed.
- `__init__.py` — marks the folder as a Python package.
- `data_prep/__init__.py`, `demo/__init__.py`, `evaluation/__init__.py`, `mudra_eval/__init__.py`, `mudra_mlp/__init__.py`, `sequence/__init__.py` — package markers for those Python subfolders.
- `data_prep/extract_hand_landmarks.py` — extracts hand keypoints from images or video frames.
- `data_prep/prepare_reference_sequence.py` — prepares reference clips/sequences in the format used for comparison.
- `data_prep/validate_dataset.py` — checks that the training/evaluation dataset is arranged correctly.
- `demo/run_demo.py` — runs a sample end-to-end model demonstration.
- `evaluation/results/classification_report.csv` — per-class precision, recall and F1 results from a model evaluation.
- `evaluation/results/confusion_matrix.png` — picture showing which mudras the model confuses.
- `evaluation/results/metrics.json` — machine-readable summary of model evaluation results.
- `evaluation/results/per_class_metrics.csv` — model scores and sample counts for each evaluated class.
- `models/mudra_mlp_confusion_matrix.csv` — numeric confusion-matrix values for the MLP model.
- `models/mudra_mlp_metrics.json` — saved summary metrics for the MLP model.
- `mudra_eval/build_result.py` — formats evaluator output for the application.
- `mudra_mlp/catalogue.py` — defines the MLP class names and their mudra IDs.
- `mudra_mlp/evaluate.py` — evaluates the trained MLP on a separate test set and writes reports.
- `mudra_mlp/features.py` — converts hand landmarks into the feature vector the MLP expects.
- `mudra_mlp/predict.py` — loads the trained MLP and predicts a mudra from landmark features.
- `mudra_mlp/train.py` — trains the MLP on labeled landmark examples.
- `sequence/dtw.py` — compares movement over time using Dynamic Time Warping.
- `sequence/reference.py` — loads and handles reference movement sequences.
- `tests/test_build_result.py`, `tests/test_dtw.py`, `tests/test_extract_hand_landmarks.py`, `tests/test_mudra_mlp.py`, `tests/test_prepare_reference_sequence.py`, `tests/test_reference_sequence.py`, `tests/test_validate_dataset.py` — automated checks for result formatting, time-sequence comparison, landmark extraction, MLP behavior, reference preparation and dataset validation.

## Frontend (`frontend/`)

### Setup and pages

- `.env.example` — example browser-safe frontend settings. It contains placeholders, not server secrets.
- `.gitignore` — excludes local dependencies, build outputs and other generated frontend files from Git.
- `AGENTS.md` — local instructions for coding work in the frontend folder.
- `README.md` — frontend setup, routes and run instructions.
- `package.json` — frontend scripts and package list.
- `package-lock.json` — exact versions installed by npm.
- `next.config.ts` — Next.js framework configuration.
- `tsconfig.json` — TypeScript compiler settings.
- `eslint.config.mjs` — JavaScript/TypeScript code style checks.
- `vitest.config.mts` — settings for frontend component and utility tests.
- `MUDRA-PROMPTS.txt` — prompts/instructions for producing a series of matching mudra illustrations.
- `app/favicon.ico` — browser tab icon.
- `app/globals.css` — global colors, fonts and page styles.
- `app/layout.tsx` — shared site frame, metadata and navigation wrapper.
- `app/page.tsx` — home page.
- `app/learn/page.tsx` — sentence learning page.
- `app/mudras/page.tsx` — mudra library page.
- `app/mudras/[id]/page.tsx` — detail page for one mudra.
- `app/practice/page.tsx` — practice landing page.
- `app/practice/[movementId]/page.tsx` — practice page for a selected movement.
- `app/progress/page.tsx` — learner progress page.
- `app/results/[sessionId]/page.tsx` — results for a completed practice session.
- `app/studio/page.tsx` — image-generation studio page.
- `app/api/studio/route.ts` — server-side route used by the image studio; keeps image service secrets off the browser.
- `app/not-found.tsx` — page shown when a route does not exist.

### Frontend components (`frontend/components/`)

- `brand/DancerIllustration.tsx` — decorative dancer artwork component.
- `brand/Mandala.tsx` — decorative mandala graphic.
- `brand/StockPhoto.tsx` — displays a selected stock photo.
- `camera/CameraStage.tsx` — shows the camera preview and recording stage.
- `home/HastaMarquee.tsx` — scrolling strip of hasta/mudra names or images.
- `home/HeroSlideshow.tsx` — rotating home-page hero visuals.
- `home/LandmarkHand.tsx` — illustration of hand landmark points.
- `home/ShlokaSection.tsx` — home-page verse or shloka section.
- `layout/BackendStatus.tsx` — shows whether the backend is online.
- `layout/NavLinks.tsx` — site navigation links.
- `layout/SiteFooter.tsx` — shared footer.
- `layout/SiteHeader.tsx` — shared top navigation/header.
- `learning/ConceptResults.tsx` — displays concepts and their mudra matches.
- `learning/LearnWorkspace.tsx` — sentence entry and sequence-building workspace.
- `learning/TutorExplanation.tsx` — displays AI tutor explanations.
- `mudras/MudraCard.tsx` — one mudra tile in the library.
- `mudras/MudraDetailView.tsx` — detailed mudra page, including reviewer image upload controls.
- `mudras/MudraImage.tsx` — shows a reference image or an unavailable-image placeholder.
- `mudras/MudraLibrary.tsx` — search and grid of mudra cards.
- `practice/LandmarkUpload.tsx` — uploads a practice video for hand-landmark extraction.
- `practice/PracticeFlow.tsx` — guides a learner through recording, uploading and evaluating practice.
- `practice/PracticeLandmarkUpload.tsx` — practice upload path focused on landmark results.
- `practice/ReferenceList.tsx` — lists available practice reference movements.
- `practice/practiceMachine.ts` — controls legal steps in the practice flow (record, upload, evaluate, results).
- `progress/ProgressView.tsx` — overall progress display.
- `progress/RecentActivity.tsx` — recent practice activity list.
- `progress/StatusBadge.tsx` — small label for session or result status.
- `progress/TrendSparkline.tsx` — small chart of progress over time.
- `results/PredictionTimeline.tsx` — timeline of mudra predictions across a video.
- `results/ResultsView.tsx` — full practice evaluation result screen.
- `studio/ImageStudio.tsx` — controls the illustration/image-generation studio.
- `ui/Button.tsx` — shared styled buttons and button links.
- `ui/Card.tsx` — shared card and badge styles.
- `ui/Icons.tsx` — reusable small SVG icons.
- `ui/Spinner.tsx` — loading spinner.
- `ui/StatusStates.tsx` — shared loading, empty, notice and error displays.

### Frontend request helpers and types

- `hooks/useApiQuery.ts` — loads API data in a component and supports reloading/canceling.
- `hooks/useCamera.ts` — opens, manages and stops the user's camera.
- `hooks/useMediaRecorder.ts` — records camera video in the browser.
- `lib/api-client.ts` — shared HTTP and upload code, response parsing and API error handling.
- `lib/api-endpoints.ts` — central list of backend route URLs.
- `lib/config.ts` — reads frontend settings and turns backend image paths into browser URLs.
- `lib/hero-mudras.ts` — mudra data used for home-page visuals.
- `lib/image-prompts.json` — prompts and settings for generated decorative images.
- `lib/margam.ts` — order and information for a Bharatanatyam margam/program sequence.
- `lib/media.ts` — browser media helpers.
- `lib/mock-api.ts` — fake API responses for clearly labeled frontend-only demo mode.
- `lib/photos.json` — selected home-page photo settings.
- `lib/photos.ts` — reads/chooses decorative photos for the site.
- `lib/server/gemini-images.mjs` — server-side helper for generating and managing decorative images with Gemini.
- `lib/utils.ts` — shared small frontend helper functions.
- `lib/validators.ts` — checks that server responses have the expected shape.
- `services/evaluation-service.ts` — frontend calls for practice result/evaluation data.
- `services/knowledge-service.ts` — frontend calls for mudras, knowledge search, tutor and mudra image upload.
- `services/landmark-service.ts` — frontend calls for video landmark extraction.
- `services/practice-service.ts` — frontend calls for creating and uploading practice sessions.
- `services/progress-service.ts` — frontend calls for learner progress.
- `types/api.ts` — common API error and health types.
- `types/evaluation.ts` — types for evaluation and result data.
- `types/knowledge.ts` — types for mudras, concepts and knowledge results.
- `types/landmarks.ts` — types for detected hand points.
- `types/practice.ts` — types for practice sessions and movement references.
- `types/progress.ts` — types for progress and activity.
- `docs/api-contract.md` — frontend-facing agreement about routes and JSON shapes.

### Frontend scripts and tests

- `scripts/download-photos.mjs` — downloads configured stock photos for the site.
- `scripts/generate-images.mjs` — creates or checks generated decorative images.
- `tests/setup.ts` — common setup for frontend tests.
- `tests/api-client.test.ts` — API request helper behavior.
- `tests/camera-hooks.test.tsx` — camera and recording hooks.
- `tests/components.test.tsx` — shared visible component behavior.
- `tests/gemini-images.test.ts` — image generation helper behavior.
- `tests/landmark-upload.test.tsx` — landmark upload interface behavior.
- `tests/media.test.ts` — media helper functions.
- `tests/practiceMachine.test.ts` — allowed practice-flow state changes.

### Frontend pictures

- `public/images/dancers/m02.jpg`, `m04.jpg`, `m05.jpg`, `m07.jpg`, `m09.jpg`, `m10.jpg`, `m11.jpg`, and `m13.jpg` — dancer photos used in site visuals.
- `public/images/generated/mudra1.jpg` through `mudra8.jpg` — generated illustrations used by the image studio/demo. They are decorative and are not authoritative gesture references.
- `public/images/hands/alapadma.jpg`, `hamsasya.jpg`, `kapittha.jpg`, `mayura.jpg`, `mushti.jpg`, `pataka.jpg`, `shikhara.jpg`, and `tripataka.jpg` — hand examples used in frontend visual sections.
- `public/images/mudras/avahitta.png` and `samputa.png` — local fallback reference images for those two mudras.
- `public/images/photos/blackPortrait.jpg`, `greenCostume.jpg`, `redStage.jpg`, `seq1.jpg` through `seq8.jpg`, `shloka.jpg`, and `smileStage.jpg` — site atmosphere and generated sequence photos.
- `public/images/photos/.gitkeep` — keeps the photos folder present even when no local photos have been downloaded.

## Vision / landmark package (`vision/`)

- `INTEGRATION_MEMBER4.md` — notes about integrating the vision package with the rest of the project.
- `__init__.py`, `detectors/__init__.py`, and `tests/__init__.py` — Python package markers.
- `adapter_member4.py` — adapter that connects this package's outputs to the evaluator interface.
- `detectors/base.py` — shared detector interface.
- `exporter.py` — saves extracted features in the expected output format.
- `feature_extractor.py` — calculates features from detected body/hand points.
- `hand_detector.py` — detects hands and hand landmarks.
- `normalization.py` — scales/centers landmark coordinates to make them more consistent.
- `pose_detector.py` — detects body pose landmarks.
- `probe_video.py` — inspects a video and reports whether it can be read.
- `requirements.txt` — packages needed by the vision code.
- `schemas.py` — shapes for vision inputs and outputs.
- `sequence_builder.py` — joins frame-by-frame detections into an ordered sequence.
- `video_reader.py` — reads frames from a video file.
- `tests/test_adapter_member4.py`, `test_detectors.py`, `test_exporter.py`, `test_feature_extractor.py`, `test_normalization.py`, `test_probe_video.py`, `test_schemas.py`, `test_sequence_builder.py`, and `test_video_reader.py` — automated checks for their correspondingly named vision features.

## Top-level mudra pictures (`mudras/`)

- `attributions.json` — picture source and credit notes for this top-level image collection.
- `<name>.png` — a picture of the mudra named by the filename. The collection includes `alapadma`, `anjali`, `arala`, `ardhachandra`, `ardhapataka`, `bherunda`, `bhramara`, `chakra`, `chandrakala`, `chatura`, `dola`, `garuda`, `hamsapaksha`, `hamsasya`, `kangula`, `kapittha`, `kapota`, `karkata`, `kartarimukha`, `kartarisvastika`, `katakamukha`, `katakavardhana`, `katva`, `kilaka`, `kurma`, `matsya`, `mayura`, `mrigashirsha`, `mukula`, `mushti`, `nagabandha`, `padmakosha`, `pasa`, `pataka`, `puspaputa`, `sakata`, `samdamsha`, `sankha`, `sarpashirsa`, `shikhara`, `shukatunda`, `simhamukha`, `sivalinga`, `suchi`, `svastika`, `tamrachuda`, `tripataka`, `trishula`, `utsanga`, and `varaha`. These are project image assets; the backend catalogue uses its own copies in `backend/data/assets/mudras/`.

## How the main pieces work together

1. The learner uses a page under `frontend/app/`.
2. A frontend component calls a helper under `frontend/services/`.
3. `frontend/lib/api-client.ts` sends the request to the matching route under `backend/app/api/`.
4. The route uses a service under `backend/app/services/` and database access under `backend/app/repositories/`.
5. `backend/app/db/models.py` describes the records; PostgreSQL stores them. Seed JSON under `backend/data/seed/` supplies the core catalogue and mappings.
6. For video practice, the `vision/` and `evaluation_module/` packages extract landmarks and use the trained MLP / sequence comparison logic.

**A note on the MLP:** Python code for training, feature preparation, prediction and evaluation is present under `evaluation_module/mudra_mlp/`. A trained model file is not listed in this project-root inventory; training code alone does not mean a model artifact is installed or ready to make predictions.
