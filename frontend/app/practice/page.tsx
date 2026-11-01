import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/Card";
import { LandmarkUpload } from "@/components/practice/LandmarkUpload";

export const metadata: Metadata = { title: "Practice" };

export default function PracticeIndexPage() {
  return (
    <div className="mx-auto max-w-6xl space-y-8 px-4 py-12 sm:px-6">
      <PageHeader
        eyebrow="Practice"
        title="Practice"
        description="Upload a video, inspect its hand landmarks, and evaluate your Bharatanatyam performance."
      />
      <LandmarkUpload />
    </div>
  );
}
