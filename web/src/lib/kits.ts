// Home colours per club, keyed by FPL's short name, from kits.json (the portrait builder reads it too).
// Plain colours only: no crests, no sponsor marks.
import kits from "./kits.json";

export type Kit = { body: string; trim: string; ink: string; stripe?: string };

const KITS: Record<string, Kit> = kits;

// A club the table does not know (a newly promoted side) gets the app's own navy and yellow.
export const FALLBACK: Kit = { body: "#061233", trim: "#FFD83D", ink: "#FFD83D" };
// Keepers wear yellow with their club's colour on the trim, so they stand apart as on a real team sheet.
export function kitFor(club: string, keeper = false): Kit {
  const k = KITS[club] ?? FALLBACK;
  if (!keeper) return k;
  return { body: "#FFD83D", trim: k.body === "#FFFFFF" || k.body === "#FFD83D" ? k.trim : k.body, ink: "#061233" };
}
// On a striped shirt the number needs an outline in the opposite tone to stay readable.
export function numberOutline(k: Kit): string | undefined {
  if (!k.stripe) return undefined;
  return k.ink === "#000000" ? "#FFFFFF" : "#000000";
}
