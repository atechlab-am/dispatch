export const fmt = (n) => `$${(Number(n) || 0).toFixed(2)}`;

export const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

export const calcServiceTotal = (svc) => {
  if (!svc.serviceId) return 0;
  if (svc.type === "hourly")   return 0;
  if (svc.type === "per_unit") return (svc.rate || 0) * (svc.qty || 1);
  if (svc.type === "flat") {
    let t = svc.base || 0;
    if (svc.extraQty && svc.perUnit) t += svc.extraQty * svc.perUnit;
    return t;
  }
  return 0;
};

export const calcHourTotal = (logs) =>
  logs.reduce((s, l) => s + (parseFloat(l.hours) || 0) * (parseFloat(l.rate) || 0), 0);

export const calcMaterialsTotal = (items) =>
  items.reduce((s, m) => s + (parseFloat(m.qty) || 0) * (parseFloat(m.unitPrice) || 0), 0);

// Money rounded the way the server does it (half a cent goes up). Whole numbers, because 100 * 0.14975
// is a hair under 14.975 in floating point and would show 14.97.
const roundDiv = (n, d) => Math.sign(n) * Math.floor((2 * Math.abs(n) + d) / (2 * d));
export const lineAmount = (qty, price) =>
  roundDiv(Math.round((Number(qty) || 0) * 100) * Math.round((Number(price) || 0) * 100), 100) / 100;
export const taxOn = (subtotal, rate) =>
  roundDiv(Math.round((Number(subtotal) || 0) * 100) * Math.round((Number(rate) || 0) * 100000), 100000) / 100;

// Draft invoice lines for a ticket (editor shape). Mirrors ticket_lines() in backend/app/billing.py.
// Each description starts with [ticket id] so that removing the ticket from the invoice also removes its lines.
export const invoiceLinesFromTicket = (t, travel) => {
  const lines = [];
  const add = (description, qty, unit_price) =>
    lines.push({ description: `[${t.id}] ${description}`.slice(0, 500), qty, unit_price, amount: qty * unit_price });
  t.services.forEach((sv) => {
    const total = calcServiceTotal(sv);
    if (total <= 0) return;
    if (sv.type === "per_unit") add(sv.name || "Service", sv.qty || 1, sv.rate || 0);
    else add(sv.name || "Service", 1, total);
  });
  t.hourLogs.forEach((hl) => {
    const hours = parseFloat(hl.hours) || 0;
    if (hours > 0) add(hl.description || `Labour ${hl.date || localDay(hl.startedAt)}`.trim(), hours, parseFloat(hl.rate) || 0);
  });
  t.materialsUsed.forEach((tm) => {
    const qty = parseFloat(tm.qty) || 0;
    const unitPrice = parseFloat(tm.unitPrice) || 0;
    if (qty * unitPrice > 0) add(tm.name || "Material", qty, unitPrice);
  });
  if (travel?.fee > 0) add(`Travel (${travel.label})`, 1, travel.fee);
  return lines;
};

// Calendar day (YYYY-MM-DD, local time) of a timestamp from the API, or of a Date.
// toISOString() gives the UTC day: after 7 or 8 pm in Quebec that is already tomorrow.
export const localDay = (iso) => (iso ? new Date(iso).toLocaleDateString("en-CA") : "");
