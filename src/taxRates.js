const TAX_PRESETS = [
  { label: "No tax (0%)", value: 0 },
  { label: "QC (14.975%)", value: 0.14975 },
  { label: "ON (13%)", value: 0.13 },
  { label: "BC (12%)", value: 0.12 },
  { label: "AB (5% GST)", value: 0.05 },
];

// Choices for a tax dropdown. A saved rate that is not a preset (set through the API, say) gets its
// own entry: otherwise the dropdown shows "No tax" while the totals below it still include tax.
export const taxOptions = (current) => {
  const rate = Number(current || 0);
  if (TAX_PRESETS.some((p) => p.value === rate)) return TAX_PRESETS;
  return [...TAX_PRESETS, { label: `Other (${Number((rate * 100).toFixed(3))}%)`, value: rate }];
};
