import { render, screen, fireEvent } from "@testing-library/react";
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

import { getInvoice, listInvoices } from "../api/invoices.js";
import { listRecurringInvoices } from "../api/recurringInvoices.js";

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
