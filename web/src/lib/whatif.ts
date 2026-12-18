/** Speculating on transfers before asking the staff: the model's numbers for
 *  the players you name over the gameweeks you pick, and the question that
 *  carries them. Pure, so it is tested. */

export interface Pick { id: number; name: string; pos: string; club: string; price: number; sell?: number; xpts: Record<string, number> }
export interface WhatIf {
  weeks: number[];
  rows: (Pick & { side: "out" | "in"; total: number; cost: number })[];
  out: number; in: number; gain: number;
  money: { have: number; need: number; fits: boolean } | null;
}

export const total = (p: Pick, weeks: number[]) => weeks.reduce((s, g) => s + (p.xpts[String(g)] ?? 0), 0);

/** Totals for the players going out and coming in over `weeks`, and whether the
 *  money works: what the outgoing sell for plus the bank, against the incoming prices. */
export function whatIf(outs: Pick[], ins: Pick[], weeks: number[], bank: number | null): WhatIf {
  const rows = [
    ...outs.map((p) => ({ ...p, side: "out" as const, total: total(p, weeks), cost: p.sell ?? p.price })),
    ...ins.map((p) => ({ ...p, side: "in" as const, total: total(p, weeks), cost: p.price })),
  ];
  const sum = (side: "out" | "in") => rows.filter((r) => r.side === side).reduce((s, r) => s + r.total, 0);
  const have = outs.reduce((s, p) => s + (p.sell ?? p.price), 0) + (bank ?? 0);
  const need = ins.reduce((s, p) => s + p.price, 0);
  return {
    weeks, rows, out: sum("out"), in: sum("in"), gain: sum("in") - sum("out"),
    money: outs.length || ins.length ? { have: round1(have), need: round1(need), fits: need <= have + 1e-9 } : null,
  };
}

const round1 = (x: number) => Math.round(x * 10) / 10;
export const span = (weeks: number[]) => (weeks.length > 1 ? `GW${weeks[0]}–${weeks[weeks.length - 1]}` : weeks.length ? `GW${weeks[0]}` : "");

/** The question as the staff will read it: what you are thinking, then the model's numbers. */
export function question(w: WhatIf, captain: string | null, text: string): string {
  const outs = w.rows.filter((r) => r.side === "out"), ins = w.rows.filter((r) => r.side === "in");
  const lines: string[] = [];
  if (outs.length || ins.length) {
    const pairs = outs.map((o, i) => `${o.name} → ${ins[i]?.name ?? "?"}`).concat(ins.slice(outs.length).map((p) => `? → ${p.name}`));
    lines.push(`Thinking about ${pairs.join(", ")} for ${span(w.weeks)}.`);
  }
  if (captain) lines.push(`Captain: ${captain}.`);
  if (text.trim()) lines.push(text.trim());
  if (w.rows.length) {
    const each = w.rows.map((r) => `${r.name} ${r.total.toFixed(1)}`).join(", ");
    lines.push(`Model xPts ${span(w.weeks)}: ${each}${outs.length && ins.length ? ` (${w.gain >= 0 ? "+" : ""}${w.gain.toFixed(1)} for the swap)` : ""}.`);
  }
  if (w.money && outs.length && ins.length) {
    lines.push(`Money: £${w.money.have.toFixed(1)}m to spend (selling prices plus bank), £${w.money.need.toFixed(1)}m needed${w.money.fits ? "" : " — short"}.`);
  }
  return lines.join("\n");
}

/** Matching names typed in the search box, accents and case ignored. */
export const fold = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ø/gi, "o").replace(/ß/g, "ss").toLowerCase();
export function search<T extends { name: string; club: string }>(all: T[], q: string, n = 6): T[] {
  const k = fold(q.trim());
  if (k.length < 2) return [];
  return all.filter((p) => fold(p.name).includes(k) || fold(p.club) === k).slice(0, n);
}

/** A staff reply's markdown as plain blocks, for React to draw without
 *  injecting HTML: hidden notes, links and tables are made readable. */
export type Block = { kind: "p" | "h"; text: string } | { kind: "ul"; items: string[] };
export function blocks(md: string): Block[] {
  const clean = md.replace(/<!--[\s\S]*?-->/g, "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
  const out: Block[] = [];
  for (const chunk of clean.split(/\n\s*\n/)) {
    const lines = chunk.split("\n").map((l) => l.replace(/^\s*>\s?/, "")).filter((l) => l.trim() && !/^\s*\|?\s*:?-{3,}/.test(l));
    if (!lines.length) continue;
    if (lines.every((l) => /^\s*([-*]|\d+\.)\s+/.test(l))) {
      out.push({ kind: "ul", items: lines.map((l) => l.replace(/^\s*([-*]|\d+\.)\s+/, "")) });
    } else if (lines.length === 1 && /^#{1,6}\s/.test(lines[0])) {
      out.push({ kind: "h", text: lines[0].replace(/^#+\s*/, "") });
    } else if (lines.every((l) => l.trim().startsWith("|"))) {
      out.push({ kind: "ul", items: lines.map((l) => l.split("|").map((c) => c.trim()).filter(Boolean).join(" · ")) });
    } else {
      out.push({ kind: "p", text: lines.join(" ") });
    }
  }
  return out;
}

/** **bold** runs within a line, as [text, bold] pairs. */
export const strong = (s: string): [string, boolean][] => s.split(/\*\*/).map((t, i) => [t, i % 2 === 1] as [string, boolean]).filter(([t]) => t);
