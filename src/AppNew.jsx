/**
 * New UI shell — sidebar layout, card-based design, branding-aware.
 * Receives the same props/state as the classic shell via AppShared.
 */
import { useEffect, useState } from "react";
import { Routes, Route, useLocation, Navigate } from "react-router-dom";
import { useBranding } from "./branding.jsx";
import { exportTickets } from "./api/tickets.js";
import DashboardPage from "./DashboardPage.jsx";
import LeadsPage from "./LeadsPage.jsx";
import ClientsPage, { ClientDetailPage } from "./ClientsPage.jsx";
import InvoicesPage, { InvoiceEditorRoute } from "./InvoicesPage.jsx";
import QuotesPage, { QuoteEditorRoute } from "./QuotesPage.jsx";
import ProjectsPage from "./ProjectsPage.jsx";
import SettingsPage from "./SettingsPage.jsx";
import DocumentsPage from "./DocumentsPage.jsx";
import ReportsPage from "./ReportsPage.jsx";
import DocsPage from "./DocsPage.jsx";
import SchedulePage from "./SchedulePage.jsx";
import PortalPage from "./PortalPage.jsx";
import BrandingSettingsPanel from "./BrandingSettingsPanel.jsx";
import LoginPageSettingsPanel from "./LoginPageSettingsPanel.jsx";
import PortalSettingsPanel from "./PortalSettingsPanel.jsx";
import DocumentBrandingSettingsPanel from "./DocumentBrandingSettingsPanel.jsx";
import UpdateBanner from "./UpdateBanner.jsx";
import NotificationBell from "./NotificationBell.jsx";
import SuiteSwitcher from "./SuiteSwitcher.jsx";
import GlobalSearch from "./GlobalSearch.jsx";
import SectionTabs, { sectionFor, sectionForExact } from "./SectionTabs.jsx";
import ErrorBoundary from "./ErrorBoundary.jsx";
import AppFooter, { FOOTER_HEIGHT } from "./AppFooter.jsx";
import useIsMobile from "./useIsMobile.js";

// ─── Icon set (inline SVG helpers) ───────────────────────────────────────────
const Icon = ({ d, size = 18, style = {} }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"
    style={style}>
    <path d={d} />
  </svg>
);

const ICONS = {
  home:      "M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2z M9 22V12h6v10",
  tickets:   "M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2 M9 5a2 2 0 002 2h2a2 2 0 002-2 M9 5a2 2 0 012-2h2a2 2 0 012 2",
  clients:   "M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2 M23 21v-2a4 4 0 00-3-3.87 M9 11a4 4 0 100-8 4 4 0 000 8z M16 3.13a4 4 0 010 7.75",
  leads:     "M22 11.08V12a10 10 0 11-5.93-9.14 M22 4L12 14.01l-3-3",
  invoices:  "M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z M14 2v6h6 M16 13H8 M16 17H8 M10 9H8",
  quotes:    "M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z M14 2v6h6 M9 15l2 2 4-4",
  projects:  "M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V7z",
  recurring: "M1 4v6h6 M23 20v-6h-6 M20.49 9A9 9 0 005.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 013.51 15",
  documents: "M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z M14 2v6h6 M12 18v-6 M9 15h6",
  schedule:  "M8 2v4 M16 2v4 M3 10h18 M5 4h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V6a2 2 0 012-2z",
  reports:   "M18 20V10 M12 20V4 M6 20v-6",
  docs:      "M4 19.5A2.5 2.5 0 016.5 17H20 M6.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15A2.5 2.5 0 016.5 2z",
  settings:  "M12 15a3 3 0 100-6 3 3 0 000 6z M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-2 2 2 2 0 01-2-2v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06A1.65 1.65 0 004.68 15a1.65 1.65 0 00-1.51-1H3a2 2 0 01-2-2 2 2 0 012-2h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06A1.65 1.65 0 009 4.68a1.65 1.65 0 001-1.51V3a2 2 0 012-2 2 2 0 012 2v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 012 2 2 2 0 01-2 2h-.09a1.65 1.65 0 00-1.51 1z",
  portal:    "M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z",
  branding:  "M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z",
  logout:    "M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4 M16 17l5-5-5-5 M21 12H9",
};

// ─── Shared style helpers ─────────────────────────────────────────────────────
const radius = { sm: 8, md: 12, lg: 16 };

function card(extra = {}) {
  return {
    background: "#fff",
    borderRadius: radius.lg,
    boxShadow: "0 1px 3px rgba(0,0,0,0.08), 0 4px 16px rgba(0,0,0,0.04)",
    ...extra,
  };
}

// ─── Sidebar nav item ─────────────────────────────────────────────────────────
function NavItem({ path, label, icon, active, onClick, primary, collapsed, dark }) {
  const [hov, setHov] = useState(false);
  const fgBase  = dark ? "rgba(255,255,255,0.72)" : "rgba(15,23,42,0.65)";
  const hovBg   = dark ? "rgba(255,255,255,0.07)" : "rgba(0,0,0,0.05)";
  const bg = active ? `${primary}20` : hov ? hovBg : "transparent";
  const fg = active ? primary : fgBase;
  return (
    <button
      onClick={() => onClick(path)}
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      title={collapsed ? label : undefined}
      style={{
        display: "flex", alignItems: "center", gap: 10,
        width: "100%", padding: collapsed ? "10px 0" : "10px 14px",
        justifyContent: collapsed ? "center" : "flex-start",
        background: bg, border: "none", borderRadius: "var(--dispatch-radius-sm)",
        color: fg, cursor: "pointer", fontSize: 13, fontWeight: active ? 700 : 500,
        fontFamily: "inherit", transition: "all 0.15s",
        borderLeft: active ? `3px solid ${primary}` : "3px solid transparent",
      }}>
      <Icon d={icon} size={16} style={{ flexShrink: 0, opacity: active ? 1 : 0.8 }} />
      {!collapsed && <span>{label}</span>}
    </button>
  );
}

// ─── Toast ────────────────────────────────────────────────────────────────────
function Toast({ msg, type, onClose }) {
  const colors = { ok: ["#f0fdf4", "#166534", "#4ade80"], err: ["#fef2f2", "#991b1b", "#f87171"] };
  const [bg, text, border] = colors[type] ?? colors.ok;
  return (
    <div style={{ position:"fixed", bottom:24, right:24, zIndex:9999, background:bg, color:text, border:`1px solid ${border}`, borderRadius:radius.md, padding:"12px 20px", fontSize:13, fontWeight:600, boxShadow:"0 4px 20px rgba(0,0,0,0.12)", display:"flex", gap:12, alignItems:"center", maxWidth:360 }}>
      <span style={{ flex:1 }}>{msg}</span>
      <button onClick={onClose} style={{ background:"none", border:"none", color:text, cursor:"pointer", fontSize:18, lineHeight:1 }}>×</button>
    </div>
  );
}

// ─── New UI shell ─────────────────────────────────────────────────────────────
export default function AppNew({
  tickets, total, loadingList,
  search, setSearch,
  statusFilter, setStatus,
  quickFilter, setQuickFilter,
  assigneeFilter, setAssigneeFilter,
  users, clients, templates,
  toast, showToast,
  invoiceDraft, setInvoiceDraft,
  newModal, setNewModal,
  saving,
  handleLogin, handleLogout,
  handleNew, handleCreate, handleSave, handleSelect, handleDelete,
  handleCreateInvoiceFromTicket, handleDashboardNav, handleBoardStatusChange,
  loadList, loadMore, loadClients, loadTemplates,
  user,
  features,
  navigate,
  // child components forwarded as render props
  TicketList, TicketEditor, TicketEditorRoute, NewTicketModal, RecurringPage,
}) {
  const branding = useBranding();
  const location = useLocation();
  const isMobile = useIsMobile();
  const [collapsedPref, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  // On phones the sidebar is an off-canvas drawer and is never icon-only.
  const collapsed = !isMobile && collapsedPref;
  const [settingsTab, setSettingsTab] = useState("users");

  const primary    = branding.primaryColor;
  const accent     = branding.accentColor;
  const dark       = branding.sidebarDark;
  const sidebarBg  = dark ? "#0f172a" : "#f1f5f9";
  const sidebarFg  = dark ? "#ffffff"   : "#0f172a";
  const sidebarMuted = dark ? "rgba(255,255,255,0.45)" : "rgba(15,23,42,0.4)";
  const sidebarBorder = dark ? "rgba(255,255,255,0.08)" : "rgba(15,23,42,0.08)";
  const collapseBtn  = dark ? { bg: "rgba(255,255,255,0.08)", fg: "rgba(255,255,255,0.6)" }
                             : { bg: "rgba(0,0,0,0.06)",       fg: "rgba(15,23,42,0.5)" };

  const isAdmin = user?.role === "admin";

  // Sidebar sections. Related views are tabs on the section's list pages (SectionTabs)
  // rather than separate sidebar items. Tabs hidden by feature flags / role are dropped.
  const SECTIONS = [
    { key: "tickets", label: "Tickets", icon: ICONS.tickets, tabs: [
      { path: "/tickets", label: "Tickets" },
      ...(features?.scheduling !== false ? [{ path: "/schedule", label: "Schedule" }] : []),
      { path: "/recurring", label: "Recurring" },
    ] },
    { key: "clients", label: "Clients", icon: ICONS.clients, tabs: [
      { path: "/clients", label: "Clients" },
      ...(features?.leads !== false ? [{ path: "/leads", label: "Leads" }] : []),
      ...(isAdmin ? [{ path: "/portal", label: "Portal" }] : []),
    ] },
    { key: "billing", label: "Billing", icon: ICONS.invoices, tabs: [
      { path: "/invoices", label: "Invoices" },
      ...(features?.quotes !== false ? [{ path: "/quotes", label: "Quotes" }] : []),
      ...(features?.quotes !== false ? [{ path: "/projects", label: "Projects" }] : []),
    ] },
  ];
  const section = (key) => SECTIONS.find(s => s.key === key);
  const sectionNav = (key) => {
    const s = section(key);
    return { path: s.tabs[0].path, label: s.label, icon: s.icon, sectionKey: key };
  };

  const NAV_GROUPS = [
    { label: "Work", items: [
      { path: "/", label: "Dashboard", icon: ICONS.home },
      sectionNav("tickets"),
    ] },
    { label: "Customers", items: [sectionNav("clients")] },
    { label: "Finance", items: [sectionNav("billing")] },
    { label: "Files", items: [
      { path: "/documents", label: "Documents", icon: ICONS.documents },
      { path: "/reports",   label: "Reports",    icon: ICONS.reports },
    ] },
  ];

  const BOTTOM_NAV = [
    { path: "/docs",      label: "Docs",       icon: ICONS.docs },
    { path: "/settings",  label: "Settings",   icon: ICONS.settings },
  ];

  const sidebarW = collapsed ? 56 : isMobile ? 260 : 220;

  // Close the drawer after navigating, and when the viewport grows past the phone breakpoint.
  useEffect(() => { setDrawerOpen(false); }, [location.pathname]);
  useEffect(() => { if (!isMobile) setDrawerOpen(false); }, [isMobile]);
  useEffect(() => {
    if (!drawerOpen) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setDrawerOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  const pageTitle = (() => {
    if (location.pathname === "/") return "Dashboard";
    if (location.pathname.startsWith("/tickets/")) return "Ticket";
    if (location.pathname === "/tickets") return "Tickets";
    if (location.pathname === "/leads") return "Leads";
    if (location.pathname.startsWith("/clients/")) return "Client";
    if (location.pathname === "/clients") return "Clients";
    if (location.pathname.startsWith("/invoices/")) return "Invoice";
    if (location.pathname === "/invoices") return "Invoices";
    if (location.pathname.startsWith("/quotes/")) return "Quote";
    if (location.pathname === "/quotes") return "Quotes";
    if (location.pathname === "/projects") return "Projects";
    if (location.pathname === "/recurring") return "Recurring Tickets";
    if (location.pathname === "/schedule") return "Schedule";
    if (location.pathname === "/documents") return "Documents";
    if (location.pathname === "/reports") return "Reports";
    if (location.pathname === "/docs") return "Documentation";
    if (location.pathname === "/portal") return "Client Portal";
    if (location.pathname === "/settings") return "Settings";
    return "";
  })();

  const isActive = (path) =>
    path === "/" ? location.pathname === "/" : location.pathname.startsWith(path);
  // Section items are active on any of their tab routes and detail routes (/tickets/:id).
  const isNavActive = (n) =>
    n.sectionKey ? sectionFor(location.pathname, SECTIONS)?.key === n.sectionKey : isActive(n.path);
  const activeTabs = sectionForExact(location.pathname, SECTIONS)?.tabs;

  return (
    <div style={{ display: "flex", minHeight: "100vh", background: "var(--dispatch-bg)", fontFamily: "var(--dispatch-font)" }}>
      <UpdateBanner user={user} />

      {isMobile && drawerOpen && (
        <div data-testid="drawer-backdrop" onClick={() => setDrawerOpen(false)}
          style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 59 }} />
      )}

      {/* ── Sidebar (off-canvas drawer on phones) ── */}
      <div
        id="app-sidebar"
        aria-hidden={isMobile && !drawerOpen ? true : undefined}
        style={{
          width: sidebarW, flexShrink: 0,
          background: sidebarBg,
          borderRight: "none",
          display: "flex", flexDirection: "column",
          position: isMobile ? "fixed" : "sticky", top: 0, left: 0, height: "100vh",
          transition: isMobile ? "transform 0.2s ease" : "width 0.2s ease",
          transform: isMobile && !drawerOpen ? "translateX(-100%)" : "none",
          visibility: isMobile && !drawerOpen ? "hidden" : "visible",
          zIndex: isMobile ? 60 : 50,
        }}>
        {/* Logo area */}
        <div style={{ padding: collapsed ? "18px 0" : "20px 16px", borderBottom: `1px solid ${sidebarBorder}`, display: "flex", alignItems: "center", justifyContent: collapsed ? "center" : "space-between", minHeight: 64 }}>
          {!collapsed && (
            <div>
              {branding.logoUrl
                ? <img src={branding.logoUrl} alt={branding.companyName} style={{ maxHeight: 32, maxWidth: 140, objectFit: "contain" }} />
                : (
                  <div style={{ fontWeight: 800, fontSize: 15, color: sidebarFg, letterSpacing: "-0.3px", lineHeight: 1.2 }}>
                    <span style={{ color: primary }}>{branding.companyName.split(" ")[0]}</span>
                    {branding.companyName.includes(" ") && (
                      <span style={{ color: sidebarFg }}> {branding.companyName.split(" ").slice(1).join(" ")}</span>
                    )}
                    {branding.tagline && (
                      <div style={{ fontSize: 10, fontWeight: 400, color: sidebarMuted, marginTop: 2 }}>{branding.tagline}</div>
                    )}
                  </div>
                )
              }
            </div>
          )}
          <button aria-label={isMobile ? "Close menu" : collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => (isMobile ? setDrawerOpen(false) : setCollapsed(c => !c))} style={{ background: collapseBtn.bg, border: "none", color: collapseBtn.fg, cursor: "pointer", borderRadius: "var(--dispatch-radius-md)", padding: "4px 6px", display: "flex", alignItems: "center", flexShrink: 0 }}>
            <Icon d={isMobile ? "M18 6L6 18 M6 6l12 12" : collapsed ? "M9 18l6-6-6-6" : "M15 18l-6-6 6-6"} size={14} />
          </button>
        </div>

        {/* Main nav */}
        <nav style={{ flex: 1, padding: "10px 8px", overflowY: "auto", display: "flex", flexDirection: "column", gap: 2 }}>
          {NAV_GROUPS.map((g, gi) => (
            <div key={g.label} role="group" aria-label={g.label} style={{ display: "flex", flexDirection: "column", gap: 2, marginTop: gi === 0 ? 0 : 10 }}>
              {collapsed
                ? (gi > 0 && <div style={{ height: 1, background: sidebarBorder, margin: "0 8px 6px" }} />)
                : <div style={{ fontSize: 10, fontWeight: 700, letterSpacing: "0.08em", textTransform: "uppercase", color: sidebarMuted, padding: "4px 10px 4px" }}>{g.label}</div>}
              {g.items.map(n => (
                <NavItem key={n.path} path={n.path} label={n.label} icon={n.icon} active={isNavActive(n)} onClick={(p) => navigate(p)} primary={accent} collapsed={collapsed} dark={dark} />
              ))}
            </div>
          ))}
        </nav>

        {/* Bottom nav */}
        <div style={{ padding: "8px 8px 6px", borderTop: `1px solid ${sidebarBorder}`, display: "flex", flexDirection: "column", gap: 2 }}>
          {BOTTOM_NAV.map(n => (
            <NavItem key={n.path} {...n} active={isActive(n.path)} onClick={(p) => navigate(p)} primary={accent} collapsed={collapsed} dark={dark} />
          ))}
          {/* User info + logout */}
          {user && (
            <div style={{ padding: collapsed ? "8px 0" : "8px 10px", marginTop: 4, borderTop: `1px solid ${sidebarBorder}` }}>
              {!collapsed && (
                <div style={{ fontSize: 11, color: sidebarMuted, marginBottom: 6, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {user.name} · {user.role}
                </div>
              )}
              <button onClick={() => handleLogout({ ask: true })} style={{ display: "flex", alignItems: "center", gap: 8, background: "none", border: "none", color: sidebarMuted, cursor: "pointer", fontSize: 12, fontFamily: "inherit", padding: 0, width: "100%", justifyContent: collapsed ? "center" : "flex-start" }}>
                <Icon d={ICONS.logout} size={14} />
                {!collapsed && "Sign out"}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* ── Main content ── */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>

        {/* Top bar */}
        <div style={{ background: "var(--dispatch-surface)", borderBottom: "1px solid var(--dispatch-border)", padding: isMobile ? "8px 12px" : "0 28px", minHeight: 56, display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: isMobile ? "wrap" : "nowrap", rowGap: 8, position: "sticky", top: 0, zIndex: 40, boxShadow: "0 1px 3px rgba(0,0,0,0.05)" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0, ...(isMobile ? { flex: "1 1 0" } : {}) }}>
            {isMobile && (
              <button aria-label="Open menu" aria-controls="app-sidebar" aria-expanded={drawerOpen} onClick={() => setDrawerOpen(true)}
                style={{ background: "none", border: "1px solid var(--dispatch-border)", borderRadius: "var(--dispatch-radius-sm)", color: "var(--dispatch-text)", cursor: "pointer", padding: 8, display: "flex", alignItems: "center", flexShrink: 0 }}>
                <Icon d="M3 6h18 M3 12h18 M3 18h18" size={20} />
              </button>
            )}
            <h1 style={{ margin: 0, fontSize: 16, fontWeight: 700, color: "var(--dispatch-text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{pageTitle}</h1>
          </div>
          <div className="dp-topbar-actions" style={{ display: "flex", gap: 14, alignItems: "center" }}>
            {features?.global_search !== false && <GlobalSearch navigate={navigate} />}
            {features?.notifications !== false && <NotificationBell user={user} navigate={navigate} />}
            <SuiteSwitcher apps={features?.suite_apps} />
            {location.pathname === "/tickets" && (
              <button
                onClick={handleNew}
                style={{ background: primary, color: "#fff", border: "none", borderRadius: "var(--dispatch-radius-sm)", padding: "8px 18px", fontSize: 13, fontWeight: 700, cursor: "pointer", fontFamily: "inherit", boxShadow: `0 2px 8px ${primary}44` }}>
                + New Ticket
              </button>
            )}
          </div>
        </div>

        {/* Page content */}
        <div style={{ flex: 1, padding: isMobile ? 14 : 28, paddingBottom: (isMobile ? 14 : 28) + FOOTER_HEIGHT, overflowY: "auto", minWidth: 0 }}>
          <SectionTabs tabs={activeTabs} pathname={location.pathname} onNavigate={navigate} primary={primary} />
          <ErrorBoundary page={location.pathname}>
          <Routes>
            <Route path="/" element={
              <DashboardPage user={user} showToast={showToast} onSelectTicket={handleSelect} onNavigate={handleDashboardNav} features={features} />
            } />
            <Route path="/tickets" element={
              <TicketList
                tickets={tickets} total={total} loading={loadingList} onLoadMore={loadMore}
                onSelect={handleSelect} onNew={handleNew}
                search={search} onSearch={setSearch}
                statusFilter={statusFilter} onStatusFilter={(s) => { setStatus(s); setQuickFilter(null); }}
                quickFilter={quickFilter} onClearQuickFilter={() => setQuickFilter(null)}
                onExport={isAdmin ? (params) => exportTickets(params).catch(() => { showToast("The export failed.", "err"); return false; }) : undefined /* admins only, like on the server */}
                users={users} assigneeFilter={assigneeFilter} onAssigneeFilter={setAssigneeFilter}
                onStatusChange={handleBoardStatusChange}
              />
            } />
            <Route path="/tickets/:ticketId" element={
              <TicketEditorRoute
                saving={saving}
                onSave={handleSave}
                onBack={() => { navigate("/tickets"); loadList(); }}
                onDelete={isAdmin ? handleDelete : undefined}
                onCreateInvoice={handleCreateInvoiceFromTicket}
                users={users}
                currentUser={user}
                onTemplateSaved={loadTemplates}
                showToast={showToast}
                clients={clients}
                onClientUpdated={loadClients}
                features={features}
              />
            } />
            {features?.leads !== false && <Route path="/leads" element={<LeadsPage showToast={showToast} isAdmin={isAdmin} />} />}
            <Route path="/clients"   element={<ClientsPage showToast={showToast} features={features} isAdmin={isAdmin} />} />
            <Route path="/clients/:clientId" element={<ClientDetailPage showToast={showToast} features={features} isAdmin={isAdmin} />} />
            <Route path="/invoices"      element={<InvoicesPage showToast={showToast} features={features} isAdmin={isAdmin} />} />
            <Route path="/invoices/new"  element={<InvoiceEditorRoute showToast={showToast} prefill={invoiceDraft} onDraftConsumed={() => setInvoiceDraft(null)} isAdmin={isAdmin} />} />
            <Route path="/invoices/:invoiceId" element={<InvoiceEditorRoute showToast={showToast} isAdmin={isAdmin} />} />
            {features?.quotes !== false && <Route path="/projects" element={<ProjectsPage showToast={showToast} />} />}
            {features?.quotes !== false && <Route path="/quotes" element={<QuotesPage showToast={showToast} />} />}
            {features?.quotes !== false && <Route path="/quotes/new" element={<QuoteEditorRoute showToast={showToast} />} />}
            {features?.quotes !== false && <Route path="/quotes/:quoteId" element={<QuoteEditorRoute showToast={showToast} />} />}
            <Route path="/recurring" element={<RecurringPage showToast={showToast} clients={clients} />} />
            {features?.scheduling !== false && <Route path="/schedule" element={<SchedulePage showToast={showToast} users={users} />} />}
            <Route path="/documents" element={<DocumentsPage showToast={showToast} user={user} />} />
            <Route path="/reports"   element={<ReportsPage features={features} />} />
            <Route path="/docs"      element={<DocsPage />} />
            {isAdmin && <Route path="/portal" element={<PortalPage showToast={showToast} />} />}
            <Route path="/settings"  element={
              <div>
                <div className="dp-scroll-x" style={{ display: "flex", gap: 6, marginBottom: 24, borderBottom: "2px solid #e2e8f0", paddingBottom: 0 }}>
                  {[
                    { id: "users", label: "Users & Account" },
                    ...(isAdmin ? [
                      { id: "appearance", label: "✦ Appearance" },
                      { id: "login", label: "Login Page" },
                      { id: "portal", label: "Client Portal" },
                      { id: "documents", label: "Quote/Invoice PDFs" },
                    ] : []),
                  ].map(tab => (
                    <button key={tab.id} onClick={() => setSettingsTab(tab.id)}
                      style={{ padding: "8px 18px", border: "none", borderBottom: `3px solid ${settingsTab === tab.id ? primary : "transparent"}`, background: "none", fontWeight: settingsTab === tab.id ? 700 : 500, fontSize: 13, color: settingsTab === tab.id ? primary : "#64748b", cursor: "pointer", fontFamily: "inherit", marginBottom: -2, transition: "all 0.12s" }}>
                      {tab.label}
                    </button>
                  ))}
                </div>
                {settingsTab === "appearance" && isAdmin && <BrandingSettingsPanel onClose={() => setSettingsTab("users")} showToast={showToast} />}
                {settingsTab === "login" && isAdmin && <LoginPageSettingsPanel onClose={() => setSettingsTab("users")} showToast={showToast} />}
                {settingsTab === "portal" && isAdmin && <PortalSettingsPanel onClose={() => setSettingsTab("users")} showToast={showToast} />}
                {settingsTab === "documents" && isAdmin && <DocumentBrandingSettingsPanel onClose={() => setSettingsTab("users")} showToast={showToast} />}
                {(settingsTab === "users" || !isAdmin) && <SettingsPage user={user} showToast={showToast} features={features} />}
              </div>
            } />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </ErrorBoundary>
        </div>

        <AppFooter version={features?.version} offsetLeft={isMobile ? 0 : sidebarW} />
      </div>

      {/* Modals */}
      {newModal && (
        <NewTicketModal
          onCreate={handleCreate} onCancel={() => setNewModal(false)}
          clients={clients} onClientCreated={loadClients} templates={templates} users={users}
        />
      )}
      {toast && <Toast msg={toast.msg} type={toast.type} onClose={() => showToast(null)} />}
    </div>
  );
}
