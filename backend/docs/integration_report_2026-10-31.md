# NrityaGuru integration report — 31 October 2026

## Scope and baseline

The repository is an integrated Next.js frontend, FastAPI/SQLAlchemy backend, `vision/`
landmark pipeline, and `evaluation_module/` classifier/DTW package. The working tree was clean
at inspection. Existing architecture and deployment limits are documented in
[`project_audit.md`](project_audit.md); this report records a fresh check against the current
checkout before code changes.

## Member 2 implementation found

- FastAPI has existing knowledge, retrieval, tutor, and additive `POST /api/knowledge/sequence`
  routes. Sequence processing translates non-English input with Gemini, keeps English as an
  identity translation, searches the curated SQL knowledge base, and calls Gemini for unmatched
  events only. Returned suggestions are constrained to current catalogue records and labelled
  AI-inferred. Source citations and verification labels are assembled from database records.
- The frontend Learn workspace already calls the sequence route and renders translations,
  ordered gestures, evidence labels, caveats, and available images. No frontend edit is indicated.
- Seed JSON contains 52 mudras: 28 Asamyuta Hasta and 24 Samyuta Hasta; 398 concept mappings
  and 4 source records. Mudras are source-cited, not teacher-verified.
- Seed field gaps: `mudra_kangula` has no meaning or description; `mudra_chatura` and
  `mudra_berunda` have no meaning; `mudra_samputa` and `mudra_avahitta` have no reference image.
  All seed records have usage, source ID, and verification status.
- The checked-in SQLite database has 52 mudras, 6 concept mappings, and 3 sources, unlike the
  seed JSON's 398 mappings and 4 sources. This is a stale/local database snapshot; startup
  seed behavior and database URL determine the live data. No destructive reseed was performed.
- `backend/.env` exists and defines a non-empty `GEMINI_API_KEY`; it selects `gemini-3.8-flash`
  and supplies a database URL. The key value was not read into output. The backend settings load
  `.env` relative to the process working directory, so documented commands must run from
  `backend/` (Compose supplies the backend env file).
- Official Google documentation checked on 31 October 2026 says `gemini-2.5-flash` remains
  available for existing users without a shutdown date, while recommending newer models for new
  projects. The existing project configuration selects a newer model; no model change is needed.

## Integration issues identified before edits

1. The requested workflow requires every repeated meaningful word occurrence to remain in the
   ordered sequence. The deterministic English extractor merges repeated concepts into one
   event, and the Gemini prompt explicitly asks for each main word only once. Adjacent identical
   gesture outputs are also collapsed. These behaviors lose occurrence-level ordering.
2. The project already has tests for multilingual translation, retrieval, validation, API
   contracts, and other modules. The sequence occurrence behavior needs a regression test.
3. Other-member limitations remain as documented in `project_audit.md`: no trained classifier
   bundle or verified reference sequences, so real MLP/DTW performance evaluation is unavailable.

## Change completed

Updated only the backend sequence service and its tests. English and deterministic fallback
extraction now expand every stored mention span; Gemini is instructed to retain repeated
occurrences; and each mapped occurrence is emitted as an individual ordered step. Learn and
the rest of the frontend were not changed.

That first implementation pass changed `app/services/multilingual_sequence.py`,
`tests/test_multilingual_sequence.py`, `README.md`, and this integration report.

## Gemini reliability follow-up

The subsequent reliability audit kept the existing route and provider architecture and made
these bounded changes:

- Added configurable primary-model retries and jittered exponential backoff for transient
  provider/network errors. The fallback model is attempted at most once per prompt. `Retry-After`
  is honored up to five seconds; longer waits stop automatic retries. A 429 is not repeated
  against the same model and waits before a fallback attempt.
- Classified SDK response status codes and common network timeout/connect errors without keeping
  provider response text. Logs identify the configured model and safe error class/code only.
- Set the configured provider timeout to 15 seconds (including the local `backend/.env` setting),
  preserving the existing API key and all other environment values.
- Restricted Gemini selection evidence to unresolved events. Mudra names/aliases must resolve
  unambiguously to a catalogue record, every returned candidate is validated, and only the first
  valid candidate is retained.
- Added local English filters for common relation words and descriptive modifiers; they remain
  in sentence context but are not independent concept events. Negation and source-backed matches
  are preserved.
- Learn now shows the sequence result alone when sequence generation succeeds. The older
  retrieval/tutor result block remains as a fallback when sequence generation fails, avoiding a
  second competing result section and unnecessary tutor request on successful sequence runs.

Files changed in the reliability follow-up: `.env.example`, `README.md`, `app/core/config.py`,
`app/services/gemini_client.py`, `app/services/multilingual_sequence.py`, `docs/gemini_tutor.md`,
`tests/test_gemini_client.py`, `tests/test_gemini_config.py`,
`tests/test_multilingual_sequence.py`, and `frontend/components/learning/LearnWorkspace.tsx`.

## Verification results

- Full backend suite after the reliability follow-up: **566 passed, 1 deselected** (one third-party Starlette/httpx deprecation
  warning).
- Frontend Vitest: **58 passed**; TypeScript typecheck and ESLint both passed.
- Backend static checks: **all passed**, including compilation of 122 Python files, import
  resolution, route documentation coverage, secret handling, and call signatures.
- Gemini key presence was confirmed without printing its value. No live provider request was run
  in this reliability pass; live availability is not claimed. The configured model remains
  `gemini-3.8-flash`.
- The checked-in local SQLite file is readable and contains 52 source-cited mudras (28 single-hand,
  24 two-hand), 6 mappings, and 3 sources. The seed files separately contain 52 mudras, 398
  mappings, and 4 sources. The tests seed an isolated database and observe the seed counts; no
  existing database was reset or modified for this audit.
- No model artifacts or database records were changed. No live camera run or container/browser
  end-to-end check was performed. Practice evaluation remains unavailable
  without a trained model and teacher-verified reference sequences, as documented in
  `project_audit.md`.

## Local translation and sequence integration (2026-10-31)

- The cached `facebook/m2m100_418M` model did not support Telugu (`te` is absent from its 100-token
  language map), and its other Indic sample outputs were mixed. It is no longer selected by the
  sequence workflow.
- Added `facebook/nllb-200-distilled-600M` to the local Hugging Face cache and mount it read-only
  in Compose. English input skips translation; Kannada, Telugu, Tamil and Hindi are enabled only
  after sample output review. Telugu was tested with three sentences in one local inference batch.
- The sequence service extracts English content concepts, looks up source-backed mappings first,
  and batches only unresolved concepts into at most one Gemini selection request. Gemini IDs,
  row count, ordering, and catalogue membership are validated. Valid predictions are cached by
  model, catalogue, and concepts/context; quota failures do not trigger fallback-model calls.
- The NLLB smoke outputs were: Telugu `Krishna is dancing in the garden.`, `I love the Telugu
  language.`, `Ram is reading a book.`; Kannada `Krishna dances in the garden.`; Tamil `Krishna is
  dancing in the garden.`; Hindi `Krishna dances in the garden.`. These validate sample behavior,
  not general translation quality. Translation remains local; model/runtime errors fail closed and
  there is no Gemini translation fallback.
- The running `/api/knowledge/sequence` endpoint also translated a two-sentence Telugu input as
  `I love the Telugu language.` and `Ram is reading a book.`, returned the exact original input,
  marked both rows translated, and made no Gemini call.
- Current verification: **574 backend tests passed, 1 cache-conditional test skipped on host, 1
  live Gemini test deselected**; frontend **60 tests passed**; TypeScript typecheck and ESLint
  passed. Real NLLB checks were executed in Docker because the host Python environment lacks PyTorch.
- Rebuilt and restarted only the backend container. It booted migrations and the idempotent seed
  against the existing PostgreSQL service (52 mudras, 398 mappings); no volume reset or data delete
  was performed.
- Gemini quota handling logs project quota exhaustion, stops retries/fallbacks on 429, preserves
  `Retry-After` for the user message, and submits at most one batched request for unresolved
  concepts. `gemini-3.8-flash` is a current stable model code; account-level quota/billing cannot
  be verified without an API request. If 429 persists, check the project's AI Studio usage tier,
  billing, and current quota.
- The configured stable model (`gemini-3.8-flash`) appears in Google's current model catalog. A
  live request in this project returned HTTP 429, so actual quota-available mudra prediction was
  not verified. The app's mock-generator tests cover ordered IDs, null results, and strict catalogue
  validation. Check AI Studio's project quota/tier and billing before expecting live predictions.
