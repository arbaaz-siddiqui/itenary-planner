"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { DEFAULT_BRANDING, type Branding } from "@/lib/branding";

interface BrandingState {
  branding: Branding;
  /** False until the company is known; the logo stays blank meanwhile. */
  ready: boolean;
}

const BrandingContext = createContext<BrandingState>({ branding: DEFAULT_BRANDING, ready: true });

export function useBranding(): BrandingState {
  return useContext(BrandingContext);
}

/**
 * Whose name and logo the app shows. `initial` comes from the server render;
 * when the server could not reach the API (null), the browser asks once.
 */
export function BrandingProvider({ initial, children }: { initial: Branding | null; children: React.ReactNode }) {
  const [state, setState] = useState<BrandingState>(
    initial ? { branding: initial, ready: true } : { branding: DEFAULT_BRANDING, ready: false },
  );

  useEffect(() => {
    if (initial) return;
    let live = true;
    api
      .branding()
      .then((b) => live && setState({ branding: b, ready: true }))
      .catch(() => live && setState({ branding: DEFAULT_BRANDING, ready: true }));
    return () => {
      live = false;
    };
  }, [initial]);

  return <BrandingContext.Provider value={state}>{children}</BrandingContext.Provider>;
}
