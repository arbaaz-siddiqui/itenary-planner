"use client";

import { useState } from "react";
import { useBranding } from "@/components/BrandingProvider";
import { API_URL } from "@/lib/api";
import { DEFAULT_LOGO, brandInitial, brandName, logoSrc } from "@/lib/branding";

/**
 * The company's logo: the client's own from its company-data API (served by
 * our API), else the GujjuTours logo. `compact` is the one-letter mark for
 * the icon rail. Blank (same size) until the company is known, so another
 * company's logo never flashes first.
 */
export function BrandLogo({ compact = false }: { compact?: boolean }) {
  const { branding, ready } = useBranding();
  const [failed, setFailed] = useState(false);
  const name = brandName(branding);
  if (compact) {
    return (
      <span
        aria-label={name}
        className="grid h-8 w-8 place-items-center rounded-lg bg-brand-red text-[15px] font-bold text-white"
      >
        {ready ? brandInitial(branding) : ""}
      </span>
    );
  }
  if (!ready) return <span aria-hidden className="block h-[30px] w-[124px] shrink-0" />;
  const src = failed ? DEFAULT_LOGO : logoSrc(branding, API_URL);
  if (failed && !branding.is_default) {
    // The logo would not load: the name reads better than another brand's logo.
    return <span className="truncate font-display text-lg font-bold text-sidebar-fg">{name}</span>;
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={name}
      width={124}
      height={30}
      onError={() => setFailed(true)}
      className="h-[30px] w-auto max-w-[180px] shrink-0 select-none object-contain"
      draggable={false}
    />
  );
}
