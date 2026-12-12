// Home colours per club, keyed by FPL's short name. Plain colours only: no crests, no sponsor marks.
export type Kit = { body: string; trim: string; ink: string; stripe?: string };

const KITS: Record<string, Kit> = {
  ARS: { body: "#EF0107", trim: "#FFFFFF", ink: "#FFFFFF" },
  AVL: { body: "#670E36", trim: "#95BFE5", ink: "#FFFFFF" },
  BHA: { body: "#0057B8", trim: "#FFFFFF", ink: "#FFFFFF", stripe: "#FFFFFF" },
  BOU: { body: "#DA291C", trim: "#000000", ink: "#FFFFFF", stripe: "#000000" },
  BRE: { body: "#E30613", trim: "#FFFFFF", ink: "#000000", stripe: "#FFFFFF" },
  CHE: { body: "#034694", trim: "#FFFFFF", ink: "#FFFFFF" },
  COV: { body: "#7EC8F2", trim: "#FFFFFF", ink: "#0B1F4D" },
  CRY: { body: "#1B458F", trim: "#C4122E", ink: "#FFFFFF", stripe: "#C4122E" },
  EVE: { body: "#003399", trim: "#FFFFFF", ink: "#FFFFFF" },
  FUL: { body: "#FFFFFF", trim: "#000000", ink: "#000000" },
  HUL: { body: "#F5A12D", trim: "#000000", ink: "#FFFFFF", stripe: "#000000" },
  IPS: { body: "#0044A9", trim: "#FFFFFF", ink: "#FFFFFF" },
  LEE: { body: "#FFFFFF", trim: "#1D428A", ink: "#1D428A" },
  LIV: { body: "#C8102E", trim: "#00B2A9", ink: "#FFFFFF" },
  MCI: { body: "#6CABDD", trim: "#FFFFFF", ink: "#1C2C5B" },
  MUN: { body: "#DA291C", trim: "#000000", ink: "#FFFFFF" },
  NEW: { body: "#000000", trim: "#FFFFFF", ink: "#FFFFFF", stripe: "#FFFFFF" },
  NFO: { body: "#DD0000", trim: "#FFFFFF", ink: "#FFFFFF" },
  SUN: { body: "#EB172B", trim: "#FFFFFF", ink: "#000000", stripe: "#FFFFFF" },
  TOT: { body: "#FFFFFF", trim: "#132257", ink: "#132257" },
};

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
