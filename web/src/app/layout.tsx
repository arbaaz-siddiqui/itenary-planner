import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { THEME_BOOT_SCRIPT } from "@/lib/themeBoot";
import { BrandingProvider } from "@/components/BrandingProvider";
import { brandName, logoSrc } from "@/lib/branding";
import { serverBranding } from "@/lib/brandingServer";
import "./globals.css";

// Text: Plus Jakarta Sans, open and friendly at small sizes, with a proper
// rupee sign (U+20B9). Headings: Bricolage Grotesque, a characterful
// grotesque for display sizes. Both carry the rupee sign, so prices never
// fall back to a system face mid-number.
//
// Self-hosted (src/app/fonts, OFL, Latin + Latin Extended + currency signs)
// so the build never downloads from Google Fonts: a Railway build failed when
// that download returned something next/font could not read.
const sans = localFont({
  src: "./fonts/PlusJakartaSans-var.woff2",
  weight: "400 700",
  variable: "--font-sans-face",
  display: "swap",
});
const display = localFont({
  src: "./fonts/BricolageGrotesque-var.woff2",
  weight: "500 800",
  variable: "--font-display-face",
  display: "swap",
});

// The company comes from the chat API (its company-data API), so the title
// is built per request: each client's deployment shows its own name.
export async function generateMetadata(): Promise<Metadata> {
  const branding = await serverBranding();
  const name = brandName(branding);
  // Browser tab icon: the company's logo from its company-data API, else the
  // built-in mark (public/brand/icon.svg).
  const apiBase = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");
  const icon = branding?.has_logo ? logoSrc(branding, apiBase) : "/brand/icon.svg";
  return {
    icons: { icon },
    title: `${name} AI Travel Agent`,
    description: `Plan trips anywhere: flights, hotels, tours, transfers and visas with the ${name} AI travel agent`,
  };
}

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  // Prevents iOS Safari zooming the page when the composer gets focus.
  maximumScale: 1,
  // Edge to edge on notched phones; the layout pads with safe-area insets.
  viewportFit: "cover",
  themeColor: "#0b0b0f",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const branding = await serverBranding();
  return (
    // data-theme is rewritten by the boot script before first paint, so the
    // server's "dark" never flashes for a light-theme user.
    <html lang="en" data-theme="dark" className={`${sans.variable} ${display.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body className="h-full font-sans antialiased">
        <BrandingProvider initial={branding}>{children}</BrandingProvider>
      </body>
    </html>
  );
}
