import { render, screen, act } from "@testing-library/react";
import { vi } from "vitest";
import useIsMobile, { MOBILE_QUERY } from "../useIsMobile.js";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

function Probe() {
  return <div>{useIsMobile() ? "mobile" : "desktop"}</div>;
}

describe("useIsMobile", () => {
  const original = window.matchMedia;
  afterEach(() => { window.matchMedia = original; });

  test("reports the current match and follows changes", () => {
    let listener;
    const mq = {
      matches: false,
      addEventListener: vi.fn((_, fn) => { listener = fn; }),
      removeEventListener: vi.fn(),
    };
    window.matchMedia = vi.fn().mockReturnValue(mq);
    const { unmount } = render(<Probe />);
    expect(window.matchMedia).toHaveBeenCalledWith(MOBILE_QUERY);
    expect(screen.getByText("desktop")).toBeInTheDocument();

    act(() => { mq.matches = true; listener(); });
    expect(screen.getByText("mobile")).toBeInTheDocument();

    unmount();
    expect(mq.removeEventListener).toHaveBeenCalled();
  });

  test("falls back to desktop when matchMedia is unavailable", () => {
    window.matchMedia = undefined;
    render(<Probe />);
    expect(screen.getByText("desktop")).toBeInTheDocument();
  });

  test("breakpoint matches the CSS", () => {
    const css = readFileSync(resolve(process.cwd(), "src/mobile.css"), "utf8");
    const px = MOBILE_QUERY.match(/(\d+)px/)[1];
    expect(css).toContain(`@media (max-width: ${px}px)`);
  });
});
