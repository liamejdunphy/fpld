import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "@fontsource/vt323/400.css";
import "@fontsource/press-start-2p/400.css";
import "@fontsource/barlow-condensed/latin-500.css";
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/audiowide/latin-400.css";
import "./globals.css";
import { loadLive } from "@/lib/brief";

const base = process.env.FPLD_BASE_PATH || "";

export const metadata: Metadata = {
  title: "FPLD · the manager's office",
  description: "A read-only Fantasy Premier League assistant, dressed as a 90s management sim.",
  // Added to a home screen it opens full screen, under the name FPLD, with its own icon.
  appleWebApp: { capable: true, title: "FPLD", statusBarStyle: "black-translucent" },
  icons: { icon: `${base}/icons/favicon-32.png`, apple: `${base}/icons/apple-touch-icon.png` },
};

// The page runs under the phone's notch and home bar; the CSS keeps content clear of both (safe-area insets).
export const viewport: Viewport = { themeColor: "#1a0f5c", viewportFit: "cover", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: ReactNode }) {
  // In play from a deadline to the last whistle; the switch in the header changes it for the visit.
  return (
    <html lang="en-GB" data-skin="ninetyeight" data-view={loadLive()?.status === "in_play" ? "live" : "next"} suppressHydrationWarning>
      <head>
        {/* The look chosen on this device, set before the first paint so the page doesn't flash the default. */}
        <script dangerouslySetInnerHTML={{ __html: `try{var s=localStorage.getItem("fpld-skin");if(s==="touchline"||s==="ninetyeight")document.documentElement.dataset.skin=s}catch(e){}` }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
