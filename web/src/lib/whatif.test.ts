import { describe, expect, it } from "vitest";
import { blocks, question, search, strong, whatIf, type Pick } from "./whatif";

const saka: Pick = { id: 1, name: "Saka", pos: "MID", club: "ARS", price: 10.2, sell: 10.0, xpts: { "16": 5, "17": 4, "18": 6 } };
const palmer: Pick = { id: 2, name: "Palmer", pos: "MID", club: "CHE", price: 10.5, xpts: { "16": 6, "17": 6, "18": 5 } };
const odegaard: Pick = { id: 3, name: "Ødegaard", pos: "MID", club: "ARS", price: 6.7, xpts: { "16": 5.3 } };

describe("what if", () => {
  it("totals each side over the chosen weeks and checks the money", () => {
    const w = whatIf([saka], [palmer], [16, 17], 0.3);
    expect(w.out).toBe(9);
    expect(w.in).toBe(12);
    expect(w.gain).toBe(3);
    expect(w.money).toEqual({ have: 10.3, need: 10.5, fits: false });
    expect(whatIf([saka], [palmer], [16], 0.5).money?.fits).toBe(true);
  });
  it("counts a week with no prediction as zero", () => {
    expect(whatIf([], [odegaard], [16, 17], null).in).toBeCloseTo(5.3);
  });
  it("writes the question with the numbers in it", () => {
    const q = question(whatIf([saka], [palmer], [16, 17, 18], 0.5), "Haaland", "Worth it before the double?");
    expect(q).toBe([
      "Thinking about Saka → Palmer for GW16–18.",
      "Captain: Haaland.",
      "Worth it before the double?",
      "Model xPts GW16–18: Saka 15.0, Palmer 17.0 (+2.0 for the swap).",
      "Money: £10.5m to spend (selling prices plus bank), £10.5m needed.",
    ].join("\n"));
    expect(question(whatIf([], [], [16], 0), null, "  Who starts?  ")).toBe("Who starts?");
  });
  it("finds players without accents and by club", () => {
    expect(search([saka, palmer, odegaard], "odeg").map((p) => p.name)).toEqual(["Ødegaard"]);
    expect(search([saka, palmer, odegaard], "ars").map((p) => p.name)).toEqual(["Saka", "Ødegaard"]);
    expect(search([saka], "s")).toEqual([]);
  });
});

describe("replies", () => {
  it("turns markdown into plain blocks", () => {
    const md = "> **Pep Talk** · Coach\n\n## Verdict\n\nBack the [call](http://x).\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n<!-- fpld-pick {\"c\":1} -->";
    expect(blocks(md)).toEqual([
      { kind: "p", text: "**Pep Talk** · Coach" },
      { kind: "h", text: "Verdict" },
      { kind: "p", text: "Back the call." },
      { kind: "ul", items: ["one", "two"] },
      { kind: "ul", items: ["a · b", "1 · 2"] },
    ]);
    expect(strong("a **b** c")).toEqual([["a ", false], ["b", true], [" c", false]]);
  });
});
