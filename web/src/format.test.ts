import { describe, expect, it } from "vitest";
import { pct } from "./format";

describe("pct", () => {
  it("renders a ratio as a percent", () => {
    expect(pct(0.9123)).toBe("91.2%");
  });

  it("renders a missing ratio as an em dash", () => {
    expect(pct(null)).toBe("—");
  });
});
