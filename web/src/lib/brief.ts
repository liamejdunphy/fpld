// Shapes of the files the daily run commits to data/, and a loader for them.
// Server only: reads the filesystem. Nothing here writes, and nothing talks to FPL.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

export type Pos = "GK" | "DEF" | "MID" | "FWD";
export interface Fixture { gw: number; opp: string; home: boolean; fdr: number }
export interface SquadPlayer {
  id: number; name: string; pos: Pos; club: string; price: number; sell: number;
  form: number; owned: number; xpts?: number; xpts_horizon?: number; fixtures: Fixture[];
}
export interface Named { id: number; name: string }
export interface Recommendation {
  gw: number; mode: string; captain: Named; vice: Named; captain_why: string;
  xi: Named[]; bench: Named[]; transfers: { out: Named; in: Named; gain?: number; hit?: boolean }[]; transfer_note: string;
  /** The same choices for the squad as it stands, when the call includes a transfer not yet made. */
  current?: { xi: Named[]; bench: Named[]; captain: Named | null; vice: Named | null } | null;
}
export interface Availability {
  id: number; name: string; club: string; pos: Pos; status: string; chance: number | null;
  news: string; news_date: string; minutes: number[]; starts: number; matches: number; p_play: number;
}
export interface OutsidePlayer {
  id: number; name: string; team_goals: number | null; clean_sheet: number | null;
  to_score: number | null; set_pieces: Record<string, number>;
}
export interface Match {
  home: string; away: string; date: string;
  home_goals: number; away_goals: number; home_cs: number; away_cs: number;
}
export interface TitleRow { entry: number; name: string; total: number; win: number; top2: number; projected: number; edge_per_gw: number }
export interface PlanMove { gw: number; out: { id: number; name: string; club: string }; in: { id: number; name: string; club: string; price: number }; is_hit: boolean }
export interface Brief {
  date: string; written: string; gw: number; deadline: string;
  dial: { mode: string; behind: number; left: number; gloss: string };
  facts?: { applied: { player: string; start: number; model: number; before: number; after: number; source: string; date: string; skipped?: string }[]; ignored: string[] };
  squad_state: { free_transfers: number; bank: number; chips: string[]; squad_sell: number };
  recommendation: Recommendation;
  chips?: { weeks: number[]; expires_after: number; new_set: number | null; chips: { chip: string; play_gw: number | null; play_now: boolean; consider_gw: number | null; why: string; gains: Record<string, number> }[] } | null;
  free_hit?: { play_gw: number; play_now: boolean; why: string; weeks: { gw: number; own: number; free_hit: number; gain: number }[] };
  title_race?: { win: number; top2: number; margin: { p10: number; p50: number; p90: number }; sims: number; table: TitleRow[] };
  outside?: { matches: Match[]; squad: OutsidePlayer[]; top_scorers: { name: string; club: string; to_score: number }[] };
  availability?: { squad: Availability[]; flagged: Availability[] };
  squad: SquadPlayer[];
  plans?: Record<string, { moves: PlanMove[]; summary: string }>;
  shortlists?: Shortlist[];
  incoming?: SquadPlayer[];
}
export interface ShortPlayer { id: number; name: string; pos: Pos; club: string; price: number; owned: number; form: number; score: number; fixtures: Fixture[] }
export interface Shortlist {
  out: ShortPlayer & { sell: number; status: string; news: string };
  budget: number; ranked_by: string;
  options: (ShortPlayer & { gain: number })[];
}
export interface StaffNote { who: "coach" | "scout" | "gaffer" | "analyst" | "quant"; when: string; about: string; text: string; url?: string }

export const dataDir = () => process.env.FPLD_DATA ?? path.join(/*turbopackIgnore: true*/ process.cwd(), "..", "data");

function read(file: string): string | null {
  try { return readFileSync(path.join(dataDir(), file), "utf8"); } catch { return null; }
}
function json<T>(file: string): T | null {
  const text = read(file);
  if (text === null) return null;
  try { return JSON.parse(text) as T; } catch { return null; }
}

export function loadBrief(): Brief | null { return json<Brief>("brief.json"); }
export function loadReview(): string | null { return read(path.join("briefs", "review-latest.md")); }
/** Staff commentary. The daily run does not write this file yet, so it is usually absent. */
export function loadStaffNotes(): StaffNote[] { return json<StaffNote[]>("staff_notes.json") ?? []; }
export function teamId(): number | null {
  try {
    const cfg = JSON.parse(readFileSync(path.join(dataDir(), "..", "config.json"), "utf8")) as { team_id?: number };
    return cfg.team_id ?? null;
  } catch { return null; }
}

// Player id -> address of his pixel portrait, for the portraits scripts/portraits.mjs has built.
// A player without one is simply absent, and the app draws his club shirt instead.
export function loadPortraits(): Record<number, string> {
  const players = json<Record<string, { code?: number | null; club?: string }>>("players.json") ?? {};
  const dir = path.join(/*turbopackIgnore: true*/ process.cwd(), "public", "portraits");
  const out: Record<number, string> = {};
  for (const [id, p] of Object.entries(players)) {
    const file = `${p.code}-${p.club}.png`;   // the club is in the name, so a transferred player is redrawn in his new shirt
    if (p.code && existsSync(path.join(dir, file))) out[Number(id)] = `${process.env.FPLD_BASE_PATH || ""}/portraits/${file}`;
  }
  return out;
}
