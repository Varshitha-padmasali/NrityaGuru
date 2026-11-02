import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/ui/Card";
import { PracticeLandmarkUpload } from "@/components/practice/PracticeLandmarkUpload";

export const metadata: Metadata = { title: "Practice" };

export default function PracticeIndexPage() {
  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-12 sm:px-6">
      <PageHeader
        eyebrow="Practice"
        title="Practice"
        description="Upload a video, inspect its hand landmarks, and evaluate your Bharatanatyam performance."
      />
      <Suspense fallback={<p className="text-sm text-ink-muted">Preparing your practice…</p>}>
        <PracticeLandmarkUpload />
      </Suspense>
    </div>
  );
}
