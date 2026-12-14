// Turns the board report the daily run writes as markdown into sections of tables, lists and lines,
// so the Board room can lay it out as panels. Pure, so it is unit-tested.
export type Block =
  | { kind: "table"; head: string[]; rows: string[][] }
  | { kind: "list"; items: string[] }
  | { kind: "line"; text: string }
  | { kind: "note"; text: string };
export interface Section { title: string; blocks: Block[] }
export interface Report { title: string; lead: Block[]; sections: Section[] }

// The pixel faces have no emoji, so the report's arrows become plain marks.
const clean = (s: string) => s.replace(/📈/g, "▲").replace(/📉/g, "▼").replace(/➡️?/g, "=").replace(/[\u{1F300}-\u{1FAFF}\u{FE0F}]/gu, "").trim();
const cells = (line: string) => line.replace(/^\||\|$/g, "").split("|").map((c) => clean(c));

export function parseReport(md: string): Report {
  const out: Report = { title: "", lead: [], sections: [] };
  let blocks = out.lead;
  const last = () => blocks[blocks.length - 1];
  for (const raw of md.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      if (!out.title && h[1].length <= 2) { out.title = clean(h[2]); continue; }
      const s: Section = { title: clean(h[2]), blocks: [] };
      out.sections.push(s); blocks = s.blocks; continue;
    }
    if (line.startsWith("|")) {
      if (/^\|[\s:|-]+\|?$/.test(line)) {                               // the |---| rule under a header
        const t = last();                                                // a rule after data rows: the row above it heads a new table
        if (t?.kind === "table" && t.rows.length) blocks.push({ kind: "table", head: t.rows.pop()!, rows: [] });
        continue;
      }
      const t = last();
      if (t?.kind === "table") t.rows.push(cells(line)); else blocks.push({ kind: "table", head: cells(line), rows: [] });
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      const item = clean(line.replace(/^[-*]\s+/, "")), l = last();
      if (l?.kind === "list") l.items.push(item); else blocks.push({ kind: "list", items: [item] });
      continue;
    }
    if (/^_.*_$/.test(line)) { blocks.push({ kind: "note", text: clean(line.slice(1, -1)) }); continue; }
    blocks.push({ kind: "line", text: clean(line) });
  }
  return out;
}

/** Split "a **b** c" into plain and strong runs. */
export function runs(text: string): { text: string; strong: boolean }[] {
  return text.split("**").map((t, i) => ({ text: t, strong: i % 2 === 1 })).filter((r) => r.text);
}
