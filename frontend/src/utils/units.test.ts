import { describe, expect, it } from "vitest";
import { convertAreaFromSqmAllUnits, formatAreaFromSqm } from "./units";

describe("formatAreaFromSqm", () => {
  it("converts acres, cents, and square yards accurately", () => {
    const conv = convertAreaFromSqmAllUnits(4046.8564224);
    expect(conv.acre).toBeCloseTo(1.0, 5);
    expect(conv.cent).toBeCloseTo(100.0, 3);
    expect(conv.sqyd).toBeCloseTo(4840.0, 2);
  });

  it("formats metric values in m2 and hectares", () => {
    expect(formatAreaFromSqm(6000, "metric")).toBe("6,000 m²");
    expect(formatAreaFromSqm(15000, "metric")).toBe("15,000 m² (1.5 ha)");
  });

  it("formats imperial values in sq ft and acres", () => {
    const out = formatAreaFromSqm(4046.8564224, "imperial");
    expect(out).toContain("43,560 sq ft");
    expect(out).toContain("1 acres");
  });

  it("handles null and non-finite inputs", () => {
    expect(formatAreaFromSqm(null, "metric")).toBe("Not set");
    expect(formatAreaFromSqm(Number.NaN, "imperial")).toBe("Not set");
  });
});
