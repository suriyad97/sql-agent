import { describe, expect, it } from "vitest";
import { when } from "./Sidebar";

describe("when", () => {
  const now = new Date(2026, 11, 2, 15, 0); // 2 Dec 2026, 15:00 local time

  it("shows only the time for today", () => {
    expect(when(new Date(2026, 11, 2, 9, 5).toISOString(), now)).toMatch(/09:05|9:05/);
  });

  it("shows the day for earlier dates, and the year only when it differs", () => {
    expect(when(new Date(2026, 10, 20, 9, 5).toISOString(), now)).toMatch(/20/);
    expect(when(new Date(2026, 10, 20, 9, 5).toISOString(), now)).not.toMatch(/2026/);
    expect(when(new Date(2025, 10, 20, 9, 5).toISOString(), now)).toMatch(/2025/);
  });

  it("returns nothing for a bad date", () => {
    expect(when("not a date", now)).toBe("");
  });
});
