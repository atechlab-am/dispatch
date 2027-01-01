import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { vi } from "vitest";
import InvoicesPage, { InvoiceEditorRoute } from "../InvoicesPage.jsx";

vi.mock("../api/invoices.js", () => ({
  listInvoices: vi.fn().mockResolvedValue({
    items: [{ id: "INV-2026-00001", client_name: "Acme Corp", status: "Draft",
      issue_date: "2026-06-01", due_date: null, total: 100 }],
    total: 1,
  }),
  getInvoice: vi.fn().mockResolvedValue({
    id: "INV-2026-00042", ticket_id: null, client_id: null, client_name: "Acme Corp",
    client_email: "", client_address: "", status: "Draft", issue_date: "2026-06-01",
    due_date: "", notes: "", tax_rate: 0, subtotal: 100, tax_amount: 0, total: 100,
    amount_paid: 0, balance: 100, lines: [], linked_tickets: [],
  }),
  createInvoice: vi.fn(), updateInvoice: vi.fn(), deleteInvoice: vi.fn(),
  listPayments: vi.fn().mockResolvedValue([]),
  recordPayment: vi.fn(), deletePayment: vi.fn(), sendInvoiceEmail: vi.fn(),
  invoicePdfUrl: vi.fn((id) => `/invoices/${id}/pdf`),
  listUnbilledTickets: vi.fn().mockResolvedValue([]),
  listUnbilledTicketsForClient: vi.fn().mockResolvedValue([]),
  attachTickets: vi.fn(), detachTicket: vi.fn(), markTicketsPaid: vi.fn(),
}));
vi.mock("../api/clients.js", () => ({ listClients: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/client.js", () => ({ openPdfWithAuth: vi.fn() }));
vi.mock("../api/recurringInvoices.js", () => ({
  listRecurringInvoices: vi.fn().mockResolvedValue([
    { id: 1, name: "Acme Retainer", active: true, interval: "monthly", client_name: "Acme Corp",
      auto_send: false, next_run: "2026-08-01T00:00:00Z", lines: [] },
  ]),
  getRecurringInvoice: vi.fn(), createRecurringInvoice: vi.fn(),
  updateRecurringInvoice: vi.fn(), deleteRecurringInvoice: vi.fn(),
}));

import { attachTickets, createInvoice, getInvoice, listUnbilledTicketsForClient, listInvoices, listUnbilledTickets, sendInvoiceEmail, updateInvoice } from "../api/invoices.js";
import { createRecurringInvoice, listRecurringInvoices } from "../api/recurringInvoices.js";

const noop = () => {};

test("invoice list renders rows from the API", async () => {
  render(
    <MemoryRouter initialEntries={["/invoices"]}>
      <InvoicesPage showToast={noop} />
    </MemoryRouter>
  );
  expect(await screen.findByText("INV-2026-00001")).toBeInTheDocument();
  expect(screen.getByText("Acme Corp")).toBeInTheDocument();
});

test("defaults to the Active status filter on load, not All", async () => {
  render(
    <MemoryRouter initialEntries={["/invoices"]}>
      <InvoicesPage showToast={noop} />
    </MemoryRouter>
  );
  await screen.findByText("INV-2026-00001");

  expect(listInvoices).toHaveBeenCalledWith(expect.objectContaining({ status: "Active" }));
  const activeButton = screen.getByText("Active");
  expect(activeButton.style.background).toBe("var(--dispatch-primary)"); // brand.blue — selected pill

  fireEvent.click(screen.getByText("All"));
  expect(listInvoices).toHaveBeenCalledWith(expect.not.objectContaining({ status: expect.anything() }));
});

test("/invoices/new renders the create form (no fetch)", async () => {
  render(
    <MemoryRouter initialEntries={["/invoices/new"]}>
      <Routes>
        <Route path="/invoices/new" element={<InvoiceEditorRoute showToast={noop} />} />
      </Routes>
    </MemoryRouter>
  );
  expect(await screen.findByText("New Invoice")).toBeInTheDocument();
  expect(screen.getByText("Create Invoice")).toBeInTheDocument();
  expect(getInvoice).not.toHaveBeenCalled();
});

test("/invoices/:id fetches and renders the invoice", async () => {
  render(
    <MemoryRouter initialEntries={["/invoices/INV-2026-00042"]}>
      <Routes>
        <Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={noop} />} />
      </Routes>
    </MemoryRouter>
  );
  expect(await screen.findByText("Invoice INV-2026-00042")).toBeInTheDocument();
  expect(getInvoice).toHaveBeenCalledWith("INV-2026-00042");
});

test("Recurring tab renders schedules from the API", async () => {
  render(
    <MemoryRouter initialEntries={["/invoices"]}>
      <InvoicesPage showToast={noop} />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByText("Recurring"));

  expect(await screen.findByText("Acme Retainer")).toBeInTheDocument();
  expect(listRecurringInvoices).toHaveBeenCalled();
});

test("Recurring tab is hidden when the recurring_invoicing feature is disabled", async () => {
  render(
    <MemoryRouter initialEntries={["/invoices"]}>
      <InvoicesPage showToast={noop} features={{ recurring_invoicing: false }} />
    </MemoryRouter>
  );
  expect(await screen.findByText("INV-2026-00001")).toBeInTheDocument();
  expect(screen.queryByText("Recurring")).not.toBeInTheDocument();
});

// ─── Admin-only controls (backend returns 403 for technicians) ────────────────

function renderList(isAdmin) {
  return render(
    <MemoryRouter initialEntries={["/invoices"]}>
      <InvoicesPage showToast={noop} isAdmin={isAdmin} />
    </MemoryRouter>
  );
}

function renderEditor(isAdmin) {
  return render(
    <MemoryRouter initialEntries={["/invoices/INV-2026-00042"]}>
      <Routes>
        <Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={noop} isAdmin={isAdmin} />} />
      </Routes>
    </MemoryRouter>
  );
}

test("invoice list shows Delete for admins", async () => {
  renderList(true);
  await screen.findByText("INV-2026-00001");
  expect(screen.getByRole("button", { name: "Delete" })).toBeInTheDocument();
});

test("invoice list hides Delete from technicians but keeps Edit", async () => {
  renderList(false);
  await screen.findByText("INV-2026-00001");
  expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
});

test("payments panel shows Record Payment for admins", async () => {
  renderEditor(true);
  expect(await screen.findByText("+ Record Payment")).toBeInTheDocument();
});

test("payments panel hides Record Payment from technicians", async () => {
  renderEditor(false);
  await screen.findByText("Payments");
  expect(screen.queryByText("+ Record Payment")).not.toBeInTheDocument();
});


// ─── Status select / save errors (server rules: Paid only via payments) ───────

const INVOICE_42 = {
  id: "INV-2026-00042", ticket_id: null, client_id: null, client_name: "Acme Corp",
  client_email: "", client_address: "", status: "Draft", issue_date: "2026-06-01",
  due_date: "", notes: "", tax_rate: 0, subtotal: 100, tax_amount: 0, total: 100,
  amount_paid: 0, balance: 100, lines: [], linked_tickets: [],
};

function renderEditorWith(invoice, showToast = noop) {
  getInvoice.mockResolvedValueOnce(invoice);
  return render(
    <MemoryRouter initialEntries={["/invoices/INV-2026-00042"]}>
      <Routes>
        <Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={showToast} isAdmin />} />
      </Routes>
    </MemoryRouter>
  );
}

const statusOptions = () => {
  const select = screen.getByText("Status").parentElement.querySelector("select");
  return [...select.querySelectorAll("option")].map(o => o.textContent);
};

test("the status select doesn't offer Paid for an unpaid invoice (Paid comes from recording payments)", async () => {
  renderEditorWith({ ...INVOICE_42, status: "Sent" });
  await screen.findByText("Invoice INV-2026-00042");
  expect(statusOptions()).toEqual(["Draft", "Sent", "Void"]);
});

test("a Paid invoice still shows Paid as its current status", async () => {
  renderEditorWith({ ...INVOICE_42, status: "Paid", amount_paid: 100, balance: 0 });
  await screen.findByText("Invoice INV-2026-00042");
  expect(statusOptions()).toEqual(["Draft", "Sent", "Paid", "Void"]);
});

test("a save the server refuses shows the server's reason, not a generic message", async () => {
  updateInvoice.mockRejectedValueOnce({ response: { data: { detail: "A paid invoice can only be voided — delete a payment to reopen it" } } });
  const showToast = vi.fn();
  renderEditorWith({ ...INVOICE_42, status: "Paid", amount_paid: 100, balance: 0 }, showToast);
  await screen.findByText("Invoice INV-2026-00042");
  fireEvent.click(screen.getByRole("button", { name: /Save|Update/i }));
  await waitFor(() => expect(showToast).toHaveBeenCalledWith(
    "A paid invoice can only be voided — delete a payment to reopen it", "err"));
});

test("a non-string validation detail falls back to the generic message", async () => {
  updateInvoice.mockRejectedValueOnce({ response: { data: { detail: [{ loc: ["body", "tax_rate"], msg: "bad" }] } } });
  const showToast = vi.fn();
  renderEditorWith(INVOICE_42, showToast);
  await screen.findByText("Invoice INV-2026-00042");
  fireEvent.click(screen.getByRole("button", { name: /Save|Update/i }));
  await waitFor(() => expect(showToast).toHaveBeenCalledWith("Failed to save invoice.", "err"));
});

test("Recurring tab shows why a schedule was paused", async () => {
  listRecurringInvoices.mockResolvedValueOnce([{
    id: 7, name: "Broken Retainer", active: false, interval: "monthly", client_name: "Acme Corp", auto_send: false,
    next_run: "2026-12-01T00:00:00", lines: [], consecutive_failures: 5, last_error: "RuntimeError: client record is gone",
  }]);
  render(
    <MemoryRouter initialEntries={["/invoices"]}>
      <InvoicesPage showToast={noop} />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByText("Recurring"));

  expect(await screen.findByText("Broken Retainer")).toBeInTheDocument();
  expect(screen.getByText(/Paused after 5 failed runs: RuntimeError: client record is gone/)).toBeInTheDocument();
});

const editInvoice = (showToast = noop) => render(
  <MemoryRouter initialEntries={["/invoices/INV-2026-00042"]}>
    <Routes>
      <Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={showToast} isAdmin />} />
    </Routes>
  </MemoryRouter>
);

test("a failed send shows the reason from the server and keeps the dialog open", async () => {
  sendInvoiceEmail.mockRejectedValueOnce({ response: { data: { detail: "Invoice not sent: email is not set up on this server" } } });
  const showToast = vi.fn();
  editInvoice(showToast);
  fireEvent.click(await screen.findByText("✉ Send"));
  // the dialog's field; the form behind it has one with the same placeholder
  fireEvent.change(screen.getAllByPlaceholderText("client@example.com")[0], { target: { value: "c@example.com" } });
  fireEvent.click(screen.getByText("Send Invoice"));
  await waitFor(() => expect(showToast).toHaveBeenCalledWith("Invoice not sent: email is not set up on this server", "err"));
  expect(screen.getByText("Send Invoice")).toBeInTheDocument();
});

test("adding a ticket to a paid invoice: saving afterwards keeps the reopened status", async () => {
  const base = { id: "INV-2026-00042", ticket_id: null, client_id: null, client_name: "Acme Corp", client_email: "",
    client_address: "", issue_date: "2026-06-01", due_date: "", notes: "", tax_rate: 0, subtotal: 50, tax_amount: 0 };
  getInvoice.mockResolvedValueOnce({ ...base, status: "Paid", total: 50, amount_paid: 50, balance: 0, lines: [], linked_tickets: [] });
  listUnbilledTickets.mockResolvedValueOnce([{ id: "TKT-9", title: "More work", status: "Resolved", created_at: "2026-06-01T00:00:00Z" }]);
  const reopened = { ...base, status: "Sent", total: 150, amount_paid: 50, balance: 100, linked_tickets: [],
    lines: [{ id: 1, description: "[TKT-9] Labour", qty: 1, unit_price: 100, amount: 100 }] };
  attachTickets.mockResolvedValueOnce(reopened);
  updateInvoice.mockResolvedValueOnce(reopened);
  editInvoice();
  fireEvent.click(await screen.findByText("TKT-9"));
  fireEvent.click(await screen.findByText("+ Add 1 Selected"));
  await screen.findByDisplayValue("[TKT-9] Labour");
  fireEvent.click(screen.getByText("Save Changes"));
  await waitFor(() => expect(updateInvoice).toHaveBeenCalledWith("INV-2026-00042", expect.objectContaining({ status: "Sent" })));
});

const INV = (over = {}) => ({
  id: "INV-2026-00042", ticket_id: null, client_id: 1, client_name: "Acme Corp", client_email: "a@example.com",
  client_address: "", status: "Draft", issue_date: "2026-06-01", due_date: "", notes: "", tax_rate: 0,
  subtotal: 100, tax_amount: 0, total: 100, amount_paid: 0, balance: 100,
  lines: [{ description: "Work", qty: 1, unit_price: 100, amount: 100 }], linked_tickets: [], ...over,
});
const open = (path, showToast = noop) => render(
  <MemoryRouter initialEntries={[path]}>
    <Routes>
      <Route path="/invoices" element={<div>the list</div>} />
      <Route path="/invoices/new" element={<InvoiceEditorRoute showToast={showToast} />} />
      <Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={showToast} />} />
    </Routes>
  </MemoryRouter>
);

test("saving after sending keeps the invoice Sent", async () => {
  getInvoice.mockResolvedValueOnce(INV()).mockResolvedValueOnce(INV({ status: "Sent" }));
  sendInvoiceEmail.mockResolvedValue({});
  updateInvoice.mockReset();
  updateInvoice.mockResolvedValue(INV({ status: "Sent" }));
  open("/invoices/INV-2026-00042");

  fireEvent.click(await screen.findByText("✉ Send"));
  fireEvent.click(await screen.findByText("Send Invoice"));
  expect(await screen.findByDisplayValue("Sent")).toBeInTheDocument();
  fireEvent.click(screen.getByText("Save Changes"));

  await waitFor(() => expect(updateInvoice).toHaveBeenCalledWith("INV-2026-00042", expect.objectContaining({ status: "Sent" })));
});

test("tickets can't be added while there are unsaved edits, so these are not lost", async () => {
  getInvoice.mockResolvedValueOnce(INV());
  listUnbilledTickets.mockResolvedValueOnce([{ id: "TKT-1", title: "Fix", created_at: "2026-06-01T00:00:00Z" }]);
  attachTickets.mockReset();
  const showToast = vi.fn();
  open("/invoices/INV-2026-00042", showToast);

  fireEvent.click(await screen.findByText("TKT-1"));
  fireEvent.change(screen.getByDisplayValue("Work"), { target: { value: "More work" } });
  fireEvent.click(screen.getByText("+ Add 1 Selected"));

  expect(attachTickets).not.toHaveBeenCalled();
  expect(showToast).toHaveBeenCalledWith("You have unsaved changes. Save them first.", "err");
  expect(screen.getByDisplayValue("More work")).toBeInTheDocument();
});

test("a new invoice whose tickets can't be attached says so and opens, instead of just 'created'", async () => {
  listUnbilledTicketsForClient.mockResolvedValue([{ id: "TKT-1", title: "Fix", created_at: "2026-06-01T00:00:00Z" }]);
  createInvoice.mockResolvedValue(INV());
  getInvoice.mockResolvedValueOnce(INV());
  attachTickets.mockReset();
  attachTickets.mockRejectedValue({ response: { data: { detail: "Ticket TKT-1 is already billed" } } });
  const showToast = vi.fn();
  open("/invoices/new", showToast);

  fireEvent.change(await screen.findByPlaceholderText("Client name"), { target: { value: "Acme Corp" } });
  fireEvent.click(await screen.findByText("TKT-1"));
  fireEvent.click(screen.getByText("Create Invoice"));

  expect(await screen.findByText("Invoice INV-2026-00042")).toBeInTheDocument();
  expect(screen.getByDisplayValue("Work")).toBeInTheDocument();
  expect(showToast).toHaveBeenCalledTimes(1);
  expect(showToast.mock.calls[0]).toEqual([expect.stringContaining("already billed"), "err"]);
});

test("tickets ticked for one client are dropped when the client changes", async () => {
  listUnbilledTicketsForClient.mockResolvedValue([{ id: "TKT-1", title: "Fix", created_at: "2026-06-01T00:00:00Z" }]);
  open("/invoices/new");
  const name = await screen.findByPlaceholderText("Client name");
  fireEvent.change(name, { target: { value: "Acme Corp" } });
  fireEvent.click(await screen.findByText("TKT-1"));
  expect(screen.getByText(/will be attached/)).toBeInTheDocument();

  fireEvent.change(name, { target: { value: "Beacon" } });
  await waitFor(() => expect(screen.queryByText(/will be attached/)).not.toBeInTheDocument());
});

test("a recurring line with an amount but no text is refused, not dropped", async () => {
  const showToast = vi.fn();
  createRecurringInvoice.mockReset();
  const { listClients } = await import("../api/clients.js");
  listClients.mockResolvedValue([{ id: 1, name: "Acme", email: "a@example.com", address: "" }]);
  render(<MemoryRouter><InvoicesPage showToast={showToast} /></MemoryRouter>);
  fireEvent.click(screen.getByText("Recurring"));
  fireEvent.click(await screen.findByText("+ New Schedule"));
  fireEvent.change(screen.getByPlaceholderText("e.g. Acme Monthly Retainer"), { target: { value: "Retainer" } });
  fireEvent.change(screen.getByDisplayValue("— Select client —"), { target: { value: "1" } });
  fireEvent.change(screen.getByPlaceholderText("Unit price"), { target: { value: "50" } });
  fireEvent.click(screen.getByText("Save"));

  expect(showToast).toHaveBeenCalledWith("Every line with an amount needs a description.", "err");
  expect(createRecurringInvoice).not.toHaveBeenCalled();
});

test("a draft-only recurring invoice can be saved for a client without an email; auto-send cannot", async () => {
  const showToast = vi.fn();
  createRecurringInvoice.mockReset();
  createRecurringInvoice.mockResolvedValue({});
  const { listClients } = await import("../api/clients.js");
  listClients.mockResolvedValue([{ id: 1, name: "Acme", email: "", address: "" }]);
  render(<MemoryRouter><InvoicesPage showToast={showToast} /></MemoryRouter>);
  fireEvent.click(screen.getByText("Recurring"));
  fireEvent.click(await screen.findByText("+ New Schedule"));
  fireEvent.change(screen.getByPlaceholderText("e.g. Acme Monthly Retainer"), { target: { value: "Retainer" } });
  fireEvent.change(screen.getByDisplayValue("— Select client —"), { target: { value: "1" } });
  fireEvent.change(screen.getByPlaceholderText("Description"), { target: { value: "Support" } });

  fireEvent.change(screen.getByDisplayValue("No — save as Draft"), { target: { value: "true" } });
  fireEvent.click(screen.getByText("Save"));
  expect(showToast).toHaveBeenCalledWith(expect.stringMatching(/no email address/), "err");
  expect(createRecurringInvoice).not.toHaveBeenCalled();

  fireEvent.change(screen.getByDisplayValue("Yes — email immediately"), { target: { value: "false" } });
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(createRecurringInvoice).toHaveBeenCalledTimes(1));
});

test("only admins can choose Void for an invoice", async () => {
  const show = (isAdmin) => render(
    <MemoryRouter initialEntries={["/invoices/INV-2026-00042"]}>
      <Routes><Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={noop} isAdmin={isAdmin} />} /></Routes>
    </MemoryRouter>
  );
  const { unmount } = show(false);
  await screen.findByRole("option", { name: "Sent" });
  expect(screen.queryByRole("option", { name: "Void" })).toBeNull();
  unmount();
  show(true);
  expect(await screen.findByRole("option", { name: "Void" })).toBeInTheDocument();
});
