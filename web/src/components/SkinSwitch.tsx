"use client";
import { useEffect, useState } from "react";

export const SKINS = [["ninetyeight", "'98"], ["touchline", "TOUCHLINE"]] as const;
type Skin = (typeof SKINS)[number][0];
export const SKIN_KEY = "fpld-skin";

/** Picks the look. Colours, faces and a few shapes hang off <html data-skin>;
 *  the choice is kept on this device. A script in the layout sets it before paint. */
export function SkinSwitch() {
  const [skin, setSkin] = useState<Skin | null>(null);
  useEffect(() => { setSkin((document.documentElement.dataset.skin as Skin) ?? "ninetyeight"); }, []);
  const pick = (s: Skin) => {
    document.documentElement.dataset.skin = s;
    try { localStorage.setItem(SKIN_KEY, s); } catch { /* private mode: the choice lasts for the page */ }
    setSkin(s);
  };
  return (
    <div className="btns" role="group" aria-label="Look">
      {SKINS.map(([id, name]) => (
        <button key={id} type="button" className="tab" aria-pressed={skin === null ? undefined : skin === id} onClick={() => pick(id)}>{name}</button>
      ))}
    </div>
  );
}
