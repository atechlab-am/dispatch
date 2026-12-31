import { vi } from "vitest";
import { prepareHtml, openHtmlWindow } from "../printWindow.js";

test("removes scripts and injects a script-blocking CSP into <head>", () => {
  const out = prepareHtml("<html><head><title>x</title></head><body>hi<script>alert(1)</script></body></html>");
  expect(out).not.toMatch(/alert\(1\)/);
  expect(out).toMatch(/<head><meta http-equiv="Content-Security-Policy" content="[^"]*script-src 'none'/);
});

test("wraps fragments that have no <head>", () => {
  const out = prepareHtml("<p>fragment</p>");
  expect(out).toMatch(/^<!doctype html>/);
  expect(out).toContain("Content-Security-Policy");
  expect(out).toContain("<p>fragment</p>");
});

test("does not mistake <header> for <head>: the CSP must end up in the head", () => {
  const out = prepareHtml("<body><header>Acme</header><p>hi</p></body>");
  const doc = new DOMParser().parseFromString(out, "text/html");
  expect(doc.head.querySelector('meta[http-equiv="Content-Security-Policy"]')).not.toBeNull();
});

test("returns null and does not throw when the popup is blocked", () => {
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(window, "open").mockReturnValue(null);
  expect(openHtmlWindow("<p>x</p>")).toBeNull();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:x");
});

test("prints from the opener once the document has loaded", () => {
  URL.createObjectURL = vi.fn(() => "blob:y");
  URL.revokeObjectURL = vi.fn();
  const handlers = {};
  const fake = { print: vi.fn(), addEventListener: (e, h) => { handlers[e] = h; } };
  vi.spyOn(window, "open").mockReturnValue(fake);
  openHtmlWindow("<p>x</p>", { print: true });
  expect(fake.print).not.toHaveBeenCalled();
  handlers.load();
  expect(fake.print).toHaveBeenCalled();
  expect(fake.opener).toBeNull();
});
