"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { generateMudraSequence, MAX_QUERY_LENGTH, validateLearningQuery } from "@/services/knowledge-service";
import type { SequenceResponse, SequenceStep } from "@/types/knowledge";
import { ApiError } from "@/types/api";
import { Button } from "@/components/ui/Button";
import { Badge, Card } from "@/components/ui/Card";
import { ErrorState, LoadingState, Notice } from "@/components/ui/StatusStates";
import { IconSearch } from "@/components/ui/Icons";
import { MudraImage } from "@/components/mudras/MudraImage";
import { buttonClasses } from "@/components/ui/Button";

const EXAMPLES = ["Krishna is singing and dancing in the garden.", "The lotus blooms by the river.", "A peacock dances in the rain."];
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
  const controllerRef = useRef<AbortController | null>(null);
  const resultsRef = useRef<HTMLDivElement>(null);

  useEffect(() => () => controllerRef.current?.abort(), []);

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (sequenceLoading) return;
    const problem = validateLearningQuery(text);
    setValidationError(problem);
    if (problem) return;

    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setSequence(null);
    setSequenceError(null);
    setSequenceLoading(true);
    try {
      setSequence(await generateMudraSequence(text, controller.signal));
      requestAnimationFrame(() => resultsRef.current?.focus());
    } catch (error) {
      if (!(error instanceof ApiError && error.kind === "aborted")) setSequenceError(error);
    } finally {
      if (!controller.signal.aborted) setSequenceLoading(false);
    }
  };

  return (
    <div>
      <form onSubmit={submit} noValidate className="rounded-3xl border border-line bg-paper p-5 shadow-[var(--shadow-card)] sm:p-7">
        <label htmlFor="learn-input" className="font-display text-2xl font-semibold text-maroon-dark">What would you like to express?</label>
        <p id="learn-help" className="mt-1 text-sm text-ink-muted">Enter a sentence or lyric. We&apos;ll translate it when needed and arrange meaningful concepts in order.</p>
        <textarea
          id="learn-input" value={text} onChange={(event) => { setText(event.target.value); setValidationError(null); }}
          onKeyDown={(event) => { if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) void submit(); }}
          rows={3} maxLength={MAX_QUERY_LENGTH} aria-describedby={`learn-help${validationError ? " learn-error" : ""}`}
          aria-invalid={validationError ? true : undefined} placeholder="e.g. Krishna is singing and dancing in the garden."
          className="mt-4 w-full resize-y rounded-xl border border-line bg-ivory/60 px-4 py-3 text-lg text-ink placeholder:text-ink-muted/60 focus:border-gold focus:outline-none"
        />
        <div className="mt-2 flex items-center justify-between text-xs text-ink-muted">
          {validationError ? <p id="learn-error" role="alert" className="font-medium text-danger">{validationError}</p> : <span>Ctrl/⌘ + Enter to build</span>}
          <span>{text.length}/{MAX_QUERY_LENGTH}</span>
        </div>
        <div className="mt-5 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-ink-muted">Try:</span>
            {EXAMPLES.map((example) => <button key={example} type="button" onClick={() => { setText(example); setValidationError(null); }} className="rounded-full border border-line bg-ivory px-3 py-1 text-sm text-ink-muted transition-colors hover:border-gold hover:text-maroon">{example}</button>)}
          </div>
          <Button type="submit" size="lg" loading={sequenceLoading} icon={<IconSearch width={18} height={18} />}>Build mudra sequence</Button>
        </div>
      </form>

      <div ref={resultsRef} tabIndex={-1} className="mt-12 outline-none" aria-live="polite">
        {sequenceLoading ? <LoadingState label="Translating and arranging your mudra sequence…" /> : null}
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
