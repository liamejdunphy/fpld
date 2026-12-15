import { describe, expect, it } from "vitest";
import type { Pos } from "./brief";
import { armband, expected, formation, legal, swap, type Lineup } from "./lineup";
import { fixtureLabel, minutesRisk, ordinal, setPieces, standings } from "./view";

const POS: Record<string, Pos> = {
  Verbruggen: "GK", "De Cuyper": "DEF", "Van Hecke": "DEF", Hill: "DEF", Barnes: "MID", Groß: "MID", "Gibbs-White": "MID", Wirtz: "MID",
  Haaland: "FWD", Isak: "FWD", "N.Jackson": "FWD", Gvardiol: "DEF", Tavernier: "MID", Dasilva: "DEF", Forster: "GK",
};
const X: Record<string, number> = {
  Verbruggen: 3.9, "De Cuyper": 5.0, "Van Hecke": 3.5, Hill: 3.5, Barnes: 4.5, Groß: 4.4, "Gibbs-White": 4.3, Wirtz: 4.1,
  Haaland: 5.4, Isak: 3.9, "N.Jackson": 3.2, Gvardiol: 3.0, Tavernier: 2.9, Dasilva: 2.6, Forster: 0.2,
};
const posOf = (n: string) => POS[n];
const call: Lineup = {
  xi: ["Verbruggen", "De Cuyper", "Van Hecke", "Hill", "Barnes", "Groß", "Gibbs-White", "Wirtz", "Haaland", "Isak", "N.Jackson"],
  bench: ["Gvardiol", "Tavernier", "Dasilva", "Forster"], captain: "Haaland", vice: "De Cuyper",
};

describe("lineup", () => {
  it("reads the call as a legal 3-4-3 worth 51.1", () => {
    expect(legal(call.xi, posOf)).toBe(true);
    expect(formation(call.xi, posOf)).toBe("3-4-3");
    expect(expected(call, (n) => X[n])).toBeCloseTo(51.1, 1);
  });
  it("swaps a forward for a defender into a 4-4-2", () => {
    const r = swap(call, "N.Jackson", "Gvardiol", posOf);
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(formation(r.lineup.xi, posOf)).toBe("4-4-2");
      expect(r.lineup.bench).toContain("N.Jackson");
      expect(expected(r.lineup, (n) => X[n])).toBeCloseTo(50.9, 1);
    }
  });
  it("allows 3-5-2, 5-4-1 and the other FPL shapes", () => {
    const r = swap(call, "N.Jackson", "Tavernier", posOf);
    expect(r.ok && formation(r.lineup.xi, posOf)).toBe("3-5-2");
    const five = swap(call, "Isak", "Gvardiol", posOf);
    const back = five.ok ? swap(five.lineup, "N.Jackson", "Dasilva", posOf) : five;
    expect(back.ok && formation(back.lineup.xi, posOf)).toBe("5-4-1");
  });
  it("refuses a keeper for an outfield player", () => {
    expect(swap(call, "Verbruggen", "Tavernier", posOf).ok).toBe(false);
  });
  it("refuses a swap inside the XI and reorders the bench", () => {
    expect(swap(call, "Haaland", "Isak", posOf).ok).toBe(false);
    const r = swap(call, "Gvardiol", "Dasilva", posOf);
    expect(r.ok && r.lineup.bench).toEqual(["Dasilva", "Tavernier", "Gvardiol", "Forster"]);
  });
  it("hands the armband to whoever replaces the captain", () => {
    const three = { ...call, xi: call.xi.map((n) => (n === "Isak" ? "Tavernier" : n)), bench: ["Gvardiol", "Isak", "Dasilva", "Forster"] };
    const r = swap(three, "Haaland", "Isak", posOf);
    expect(r.ok && r.lineup.captain).toBe("Isak");
  });
  it("moves the armbands", () => {
    const r = armband(call, "De Cuyper", "captain");
    expect(r.ok && [r.lineup.captain, r.lineup.vice]).toEqual(["De Cuyper", "Haaland"]);
    expect(armband(call, "Gvardiol", "captain").ok).toBe(false);
  });
});

describe("view helpers", () => {
  it("flags rotation risks but not a backup keeper", () => {
    expect(minutesRisk({ starts: 3, matches: 6, pos: "DEF" })).toBe(true);
    expect(minutesRisk({ starts: 5, matches: 6, pos: "FWD" })).toBe(false);
    expect(minutesRisk({ starts: 0, matches: 6, pos: "GK" })).toBe(false);
    expect(minutesRisk({ starts: 1, matches: 3, pos: "MID" })).toBe(false);
  });
  it("writes fixtures as (H) and (A)", () => {
    expect(fixtureLabel({ opp: "CHE", home: true })).toBe("CHE (H)");
    expect(fixtureLabel({ opp: "ARS", home: false })).toBe("ARS (A)");
  });
  it("words set-piece duty and ranks", () => {
    expect(setPieces({ pens: 3, "free kicks": 1 })).toBe("Penalties (3rd), Free kicks (1st)");
    expect(setPieces({})).toBe("None");
    expect([1, 2, 3, 4, 11, 22].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "22nd"]);
  });
  it("ranks the league and finds my row", () => {
    const rows = standings([
      { entry: 1, name: "A", total: 811, win: 0.46, top2: 0.78, projected: 2119, edge_per_gw: 2 },
      { entry: 2, name: "B", total: 801, win: 0.38, top2: 0.74, projected: 2111, edge_per_gw: 1.6 },
    ], 2);
    expect(rows[1]).toMatchObject({ rank: 2, gap: -10, mine: true });
  });
});

import { kitFor, numberOutline, FALLBACK } from "./kits";
describe("kits", () => {
  it("gives every club in the brief its own colours", () => {
    for (const c of ["ARS","AVL","BHA","BOU","BRE","CHE","COV","CRY","EVE","FUL","HUL","IPS","LEE","LIV","MCI","MUN","NEW","NFO","SUN","TOT"]) expect(kitFor(c)).not.toBe(FALLBACK);
    expect(kitFor("XXX")).toBe(FALLBACK);
  });
  it("puts keepers in yellow with club trim and outlines numbers on stripes", () => {
    expect(kitFor("BHA", true)).toMatchObject({ body: "#FFD83D", trim: "#0057B8" });
    expect(kitFor("TOT", true).trim).toBe("#132257");
    expect(numberOutline(kitFor("NEW"))).toBe("#000000");
    expect(numberOutline(kitFor("MCI"))).toBeUndefined();
  });
});

import { parseReport, runs } from "./report";
describe("board report", () => {
  const md = "## GW14 board report\n\n**42 pts** (bench 6)\n\n### The league\n\n| | Team | GW |\n|---|---|---|\n| 1 ▲1 | A | 60 |\n| 2 | **B** | 42 |\n\n### Your decisions\n\n**Captain:** Haaland\n- X → Y 📈 +2pts\n- Z → W ➡️ +0pts\n\n_A note._\n";
  it("keeps two tables apart when only a blank line separates them", () => {
    const two = parseReport("## T\n\n### S\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n| C | D |\n|---|---|\n| 3 | 4 |\n");
    const tables = two.sections[0].blocks.filter((b) => b.kind === "table");
    expect(tables.map((t) => (t.kind === "table" ? [t.head, t.rows] : null))).toEqual([[["A", "B"], [["1", "2"]]], [["C", "D"], [["3", "4"]]]]);
  });
  it("splits the markdown into a title, a lead and sections", () => {
    const r = parseReport(md);
    expect(r.title).toBe("GW14 board report");
    expect(r.lead).toEqual([{ kind: "line", text: "**42 pts** (bench 6)" }]);
    expect(r.sections.map((s) => s.title)).toEqual(["The league", "Your decisions"]);
    expect(r.sections[0].blocks[0]).toEqual({ kind: "table", head: ["", "Team", "GW"], rows: [["1 ▲1", "A", "60"], ["2", "**B**", "42"]] });
  });
  it("keeps lists and notes and swaps emoji for plain marks", () => {
    const b = parseReport(md).sections[1].blocks;
    expect(b[1]).toEqual({ kind: "list", items: ["X → Y ▲ +2pts", "Z → W = +0pts"] });
    expect(b[2]).toEqual({ kind: "note", text: "A note." });
    expect(runs("**Captain:** Haaland")).toEqual([{ text: "Captain:", strong: true }, { text: " Haaland", strong: false }]);
  });
});
