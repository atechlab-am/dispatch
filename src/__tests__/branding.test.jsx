import { vi } from "vitest";

vi.mock("../api/branding.js", () => ({
  getBranding: vi.fn().mockRejectedValue(new Error("not configured")),
  updateBranding: vi.fn(),
}));

import { applyThemeVars } from "../branding.jsx";

// jsdom in this test environment doesn't provide a real localStorage — polyfill a
// minimal in-memory version so the legacy-key cleanup can be tested.
if (typeof globalThis.localStorage === "undefined") {
  const store = new Map();
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
    clear: () => store.clear(),
  };
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.style.cssText = "";
  document.documentElement.removeAttribute("data-theme");
});

test("applyThemeVars sets the page palette and font", () => {
  applyThemeVars();
  const root = document.documentElement.style;
  expect(root.getPropertyValue("--dispatch-bg")).toBe("#F4F7FC");
  expect(root.getPropertyValue("--dispatch-surface")).toBe("#FFFFFF");
  expect(root.getPropertyValue("--dispatch-font")).toContain("Inter");
});

test("does not set a data-theme attribute (Office UI removed)", () => {
  applyThemeVars();
  expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
});

test("clears the legacy Office UI preference and ignores it", () => {
  localStorage.setItem("dispatch-theme-mode", "office");
  applyThemeVars();
  expect(localStorage.getItem("dispatch-theme-mode")).toBeNull();
  expect(document.documentElement.style.getPropertyValue("--dispatch-bg")).toBe("#F4F7FC");
});
