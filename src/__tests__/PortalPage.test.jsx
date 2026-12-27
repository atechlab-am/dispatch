import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import PortalPage from "../PortalPage.jsx";

const BUSINESS_A = {
  id: 1, name: "Acme Corp", email: "", phone: "", address: "",
  client_type: "business", company: "Acme Corp", slug: null,
};
const BUSINESS_B = {
  id: 2, name: "Beacon Plumbing", email: "", phone: "", address: "",
  client_type: "business", company: "Beacon Plumbing", slug: null,
};

vi.mock("../api/clients.js", () => ({
  listClients: vi.fn(),
  updateClient: vi.fn(),
}));

vi.mock("../api/portal.js", () => ({
  listPortalAccounts: vi.fn().mockResolvedValue([]),
  createPortalAccount: vi.fn(),
  updatePortalAccount: vi.fn(),
  deletePortalAccount: vi.fn(),
}));

import { listClients, updateClient } from "../api/clients.js";
import { createPortalAccount } from "../api/portal.js";

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <PortalPage showToast={() => {}} />
    </MemoryRouter>
  );
}

test("without a deep-link, companies with no portal activity are hidden by default", async () => {
  listClients.mockResolvedValue([BUSINESS_A, BUSINESS_B]);
  renderAt("/portal");

  expect(await screen.findByText(/No portals configured yet/)).toBeInTheDocument();
  expect(screen.queryByText("Acme Corp")).not.toBeInTheDocument();
});

test("deep-linking with ?search= shows and expands the matching company even with no portal activity yet", async () => {
  listClients.mockResolvedValue([BUSINESS_A, BUSINESS_B]);
  renderAt("/portal?search=Acme%20Corp");

  expect(await screen.findByText("1 entry")).toBeInTheDocument();
  expect(screen.getAllByText("Acme Corp").length).toBeGreaterThan(0);
  expect(screen.queryByText("Beacon Plumbing")).not.toBeInTheDocument();
  // Auto-expanded: its "+ Add Portal User" action should already be visible.
  expect(await screen.findByText("+ Add Portal User")).toBeInTheDocument();
});

test("Add Portal User contact dropdown labels the company's primary (lowest-id) record as the billing email", async () => {
  const primaryContact = { id: 5, name: "Acme Corp", email: "billing@acme.example.com", phone: "", address: "", client_type: "business", company: "Acme Corp", slug: null };
  const namedContact = { id: 9, name: "Jane Smith", email: "jane@acme.example.com", phone: "", address: "", client_type: "business", company: "Acme Corp", slug: null };
  listClients.mockResolvedValue([namedContact, primaryContact]);
  renderAt("/portal?search=Acme%20Corp");

  fireEvent.click(await screen.findByText("+ Add Portal User"));

  const options = await screen.findAllByRole("option");
  const optionTexts = options.map(o => o.textContent);
  expect(optionTexts).toContain("Acme Corp (billing@acme.example.com) — business billing email");
  expect(optionTexts).toContain("Jane Smith (jane@acme.example.com)");
});

test("a residential client can get a portal user", async () => {
  const jane = { id: 7, name: "Jane Doe", email: "jane@example.com", phone: "", address: "", client_type: "residential", company: "", slug: null };
  listClients.mockResolvedValue([jane]);
  createPortalAccount.mockResolvedValue({ id: 1, client_id: 7, name: "Jane Doe", email: "jane@example.com", active: true });
  renderAt("/portal?search=Jane%20Doe");

  fireEvent.click(await screen.findByText("+ Add Portal User"));
  expect(screen.getByDisplayValue("jane@example.com")).toBeInTheDocument();
  fireEvent.change(screen.getByPlaceholderText("Min 8 characters"), { target: { value: "long-enough" } });
  fireEvent.click(screen.getByText("Add"));

  await waitFor(() => expect(createPortalAccount).toHaveBeenCalledWith(
    { name: "Jane Doe", email: "jane@example.com", password: "long-enough", client_id: 7 }));
  expect(screen.getByText("Set URL")).toBeInTheDocument();
});

test("changing the portal URL keeps the client's SLA tier", async () => {
  listClients.mockResolvedValue([{ ...BUSINESS_A, slug: "acme", sla_tier: "gold" }]);
  updateClient.mockResolvedValue({ ...BUSINESS_A, slug: "acme-2", sla_tier: "gold" });
  renderAt("/portal?search=Acme%20Corp");

  fireEvent.click(await screen.findByText("Edit"));
  fireEvent.change(screen.getByDisplayValue("acme"), { target: { value: "acme-2" } });
  fireEvent.click(screen.getByText("Save"));

  await waitFor(() => expect(updateClient).toHaveBeenCalledWith(1, expect.objectContaining({ slug: "acme-2", sla_tier: "gold" })));
});
