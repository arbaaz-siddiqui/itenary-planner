// White-label branding: whose name, logo and contact details this deployment
// shows. The chat API reads them from the client's company-data API at boot
// and every 24 hours (GET /branding); nothing set = GujjuTours as before.

export interface Branding {
  company_name: string;
  phone: string;
  email: string;
  has_logo: boolean;
  /** Short hash of the logo; part of its URL so a new logo is fetched at once. */
  logo_version: string;
  /** True while nothing came from the company-data API. */
  is_default: boolean;
}

export const DEFAULT_BRANDING: Branding = {
  company_name: "GujjuTours",
  phone: "",
  email: "",
  has_logo: false,
  logo_version: "",
  is_default: true,
};

export const DEFAULT_LOGO = "/brand/gujju-logo.svg";
const GUJJU_CONTACT = "https://www.gujjutours.com/en/contact-us";

/** The logo to show: the company's own (served by our API) or the built-in one. */
export function logoSrc(b: Branding, apiBase = ""): string {
  if (!b.has_logo || !b.logo_version) return DEFAULT_LOGO;
  return `${apiBase}/branding/logo?v=${encodeURIComponent(b.logo_version)}`;
}

export function brandName(b: Branding | null | undefined): string {
  return b?.company_name?.trim() || DEFAULT_BRANDING.company_name;
}

/** First letter of the name, for the collapsed sidebar mark. */
export function brandInitial(b: Branding | null | undefined): string {
  return (brandName(b).match(/[A-Za-z0-9]/)?.[0] ?? "g").toLowerCase();
}

/**
 * Where "Help" goes: the company's email, else its phone, else (GujjuTours,
 * or nothing known) the GujjuTours contact page.
 */
export function helpHref(b: Branding | null | undefined): string {
  if (!b || b.is_default) return GUJJU_CONTACT;
  if (b.email) return `mailto:${b.email}`;
  const digits = b.phone.replace(/[^\d+]/g, "");
  if (digits) return `tel:${digits}`;
  return isGujju(b) ? GUJJU_CONTACT : "";
}

export function isGujju(b: Branding | null | undefined): boolean {
  return brandName(b).toLowerCase().replace(/[^a-z0-9]/g, "") === "gujjutours";
}

/** Read a /branding answer defensively (an older API may lack fields). */
export function parseBranding(raw: unknown): Branding {
  const o = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const s = (k: string) => (typeof o[k] === "string" ? (o[k] as string) : "");
  const name = s("company_name").trim();
  return {
    company_name: name || DEFAULT_BRANDING.company_name,
    phone: s("phone"),
    email: s("email"),
    has_logo: o.has_logo === true && !!s("logo_version"),
    logo_version: s("logo_version"),
    is_default: o.is_default === undefined ? !name : o.is_default === true,
  };
}
