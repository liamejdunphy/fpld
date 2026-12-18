import { describe, expect, it } from "vitest";
import { countdown } from "./view";

describe("countdown", () => {
  const dl = "2026-12-19T11:00:00Z", at = (iso: string) => Date.parse(iso);
  it("counts hours and minutes inside two days", () => {
    expect(countdown(dl, at("2026-12-18T13:46:00Z"), "SAT 19 DEC 11:00")).toBe("21H 14M");
    expect(countdown(dl, at("2026-12-19T10:15:30Z"), "x")).toBe("44M");
    expect(countdown(dl, at("2026-12-17T11:01:00Z"), "x")).toBe("47H 59M");
  });
  it("gives the date further out, and says when it has passed", () => {
    expect(countdown(dl, at("2026-12-17T11:00:00Z"), "SAT 19 DEC 11:00")).toBe("SAT 19 DEC 11:00");
    expect(countdown(dl, at("2026-12-19T11:00:00Z"), "x")).toBe("CLOSED");
    expect(countdown("not a date", 0, "x")).toBe("x");
  });
});
