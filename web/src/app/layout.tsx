import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource/vt323/400.css";
import "@fontsource/press-start-2p/400.css";
import "@fontsource/barlow-condensed/latin-500.css";
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/barlow-condensed/latin-800-italic.css";
import "./globals.css";
import { loadLive } from "@/lib/brief";

export const metadata: Metadata = {
  title: "FPLD · the manager's office",
  description: "A read-only Fantasy Premier League assistant, dressed as a 90s management sim.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  // In play from a deadline to the last whistle; the switch in the header changes it for the visit.
  return (
    <html lang="en-GB" data-skin="touchline" data-view={loadLive()?.status === "in_play" ? "live" : "next"} suppressHydrationWarning>
      <head>
        {/* The look chosen on this device, set before the first paint so the page doesn't flash the default. */}
        <script dangerouslySetInnerHTML={{ __html: `try{var s=localStorage.getItem("fpld-skin");if(s==="touchline"||s==="ninetyeight")document.documentElement.dataset.skin=s}catch(e){}` }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
