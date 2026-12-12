// The line-up as state, and the three things a manager can do to it. Pure, so the rules are tested.
import type { Pos } from "./brief";

export interface Lineup { xi: string[]; bench: string[]; captain: string; vice: string }
export type PosOf = (name: string) => Pos;
export type Result = { ok: true; lineup: Lineup; message: string } | { ok: false; message: string };

const ORDER: Record<Pos, number> = { GK: 0, DEF: 1, MID: 2, FWD: 3 };
const count = (xi: string[], pos: Pos, posOf: PosOf) => xi.filter((n) => posOf(n) === pos).length;

/** FPL's formation rule: one keeper, at least three defenders, two midfielders and one forward. */
export function legal(xi: string[], posOf: PosOf): boolean {
  return xi.length === 11 && count(xi, "GK", posOf) === 1 && count(xi, "DEF", posOf) >= 3
    && count(xi, "MID", posOf) >= 2 && count(xi, "FWD", posOf) >= 1;
}

export function formation(xi: string[], posOf: PosOf): string {
  return `${count(xi, "DEF", posOf)}-${count(xi, "MID", posOf)}-${count(xi, "FWD", posOf)}`;
}

/** Expected points of the XI, with the captain counted twice. */
export function expected(l: Lineup, xpts: (name: string) => number): number {
  return l.xi.reduce((t, n) => t + xpts(n), 0) + xpts(l.captain);
}

export function swap(l: Lineup, a: string, b: string, posOf: PosOf): Result {
  const xi = [...l.xi], bench = [...l.bench];
  const ia = xi.indexOf(a), ib = xi.indexOf(b), ja = bench.indexOf(a), jb = bench.indexOf(b);
  if (a === b || (ia < 0 && ja < 0) || (ib < 0 && jb < 0)) return { ok: false, message: "Pick two different players from the squad." };
  if (ia >= 0 && ib >= 0) return { ok: false, message: "Both are already in the XI." };
  let { captain, vice } = l;
  if (ja >= 0 && jb >= 0) { bench[ja] = b; bench[jb] = a; }
  else {
    const out = ia >= 0 ? a : b, inn = ia >= 0 ? b : a;
    xi[xi.indexOf(out)] = inn; bench[bench.indexOf(inn)] = out;
    if (!legal(xi, posOf)) return { ok: false, message: "Not a legal formation: one keeper, at least three defenders, two midfielders and one forward." };
    if (captain === out) captain = inn;
    if (vice === out) vice = inn;
    xi.sort((x, y) => ORDER[posOf(x)] - ORDER[posOf(y)]);
  }
  return { ok: true, lineup: { xi, bench, captain, vice }, message: `${a} and ${b} swapped.` };
}

export function armband(l: Lineup, name: string, role: "captain" | "vice"): Result {
  if (!l.xi.includes(name)) return { ok: false, message: "He is on the bench. Bring him into the XI first." };
  const other = role === "captain" ? "vice" : "captain";
  const next: Lineup = { ...l, [role]: name };
  if (l[other] === name) next[other] = l[role];
  return { ok: true, lineup: next, message: `${name} is ${role === "captain" ? "captain" : "vice-captain"}.` };
}
