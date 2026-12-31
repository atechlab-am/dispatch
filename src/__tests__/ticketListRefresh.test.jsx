import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

vi.mock("../api/setup.js", () => ({ getSetupStatus: vi.fn().mockResolvedValue({ needs_setup: false }) }));
vi.mock("../api/auth.js", () => ({
  me: vi.fn().mockResolvedValue({ id: 1, name: "Tess Tech", role: "technician" }), logout: vi.fn(),
}));
vi.mock("../api/client.js", () => ({
  default: { get: vi.fn().mockResolvedValue({ data: [] }) },
  setTokens: vi.fn(), clearTokens: vi.fn(), registerLogoutHandler: vi.fn(), downloadWithAuth: vi.fn(),
  hasStoredSession: vi.fn(() => true), refreshAccessToken: vi.fn().mockResolvedValue(), isSessionRefused: vi.fn(() => false),
}));
vi.mock("../api/tickets.js", () => ({
  listTickets: vi.fn().mockResolvedValue({ items: [], total: 0 }), getTicket: vi.fn(), createTicket: vi.fn(),
  updateTicket: vi.fn(), deleteTicket: vi.fn(), exportTickets: vi.fn(),
}));
vi.mock("../api/clients.js", () => ({ listClients: vi.fn().mockResolvedValue([]), createClient: vi.fn(), updateClient: vi.fn(), deleteClient: vi.fn() }));
vi.mock("../api/users.js", () => ({ listUserNames: vi.fn().mockResolvedValue([]) }));
vi.mock("../api/templates.js", () => ({ listTemplates: vi.fn().mockResolvedValue([]), createTemplate: vi.fn(), deleteTemplate: vi.fn() }));
vi.mock("../api/config.js", () => ({ getFeatureConfig: vi.fn().mockResolvedValue({ notifications: false, global_search: false }) }));
vi.mock("../api/dashboard.js", () => ({
  getDashboard: vi.fn().mockResolvedValue({ stats: [], funnel: [], my_active: [], sla_urgent: [], recent_open: [] }),
}));
vi.mock("../api/branding.js", () => ({ getBranding: vi.fn().mockRejectedValue(new Error("none")), updateBranding: vi.fn() }));
vi.mock("../UpdateBanner.jsx", () => ({ default: () => null }));

import App from "../App.jsx";
import { listTickets } from "../api/tickets.js";

test("opening the ticket list again fetches it again", async () => {
  render(<MemoryRouter><App /></MemoryRouter>);
  await waitFor(() => expect(listTickets).toHaveBeenCalledTimes(1));

  fireEvent.click(await screen.findByRole("button", { name: "Tickets" }));

  await waitFor(() => expect(listTickets).toHaveBeenCalledTimes(2));
});
