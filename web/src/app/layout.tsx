import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource/vt323/400.css";
import "@fontsource/press-start-2p/400.css";
import "./globals.css";
import { loadLive } from "@/lib/brief";

export const metadata: Metadata = {
  title: "FPLD · the manager's office",
  description: "A read-only Fantasy Premier League assistant, dressed as a 90s management sim.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  // In play from a deadline to the last whistle; the switch in the header changes it for the visit.
  return (
    <html lang="en-GB" data-skin="touchline" data-view={loadLive()?.status === "in_play" ? "live" : "next"}>
      <body>{children}</body>
    </html>
  );
}
