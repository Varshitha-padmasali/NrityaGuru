"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { generateMudraSequence, MAX_QUERY_LENGTH, transcribeSong, validateLearningQuery } from "@/services/knowledge-service";
import type { SequenceResponse, SequenceStep } from "@/types/knowledge";
import { ApiError } from "@/types/api";
import { Button } from "@/components/ui/Button";
import { Badge, Card } from "@/components/ui/Card";
import { ErrorState, LoadingState, Notice } from "@/components/ui/StatusStates";
import { IconSearch } from "@/components/ui/Icons";
import { MudraImage } from "@/components/mudras/MudraImage";
import { buttonClasses } from "@/components/ui/Button";

const EXAMPLES = ["Krishna is singing and dancing in the garden.", "The lotus blooms by the river.", "A peacock dances in the rain."];
const TRANSCRIPTION_LANGUAGES = [
  ["auto", "Auto detect"], ["te", "Telugu"], ["ta", "Tamil"], ["kn", "Kannada"],
  ["hi", "Hindi"], ["ml", "Malayalam"], ["sa", "Sanskrit"], ["en", "English"],
  ["bn", "Bengali"], ["mr", "Marathi"], ["gu", "Gujarati"], ["pa", "Punjabi"],
] as const;
const FUNCTION_WORDS = new Set(
  "a an the am is are was were be been being has have had do does did and or but because although though if unless while whereas in on at to from by with of for about into over under through across around above below between behind beside beyond toward towards not no".split(" "),
);
const PRONOUNS = new Set(
  "i me my mine we us our ours you your yours he him his she her hers it its they them their theirs this that these those who whom what which all any anybody anyone anything both each either everybody everyone everything few many neither nobody none one several somebody someone something".split(" "),
);
const FUNCTION_ROLES = new Set([
  "article", "auxiliary", "past auxiliary", "conjunction", "preposition", "determiner",
  "particle", "postposition", "ergative postposition", "object postposition",
  "locative postposition", "possessive postposition", "negation",
]);

/** Final UI guard: render semantic concepts, never standalone grammar tokens. */
export function isMeaningfulSequenceEvent(event: { phrase: string; event_type: string }): boolean {
  const role = event.event_type.trim().toLocaleLowerCase();
  const token = event.phrase.normalize("NFKC").toLocaleLowerCase().replace(/^[^\p{L}\p{M}]+|[^\p{L}\p{M}]+$/gu, "");
  if (!token || FUNCTION_ROLES.has(role)) return false;
  if (PRONOUNS.has(token)) return true;
  return !FUNCTION_WORDS.has(token);
}

export function LearnWorkspace() {
  const [text, setText] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [sequence, setSequence] = useState<SequenceResponse | null>(null);
  const [sequenceLoading, setSequenceLoading] = useState(false);
  const [sequenceError, setSequenceError] = useState<unknown>(null);
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioLanguage, setAudioLanguage] = useState("auto");
  const [transcriptionLoading, setTranscriptionLoading] = useState(false);
  const [transcriptionError, setTranscriptionError] = useState<unknown>(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [transcriptNote, setTranscriptNote] = useState<string | null>(null);
  const [englishTranslation, setEnglishTranslation] = useState("");
  const [hasTranscribedLyrics, setHasTranscribedLyrics] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);
  const resultsRef = useRef<HTMLDivElement>(null);
  const audioInputRef = useRef<HTMLInputElement>(null);
  const textInputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => () => controllerRef.current?.abort(), []);

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (sequenceLoading || transcriptionLoading) return;
    const sequenceText = hasTranscribedLyrics ? englishTranslation : text;
    const problem = audioFile
      ? "Transcribe the selected song first, then build a sequence from the lyrics."
      : validateLearningQuery(sequenceText);
    setValidationError(problem);
    if (problem) return;

    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setSequence(null);
    setSequenceError(null);
    setSequenceLoading(true);
    try {
      setSequence(await generateMudraSequence(sequenceText, controller.signal));
      requestAnimationFrame(() => resultsRef.current?.focus());
    } catch (error) {
      if (!(error instanceof ApiError && error.kind === "aborted")) setSequenceError(error);
    } finally {
      if (!controller.signal.aborted) setSequenceLoading(false);
    }
  };

  const transcribeSelectedSong = async () => {
    if (!audioFile || transcriptionLoading) return;
    const problem = audioFile.size > 14 * 1024 * 1024
      ? "Song uploads are limited to 14 MB."
      : !/\.(mp3|wav|m4a|mp4|aac|flac|ogg|opus|webm)$/i.test(audioFile.name)
        ? "Choose an MP3, WAV, M4A, AAC, FLAC, OGG, OPUS or WebM audio file."
        : null;
    setValidationError(problem);
    if (problem) return;

    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setTranscriptionLoading(true);
    setTranscriptionError(null);
    setSequence(null);
    setSequenceError(null);
    setUploadProgress(0);
    try {
      const transcription = await transcribeSong(audioFile, controller.signal, setUploadProgress, audioLanguage);
      setText(transcription.transcript);
      setEnglishTranslation(transcription.english_translation);
      setHasTranscribedLyrics(true);
      setTranscriptNote(transcription.note);
      setAudioFile(null);
      if (audioInputRef.current) audioInputRef.current.value = "";
      requestAnimationFrame(() => textInputRef.current?.focus());
    } catch (error) {
      if (!(error instanceof ApiError && error.kind === "aborted")) setTranscriptionError(error);
    } finally {
      if (!controller.signal.aborted) setTranscriptionLoading(false);
    }
  };

  return (
    <div>
      <form onSubmit={submit} noValidate className="rounded-3xl border border-line bg-paper p-5 shadow-[var(--shadow-card)] sm:p-7">
        <label htmlFor="learn-input" className="font-display text-2xl font-semibold text-maroon-dark">{hasTranscribedLyrics ? "Original-language lyrics" : "What would you like to express?"}</label>
        <p id="learn-help" className="mt-1 text-sm text-ink-muted">Enter lyrics or a sentence, or transcribe a song to see the original lyrics and an English translation. Build an ordered sequence from the English text using knowledge-base matches, with any AI suggestions clearly labelled.</p>
        <textarea
          ref={textInputRef}
          id="learn-input" value={text} readOnly={hasTranscribedLyrics} onChange={(event) => {
            setText(event.target.value);
            setValidationError(null);
            setTranscriptNote(null);
            setHasTranscribedLyrics(false);
            setEnglishTranslation("");
            if (audioFile) {
              setAudioFile(null);
              if (audioInputRef.current) audioInputRef.current.value = "";
            }
          }}
          onKeyDown={(event) => { if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) void submit(); }}
          rows={3} maxLength={MAX_QUERY_LENGTH} aria-describedby={`learn-help${validationError ? " learn-error" : ""}`}
          aria-invalid={validationError ? true : undefined} placeholder="e.g. Krishna is singing and dancing in the garden."
          className="mt-4 w-full resize-y rounded-xl border border-line bg-ivory/60 px-4 py-3 text-lg text-ink placeholder:text-ink-muted/60 focus:border-gold focus:outline-none"
        />
        <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-center">
          <label htmlFor="learn-audio" className="text-sm font-semibold text-maroon-dark">Or upload a song</label>
          <input
            ref={audioInputRef}
            id="learn-audio"
            type="file"
            accept="audio/mpeg,audio/mp3,audio/wav,audio/x-wav,audio/mp4,audio/aac,audio/flac,audio/ogg,audio/opus,audio/webm,.mp3,.wav,.m4a,.mp4,.aac,.flac,.ogg,.opus,.webm"
            onChange={(event) => {
              const file = event.target.files?.[0] ?? null;
              setAudioFile(file);
              if (file) {
                setText("");
                setEnglishTranslation("");
                setHasTranscribedLyrics(false);
              }
              setTranscriptionError(null);
              setTranscriptNote(null);
              setValidationError(null);
              setSequence(null);
            }}
            className="min-w-0 flex-1 text-sm text-ink file:mr-3 file:rounded-lg file:border file:border-line file:bg-ivory file:px-3 file:py-2 file:text-sm file:font-medium file:text-maroon"
          />
          <label htmlFor="learn-audio-language" className="sr-only">Song language</label>
          <select id="learn-audio-language" value={audioLanguage} onChange={(event) => setAudioLanguage(event.target.value)} className="rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink">
            {TRANSCRIPTION_LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
          {audioFile ? <Button type="button" variant="secondary" size="md" loading={transcriptionLoading} onClick={() => void transcribeSelectedSong()}>
            {uploadProgress > 0 && uploadProgress < 1 ? `Uploading ${Math.round(uploadProgress * 100)}%` : "Transcribe song"}
          </Button> : null}
        </div>
        <p className="mt-1 text-xs text-ink-muted">MP3, WAV, M4A, AAC, FLAC, OGG, OPUS or WebM · up to 14 MB. Original lyrics and an English translation are generated by a local model. Audio is not sent to Gemini or retained by NrityaGuru.</p>
        {hasTranscribedLyrics ? <div className="mt-4">
          <label htmlFor="learn-english-translation" className="font-display text-xl font-semibold text-maroon-dark">English translation</label>
          <p className="mt-1 text-sm text-ink-muted">Review or edit this translation. It is the text used to build the mudra sequence.</p>
          <textarea id="learn-english-translation" value={englishTranslation} onChange={(event) => {
            setEnglishTranslation(event.target.value);
            setValidationError(null);
          }} rows={3} maxLength={MAX_QUERY_LENGTH} className="mt-2 w-full resize-y rounded-xl border border-line bg-ivory/60 px-4 py-3 text-lg text-ink placeholder:text-ink-muted/60 focus:border-gold focus:outline-none" />
        </div> : null}
        {transcriptNote ? <p className="mt-2 text-sm text-success">Original-language lyrics are shown above. The English translation is below; edit it if needed, then choose Build mudra sequence. {transcriptNote}</p> : null}
        <div className="mt-2 flex items-center justify-between text-xs text-ink-muted">
          {validationError ? <p id="learn-error" role="alert" className="font-medium text-danger">{validationError}</p> : <span>Ctrl/⌘ + Enter to build</span>}
          <span>{text.length}/{MAX_QUERY_LENGTH}</span>
        </div>
        <div className="mt-5 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-ink-muted">Try:</span>
            {EXAMPLES.map((example) => <button key={example} type="button" onClick={() => {
              setText(example);
              setEnglishTranslation("");
              setHasTranscribedLyrics(false);
              setAudioFile(null);
              if (audioInputRef.current) audioInputRef.current.value = "";
              setTranscriptNote(null);
              setValidationError(null);
            }} className="rounded-full border border-line bg-ivory px-3 py-1 text-sm text-ink-muted transition-colors hover:border-gold hover:text-maroon">{example}</button>)}
          </div>
          <Button type="submit" size="lg" loading={sequenceLoading} disabled={transcriptionLoading || Boolean(audioFile)} icon={<IconSearch width={18} height={18} />}>
            Build mudra sequence
          </Button>
        </div>
      </form>

      <div ref={resultsRef} tabIndex={-1} className="mt-12 outline-none" aria-live="polite">
        {transcriptionLoading ? <LoadingState label={uploadProgress < 1 ? `Uploading song${uploadProgress > 0 ? ` · ${Math.round(uploadProgress * 100)}%` : ""}…` : "Transcribing the song lyrics…"} /> : null}
        {transcriptionError instanceof ApiError && transcriptionError.kind === "not_found" ? (
          <Notice tone="warning">The running backend does not have the song-transcription endpoint yet. Rebuild and restart the backend and frontend containers, then try again.</Notice>
        ) : transcriptionError ? <ErrorState error={transcriptionError} title="Couldn't transcribe the song" onRetry={() => void transcribeSelectedSong()} /> : null}
        {sequenceLoading ? <LoadingState label="Translating the lyrics and building a knowledge-base-backed sequence…" /> : null}
        {sequenceError ? <ErrorState error={sequenceError} title="Couldn't build the mudra sequence" onRetry={() => void submit()} /> : null}
        {sequence ? <SequenceResults data={sequence} /> : null}
      </div>
    </div>
  );
}

function SequenceResults({ data }: { data: SequenceResponse }) {
  const stepByEvent = new Map<number, SequenceStep>();
  data.ordered_sequence.forEach((step) => stepByEvent.set(step.event_order, step));
  const unmappedByEvent = new Map(data.unmapped_concepts.map((item) => [item.event_order, item]));
  const items = data.events
    .filter(isMeaningfulSequenceEvent)
    .map((event) => ({ event, step: stepByEvent.get(event.order), unmapped: unmappedByEvent.get(event.order) }));
  const translationFailed = data.detected_language.code !== "en" && data.sentence_translations.some((sentence) => !sentence.translated);
  const aiIssue = data.interpretation_caveats.find((note) => /(?:Groq|AI suggestions are temporarily unavailable)/i.test(note));

  return (
    <section className="mb-12 space-y-5" aria-labelledby="sequence-heading">
      <div>
        <p className="text-sm text-ink-muted">Your Mudra Sequence</p>
        <h2 id="sequence-heading" className="font-display text-2xl italic text-maroon">&ldquo;{data.original_input}&rdquo;</h2>
        {data.detected_language.code !== "en" ? data.sentence_translations.map((sentence) => (
          <p key={sentence.position} className="mt-2 text-sm text-ink-muted">{sentence.english_translation ?? sentence.note ?? "Local English translation unavailable."}</p>
        )) : null}
        <div className="temple-rule mt-4" aria-hidden="true" />
      </div>
      {translationFailed ? <Notice tone="warning">Translation was unavailable. No translated concepts were used to generate this sequence.</Notice> : null}
      {!translationFailed && aiIssue ? <p className="text-sm text-ink-muted">{aiIssue}</p> : null}
      {items.length ? <ol className="space-y-3" aria-label="Ordered mudra sequence">
        {items.map(({ event, step, unmapped }) => (
          <li key={event.order}>
            <Card className="flex items-center gap-4 p-3 sm:p-4">
              <span className="w-7 shrink-0 text-center font-display text-lg text-gold">{event.order}</span>
              {step ? <>
                <div className="h-16 w-16 shrink-0 overflow-hidden rounded-lg bg-ivory-deep"><MudraImage src={step.image_url} name={step.mudra_name} className="h-full w-full" /></div>
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-ink">{event.phrase}{event.translated_phrase && event.translated_phrase.toLocaleLowerCase() !== event.phrase.toLocaleLowerCase() ? <span className="ml-1 text-sm text-ink-muted">({event.translated_phrase})</span> : null}</p>
                  <p className="font-display text-lg font-semibold text-maroon-dark">{step.mudra_name}</p>
                </div>
                <Badge tone={step.selection_type === "ai_inferred" || step.selection_type === "knowledge_base_unverified" ? "warning" : "gold"}>
                  {step.selection_type === "ai_inferred" ? "AI Prediction" : step.selection_type === "knowledge_base_unverified" ? "Knowledge Base · unverified" : "Knowledge Base"}
                </Badge>
                <Link href={`/practice?mudra=${encodeURIComponent(step.mudra_id)}`} className={buttonClasses("secondary", "sm", "shrink-0")}>
                  Practise this mudra
                </Link>
              </> : <div className="min-w-0 flex-1">
                <p className="font-medium text-ink">{event.phrase}{event.translated_phrase && event.translated_phrase.toLocaleLowerCase() !== event.phrase.toLocaleLowerCase() ? <span className="ml-1 text-sm text-ink-muted">({event.translated_phrase})</span> : null}</p>
                <p className="text-sm text-ink-muted">{unmapped ? "No suitable mudra found" : "Unmatched"}</p>
              </div>}
            </Card>
          </li>
        ))}
      </ol> : translationFailed ? null : <Notice tone="warning">No meaningful concepts were found in this sentence.</Notice>}
    </section>
  );
}
