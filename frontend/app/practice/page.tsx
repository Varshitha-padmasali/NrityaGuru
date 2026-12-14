
import type { Metadata } from "next";
import Link from "next/link";
import { PageHeader } from "@/components/ui/Card";
import { ReferenceList } from "@/components/practice/ReferenceList";
import { IconCamera, IconUpload } from "@/components/ui/Icons";

export const metadata: Metadata = { title: "Practice" };

export default function PracticeIndexPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">

      <PageHeader
        eyebrow="Practice"
        title="Practice Studio"
        description="Practise individual mudras or analyze an entire Bharatanatyam video using AI."
      />

      <div className="mb-10 grid gap-6 md:grid-cols-2">

        {/* Mudra Practice */}
        <div className="rounded-2xl border border-line bg-paper p-7 shadow-[var(--shadow-card)]">

          <IconCamera width={36} height={36} className="text-gold" />

          <h2 className="mt-4 font-display text-3xl font-semibold text-maroon-dark">
            Mudra Practice
          </h2>

          <p className="mt-3 text-ink-muted">
            Select an individual mudra, record yourself
            or upload a video and receive AI-powered feedback.
          </p>

          <a
            href="#mudra-practice"
            className="mt-6 inline-block rounded-xl bg-maroon px-6 py-3 font-semibold text-white"
          >
            Start Practice
          </a>

        </div>

        {/* Video Analysis */}
        <div className="rounded-2xl border border-line bg-paper p-7 shadow-[var(--shadow-card)]">

          <IconUpload width={36} height={36} className="text-gold" />

          <h2 className="mt-4 font-display text-3xl font-semibold text-maroon-dark">
            Video Analysis
          </h2>

          <p className="mt-3 text-ink-muted">
            Upload a Bharatanatyam dance video and automatically
            recognize mudra candidates across video frames.
          </p>

          <Link
            href="/practice/video-analysis"
            className="mt-6 inline-block rounded-xl bg-maroon px-6 py-3 font-semibold text-white"
          >
            Upload Video
          </Link>

        </div>

      </div>

      <section id="mudra-practice" className="scroll-mt-24">

        <h2 className="mb-2 font-display text-3xl font-semibold text-maroon-dark">
          Choose a Mudra
        </h2>

        <p className="mb-6 text-ink-muted">
          Select a supported mudra to begin individual practice.
        </p>

        <ReferenceList />

      </section>

    </div>
  );
}

