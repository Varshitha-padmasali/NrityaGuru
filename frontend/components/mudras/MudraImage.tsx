"use client";

/**
 * Reference image with a clearly labelled placeholder.
 * If the backend has no image, use a bundled reference for the two newly added
 * mudras; otherwise show a clearly labelled placeholder.
 */
import { useState } from "react";
import { resolveMediaUrl } from "@/lib/config";
import { cn } from "@/lib/utils";
import { IconHand } from "@/components/ui/Icons";

const LOCAL_REFERENCE_IMAGES: Record<string, string> = {
  avahitta: "/images/mudras/avahitta.png",
  samputa: "/images/mudras/samputa.png",
};

export function MudraImage({ src, name, className }: { src: string | null; name: string; className?: string }) {
  const url = resolveMediaUrl(src);
  const localFallback = LOCAL_REFERENCE_IMAGES[name.trim().toLowerCase()];
  const [failed, setFailed] = useState(false);

  const imageUrl = url && !failed ? url : localFallback;

  if (!imageUrl) {
    return (
      <div
        className={cn("flex flex-col items-center justify-center gap-2 bg-ivory-deep text-center text-ink-muted", className)}
        role="img"
        aria-label={`No reference image available for ${name}`}
      >
        <IconHand width={36} height={36} className="text-gold/70" />
        <span className="px-4 text-xs font-medium">Reference image not available</span>
      </div>
    );
  }

  return (
    // eslint-disable-next-line @next/next/no-img-element -- images come from the backend host, which is configured at runtime
    <img
      src={imageUrl}
      alt={`Reference image of the ${name} mudra`}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className={cn("bg-ivory-deep object-contain", className)}
    />
  );
}
