import { taxOptions } from "../taxRates.js";

test("a preset rate gives just the presets", () => {
  for (const rate of [0, 0.14975, "0.13", undefined]) expect(taxOptions(rate)).toHaveLength(5);
});

test("a saved rate that is no preset stays visible in the dropdown", () => {
  expect(taxOptions(0.15).at(-1)).toEqual({ label: "Other (15%)", value: 0.15 });
});
