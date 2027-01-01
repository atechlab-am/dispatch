import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import { vi } from "vitest";
import DashboardPage from "../DashboardPage.jsx";

vi.mock("../api/dashboard.js", () => ({
  getDashboard: vi.fn(),
  hideDuplicate: vi.fn(() => Promise.resolve()),
  showDuplicateAgain: vi.fn(() => Promise.resolve()),
}));

import { getDashboard, hideDuplicate, showDuplicateAgain } from "../api/dashboard.js";

const BASE_DATA = {
  stats: [
    { label: "Total Tickets", value: 5, color: "blue" },
    { label: "Active", value: 3, color: "blue" },
    { label: "Resolved / Closed", value: 2, color: "green" },
    { label: "Urgent", value: 0, color: "red" },
    { label: "SLA Breached", value: 0, color: "red" },
    { label: "SLA Warning (< 2h)", value: 0, color: "amber" },
  ],
  funnel: [],
  my_active: [],
  sla_urgent: [],
  recent_open: [],
  lead_stats: [],
  lead_pipeline: [],
  leads_follow_up: [],
};

const LEAD_STATS = [
  { label: "Total Leads", value: 6, color: "blue" },
  { label: "Active Leads", value: 3, color: "blue" },
  { label: "Won", value: 2, color: "green" },
  { label: "Lost", value: 1, color: "red" },
];
const LEAD_PIPELINE = [
  { label: "New", stage: "new", count: 2 },
  { label: "Contacted", stage: "contacted", count: 1 },
  { label: "Qualified", stage: "qualified", count: 0 },
  { label: "Proposal", stage: "proposal", count: 0 },
  { label: "Won", stage: "won", count: 2 },
  { label: "Lost", stage: "lost", count: 1 },
];

const user = { id: 1, name: "Admin User" };

test("renders the funnel widget when funnel data is present and quotes feature is enabled", async () => {
  getDashboard.mockResolvedValue({
    ...BASE_DATA,
    funnel: [
      { label: "Quotes Approved", count: 4 },
      { label: "Tickets Created", count: 3 },
      { label: "Invoices Converted", count: 1 },
    ],
  });
  render(
    <MemoryRouter>
      <DashboardPage user={user} showToast={() => {}} features={{ quotes: true }} />
    </MemoryRouter>
  );

  expect(await screen.findByText("Quote → Ticket → Invoice")).toBeInTheDocument();
  expect(screen.getByText("Quotes Approved")).toBeInTheDocument();
  expect(screen.getByText("Tickets Created")).toBeInTheDocument();
  expect(screen.getByText("Invoices Converted")).toBeInTheDocument();
});

test("hides the funnel widget when funnel data is empty", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, funnel: [] });
  render(
    <MemoryRouter>
      <DashboardPage user={user} showToast={() => {}} features={{ quotes: true }} />
    </MemoryRouter>
  );

  expect(await screen.findByText("Active")).toBeInTheDocument();
  expect(screen.queryByText("Quote → Ticket → Invoice")).not.toBeInTheDocument();
});

test("hides the funnel widget when the quotes feature is disabled, even with funnel data", async () => {
  getDashboard.mockResolvedValue({
    ...BASE_DATA,
    funnel: [
      { label: "Quotes Approved", count: 4 },
      { label: "Tickets Created", count: 3 },
      { label: "Invoices Converted", count: 1 },
    ],
  });
  render(
    <MemoryRouter>
      <DashboardPage user={user} showToast={() => {}} features={{ quotes: false }} />
    </MemoryRouter>
  );

  expect(await screen.findByText("Active")).toBeInTheDocument();
  expect(screen.queryByText("Quote → Ticket → Invoice")).not.toBeInTheDocument();
});

test("clicking + New Project navigates to /projects", async () => {
  getDashboard.mockResolvedValue({
    ...BASE_DATA,
    funnel: [
      { label: "Quotes Approved", count: 4 },
      { label: "Tickets Created", count: 3 },
      { label: "Invoices Converted", count: 1 },
    ],
  });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<DashboardPage user={user} showToast={() => {}} features={{ quotes: true }} />} />
        <Route path="/projects" element={<div>Projects Page</div>} />
      </Routes>
    </MemoryRouter>
  );

  fireEvent.click(await screen.findByText("+ New Project"));
  expect(await screen.findByText("Projects Page")).toBeInTheDocument();
});

test("renders lead stats, pipeline, and follow-up section when leads feature is enabled", async () => {
  getDashboard.mockResolvedValue({
    ...BASE_DATA,
    lead_stats: LEAD_STATS,
    lead_pipeline: LEAD_PIPELINE,
    leads_follow_up: [
      { id: 1, business_name: "Overdue Co", contact_name: "Jane Doe", stage: "contacted", follow_up_date: "2020-01-01", follow_up_scheduled: true },
    ],
  });
  render(
    <MemoryRouter>
      <DashboardPage user={user} showToast={() => {}} features={{ leads: true }} />
    </MemoryRouter>
  );

  expect(await screen.findByText("Leads")).toBeInTheDocument();
  expect(screen.getByText("Total Leads")).toBeInTheDocument();
  expect(screen.getByText("6")).toBeInTheDocument();
  expect(screen.getByText("Pipeline by Stage")).toBeInTheDocument();
  expect(screen.getByText("Overdue Co")).toBeInTheDocument();
});

test("hides the Leads section when there is no lead data", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, lead_stats: [] });
  render(
    <MemoryRouter>
      <DashboardPage user={user} showToast={() => {}} features={{ leads: true }} />
    </MemoryRouter>
  );

  await screen.findByText("Active");
  expect(screen.queryByText("Pipeline by Stage")).not.toBeInTheDocument();
});

test("hides the Leads section when the leads feature is disabled, even with lead data", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, lead_stats: LEAD_STATS, lead_pipeline: LEAD_PIPELINE });
  render(
    <MemoryRouter>
      <DashboardPage user={user} showToast={() => {}} features={{ leads: false }} />
    </MemoryRouter>
  );

  await screen.findByText("Active");
  expect(screen.queryByText("Pipeline by Stage")).not.toBeInTheDocument();
});

test("clicking a lead stat card navigates to /leads", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, lead_stats: LEAD_STATS, lead_pipeline: LEAD_PIPELINE });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<DashboardPage user={user} showToast={() => {}} features={{ leads: true }} />} />
        <Route path="/leads" element={<div>Leads Page</div>} />
      </Routes>
    </MemoryRouter>
  );

  await screen.findByText("Leads");
  fireEvent.click(screen.getByText("Total Leads"));
  expect(await screen.findByText("Leads Page")).toBeInTheDocument();
});


test("headline row shows only the four actionable counts, not lifetime totals", async () => {
  getDashboard.mockResolvedValue(BASE_DATA);
  render(<MemoryRouter><DashboardPage user={user} showToast={() => {}} features={{}} /></MemoryRouter>);
  await screen.findByText("Active");
  expect(screen.getByText("Urgent")).toBeInTheDocument();
  expect(screen.getByText("SLA Breached")).toBeInTheDocument();
  expect(screen.getByText("SLA Warning (< 2h)")).toBeInTheDocument();
  expect(screen.queryByText("Total Tickets")).not.toBeInTheDocument();
  expect(screen.queryByText("Resolved / Closed")).not.toBeInTheDocument();
});

test("charts render the server-provided counts, including Closed and On Hold", async () => {
  getDashboard.mockResolvedValue({
    ...BASE_DATA,
    priority_counts: { Urgent: 7, High: 0, Medium: 0, Low: 0 },
    status_counts: { Open: 1, "In Progress": 0, "Awaiting Client": 0, "On Hold": 4, Resolved: 0, Closed: 9 },
  });
  render(<MemoryRouter><DashboardPage user={user} showToast={() => {}} features={{}} /></MemoryRouter>);
  await screen.findByText("Tickets by Status");
  expect(screen.getByText("Closed")).toBeInTheDocument();
  expect(screen.getByText("9")).toBeInTheDocument();
  expect(screen.getByText("On Hold")).toBeInTheDocument();
  expect(screen.getByText("7")).toBeInTheDocument();
});

test("shows an inline error with Retry when the dashboard fails to load", async () => {
  getDashboard.mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce(BASE_DATA);
  const showToast = vi.fn();
  render(<MemoryRouter><DashboardPage user={user} showToast={showToast} features={{}} /></MemoryRouter>);
  expect(await screen.findByText("Couldn't load the dashboard.")).toBeInTheDocument();
  expect(showToast).toHaveBeenCalledWith("Failed to load dashboard.", "err");
  fireEvent.click(screen.getByText("Retry"));
  expect(await screen.findByText("Active")).toBeInTheDocument();
});

test("stat cards are real buttons (keyboard reachable) when clickable", async () => {
  getDashboard.mockResolvedValue(BASE_DATA);
  const onNavigate = vi.fn();
  render(<MemoryRouter><DashboardPage user={user} showToast={() => {}} onNavigate={onNavigate} features={{}} /></MemoryRouter>);
  const card = (await screen.findByText("SLA Breached")).closest("button");
  expect(card).not.toBeNull();
  fireEvent.click(card);
  expect(onNavigate).toHaveBeenCalled();
  const { quick } = onNavigate.mock.calls[0][0];
  expect(quick.label).toBe("SLA Breached");
  // The click-through filter uses the server's IDs, not a client-side date guess.
  expect(quick.fn({ id: "T-1" })).toBe(false);
});

test("SLA Breached click-through filters by the server's breached IDs", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, sla_breached_ids: ["T-1"], sla_warning_ids: ["T-2"] });
  const onNavigate = vi.fn();
  render(<MemoryRouter><DashboardPage user={user} showToast={() => {}} onNavigate={onNavigate} features={{}} /></MemoryRouter>);
  fireEvent.click((await screen.findByText("SLA Breached")).closest("button"));
  const { quick } = onNavigate.mock.calls[0][0];
  expect(quick.fn({ id: "T-1" })).toBe(true);
  expect(quick.fn({ id: "T-2" })).toBe(false);
});

test("warns about possible duplicates and opens the record", async () => {
  getDashboard.mockResolvedValue({
    ...BASE_DATA,
    duplicates: [{ key: "k1", hidden: false, matched_on: ["name", "phone"], records: [
      { type: "client", id: 7, name: "Cafe Nord", detail: "" }, { type: "lead", id: 3, name: "Cafe & Nord", detail: "" },
    ] }],
  });
  const Where = () => { const l = useLocation(); return <div>at {l.pathname}{l.search}</div>; };
  render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<DashboardPage user={user} showToast={() => {}} features={{}} />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>
  );

  expect(await screen.findByText(/Possible duplicates \(1\)/)).toBeInTheDocument();
  expect(screen.getByText("Same name, phone:")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Client Cafe Nord" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Lead Cafe & Nord" }));
  expect(screen.getByText("at /leads?search=Cafe%20%26%20Nord")).toBeInTheDocument();
});

test("shows no duplicates warning when there are none", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, duplicates: [] });
  render(<MemoryRouter><DashboardPage user={user} showToast={() => {}} features={{}} /></MemoryRouter>);
  expect(await screen.findByText("Active")).toBeInTheDocument();
  expect(screen.queryByText(/Possible duplicates/)).not.toBeInTheDocument();
});

test("an admin can hide a duplicate warning and bring it back", async () => {
  const group = { key: "k1", matched_on: ["phone"], records: [
    { type: "lead", id: 1, name: "Nord A", detail: "" }, { type: "lead", id: 2, name: "Nord B", detail: "" },
  ] };
  getDashboard.mockResolvedValueOnce({ ...BASE_DATA, duplicates: [{ ...group, hidden: false }] })
    .mockResolvedValueOnce({ ...BASE_DATA, duplicates: [{ ...group, hidden: true }] })
    .mockResolvedValue({ ...BASE_DATA, duplicates: [{ ...group, hidden: false }] });
  render(<MemoryRouter><DashboardPage user={{ ...user, role: "admin" }} showToast={() => {}} features={{}} /></MemoryRouter>);

  fireEvent.click(await screen.findByRole("button", { name: "Not a duplicate" }));
  fireEvent.click(await screen.findByRole("button", { name: "Hidden duplicate warnings (1)" }));
  expect(hideDuplicate).toHaveBeenCalledWith("k1");
  expect(screen.queryByText(/Possible duplicates/)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Show again" }));
  expect(await screen.findByText("⚠ Possible duplicates (1)")).toBeInTheDocument();
  expect(showDuplicateAgain).toHaveBeenCalledWith("k1");
});

test("a technician sees the duplicate warning without the hide button", async () => {
  getDashboard.mockResolvedValue({ ...BASE_DATA, duplicates: [{ key: "k1", hidden: false, matched_on: ["name"], records: [
    { type: "lead", id: 1, name: "Nord A", detail: "" }, { type: "lead", id: 2, name: "Nord A", detail: "" },
  ] }] });
  render(<MemoryRouter><DashboardPage user={{ ...user, role: "technician" }} showToast={() => {}} features={{}} /></MemoryRouter>);
  expect(await screen.findByText("⚠ Possible duplicates (1)")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Not a duplicate" })).not.toBeInTheDocument();
});
