import { cache } from "react";
import { DEFAULT_BRANDING, parseBranding, type Branding } from "./branding";

/**
 * The branding, read on the server for each page so the first paint already
 * shows the right company (no GujjuTours logo flashing before a client's).
 * Null when the API cannot be reached in time; the browser then asks itself.
 */
export const serverBranding = cache(async (): Promise<Branding | null> => {
  if (process.env.NEXT_PUBLIC_MOCK_MODE === "true") return DEFAULT_BRANDING;
  const base = (
    process.env.API_PROXY_TARGET ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://127.0.0.1:8000"
  ).replace(/\/$/, "");
  try {
    const res = await fetch(`${base}/branding`, { cache: "no-store", signal: AbortSignal.timeout(2000) });
    if (!res.ok) return null;
    return parseBranding(await res.json());
  } catch {
    return null;
  }
});
