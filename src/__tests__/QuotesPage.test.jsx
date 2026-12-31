import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { vi } from "vitest";
import QuotesPage, { QuoteEditorRoute, QuoteEditor } from "../QuotesPage.jsx";

vi.mock("../api/quotes.js", () => ({
  listQuotes: vi.fn().mockResolvedValue({
    items: [{ id: "QUO-2026-00001", client_name: "Acme Corp", project_name: "Office Network Upgrade", status: "Draft",
      issue_date: "2026-06-01", expiry_date: null, total: 100 }],
    total: 1,
  }),
  getQuote: vi.fn().mockResolvedValue({
    id: "QUO-2026-00042", client_id: null, client_name: "Acme Corp",
    client_email: "", client_address: "", project_name: "Office Network Upgrade", status: "Draft", issue_date: "2026-06-01",
    expiry_date: "", notes: "", tax_rate: 0, subtotal: 100, tax_amount: 0, total: 100,
    converted_invoice_id: null, lines: [],
  }),
  createQuote: vi.fn(), updateQuote: vi.fn(), deleteQuote: vi.fn(),
  setQuoteStatus: vi.fn(), convertQuoteToInvoice: vi.fn(), sendQuoteEmail: vi.fn(),
  quotePdfUrl: vi.fn((id) => `/quotes/${id}/pdf`),
}));
vi.mock("../api/clients.js", () => ({ listClients: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/materials.js", () => ({ listMaterials: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/client.js", () => ({ openPdfWithAuth: vi.fn() }));

import { getQuote, listQuotes, sendQuoteEmail, updateQuote } from "../api/quotes.js";

const noop = () => {};

test("saving a draft keeps the ticket it was written for", async () => {
  const quote = {
    id: "QUO-2026-00007", ticket_id: "TKT-2026-00003", client_id: null, client_name: "Acme Corp", client_email: "",
    client_address: "", project_name: "", status: "Draft", issue_date: "2026-06-01", expiry_date: null, notes: "",
    tax_rate: 0, lines: [{ description: "Work", item_type: "Labor", qty: 1, unit_price: 10, amount: 10 }],
  };
  updateQuote.mockResolvedValueOnce(quote);
  const { container } = render(
    <MemoryRouter><QuoteEditor quote={quote} onSave={noop} onCancel={noop} showToast={noop} /></MemoryRouter>
  );
  fireEvent.submit(container.querySelector("form"));
  await waitFor(() => expect(updateQuote).toHaveBeenCalledWith(quote.id, expect.objectContaining({ ticket_id: "TKT-2026-00003" })));
});

test("quote list renders rows from the API", async () => {
  render(
    <MemoryRouter initialEntries={["/quotes"]}>
      <QuotesPage showToast={noop} />
    </MemoryRouter>
  );
  expect(await screen.findByText("QUO-2026-00001")).toBeInTheDocument();
  expect(screen.getByText("Acme Corp")).toBeInTheDocument();
  expect(screen.getByText("Office Network Upgrade")).toBeInTheDocument();
});

test("defaults to the Active status filter on load, not All", async () => {
  render(
    <MemoryRouter initialEntries={["/quotes"]}>
      <QuotesPage showToast={noop} />
    </MemoryRouter>
  );
  await screen.findByText("QUO-2026-00001");

  expect(listQuotes).toHaveBeenCalledWith(expect.objectContaining({ status: "Active" }));
  const activeButton = screen.getByText("Active");
  expect(activeButton.style.background).toBe("var(--dispatch-primary)"); // brand.blue — selected pill

  fireEvent.click(screen.getByText("All"));
  expect(listQuotes).toHaveBeenCalledWith(expect.not.objectContaining({ status: expect.anything() }));
});

test("/quotes/new renders the create form (no fetch)", async () => {
  render(
    <MemoryRouter initialEntries={["/quotes/new"]}>
      <Routes>
        <Route path="/quotes/new" element={<QuoteEditorRoute showToast={noop} />} />
      </Routes>
    </MemoryRouter>
  );
  expect(await screen.findByText("New Quote")).toBeInTheDocument();
  expect(screen.getByText("Create Quote")).toBeInTheDocument();
  expect(getQuote).not.toHaveBeenCalled();
});

test("/quotes/:id fetches and renders the quote", async () => {
  render(
    <MemoryRouter initialEntries={["/quotes/QUO-2026-00042"]}>
      <Routes>
        <Route path="/quotes/:quoteId" element={<QuoteEditorRoute showToast={noop} />} />
      </Routes>
    </MemoryRouter>
  );
  expect(await screen.findByText("Quote QUO-2026-00042")).toBeInTheDocument();
  expect(getQuote).toHaveBeenCalledWith("QUO-2026-00042");
});

test("/quotes/:id populates the Project Name field from the fetched quote", async () => {
  render(
    <MemoryRouter initialEntries={["/quotes/QUO-2026-00042"]}>
      <Routes>
        <Route path="/quotes/:quoteId" element={<QuoteEditorRoute showToast={noop} />} />
      </Routes>
    </MemoryRouter>
  );
  expect(await screen.findByDisplayValue("Office Network Upgrade")).toBeInTheDocument();
});

describe("Service line type", () => {
  const businessClient = { id: 1, name: "Acme Corp", company: "Acme Corp", client_type: "business", email: "", address: "" };

  test("switching a line to Service shows a type-to-search input", () => {
    render(<QuoteEditor clients={[businessClient]} onSave={noop} onCancel={noop} showToast={noop} />);
    fireEvent.change(screen.getByDisplayValue("Labor"), { target: { value: "Service" } });
    expect(screen.getByPlaceholderText("Search services…")).toBeInTheDocument();
  });

  test("typing shows matching catalogue entries with a preview price", async () => {
    render(<QuoteEditor clients={[businessClient]} onSave={noop} onCancel={noop} showToast={noop} />);
    fireEvent.change(screen.getByDisplayValue("Labor"), { target: { value: "Service" } });

    const descInput = screen.getByPlaceholderText("Search services…");
    fireEvent.change(descInput, { target: { value: "Server Health" } });
    fireEvent.focus(descInput);

    expect(await screen.findByText("Server Health Check")).toBeInTheDocument();
  });

  test("picking a flat-fee service autofills qty/unit_price/amount", async () => {
    render(<QuoteEditor clients={[businessClient]} onSave={noop} onCancel={noop} showToast={noop} />);
    fireEvent.change(screen.getByDisplayValue("Labor"), { target: { value: "Service" } });

    const descInput = screen.getByPlaceholderText("Search services…");
    fireEvent.change(descInput, { target: { value: "IT Health Check" } });
    fireEvent.focus(descInput);

    const match = await screen.findByText("IT Health Check");
    fireEvent.mouseDown(match);

    await waitFor(() => expect(descInput.value).toBe("IT Health Check"));
    expect(screen.getAllByText("250.00", { exact: false }).length).toBeGreaterThan(0);
  });
});

test("a failed send shows the reason from the server", async () => {
  sendQuoteEmail.mockRejectedValueOnce({ response: { data: { detail: "Quote not sent: the mail server could not be reached" } } });
  const showToast = vi.fn();
  render(
    <MemoryRouter initialEntries={["/quotes/QUO-2026-00042"]}>
      <Routes>
        <Route path="/quotes/:quoteId" element={<QuoteEditorRoute showToast={showToast} />} />
      </Routes>
    </MemoryRouter>
  );
  fireEvent.click(await screen.findByText("✉ Send"));
  // the dialog's field; the form behind it has one with the same placeholder
  fireEvent.change(screen.getAllByPlaceholderText("client@example.com")[0], { target: { value: "c@example.com" } });
  fireEvent.click(screen.getByText("Send Quote"));
  await waitFor(() => expect(showToast).toHaveBeenCalledWith("Quote not sent: the mail server could not be reached", "err"));
});

test("a quote with unsaved edits is not sent or printed: the saved version would go out", async () => {
  const showToast = vi.fn();
  render(
    <MemoryRouter initialEntries={["/quotes/QUO-2026-00042"]}>
      <Routes><Route path="/quotes/:quoteId" element={<QuoteEditorRoute showToast={showToast} />} /></Routes>
    </MemoryRouter>
  );
  fireEvent.change(await screen.findByDisplayValue("Office Network Upgrade"), { target: { value: "Bigger upgrade" } });
  fireEvent.click(screen.getByText("✉ Send"));
  fireEvent.click(screen.getByText("⬇ PDF"));

  expect(screen.queryByText("Send Quote")).not.toBeInTheDocument();
  expect(showToast).toHaveBeenCalledTimes(2);
  expect(showToast).toHaveBeenCalledWith("You have unsaved changes. Save them first.", "err");

  fireEvent.change(screen.getByDisplayValue("Bigger upgrade"), { target: { value: "Office Network Upgrade" } });
  fireEvent.click(screen.getByText("✉ Send"));
  expect(await screen.findByText("Send Quote")).toBeInTheDocument();
});
