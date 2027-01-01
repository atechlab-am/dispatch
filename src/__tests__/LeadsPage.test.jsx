import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import LeadsPage from "../LeadsPage.jsx";

const LEAD_ONE = {
  id: 1, business_name: "Acme Plumbing", title: "Acme Plumbing", industry: "Plumbing",
  address: "1 Main St", area: "Downtown", phone: "555-0100", website: "acmeplumbing.com",
  contact_name: "Jane Doe", contact_email: "jane@acmeplumbing.com", contact_phone: "555-0101",
  stage: "new", source: "other", priority: "high", outreach_channel: null,
  value_estimate: null, lost_reason: "", date_contacted: null, follow_up_date: null,
  notes: "", owner_id: 1, converted_client_id: null,
  created_at: "2026-07-01T00:00:00Z", updated_at: "2026-07-01T00:00:00Z",
};

const LEAD_LOST = {
  ...LEAD_ONE, id: 2, business_name: "Lost Co", stage: "lost", lost_reason: "Went with a competitor",
};

vi.mock("../api/leads.js", () => ({
  listLeads: vi.fn().mockResolvedValue([]),
  deleteLead: vi.fn(),
  bulkUpdateLeads: vi.fn(),
  bulkDeleteLeads: vi.fn(),
  importLeadsCsv: vi.fn(),
  downloadLeadsCsv: vi.fn(),
  downloadLeadsSampleCsv: vi.fn(),
  createLead: vi.fn(),
  updateLead: vi.fn(),
  moveLeadStage: vi.fn(),
  convertLeadToClient: vi.fn(),
  checkLeadDuplicates: vi.fn().mockResolvedValue([]),
  listLeadActivities: vi.fn().mockResolvedValue([]),
  addLeadActivity: vi.fn(),
}));

import { listLeads, deleteLead, bulkDeleteLeads } from "../api/leads.js";

test("renders leads in the Active tab by default, excluding Lost", async () => {
  listLeads.mockResolvedValue([LEAD_ONE, LEAD_LOST]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);

  expect(await screen.findByText("Acme Plumbing")).toBeInTheDocument();
  expect(screen.queryByText("Lost Co")).not.toBeInTheDocument();
});

test("switching to the Lost tab shows lost leads", async () => {
  listLeads.mockResolvedValue([LEAD_ONE, LEAD_LOST]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");

  fireEvent.click(screen.getByText(/Lost \(1\)/));
  expect(await screen.findByText("Lost Co")).toBeInTheDocument();
  expect(screen.queryByText("Acme Plumbing")).not.toBeInTheDocument();
});

test("the All tab shows every lead regardless of stage", async () => {
  listLeads.mockResolvedValue([LEAD_ONE, LEAD_LOST]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");

  fireEvent.click(screen.getByText(/All \(2\)/));
  expect(await screen.findByText("Acme Plumbing")).toBeInTheDocument();
  expect(await screen.findByText("Lost Co")).toBeInTheDocument();
});

test("deleting a lead calls the API and removes it from the table", async () => {
  listLeads.mockResolvedValue([LEAD_ONE]);
  deleteLead.mockResolvedValue();
  window.confirm = vi.fn(() => true);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);

  await screen.findByText("Acme Plumbing");
  fireEvent.click(screen.getByText("Delete"));

  await waitFor(() => expect(deleteLead).toHaveBeenCalledWith(1));
  await waitFor(() => expect(screen.queryByText("Acme Plumbing")).not.toBeInTheDocument());
});

test("bulk selection reveals a bulk-action toolbar and bulk delete works", async () => {
  listLeads.mockResolvedValue([LEAD_ONE]);
  bulkDeleteLeads.mockResolvedValue({ updated: 1 });
  window.confirm = vi.fn(() => true);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);

  await screen.findByText("Acme Plumbing");
  const checkboxes = screen.getAllByRole("checkbox");
  fireEvent.click(checkboxes[1]); // [0] is select-all

  expect(await screen.findByText("1 selected")).toBeInTheDocument();
  fireEvent.click(screen.getByText("Delete Selected"));

  await waitFor(() => expect(bulkDeleteLeads).toHaveBeenCalledWith([1]));
});

test("clicking + New Lead opens the create modal", async () => {
  listLeads.mockResolvedValue([]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await waitFor(() => expect(listLeads).toHaveBeenCalled());

  fireEvent.click(screen.getByText("+ New Lead"));
  expect(await screen.findByText("New Lead")).toBeInTheDocument();
});

test("the table wrapper allows horizontal scrolling instead of squeezing columns to fit", async () => {
  listLeads.mockResolvedValue([LEAD_ONE]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");

  const table = document.querySelector("table");
  const wrapper = table.parentElement;
  expect(wrapper.style.overflowX).toBe("auto");
  // The table must be allowed to exceed the wrapper's width (not width:100%)
  // for the horizontal scrollbar to ever actually appear.
  expect(table.style.width).not.toBe("100%");
});

test("dragging a column's resize handle changes its width", async () => {
  listLeads.mockResolvedValue([LEAD_ONE]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");

  const businessNameHeader = screen.getByText("Business Name").closest("th");
  const initialWidth = businessNameHeader.style.width;
  const handle = businessNameHeader.querySelector("span");

  fireEvent.mouseDown(handle, { clientX: 100 });
  fireEvent.mouseMove(document, { clientX: 220 });
  fireEvent.mouseUp(document);

  expect(businessNameHeader.style.width).not.toBe(initialWidth);
  expect(parseInt(businessNameHeader.style.width, 10)).toBeGreaterThan(parseInt(initialWidth, 10));
});

test("resize handle does not trigger a column sort", async () => {
  listLeads.mockResolvedValue([LEAD_ONE]);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");

  const businessNameHeader = screen.getByText("Business Name").closest("th");
  const handle = businessNameHeader.querySelector("span");

  fireEvent.mouseDown(handle, { clientX: 100 });
  fireEvent.mouseUp(document);
  fireEvent.click(handle);

  expect(screen.queryByText(/Business Name.*[▲▼]/)).not.toBeInTheDocument();
});

test("Export CSV is shown to admins and hidden from technicians (backend export is admin-only)", async () => {
  listLeads.mockResolvedValue([LEAD_ONE]);
  const { unmount } = render(<MemoryRouter><LeadsPage showToast={() => {}} isAdmin /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");
  expect(screen.getByText("↓ Export CSV")).toBeInTheDocument();
  unmount();

  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Acme Plumbing");
  expect(screen.queryByText("↓ Export CSV")).not.toBeInTheDocument();
  expect(screen.getByText("Import CSV")).toBeInTheDocument();
});

// ─── Filters ──────────────────────────────────────────────────────────────────

const iso = (offsetDays) => {
  const d = new Date(new Date().toDateString());
  d.setDate(d.getDate() + offsetDays);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

const FILTER_LEADS = [
  { ...LEAD_ONE, id: 10, business_name: "Alpha Plumbing", industry: "Plumbing", area: "Downtown", priority: "high", source: "referral", outreach_channel: "email", stage: "new", follow_up_date: iso(-2), contact_name: "Ann Lee" },
  { ...LEAD_ONE, id: 11, business_name: "Beta Electric", industry: "Electrical", area: "Uptown", priority: "low", source: "website", outreach_channel: "phone", stage: "contacted", follow_up_date: iso(0), follow_up_scheduled: true, contact_email: "bob@beta.com", contact_name: "Bob" },
  { ...LEAD_ONE, id: 12, business_name: "Gamma Roofing", industry: "Roofing", area: "Downtown", priority: "medium", source: "event", outreach_channel: null, stage: "qualified", follow_up_date: iso(5), notes: "wants a quote", contact_name: "Cy" },
  { ...LEAD_ONE, id: 13, business_name: "Delta HVAC", industry: "Plumbing", area: "Uptown", priority: "high", source: "referral", outreach_channel: "email", stage: "proposal", follow_up_date: null, contact_name: "Di" },
  { ...LEAD_LOST, id: 14, business_name: "Epsilon Lost", industry: "Plumbing", area: "Downtown" },
];

async function renderFilterable() {
  listLeads.mockResolvedValue(FILTER_LEADS);
  render(<MemoryRouter><LeadsPage showToast={() => {}} /></MemoryRouter>);
  await screen.findByText("Alpha Plumbing");
}

const pick = (label, value) => fireEvent.change(screen.getByLabelText(`Filter by ${label}`), { target: { value } });
const shown = () => FILTER_LEADS.filter(l => screen.queryByText(l.business_name)).map(l => l.business_name);

test("search matches business, contact, email and notes, case-insensitively", async () => {
  await renderFilterable();
  const search = screen.getByLabelText("Search leads");

  fireEvent.change(search, { target: { value: "ELECTRIC" } });
  expect(shown()).toEqual(["Beta Electric"]);
  fireEvent.change(search, { target: { value: "bob@beta" } });
  expect(shown()).toEqual(["Beta Electric"]);
  fireEvent.change(search, { target: { value: "a quote" } });
  expect(shown()).toEqual(["Gamma Roofing"]);
});

test("priority, source, outreach and status filters narrow the list and combine", async () => {
  await renderFilterable();
  pick("Priority", "high");
  expect(shown()).toEqual(["Alpha Plumbing", "Delta HVAC"]);
  pick("Source", "referral");
  pick("Outreach", "email");
  expect(shown()).toEqual(["Alpha Plumbing", "Delta HVAC"]);
  pick("Status", "proposal");
  expect(shown()).toEqual(["Delta HVAC"]);
});

test("category and area choices come from the leads in the current tab", async () => {
  await renderFilterable();
  const cats = [...screen.getByLabelText("Filter by Category").querySelectorAll("option")].map(o => o.textContent);
  expect(cats).toEqual(["Category: all", "Electrical", "Plumbing", "Roofing"]);
  pick("Category", "Plumbing");
  expect(shown()).toEqual(["Alpha Plumbing", "Delta HVAC"]);
  pick("Area", "Uptown");
  expect(shown()).toEqual(["Delta HVAC"]);
});

test("follow-up filter: overdue, today, next 7 days, scheduled and none", async () => {
  await renderFilterable();
  pick("Follow-up", "overdue");
  expect(shown()).toEqual(["Alpha Plumbing"]);
  pick("Follow-up", "today");
  expect(shown()).toEqual(["Beta Electric"]);
  pick("Follow-up", "week");
  expect(shown()).toEqual(["Beta Electric", "Gamma Roofing"]);
  pick("Follow-up", "scheduled");
  expect(shown()).toEqual(["Beta Electric"]);
  pick("Follow-up", "none");
  expect(shown()).toEqual(["Delta HVAC"]);
});

test("Clear filters restores the list; an empty result says no leads match", async () => {
  await renderFilterable();
  expect(screen.queryByText(/Clear filters/)).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Search leads"), { target: { value: "zzz-nothing" } });
  expect(await screen.findByText("No leads match these filters.")).toBeInTheDocument();
  expect(screen.getByText(/Showing 0 of 4/)).toBeInTheDocument();

  fireEvent.click(screen.getByText("Clear filters"));
  expect(shown()).toEqual(["Alpha Plumbing", "Beta Electric", "Gamma Roofing", "Delta HVAC"]);
  expect(screen.getByLabelText("Search leads")).toHaveValue("");
});

test("the status filter only offers the stages of the current tab", async () => {
  await renderFilterable();
  const opts = () => [...screen.getByLabelText("Filter by Status").querySelectorAll("option")].map(o => o.textContent);
  expect(opts()).not.toContain("Lost");
  fireEvent.click(screen.getByText(/Lost \(1\)/));
  expect(opts()).toEqual(["Status: all", "Lost"]);
});

test("a selection that a filter hides is dropped", async () => {
  await renderFilterable();
  const boxes = () => screen.getAllByRole("checkbox");
  fireEvent.click(boxes()[1]);                       // first row (Alpha)
  expect(screen.getByText("1 selected")).toBeInTheDocument();
  pick("Priority", "low");                           // Alpha is hidden
  await waitFor(() => expect(screen.queryByText("1 selected")).not.toBeInTheDocument());
});

test("a dashboard link opens the list searched, including lost leads", async () => {
  listLeads.mockResolvedValue([LEAD_ONE, LEAD_LOST]);
  render(<MemoryRouter initialEntries={["/leads?search=Lost%20Co"]}><LeadsPage showToast={() => {}} /></MemoryRouter>);

  expect(await screen.findByText("Lost Co")).toBeInTheDocument();
  expect(screen.queryByText("Acme Plumbing")).not.toBeInTheDocument();
});
