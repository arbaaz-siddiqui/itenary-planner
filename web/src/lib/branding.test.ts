import { describe, expect, it } from "vitest";
import {
  DEFAULT_BRANDING,
  DEFAULT_LOGO,
  brandInitial,
  brandName,
  helpHref,
  logoSrc,
  parseBranding,
  type Branding,
} from "./branding";

const ACME: Branding = {
  company_name: "Acme Holidays",
  phone: "+91 98000 00000",
  email: "hi@acme.example",
  has_logo: true,
  logo_version: "61fe4a1f775e",
  is_default: false,
};

describe("branding", () => {
  it("uses the built-in logo until the API has one", () => {
    expect(logoSrc(DEFAULT_BRANDING)).toBe(DEFAULT_LOGO);
    expect(logoSrc({ ...ACME, has_logo: false })).toBe(DEFAULT_LOGO);
  });

  it("serves the company logo from the API, versioned", () => {
    expect(logoSrc(ACME)).toBe("/branding/logo?v=61fe4a1f775e");
    expect(logoSrc(ACME, "https://api.example")).toBe("https://api.example/branding/logo?v=61fe4a1f775e");
  });

  it("names and marks the company", () => {
    expect(brandName(ACME)).toBe("Acme Holidays");
    expect(brandName(null)).toBe("GujjuTours");
    expect(brandInitial(ACME)).toBe("a");
    expect(brandInitial(DEFAULT_BRANDING)).toBe("g");
  });

  it("sends Help to the company's email, then phone", () => {
    expect(helpHref(DEFAULT_BRANDING)).toContain("gujjutours.com");
    expect(helpHref(ACME)).toBe("mailto:hi@acme.example");
    expect(helpHref({ ...ACME, email: "" })).toBe("tel:+919800000000");
  });

  it("reads a partial or odd answer safely", () => {
    expect(parseBranding(null)).toEqual(DEFAULT_BRANDING);
    expect(parseBranding({ company_name: "  " })).toEqual(DEFAULT_BRANDING);
    const p = parseBranding({ ...ACME, has_logo: true, logo_version: "" });
    expect(p.has_logo).toBe(false);
    expect(parseBranding(ACME)).toEqual(ACME);
  });
});
