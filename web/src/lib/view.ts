// Pure helpers that turn the brief into what the screens show. No I/O, so they are unit-tested.
import type { Availability, Brief, Fixture, OutsidePlayer, Pos, SquadPlayer, TitleRow } from "./brief";

export interface PlayerView {
  id: number; portrait: string | null;
  name: string; pos: Pos; club: string; price: number; sell: number; form: number; owned: number;
  xpts: number; xpts5: number; fixture: string; fixtures: Fixture[];
  minutes: number[]; starts: number; matches: number; play: number | null; minutesRisk: boolean;
  status: string; news: string;
  teamGoals: number | null; cleanSheet: number | null; toScore: number | null; setPieces: string;
}

const DUTY: Record<string, string> = { pens: "Penalties", "free kicks": "Free kicks", corners: "Corners" };
const ORDINAL = ["", "1st", "2nd", "3rd"];

export const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
export const money = (v: number) => `£${v.toFixed(1)}m`;
export const signed = (v: number, digits = 1) => `${v < 0 ? "−" : "+"}${Math.abs(v).toFixed(digits)}`;
/** "CHE (H)" at home, "ARS (A)" away: the way FPL writes a fixture. */
export const fixtureLabel = (f: Pick<Fixture, "opp" | "home">) => `${f.opp} (${f.home ? "H" : "A"})`;

/** Started half or fewer of at least four recent matches; a backup keeper who never plays is not news. */
export function minutesRisk(a: Pick<Availability, "starts" | "matches" | "pos">): boolean {
  if (a.matches < 4) return false;
  if (a.pos === "GK" && a.starts === 0) return false;
  return a.starts <= a.matches / 2;
}

export function setPieces(d: Record<string, number>): string {
  const parts = Object.entries(d).map(([k, n]) => `${DUTY[k] ?? k} (${ORDINAL[n] ?? `${n}th`})`);
  return parts.length ? parts.join(", ") : "None";
}

export function playerViews(brief: Brief, portraits: Record<number, string> = {}): Record<string, PlayerView> {
  const avail = new Map<number, Availability>((brief.availability?.squad ?? []).map((a) => [a.id, a]));
  const odds = new Map<number, OutsidePlayer>((brief.outside?.squad ?? []).map((o) => [o.id, o]));
  const out: Record<string, PlayerView> = {};
  for (const p of [...brief.squad, ...(brief.incoming ?? [])] as SquadPlayer[]) {
    const a = avail.get(p.id), o = odds.get(p.id);
    out[p.name] = {
      id: p.id, portrait: portraits[p.id] ?? null,
      name: p.name, pos: p.pos, club: p.club, price: p.price, sell: p.sell, form: p.form, owned: p.owned,
      xpts: p.xpts ?? 0, xpts5: p.xpts_horizon ?? 0,
      fixture: p.fixtures[0] ? fixtureLabel(p.fixtures[0]) : "—", fixtures: p.fixtures,
      minutes: a?.minutes ?? [], starts: a?.starts ?? 0, matches: a?.matches ?? 0, play: a?.p_play ?? null,
      minutesRisk: a ? minutesRisk(a) : false, status: a?.status ?? "", news: a?.news ?? "",
      teamGoals: o?.team_goals ?? null, cleanSheet: o?.clean_sheet ?? null, toScore: o?.to_score ?? null,
      setPieces: setPieces(o?.set_pieces ?? {}),
    };
  }
  return out;
}

export interface Standing extends TitleRow { rank: number; gap: number; mine: boolean }
export function standings(table: TitleRow[], mine: number | null): Standing[] {
  const top = table[0]?.total ?? 0;
  return table.map((t, i) => ({ ...t, rank: i + 1, gap: t.total - top, mine: t.entry === mine }));
}

export function ordinal(n: number): string {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return `${n}${s[(v - 20) % 10] ?? s[v] ?? s[0]}`;
}

/** "Sat 12 Dec 13:30" in UK time, which is what FPL deadlines are quoted in. */
/** How long is left before a deadline: "2h 05m", "21h 14m"; more than two days away, its date and time; after it, "closed". */
export function countdown(iso: string, now: number, far: string): string {
  const ms = Date.parse(iso) - now;
  if (Number.isNaN(ms)) return far;
  if (ms <= 0) return "CLOSED";
  const mins = Math.floor(ms / 60000);
  if (mins >= 48 * 60) return far;
  const h = Math.floor(mins / 60), m = mins % 60;
  return h ? `${h}H ${String(m).padStart(2, "0")}M` : `${m}M`;
}

export function deadlineLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const f = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
  return f.format(d).replace(",", "").toUpperCase();
}
