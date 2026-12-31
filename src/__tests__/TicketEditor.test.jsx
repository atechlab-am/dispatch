import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { vi } from "vitest";

vi.mock("../api/tickets.js", () => ({
  listTickets: vi.fn(), getTicket: vi.fn(), createTicket: vi.fn(),
  updateTicket: vi.fn(), deleteTicket: vi.fn(),
}));
vi.mock("../api/quotes.js", () => ({
  listQuotes: vi.fn(),
  convertQuoteToInvoice: vi.fn(),
}));
vi.mock("../api/comments.js", () => ({
  listComments: vi.fn().mockResolvedValue([]),
  addComment: vi.fn(),
  deleteComment: vi.fn(),
}));
vi.mock("../api/cannedResponses.js", () => ({ listCannedResponses: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/audit.js", () => ({ listTicketAudit: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/config.js", () => ({ getFeatureConfig: vi.fn().mockResolvedValue({}) }));
vi.mock("../api/timer.js", () => ({
  startTimer: vi.fn(), stopTimer: vi.fn(), getActiveTimer: vi.fn().mockResolvedValue(null),
}));
vi.mock("../api/templates.js", () => ({
  listTemplates: vi.fn().mockResolvedValue([]), createTemplate: vi.fn(), deleteTemplate: vi.fn(),
}));
vi.mock("../api/attachments.js", () => ({
  listAttachments: vi.fn().mockResolvedValue([]), uploadAttachment: vi.fn(),
  deleteAttachment: vi.fn(), downloadUrl: vi.fn(),
}));
vi.mock("../api/recurring.js", () => ({
  listRecurring: vi.fn().mockResolvedValue([]), createRecurring: vi.fn(),
  updateRecurring: vi.fn(), deleteRecurring: vi.fn(),
}));
vi.mock("../api/users.js", () => ({ listUsers: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/clients.js", () => ({
  listClients: vi.fn().mockResolvedValue([]), createClient: vi.fn(),
  updateClient: vi.fn(), deleteClient: vi.fn(),
}));
vi.mock("../api/documents.js", () => ({ listDocuments: vi.fn().mockResolvedValue([]), downloadUrl: vi.fn() }));
vi.mock("../api/ticketDocuments.js", () => ({
  listTicketDocuments: vi.fn().mockResolvedValue([]), attachDocument: vi.fn(),
  updateTicketDocument: vi.fn(), detachDocument: vi.fn(),
}));
vi.mock("../api/formTemplates.js", () => ({
  listFormTemplates: vi.fn().mockResolvedValue([]),
  listFormInstances: vi.fn().mockResolvedValue([]),
  createFormInstance: vi.fn(), updateFormInstance: vi.fn(), deleteFormInstance: vi.fn(),
}));
vi.mock("../api/setup.js", () => ({ getSetupStatus: vi.fn().mockResolvedValue({ needs_setup: false }) }));
vi.mock("../api/auth.js", () => ({ me: vi.fn(), logout: vi.fn() }));
vi.mock("../api/client.js", () => ({
  setTokens: vi.fn(), clearTokens: vi.fn(), registerLogoutHandler: vi.fn(),
  hasStoredSession: vi.fn(() => false), downloadWithAuth: vi.fn(),
}));

import { TicketEditor } from "../App.jsx";
import { listQuotes, convertQuoteToInvoice } from "../api/quotes.js";

const baseTicket = () => ({
  id: "TKT-2026-00001",
  createdAt: "2026-07-01",
  createdAtIso: "2026-07-01T00:00:00Z",
  slaResponseDue: null, slaResolutionDue: null, slaPausedAt: null,
  clientId: null, assignedTo: null,
  ticketType: "Request", clientType: "business",
  status: "Open", priority: "Medium",
  clientName: "Acme Corp", clientEmail: "acme@example.com", clientPhone: "", clientAddress: "",
  title: "Quote QUO-2026-00001 approved — work order",
  description: "", internalNotes: "", travelFee: "travel_none",
  workLocation: "on_site", needsScheduling: true,
  billingStatus: "unbilled",
  services: [], hourLogs: [], materialsUsed: [],
});

const APPROVED_QUOTE = {
  id: "QUO-2026-00001", status: "Approved", total: 220, converted_invoice_id: null,
};

beforeEach(() => {
  vi.clearAllMocks();
  listQuotes.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25 });
});

test("does not prompt to convert when saving without a status change into Resolved/Closed", async () => {
  const onSave = vi.fn().mockResolvedValue();
  render(<TicketEditor ticket={baseTicket()} onSave={onSave} showToast={() => {}} />);

  fireEvent.click(screen.getByText("✓ Save Ticket"));

  await waitFor(() => expect(onSave).toHaveBeenCalled());
  expect(listQuotes).not.toHaveBeenCalled();
  expect(screen.queryByText("Convert Quote to Invoice?")).not.toBeInTheDocument();
});

test("does not prompt when transitioning to Resolved with no linked quote", async () => {
  listQuotes.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25 });
  const onSave = vi.fn().mockResolvedValue();
  const ticket = baseTicket();
  render(<TicketEditor ticket={ticket} onSave={onSave} showToast={() => {}} />);

  fireEvent.change(screen.getByDisplayValue("Open"), { target: { value: "Resolved" } });
  fireEvent.click(screen.getByText("✓ Save Ticket"));

  await waitFor(() => expect(listQuotes).toHaveBeenCalledWith({ ticket_id: ticket.id }));
  await waitFor(() => expect(onSave).toHaveBeenCalled());
  expect(screen.queryByText("Convert Quote to Invoice?")).not.toBeInTheDocument();
});

test("prompts to convert when transitioning to Resolved with a linked Approved unconverted quote, and defers the save", async () => {
  listQuotes.mockResolvedValue({ items: [APPROVED_QUOTE], total: 1, page: 1, page_size: 25 });
  const onSave = vi.fn().mockResolvedValue();
  const ticket = baseTicket();
  render(<TicketEditor ticket={ticket} onSave={onSave} showToast={() => {}} />);

  fireEvent.change(screen.getByDisplayValue("Open"), { target: { value: "Resolved" } });
  fireEvent.click(screen.getByText("✓ Save Ticket"));

  expect(await screen.findByText("Convert Quote to Invoice?")).toBeInTheDocument();
  expect(screen.getByText("QUO-2026-00001", { exact: false })).toBeInTheDocument();
  expect(onSave).not.toHaveBeenCalled();
});

test("clicking Convert to Invoice calls convertQuoteToInvoice, then proceeds with the save", async () => {
  listQuotes.mockResolvedValue({ items: [APPROVED_QUOTE], total: 1, page: 1, page_size: 25 });
  convertQuoteToInvoice.mockResolvedValue({ invoice_id: "INV-2026-00001" });
  const onSave = vi.fn().mockResolvedValue();
  const showToast = vi.fn();
  const ticket = baseTicket();
  render(<TicketEditor ticket={ticket} onSave={onSave} showToast={showToast} />);

  fireEvent.change(screen.getByDisplayValue("Open"), { target: { value: "Resolved" } });
  fireEvent.click(screen.getByText("✓ Save Ticket"));
  await screen.findByText("Convert Quote to Invoice?");

  fireEvent.click(screen.getByText("Convert to Invoice"));

  await waitFor(() => expect(convertQuoteToInvoice).toHaveBeenCalledWith("QUO-2026-00001"));
  await waitFor(() => expect(onSave).toHaveBeenCalled());
  expect(showToast).toHaveBeenCalledWith("Converted to invoice INV-2026-00001.", "ok");
  expect(screen.queryByText("Convert Quote to Invoice?")).not.toBeInTheDocument();
});

test("clicking Not now dismisses the prompt and still proceeds with the save", async () => {
  listQuotes.mockResolvedValue({ items: [APPROVED_QUOTE], total: 1, page: 1, page_size: 25 });
  const onSave = vi.fn().mockResolvedValue();
  const ticket = baseTicket();
  render(<TicketEditor ticket={ticket} onSave={onSave} showToast={() => {}} />);

  fireEvent.change(screen.getByDisplayValue("Open"), { target: { value: "Resolved" } });
  fireEvent.click(screen.getByText("✓ Save Ticket"));
  await screen.findByText("Convert Quote to Invoice?");

  fireEvent.click(screen.getByText("Not now"));

  await waitFor(() => expect(onSave).toHaveBeenCalled());
  expect(convertQuoteToInvoice).not.toHaveBeenCalled();
  expect(screen.queryByText("Convert Quote to Invoice?")).not.toBeInTheDocument();
});

describe("Timer elapsed-time display", () => {
  test("shows a small positive elapsed time for a timer started a few seconds ago", async () => {
    const { getActiveTimer } = await import("../api/timer.js");
    // Timestamps from the API end in "Z" (backend/tests/test_times.py guards that).
    const startedAt = new Date(Date.now() - 5000).toISOString();
    getActiveTimer.mockResolvedValueOnce({ id: 1, started_at: startedAt, is_running: true });

    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);

    await waitFor(() => expect(screen.getByText("■ Stop Timer")).toBeInTheDocument());
    const elapsedText = screen.getByText(/^\d{2}:\d{2}:\d{2}$/).textContent;
    const [h, m, s] = elapsedText.split(":").map(Number);
    // Should read as a few seconds elapsed (00:00:0x), never negative/garbled.
    expect(h).toBe(0);
    expect(m).toBe(0);
    expect(s).toBeGreaterThanOrEqual(0);
    expect(s).toBeLessThan(30);
  });

  test("drops the Stop button when someone else has already stopped the timer", async () => {
    const { getActiveTimer, stopTimer } = await import("../api/timer.js");
    getActiveTimer.mockResolvedValueOnce({ id: 1, started_at: new Date().toISOString(), is_running: true });
    stopTimer.mockRejectedValueOnce({ response: { status: 404 } });

    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
    fireEvent.click(await screen.findByText("■ Stop Timer"));

    await waitFor(() => expect(screen.queryByText("■ Stop Timer")).not.toBeInTheDocument());
  });
});

describe("Autosave pending indicator", () => {
  test("shows an immediate 'Unsaved changes' indicator on a header field change, before the debounced autosave fires", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const onSave = vi.fn().mockResolvedValue();
    const ticket = baseTicket();
    render(<TicketEditor ticket={ticket} onSave={onSave} showToast={() => {}} />);

    fireEvent.change(screen.getByDisplayValue("Medium"), { target: { value: "High" } });

    // Immediately after the change (well before the 3s autosave debounce),
    // the pending indicator should already be visible and onSave not yet called.
    expect(await screen.findByText("● Unsaved changes…")).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();

    vi.advanceTimersByTime(3000);
    await vi.waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ priority: "High" }), true));

    vi.useRealTimers();
  });

  test("does not show the pending indicator on initial render with no edits", () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
    expect(screen.queryByText("● Unsaved changes…")).not.toBeInTheDocument();
  });
});

describe("Scheduling section (Work Location / Needs Scheduling)", () => {
  test("defaults to On-Site and Needs Scheduling checked", () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
    expect(screen.getByLabelText("Needs scheduling")).toBeChecked();
  });

  test("picking Remote on a NEW ticket auto-unchecks Needs Scheduling", () => {
    const newTicket = { ...baseTicket(), id: null };
    render(<TicketEditor ticket={newTicket} onSave={vi.fn()} showToast={() => {}} />);

    fireEvent.click(screen.getByText("Remote"));
    expect(screen.getByLabelText("Needs scheduling")).not.toBeChecked();
  });

  test("picking Remote on an EXISTING ticket does not touch Needs Scheduling", () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);

    fireEvent.click(screen.getByText("Remote"));
    // baseTicket() already has id set (existing ticket) and needsScheduling: true —
    // the auto-default rule must only apply at creation time, never on edit.
    expect(screen.getByLabelText("Needs scheduling")).toBeChecked();
  });

  test("manually re-checking Needs Scheduling after picking Remote on a new ticket works normally", () => {
    const newTicket = { ...baseTicket(), id: null };
    render(<TicketEditor ticket={newTicket} onSave={vi.fn()} showToast={() => {}} />);

    fireEvent.click(screen.getByText("Remote"));
    expect(screen.getByLabelText("Needs scheduling")).not.toBeChecked();

    fireEvent.click(screen.getByLabelText("Needs scheduling"));
    expect(screen.getByLabelText("Needs scheduling")).toBeChecked();
  });

  test("saves the chosen work location and needs-scheduling value", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const onSave = vi.fn().mockResolvedValue();
    render(<TicketEditor ticket={baseTicket()} onSave={onSave} showToast={() => {}} />);

    fireEvent.click(screen.getByText("Remote"));
    fireEvent.click(screen.getByLabelText("Needs scheduling")); // uncheck

    vi.advanceTimersByTime(3000);
    await vi.waitFor(() => expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({ workLocation: "remote", needsScheduling: false }), true,
    ));

    vi.useRealTimers();
  });
});

describe("Materials Used section", () => {
  const CATALOG = [
    { id: 1, name: "Cat6 Cable", category: "Networking", description: "", unit_price: 25 },
  ];

  test("renders the section and adds a row via + Add Material", async () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} materials={CATALOG} />);
    expect(screen.getByText("Materials Used")).toBeInTheDocument();

    fireEvent.click(screen.getByText("+ Add Material"));
    expect(screen.getByPlaceholderText(/Search materials or type a name/i)).toBeInTheDocument();
  });

  test("picking a catalog match autofills name and unit price, and rolls into the total", async () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} materials={CATALOG} />);
    fireEvent.click(screen.getByText("+ Add Material"));

    const nameInput = screen.getByPlaceholderText(/Search materials or type a name/i);
    fireEvent.change(nameInput, { target: { value: "Cat6" } });
    fireEvent.focus(nameInput);

    const match = await screen.findByText("Cat6 Cable");
    fireEvent.mouseDown(match);

    await waitFor(() => expect(nameInput.value).toBe("Cat6 Cable"));
    expect(screen.getAllByText("$25.00", { exact: false }).length).toBeGreaterThan(0);
  });

  test("removing a material row drops it from the section", async () => {
    const ticket = { ...baseTicket(), materialsUsed: [{ _id: 1, materialId: 1, name: "Cat6 Cable", unitPrice: 25, qty: 2 }] };
    render(<TicketEditor ticket={ticket} onSave={vi.fn()} showToast={() => {}} materials={CATALOG} />);
    expect(screen.getByDisplayValue("Cat6 Cable")).toBeInTheDocument();

    const removeButtons = screen.getAllByText("×");
    fireEvent.click(removeButtons[removeButtons.length - 1]);

    expect(screen.queryByDisplayValue("Cat6 Cable")).not.toBeInTheDocument();
  });

  test("hides the section when the materials feature is disabled", () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} features={{ materials: false }} />);
    expect(screen.queryByText("Materials Used")).not.toBeInTheDocument();
  });

  test("includes materials subtotal in the Invoice Summary total", async () => {
    const ticket = { ...baseTicket(), materialsUsed: [{ _id: 1, materialId: null, name: "Cat6 Cable", unitPrice: 25, qty: 2 }] };
    render(<TicketEditor ticket={ticket} onSave={vi.fn()} showToast={() => {}} materials={CATALOG} />);
    expect(screen.getByText("Materials")).toBeInTheDocument();
    expect(screen.getAllByText("$50.00").length).toBeGreaterThan(0);
  });
});

describe("Services section", () => {
  test("renders a type-to-search input instead of a dropdown", async () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
    fireEvent.click(screen.getByText("+ Add Service"));
    expect(screen.getByPlaceholderText("Search services…")).toBeInTheDocument();
    expect(screen.queryByText("— Select service —")).not.toBeInTheDocument();
  });

  test("typing shows matching catalogue entries, and picking one autofills the row", async () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
    fireEvent.click(screen.getByText("+ Add Service"));

    const nameInput = screen.getByPlaceholderText("Search services…");
    fireEvent.change(nameInput, { target: { value: "Server Health" } });
    fireEvent.focus(nameInput);

    const match = await screen.findByText("Server Health Check");
    fireEvent.mouseDown(match);

    await waitFor(() => expect(nameInput.value).toBe("Server Health Check"));
    expect(screen.getAllByText("$300.00", { exact: false }).length).toBeGreaterThan(0);
  });

  test("shows no matches for a non-matching search", async () => {
    render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
    fireEvent.click(screen.getByText("+ Add Service"));

    const nameInput = screen.getByPlaceholderText("Search services…");
    fireEvent.change(nameInput, { target: { value: "Nonexistent Service Zzz" } });
    fireEvent.focus(nameInput);

    expect(await screen.findByText("No matches")).toBeInTheDocument();
  });
});

test("Delete Ticket only renders when an onDelete handler is passed (admins only; backend returns 403 otherwise)", () => {
  const { unmount } = render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} onDelete={vi.fn()} showToast={() => {}} />);
  expect(screen.getByText("Delete Ticket")).toBeInTheDocument();
  unmount();

  render(<TicketEditor ticket={baseTicket()} onSave={vi.fn()} showToast={() => {}} />);
  expect(screen.queryByText("Delete Ticket")).not.toBeInTheDocument();
});

describe("Autosave keeps edits safe", () => {
  const fail = (status) => Object.assign(new Error("save failed"), { status });
  const setTitle = (value) => fireEvent.change(screen.getByDisplayValue(/work order|^Edit/), { target: { value } });
  const ticketR1 = () => ({ ...baseTicket(), revision: "r1" });

  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => { window.confirm.mockRestore?.(); vi.useRealTimers(); });
  const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));

  test("a failed autosave is shown, retried by itself, and clears once it works", async () => {
    const onSave = vi.fn().mockRejectedValueOnce(fail(undefined)).mockResolvedValue({ revision: "r2" });
    render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    setTitle("Edit 1");
    await wait(3000);
    expect(screen.getByRole("alert")).toHaveTextContent("Your changes are not saved.");
    await wait(15000);
    expect(onSave).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  test("a rejected change is not retried in a loop, but Try again works", async () => {
    const onSave = vi.fn().mockRejectedValue(fail(422));
    render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    setTitle("Edit 1");
    await wait(60000);
    expect(onSave).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByText("Try again"));
    await wait(0);
    expect(onSave).toHaveBeenCalledTimes(2);
  });

  test("leaving within 3 seconds still saves the edit", async () => {
    const onSave = vi.fn().mockResolvedValue({ revision: "r2" });
    const { unmount } = render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    setTitle("Edit 1");
    unmount();
    await wait(0);
    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ title: "Edit 1" }), true);
  });

  test("leaving without edits saves nothing", async () => {
    const onSave = vi.fn();
    const { unmount } = render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    unmount();
    await wait(5000);
    expect(onSave).not.toHaveBeenCalled();
  });

  test("a save that fails after leaving is reported", async () => {
    const showToast = vi.fn();
    const { unmount } = render(<TicketEditor ticket={ticketR1()} onSave={vi.fn().mockRejectedValue(fail(500))} showToast={showToast} />);
    setTitle("Edit 1");
    unmount();
    await wait(0);
    expect(showToast).toHaveBeenCalledWith(expect.stringContaining("were not saved"), "err");
  });

  test("the back button saves first, and asks before dropping edits that can't be saved", async () => {
    const onBack = vi.fn();
    const onSave = vi.fn().mockRejectedValueOnce(fail(500)).mockRejectedValueOnce(fail(500)).mockResolvedValue({ revision: "r2" });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<TicketEditor ticket={ticketR1()} onSave={onSave} onBack={onBack} showToast={() => {}} />);
    setTitle("Edit 1");
    fireEvent.click(screen.getByLabelText("Back to tickets"));
    await wait(0);
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(onBack).not.toHaveBeenCalled();
    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByLabelText("Back to tickets"));
    await wait(0);
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  test("saves run one at a time, each with the revision of the one before", async () => {
    let finishFirst;
    const onSave = vi.fn()
      .mockImplementationOnce(() => new Promise((res) => { finishFirst = () => res({ revision: "r2" }); }))
      .mockResolvedValue({ revision: "r3" });
    render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    setTitle("Edit 1");
    await wait(3000);
    setTitle("Edit 2");
    await wait(4000);
    expect(onSave).toHaveBeenCalledTimes(1);      // the second waits for the first
    finishFirst();
    await wait(0);
    expect(onSave.mock.calls.map(([v]) => [v.title, v.revision])).toEqual([["Edit 1", "r1"], ["Edit 2", "r2"]]);
  });

  test("a conflict stops autosave until the user chooses to replace the other version", async () => {
    const onSave = vi.fn().mockRejectedValueOnce(fail(409)).mockResolvedValue({ revision: "r9" });
    render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    setTitle("Edit 1");
    await wait(3000);
    expect(screen.getByRole("alert")).toHaveTextContent("changed somewhere else");
    setTitle("Edit 2");
    await wait(30000);
    expect(onSave).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByText("Replace with mine"));
    await wait(0);
    const [value] = onSave.mock.calls[1];
    expect([value.title, value.revision]).toEqual(["Edit 2", undefined]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  test("loading the latest version drops the edits instead of saving them", async () => {
    const onSave = vi.fn().mockRejectedValue(fail(409));
    const onReload = vi.fn().mockResolvedValue(true);
    const { unmount } = render(<TicketEditor ticket={ticketR1()} onSave={onSave} onReload={onReload} showToast={() => {}} />);
    setTitle("Edit 1");
    await wait(3000);
    fireEvent.click(screen.getByText("Load latest version"));
    await wait(0);
    unmount();
    await wait(5000);
    expect(onReload).toHaveBeenCalled();
    expect(onSave).toHaveBeenCalledTimes(1);
  });

  test("an empty title is reported as not saved", async () => {
    const onSave = vi.fn();
    render(<TicketEditor ticket={ticketR1()} onSave={onSave} showToast={() => {}} />);
    setTitle("");
    await wait(3000);
    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("needs a title");
  });

  test("deleting a ticket with unsaved edits does not try to save it afterwards", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const onSave = vi.fn();
    const { unmount } = render(<TicketEditor ticket={ticketR1()} onSave={onSave} onDelete={vi.fn().mockResolvedValue()} showToast={() => {}} />);
    setTitle("Edit 1");
    fireEvent.click(screen.getByText("Delete Ticket"));
    unmount();
    await wait(5000);
    expect(onSave).not.toHaveBeenCalled();
  });
});

// ─── Things that must not be lost or leaked ───────────────────────────────────

const SERVICE = { _id: 1, serviceId: "health_check", name: "IT Health Check", type: "flat", base: 250 };
const HOURS = { _id: 2, date: "2026-07-01", hours: "2", rate: 110, description: "Cabling work" };

test("the client PDF does not contain the internal notes", () => {
  let html = "";
  const open = vi.spyOn(window, "open").mockReturnValue(null);
  vi.stubGlobal("Blob", class { constructor(parts) { html = parts.join(""); } });
  vi.stubGlobal("URL", { createObjectURL: () => "blob:x", revokeObjectURL: () => {} });
  render(<TicketEditor ticket={{ ...baseTicket(), description: "Replace the switch", internalNotes: "pays late, charge extra" }}
    onSave={vi.fn()} showToast={() => {}} />);
  fireEvent.click(screen.getByText(/Export PDF/));
  expect(html).toContain("TKT-2026-00001");
  expect(html).not.toContain("pays late");
  vi.unstubAllGlobals();
  open.mockRestore();
});

test("the client type button keeps the hours, and asks before it removes services", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const onSave = vi.fn().mockResolvedValue();
  render(<TicketEditor ticket={{ ...baseTicket(), services: [SERVICE], hourLogs: [HOURS] }} onSave={onSave} showToast={() => {}} />);
  const saved = async () => {
    onSave.mockClear();
    fireEvent.click(screen.getByText("✓ Save Ticket"));
    await waitFor(() => expect(onSave).toHaveBeenCalled());
    const { clientType, services, hourLogs } = onSave.mock.calls[0][0];
    return [clientType, services.length, hourLogs.length];
  };
  fireEvent.click(screen.getByRole("button", { name: "🏢" })); // already business
  expect(confirm).not.toHaveBeenCalled();
  expect(await saved()).toEqual(["business", 1, 1]);

  fireEvent.click(screen.getByRole("button", { name: "🏠" })); // answered No
  expect(await saved()).toEqual(["business", 1, 1]);

  confirm.mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "🏠" }));
  expect(await saved()).toEqual(["residential", 0, 1]);
  confirm.mockRestore();
});

test("another client without an email does not inherit the previous client's", async () => {
  const onSave = vi.fn().mockResolvedValue();
  const clients = [
    { id: 1, name: "Ann", company: "", client_type: "residential", email: "ann@example.com", phone: "1", address: "A" },
    { id: 2, name: "Bob", company: "", client_type: "residential", email: "", phone: "", address: "" },
  ];
  render(<TicketEditor ticket={{ ...baseTicket(), clientType: "residential", clientId: 1, clientName: "Ann", clientEmail: "ann@example.com", clientPhone: "1", clientAddress: "A" }}
    clients={clients} onSave={onSave} showToast={() => {}} />);
  const picker = screen.getAllByRole("combobox").find(s => [...s.options].some(o => o.value === "2" && /Bob/.test(o.text)));
  fireEvent.change(picker, { target: { value: "2" } });
  fireEvent.click(screen.getByText("✓ Save Ticket"));
  await waitFor(() => expect(onSave).toHaveBeenCalled());
  expect(onSave.mock.calls[0][0]).toMatchObject({ clientId: 2, clientName: "Bob", clientEmail: "", clientPhone: "", clientAddress: "" });
});

test("signing out waits for the last edits to be saved", async () => {
  const { flushAutoSaves } = await import("../useAutoSave.js");
  const onSave = vi.fn().mockResolvedValue({ revision: "2" });
  render(<TicketEditor ticket={baseTicket()} onSave={onSave} showToast={() => {}} />);
  fireEvent.change(screen.getByPlaceholderText("Full details, symptoms, scope…"), { target: { value: "typed just now" } });

  let saved;
  await act(async () => { saved = await flushAutoSaves(); });
  expect(saved).toBe(true);
  expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ description: "typed just now" }), true);

  onSave.mockRejectedValue(Object.assign(new Error("x"), { status: 422 }));
  fireEvent.change(screen.getByPlaceholderText("Full details, symptoms, scope…"), { target: { value: "again" } });
  await act(async () => { saved = await flushAutoSaves(); });
  expect(saved).toBe(false);
});

test("an hour rate of 0 stays 0, and a service outside the price list is announced as not saved", () => {
  const ticket = { ...baseTicket(), hourLogs: [{ _id: 1, date: "2026-07-01", hours: "2", rate: 110, description: "" }],
    services: [{ _id: 1, serviceId: "", name: "Something else", type: "" }] };
  render(<TicketEditor ticket={ticket} onSave={vi.fn()} showToast={() => {}} />);
  fireEvent.change(screen.getByDisplayValue("110"), { target: { value: "0" } });
  expect(screen.getByDisplayValue("0")).toBeInTheDocument();
  expect(screen.queryByDisplayValue("110")).not.toBeInTheDocument();
  expect(screen.getByText(/is not in the price list/)).toBeInTheDocument();
});

test("the SLA panel shows when a ticket was answered, and whether that was late", () => {
  const ticket = { ...baseTicket(), slaResponseDue: "2026-07-01T08:00:00Z", slaResolutionDue: "2999-01-01T00:00:00Z" };
  const { rerender } = render(<TicketEditor key="a" ticket={ticket} onSave={vi.fn()} showToast={() => {}} />);
  expect(screen.getByText("BREACHED")).toBeInTheDocument();
  rerender(<TicketEditor key="b" ticket={{ ...ticket, firstResponseAt: "2026-07-01T07:00:00Z" }} onSave={vi.fn()} showToast={() => {}} />);
  expect(screen.getByText("Responded")).toBeInTheDocument();
  rerender(<TicketEditor key="c" ticket={{ ...ticket, firstResponseAt: "2026-07-01T09:00:00Z" }} onSave={vi.fn()} showToast={() => {}} />);
  expect(screen.getByText("Responded late")).toBeInTheDocument();
});
