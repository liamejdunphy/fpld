"use client";
import { useEffect, useState } from "react";

type View = "live" | "next";
const KEY = "fpld-view";

/** Switches every tab between the gameweek being played and the next one.
 *  The page is built with a default on <html data-view>; a choice lasts for the visit. */
export function ViewSwitch({ live, next }: { live: string; next: string }) {
  const [view, setView] = useState<View | null>(null);
  useEffect(() => {
    const saved = sessionStorage.getItem(KEY);
    const now = saved === "live" || saved === "next" ? saved : (document.documentElement.dataset.view as View) ?? "next";
    document.documentElement.dataset.view = now;
    setView(now);
  }, []);
  const pick = (v: View) => { document.documentElement.dataset.view = v; sessionStorage.setItem(KEY, v); setView(v); };
  return (
    <div className="btns" role="group" aria-label="Which gameweek">
      <button type="button" className="tab vs-live" aria-pressed={view === null ? undefined : view === "live"} onClick={() => pick("live")}>{live}</button>
      <button type="button" className="tab vs-next" aria-pressed={view === null ? undefined : view === "next"} onClick={() => pick("next")}>{next}</button>
    </div>
  );
}
