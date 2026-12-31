// Open generated HTML (invoices, quotes, forms, previews) in a new tab for viewing/printing.
//
// The HTML is built from user-entered data and admin-authored templates, so it is never
// written into a window on our origin directly. It is loaded from a Blob URL with a
// Content-Security-Policy that forbids scripts, plugins, forms and <base>; any <script>
// in the markup is also removed. Printing is triggered from here, not from inline script.

const CSP = [
  "default-src 'none'",
  "script-src 'none'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
  "img-src data: https: http:",
  "style-src 'unsafe-inline'",
  "font-src data: https:",
].join("; ");

export function prepareHtml(html) {
  const stripped = String(html ?? "").replace(/<script\b[\s\S]*?<\/script\s*>/gi, "");
  const meta = `<meta http-equiv="Content-Security-Policy" content="${CSP}">`;
  const head = /<head(\s[^>]*)?>/i;   // not <header>: a CSP <meta> outside <head> is ignored
  return head.test(stripped)
    ? stripped.replace(head, m => `${m}${meta}`)
    : `<!doctype html><html><head><meta charset="utf-8">${meta}</head><body>${stripped}</body></html>`;
}

// Returns the opened window, or null when the browser blocked the popup.
export function openHtmlWindow(html, { print = false } = {}) {
  const url = URL.createObjectURL(new Blob([prepareHtml(html)], { type: "text/html" }));
  const win = window.open(url, "_blank");
  if (!win) { URL.revokeObjectURL(url); return null; }
  try { win.opener = null; } catch { /* cross-origin already */ }
  if (print) win.addEventListener("load", () => { try { win.print(); } catch { /* user closed it */ } });
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return win;
}
