"use client";
import { useEffect, useState } from "react";
import { countdown } from "@/lib/view";

/** The time left to a deadline, ticking each minute. The page is built with the deadline's date and time;
 *  the count replaces it once the page is open, so the built page and the first render agree. */
export function Countdown({ gw, iso, fallback }: { gw: number; iso: string; fallback: string }) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(t);
  }, []);
  return <span className="countdown">GW{gw} · {now === null ? fallback : countdown(iso, now, fallback)}</span>;
}
