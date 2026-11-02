"use client";

import { useSearchParams } from "next/navigation";
import { LandmarkUpload } from "@/components/practice/LandmarkUpload";

/** Pass an optional mudra selected by the Learn sentence flow into Practice. */
export function PracticeLandmarkUpload() {
  const searchParams = useSearchParams();
  return <LandmarkUpload initialExpectedMudraId={searchParams.get("mudra") ?? ""} />;
}
