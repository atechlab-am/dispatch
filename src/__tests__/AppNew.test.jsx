import { render, screen, within, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

// Every page / widget the shell mounts is stubbed — these tests cover the shell itself:
// sidebar grouping, section tab bars (feature flags + role), footer, and admin-only wiring.
// (vi.mock factories are hoisted above imports, so the stub builder lives in vi.hoisted and
// uses createElement rather than JSX.)
const { page } = vi.hoisted(() => ({
  page: (name, named = []) => async () => {
    const { createElement } = await import("react");
    const Stub = () => createElement("div", null, `${name} stub`);
    return { default: Stub, ...Object.fromEntries(named.map(n => [n, Stub])) };
  },
}));
vi.mock("../DashboardPage.jsx", page("Dashboard"));
vi.mock("../LeadsPage.jsx", page("Leads"));
vi.mock("../ClientsPage.jsx", page("Clients", ["ClientDetailPage"]));
vi.mock("../InvoicesPage.jsx", page("Invoices", ["InvoiceEditorRoute"]));
vi.mock("../QuotesPage.jsx", page("Quotes", ["QuoteEditorRoute"]));
vi.mock("../ProjectsPage.jsx", page("Projects"));
vi.mock("../SettingsPage.jsx", page("Settings"));
vi.mock("../DocumentsPage.jsx", page("Documents"));
vi.mock("../ReportsPage.jsx", page("Reports"));
vi.mock("../DocsPage.jsx", page("Docs"));
vi.mock("../SchedulePage.jsx", page("Schedule"));
vi.mock("../PortalPage.jsx", page("Portal"));
vi.mock("../BrandingSettingsPanel.jsx", page("Branding"));
vi.mock("../LoginPageSettingsPanel.jsx", page("LoginSettings"));
vi.mock("../PortalSettingsPanel.jsx", page("PortalSettings"));
vi.mock("../DocumentBrandingSettingsPanel.jsx", page("DocBranding"));
vi.mock("../UpdateBanner.jsx", page("UpdateBanner"));
vi.mock("../NotificationBell.jsx", page("NotificationBell"));
vi.mock("../SuiteSwitcher.jsx", page("SuiteSwitcher"));
vi.mock("../GlobalSearch.jsx", page("GlobalSearch"));

import AppNew from "../AppNew.jsx";

const stub = (name) => () => <div>{name} stub</div>;

const admin = { id: 1, name: "Ada Admin", role: "admin" };
const tech = { id: 2, name: "Tom Tech", role: "technician" };

function renderShell({ path = "/tickets", user = admin, features = {}, ticketEditorRoute } = {}) {
  const navigate = vi.fn();
  const props = {
    tickets: [], total: 0, loadingList: false, search: "", setSearch: vi.fn(),
    statusFilter: "Active", setStatus: vi.fn(), quickFilter: null, setQuickFilter: vi.fn(),
    assigneeFilter: "", setAssigneeFilter: vi.fn(), users: [], clients: [], templates: [],
    toast: null, showToast: vi.fn(), invoiceDraft: null, setInvoiceDraft: vi.fn(),
    newModal: false, setNewModal: vi.fn(), saving: false,
    handleLogin: vi.fn(), handleLogout: vi.fn(), handleNew: vi.fn(), handleCreate: vi.fn(),
    handleSave: vi.fn(), handleSelect: vi.fn(), handleDelete: vi.fn(),
    handleCreateInvoiceFromTicket: vi.fn(), handleDashboardNav: vi.fn(), handleBoardStatusChange: vi.fn(),
    loadList: vi.fn(), loadClients: vi.fn(), loadTemplates: vi.fn(),
    user, features, navigate,
    TicketList: stub("TicketList"),
    TicketEditor: stub("TicketEditor"),
    TicketEditorRoute: ticketEditorRoute ?? stub("TicketEditorRoute"),
    NewTicketModal: stub("NewTicketModal"),
    RecurringPage: stub("Recurring"),
  };
  const { unmount } = render(
    <MemoryRouter initialEntries={[path]}>
      <AppNew {...props} />
    </MemoryRouter>
  );
  return { navigate, props, unmount };
}

const sidebarButtons = () =>
  screen.getAllByRole("button").map(b => b.textContent.trim());
const tabNames = () => screen.queryAllByRole("tab").map(t => t.textContent.trim());

describe("sidebar", () => {
  test("is grouped Work / Customers / Finance / Files with six main items", () => {
    renderShell({ path: "/" });
    for (const group of ["Work", "Customers", "Finance", "Files"]) {
      expect(screen.getByRole("group", { name: group })).toBeInTheDocument();
    }
    expect(within(screen.getByRole("group", { name: "Work" })).getAllByRole("button").map(b => b.textContent.trim()))
      .toEqual(["Dashboard", "Tickets"]);
    expect(within(screen.getByRole("group", { name: "Customers" })).getAllByRole("button").map(b => b.textContent.trim()))
      .toEqual(["Clients"]);
    expect(within(screen.getByRole("group", { name: "Finance" })).getAllByRole("button").map(b => b.textContent.trim()))
      .toEqual(["Billing"]);
    expect(within(screen.getByRole("group", { name: "Files" })).getAllByRole("button").map(b => b.textContent.trim()))
      .toEqual(["Documents", "Reports"]);
  });

  test("related views are tabs, not sidebar items; Docs and Settings stay pinned", () => {
    renderShell({ path: "/" });
    const labels = sidebarButtons();
    for (const moved of ["Schedule", "Recurring Tickets", "Leads", "Quotes", "Projects", "Invoices", "Portal"]) {
      expect(labels).not.toContain(moved);
    }
    expect(labels).toContain("Docs");
    expect(labels).toContain("Settings");
  });

  test("clicking a section item navigates to its first tab", () => {
    const { navigate } = renderShell({ path: "/" });
    fireEvent.click(within(screen.getByRole("group", { name: "Finance" })).getByRole("button", { name: "Billing" }));
    expect(navigate).toHaveBeenCalledWith("/invoices");
  });
});

describe("section tab bars", () => {
  test("Tickets section: Tickets · Schedule · Recurring", () => {
    renderShell({ path: "/tickets" });
    expect(tabNames()).toEqual(["Tickets", "Schedule", "Recurring"]);
  });

  test("Schedule tab is hidden when the scheduling feature is off", () => {
    renderShell({ path: "/tickets", features: { scheduling: false } });
    expect(tabNames()).toEqual(["Tickets", "Recurring"]);
  });

  test("tab bar also shows on the section's other list pages", () => {
    renderShell({ path: "/recurring" });
    expect(tabNames()).toEqual(["Tickets", "Schedule", "Recurring"]);
    expect(screen.getByRole("tab", { name: "Recurring" })).toHaveAttribute("aria-selected", "true");
  });

  test("Clients section for admin: Clients · Leads · Portal", () => {
    renderShell({ path: "/clients", user: admin });
    expect(tabNames()).toEqual(["Clients", "Leads", "Portal"]);
  });

  test("Portal tab is admin-only", () => {
    renderShell({ path: "/clients", user: tech });
    expect(tabNames()).toEqual(["Clients", "Leads"]);
  });

  test("Leads tab is hidden when the leads feature is off", () => {
    renderShell({ path: "/clients", features: { leads: false } });
    expect(tabNames()).toEqual(["Clients", "Portal"]);
  });

  test("Billing section: Invoices · Quotes · Projects, and quotes/projects drop out with the quotes flag", () => {
    const { unmount } = renderShell({ path: "/invoices" });
    expect(tabNames()).toEqual(["Invoices", "Quotes", "Projects"]);
    unmount();
    renderShell({ path: "/invoices", features: { quotes: false } });
    expect(tabNames()).toEqual([]); // a single tab shows no bar
  });

  test("clicking another tab navigates to its route", () => {
    const { navigate } = renderShell({ path: "/tickets" });
    fireEvent.click(screen.getByRole("tab", { name: "Schedule" }));
    expect(navigate).toHaveBeenCalledWith("/schedule");
  });

  test("no tab bar on detail/editor pages or non-section pages", () => {
    const { unmount } = renderShell({ path: "/tickets/TKT-1" });
    expect(tabNames()).toEqual([]);
    unmount();
    const second = renderShell({ path: "/reports" });
    expect(tabNames()).toEqual([]);
    second.unmount();
    renderShell({ path: "/invoices/new" });
    expect(tabNames()).toEqual([]);
  });
});

describe("footer", () => {
  test("shows attribution, GitHub link and the running version from the feature config", () => {
    renderShell({ path: "/", features: { version: "9.9.9" } });
    const footer = screen.getByRole("contentinfo");
    expect(footer).toHaveTextContent("Built By: ATechSolutions");
    expect(footer).toHaveTextContent("v9.9.9");
    expect(within(footer).getByRole("link", { name: "GitHub" })).toBeInTheDocument();
  });
});

describe("admin-only wiring", () => {
  const capture = () => {
    const seen = {};
    const Route = (p) => { seen.onDelete = p.onDelete; return <div>editor</div>; };
    return { seen, Route };
  };

  test("admins get the ticket delete handler", () => {
    const { seen, Route } = capture();
    renderShell({ path: "/tickets/TKT-1", user: admin, ticketEditorRoute: Route });
    expect(typeof seen.onDelete).toBe("function");
  });

  test("technicians don't (so the editor hides Delete Ticket)", () => {
    const { seen, Route } = capture();
    renderShell({ path: "/tickets/TKT-1", user: tech, ticketEditorRoute: Route });
    expect(seen.onDelete).toBeUndefined();
  });
});

describe("mobile layout", () => {
  const original = window.matchMedia;
  afterEach(() => { window.matchMedia = original; });
  const phone = (matches = true) => {
    window.matchMedia = vi.fn().mockImplementation((query) => ({
      matches, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn(),
    }));
  };

  test("desktop keeps the sidebar visible and has no menu button", () => {
    phone(false);
    renderShell({ path: "/" });
    expect(screen.queryByRole("button", { name: "Open menu" })).toBeNull();
    expect(document.getElementById("app-sidebar")).not.toHaveAttribute("aria-hidden");
    expect(screen.getByRole("button", { name: "Collapse sidebar" })).toBeInTheDocument();
  });

  test("phone hides the sidebar behind a menu button and opens it as a drawer", () => {
    phone(true);
    renderShell({ path: "/" });
    const sidebar = document.getElementById("app-sidebar");
    expect(sidebar).toHaveAttribute("aria-hidden", "true");
    expect(sidebar.style.visibility).toBe("hidden");
    expect(screen.queryByTestId("drawer-backdrop")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Open menu" }));
    expect(sidebar).not.toHaveAttribute("aria-hidden");
    expect(sidebar.style.visibility).toBe("visible");
    expect(screen.getByRole("button", { name: "Open menu" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("drawer-backdrop")).toBeInTheDocument();
  });

  test("the drawer closes from the backdrop, the close button and Escape", () => {
    phone(true);
    renderShell({ path: "/" });
    const open = () => fireEvent.click(screen.getByRole("button", { name: "Open menu" }));
    const sidebar = document.getElementById("app-sidebar");

    open(); fireEvent.click(screen.getByTestId("drawer-backdrop"));
    expect(sidebar).toHaveAttribute("aria-hidden", "true");

    open(); fireEvent.click(screen.getByRole("button", { name: "Close menu" }));
    expect(sidebar).toHaveAttribute("aria-hidden", "true");

    open(); fireEvent.keyDown(window, { key: "Escape" });
    expect(sidebar).toHaveAttribute("aria-hidden", "true");
  });

  test("picking a destination navigates (and the drawer closes on the route change)", () => {
    phone(true);
    const { navigate } = renderShell({ path: "/" });
    fireEvent.click(screen.getByRole("button", { name: "Open menu" }));
    fireEvent.click(within(screen.getByRole("group", { name: "Files" })).getByRole("button", { name: "Reports" }));
    expect(navigate).toHaveBeenCalledWith("/reports");
  });

  test("phone never shows the icon-only collapsed sidebar", () => {
    phone(true);
    renderShell({ path: "/" });
    // Labels are rendered (not just icons) even though the drawer is closed.
    expect(document.getElementById("app-sidebar")).toHaveTextContent("Dashboard");
    expect(document.getElementById("app-sidebar")).toHaveTextContent("Billing");
  });
});
