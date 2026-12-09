// Tab bar shown above the list pages of a nav section (e.g. Tickets · Schedule · Recurring).
// Each tab is an existing route, so deep links and bookmarks keep working.

// Section whose tab paths include `pathname` exactly (list pages only — editor/detail
// routes like /tickets/:id are focused views and don't show the bar).
export function sectionForExact(pathname, sections) {
  return sections.find(s => s.tabs.some(t => t.path === pathname)) ?? null;
}

// Section that owns `pathname`, including detail routes (/tickets/TKT-1, /invoices/new).
export function sectionFor(pathname, sections) {
  return sections.find(s => s.tabs.some(t => pathname === t.path || pathname.startsWith(t.path + "/"))) ?? null;
}

export default function SectionTabs({ tabs, pathname, onNavigate, primary }) {
  if (!tabs || tabs.length < 2) return null;
  return (
    <div role="tablist" className="dp-scroll-x" style={{ display: "flex", gap: 6, marginBottom: 24, borderBottom: "2px solid var(--dispatch-border)" }}>
      {tabs.map(t => {
        const active = pathname === t.path;
        return (
          <button
            key={t.path}
            role="tab"
            aria-selected={active}
            onClick={() => !active && onNavigate(t.path)}
            style={{ padding: "8px 18px", border: "none", borderBottom: `3px solid ${active ? primary : "transparent"}`, background: "none", fontWeight: active ? 700 : 500, fontSize: 13, color: active ? primary : "var(--dispatch-muted)", cursor: "pointer", fontFamily: "inherit", marginBottom: -2, transition: "all 0.12s" }}>
            {t.label}
          </button>
        );
      })}
    </div>
  );
}
