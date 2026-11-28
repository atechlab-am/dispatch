import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import SectionTabs, { sectionFor, sectionForExact } from "../SectionTabs.jsx";

const SECTIONS = [
  { key: "tickets", tabs: [{ path: "/tickets", label: "Tickets" }, { path: "/schedule", label: "Schedule" }, { path: "/recurring", label: "Recurring" }] },
  { key: "billing", tabs: [{ path: "/invoices", label: "Invoices" }, { path: "/quotes", label: "Quotes" }] },
];

describe("sectionFor / sectionForExact", () => {
  it("exact match only on list pages", () => {
    expect(sectionForExact("/schedule", SECTIONS)?.key).toBe("tickets");
    expect(sectionForExact("/tickets/TKT-1", SECTIONS)).toBeNull();
    expect(sectionForExact("/invoices/new", SECTIONS)).toBeNull();
  });
  it("sectionFor also owns detail routes", () => {
    expect(sectionFor("/tickets/TKT-1", SECTIONS)?.key).toBe("tickets");
    expect(sectionFor("/invoices/new", SECTIONS)?.key).toBe("billing");
    expect(sectionFor("/ticketsx", SECTIONS)).toBeNull();
    expect(sectionFor("/reports", SECTIONS)).toBeNull();
  });
});

describe("SectionTabs", () => {
  it("renders tabs and marks the current one selected", () => {
    render(<SectionTabs tabs={SECTIONS[0].tabs} pathname="/schedule" onNavigate={() => {}} primary="#00f" />);
    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(screen.getByRole("tab", { name: "Schedule" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Tickets" })).toHaveAttribute("aria-selected", "false");
  });

  it("navigates when another tab is clicked, not the active one", () => {
    const onNavigate = vi.fn();
    render(<SectionTabs tabs={SECTIONS[0].tabs} pathname="/tickets" onNavigate={onNavigate} primary="#00f" />);
    fireEvent.click(screen.getByRole("tab", { name: "Tickets" }));
    expect(onNavigate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("tab", { name: "Recurring" }));
    expect(onNavigate).toHaveBeenCalledWith("/recurring");
  });

  it("renders nothing for no tabs or a single tab", () => {
    const { container, rerender } = render(<SectionTabs tabs={undefined} pathname="/x" onNavigate={() => {}} primary="#00f" />);
    expect(container).toBeEmptyDOMElement();
    rerender(<SectionTabs tabs={[{ path: "/a", label: "A" }]} pathname="/a" onNavigate={() => {}} primary="#00f" />);
    expect(container).toBeEmptyDOMElement();
  });
});
