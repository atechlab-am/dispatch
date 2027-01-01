import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { getDashboard, hideDuplicate, showDuplicateAgain } from "./api/dashboard.js";

const brand = {
  blue: "var(--dispatch-primary)", accent: "#F59E0B", bg: "var(--dispatch-bg)", surface: "var(--dispatch-surface)",
  border: "var(--dispatch-border)", text: "var(--dispatch-text)", muted: "var(--dispatch-muted)",
  success: "#1a8f4a", danger: "#c0392b", amber: "#d97706",
};

// ─── Helpers ──────────────────────────────────────────────────────────────────

const PRIORITY_COLOR = { Urgent: brand.danger, High: brand.amber, Medium: brand.blue, Low: brand.muted };
const PRIORITY_BG    = { Urgent: "#fee2e2",     High: "#fef3c7",   Medium: "#dbeafe",  Low: "#f3f4f6" };
const STATUS_COLOR   = {
  "Open": brand.blue, "In Progress": brand.amber,
  "Awaiting Client": "#7c3aed", "On Hold": "#64748b", "Resolved": brand.success, "Closed": brand.muted,
};

function slaCountdown(dueIso, createdIso, pausedIso) {
  if (!dueIso) return null;
  const now  = pausedIso ? new Date(pausedIso).getTime() : Date.now();   // the clock stands still while paused
  const due  = new Date(dueIso).getTime();
  const base = createdIso ? new Date(createdIso).getTime() : due - 86400000;
  const left  = due - now;
  const total = due - base;
  if (left <= 0) return { breached: true, label: "Breached", pct: 0, color: brand.danger };
  const pct   = left / total;
  const color = pct > 0.5 ? brand.success : pct > 0.2 ? brand.amber : brand.danger;
  const h = Math.floor(left / 3600000);
  const m = Math.floor((left % 3600000) / 60000);
  const label = h >= 24 ? `${Math.floor(h / 24)}d ${h % 24}h` : h > 0 ? `${h}h ${m}m` : `${m}m`;
  return { breached: false, label, pct, color };
}

function fmtRelative(iso) {
  const diff = Date.now() - new Date(iso).getTime();
  const m = Math.floor(diff / 60000);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

// ─── Sub-components ───────────────────────────────────────────────────────────

function StatCard({ label, value, color, onClick }) {
  const colors = {
    blue:  { bg: "#dbeafe", text: brand.blue,    border: "#93c5fd" },
    green: { bg: "#d1fae5", text: brand.success,  border: "#6ee7b7" },
    red:   { bg: "#fee2e2", text: brand.danger,   border: "#fca5a5" },
    amber: { bg: "#fef3c7", text: brand.amber,    border: "#fcd34d" },
  }[color] || { bg: "#f3f4f6", text: brand.muted, border: brand.border };

  const Tag = onClick ? "button" : "div";
  return (
    <Tag onClick={onClick} type={onClick ? "button" : undefined}
      style={{ background: colors.bg, border: `1.5px solid ${colors.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "18px 20px", display: "flex", flexDirection: "column", gap: 4, cursor: onClick ? "pointer" : "default", textAlign: "left", fontFamily: "inherit", width: "100%" }}
      onMouseEnter={e => { if (onClick) e.currentTarget.style.filter = "brightness(0.95)"; }}
      onMouseLeave={e => { e.currentTarget.style.filter = "none"; }}
    >
      <div style={{ fontSize: 32, fontWeight: 800, color: colors.text, lineHeight: 1 }}>{value}</div>
      <div style={{ fontSize: 12, fontWeight: 600, color: colors.text, opacity: 0.8 }}>{label}</div>
      {onClick && <div style={{ fontSize: 10, color: colors.text, opacity: 0.5, marginTop: 2 }}>Click to view →</div>}
    </Tag>
  );
}

function GroupLabel({ children }) {
  return (
    <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.08em", textTransform: "uppercase", color: brand.muted, margin: "28px 0 12px" }}>
      {children}
    </div>
  );
}

const DUPLICATE_TYPE = { client: "Client", lead: "Lead", material: "Material" };
const DUPLICATES_SHOWN = 5;

const linkButton = { background: "none", border: "none", padding: "4px 0", fontSize: 12, color: brand.blue, cursor: "pointer", fontFamily: "inherit" };

function DuplicatesWarning({ groups = [], isAdmin, onOpen, onHide, onShowAgain }) {
  const [showAll, setShowAll] = useState(false);
  const [showHidden, setShowHidden] = useState(false);
  const open   = groups.filter(g => !g.hidden);
  const hidden = groups.filter(g => g.hidden);
  if (!groups.length) return null;

  const row = g => (
    <div key={g.key} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 14px", padding: "8px 0", borderTop: `1px solid ${brand.border}` }}>
      <span style={{ fontSize: 12, color: brand.muted }}>Same {g.matched_on.join(", ")}:</span>
      {g.records.map(r => (
        <button key={`${r.type}${r.id}`} onClick={() => onOpen(r)} style={{ ...linkButton, fontSize: 13, color: brand.text, textAlign: "left", overflowWrap: "anywhere" }}>
          {DUPLICATE_TYPE[r.type]} <span style={{ color: brand.blue, fontWeight: 600, textDecoration: "underline" }}>{r.name}</span>{r.detail ? ` (${r.detail})` : ""}
        </button>
      ))}
      {isAdmin && (
        <button onClick={() => (g.hidden ? onShowAgain : onHide)(g)} style={{ marginLeft: "auto", background: brand.surface, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)", padding: "4px 10px", fontSize: 12, color: brand.text, cursor: "pointer", fontFamily: "inherit" }}>
          {g.hidden ? "Show again" : "Not a duplicate"}
        </button>
      )}
    </div>
  );
  const hiddenList = hidden.length > 0 && (
    <>
      <button onClick={() => setShowHidden(!showHidden)} aria-expanded={showHidden} style={{ ...linkButton, color: brand.muted }}>
        {showHidden ? "Close hidden warnings" : `Hidden duplicate warnings (${hidden.length})`}
      </button>
      {showHidden && hidden.map(row)}
    </>
  );
  if (!open.length) return <div style={{ marginBottom: 16 }}>{hiddenList}</div>;

  return (
    <section aria-label="Possible duplicates" style={{ background: brand.surface, border: `1px solid ${brand.border}`, borderLeft: `4px solid ${brand.amber}`, borderRadius: "var(--dispatch-radius-md)", padding: "12px 16px", marginBottom: 24 }}>
      <div style={{ fontWeight: 700, fontSize: 14, color: brand.text }}>⚠ Possible duplicates ({open.length})</div>
      <div style={{ fontSize: 12, color: brand.muted, marginBottom: 4 }}>These look like they were entered more than once. Open them to check, then change or delete the extra one.</div>
      {(showAll ? open : open.slice(0, DUPLICATES_SHOWN)).map(row)}
      {open.length > DUPLICATES_SHOWN && (
        <div><button onClick={() => setShowAll(!showAll)} style={linkButton}>{showAll ? "Show fewer" : `Show all ${open.length}`}</button></div>
      )}
      {hiddenList}
    </section>
  );
}

function TicketRow({ ticket, onSelect }) {
  const sla = slaCountdown(ticket.sla_resolution_due, ticket.created_at, ticket.sla_paused_at);
  const pc  = PRIORITY_COLOR[ticket.priority] || brand.muted;
  const pb  = PRIORITY_BG[ticket.priority]    || "#f3f4f6";
  const sc  = STATUS_COLOR[ticket.status]     || brand.muted;

  return (
    <div onClick={() => onSelect(ticket.id)}
      style={{ display: "flex", alignItems: "center", gap: 12, padding: "11px 14px", borderBottom: `1px solid ${brand.border}`, cursor: "pointer", transition: "background 0.12s" }}
      onMouseEnter={e => e.currentTarget.style.background = brand.bg}
      onMouseLeave={e => e.currentTarget.style.background = "transparent"}
    >
      {/* Priority dot */}
      <div className="dispatch-pill" style={{ width: 10, height: 10, borderRadius: "50%", background: pc, flexShrink: 0 }} />

      {/* Main content */}
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 2 }}>
          <span style={{ fontSize: 11, fontWeight: 700, color: brand.muted, fontFamily: "monospace" }}>{ticket.id}</span>
          <span className="dispatch-pill" style={{ background: pb, color: pc, borderRadius: 20, padding: "1px 8px", fontSize: 10, fontWeight: 700 }}>{ticket.priority}</span>
          <span className="dispatch-pill" style={{ background: "#f0f0f0", color: sc, borderRadius: 20, padding: "1px 8px", fontSize: 10, fontWeight: 700 }}>{ticket.status}</span>
        </div>
        <div style={{ fontWeight: 600, fontSize: 13, color: brand.text, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {ticket.title || "(No title)"}
        </div>
        <div style={{ fontSize: 11, color: brand.muted, marginTop: 1 }}>
          {ticket.client_name || "—"} · {fmtRelative(ticket.created_at)}
        </div>
      </div>

      {/* SLA badge */}
      {sla && (
        <div style={{ flexShrink: 0, display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 3 }}>
          <div className="dispatch-pill" style={{ display: "flex", alignItems: "center", gap: 4, background: sla.breached ? "#fee2e2" : "#f8faff", border: `1px solid ${sla.color}44`, borderRadius: 20, padding: "2px 9px" }}>
            <div className="dispatch-pill" style={{ width: 6, height: 6, borderRadius: "50%", background: sla.color }} />
            <span style={{ fontSize: 10, fontWeight: 700, color: sla.color, whiteSpace: "nowrap" }}>
              {sla.breached ? "BREACHED" : ticket.sla_paused_at ? `⏸ ${sla.label}` : sla.label}
            </span>
          </div>
          <div style={{ width: 80, height: 3, background: "#e5e7eb", borderRadius: "var(--dispatch-radius-sm)", overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${Math.max(0, Math.min(100, sla.pct * 100))}%`, background: sla.color, borderRadius: "var(--dispatch-radius-sm)" }} />
          </div>
        </div>
      )}
    </div>
  );
}

function Section({ title, accent, children, empty, onViewAll }) {
  return (
    <div style={{ background: brand.surface, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden" }}>
      <div style={{ padding: "13px 16px", borderBottom: `1px solid ${brand.border}`, background: brand.bg, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {accent && <div style={{ width: 4, height: 18, borderRadius: "var(--dispatch-radius-sm)", background: accent }} />}
          <div style={{ fontWeight: 700, fontSize: 13, color: brand.text }}>{title}</div>
        </div>
        {onViewAll && (
          <button onClick={onViewAll} style={{ background: "none", border: "none", color: brand.blue, fontSize: 12, fontWeight: 600, cursor: "pointer", fontFamily: "inherit", padding: "2px 6px" }}>
            View all →
          </button>
        )}
      </div>
      {children || (
        <div style={{ padding: "24px 16px", textAlign: "center", color: brand.muted, fontSize: 13 }}>{empty}</div>
      )}
    </div>
  );
}

// ─── Mini bar chart for priority breakdown ────────────────────────────────────
function PriorityChart({ counts: serverCounts = {} }) {
  const counts = { Urgent: 0, High: 0, Medium: 0, Low: 0, ...serverCounts };
  const max = Math.max(...Object.values(counts), 1);
  return (
    <div style={{ display: "flex", gap: 12, alignItems: "flex-end", height: 80, padding: "0 4px" }}>
      {Object.entries(counts).map(([p, n]) => (
        <div key={p} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: PRIORITY_COLOR[p] }}>{n}</div>
          <div style={{ width: "100%", background: PRIORITY_BG[p], borderRadius: "var(--dispatch-radius-sm)", height: `${Math.max(4, (n / max) * 56)}px`, border: `1px solid ${PRIORITY_COLOR[p]}44` }} />
          <div style={{ fontSize: 10, color: brand.muted, fontWeight: 600 }}>{p.slice(0, 3)}</div>
        </div>
      ))}
    </div>
  );
}

// ─── Quote -> Ticket -> Invoice funnel ────────────────────────────────────────
function FunnelWidget({ stages, onNewProject }) {
  const max = Math.max(...stages.map(s => s.count), 1);
  return (
    <div style={{ background: brand.surface, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "16px 20px", marginBottom: 24 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
        <div style={{ fontWeight: 700, fontSize: 13, color: brand.text }}>Quote → Ticket → Invoice</div>
        <button onClick={onNewProject} style={{ background: brand.blue, color: "#fff", border: "none", borderRadius: "var(--dispatch-radius-md)", padding: "6px 14px", fontSize: 12, fontWeight: 700, cursor: "pointer", fontFamily: "inherit" }}>
          + New Project
        </button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${stages.length}, 1fr)`, gap: 0 }}>
        {stages.map((s, i) => {
          const pct = Math.round((s.count / max) * 100);
          return (
            <div key={s.label} style={{ position: "relative", padding: "14px 16px", borderLeft: i > 0 ? `1px solid ${brand.border}` : "none" }}>
              <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 3, background: brand.bg, overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${pct}%`, background: brand.blue }} />
              </div>
              <div style={{ display: "flex", alignItems: "baseline", gap: 6, marginTop: 10 }}>
                <span style={{ fontSize: 26, fontWeight: 800, color: brand.text, lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>{s.count}</span>
                {i > 0 && <span style={{ fontSize: 11, color: brand.muted, fontWeight: 600 }}>of {stages[0].count}</span>}
              </div>
              <div style={{ fontSize: 11, fontWeight: 600, color: brand.muted, marginTop: 3, whiteSpace: "nowrap", textTransform: "uppercase", letterSpacing: "0.3px" }}>{s.label}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ─── Lead pipeline breakdown ───────────────────────────────────────────────────
const PIPELINE_COLOR = {
  new: brand.blue, contacted: "#7c3aed", qualified: brand.amber,
  proposal: "#0891b2", won: brand.success, lost: brand.muted,
};

function LeadPipelineChart({ stages }) {
  const max = Math.max(...stages.map(s => s.count), 1);
  return (
    <div style={{ display: "flex", gap: 10, alignItems: "flex-end", height: 80, padding: "0 4px" }}>
      {stages.map(s => (
        <div key={s.stage} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: PIPELINE_COLOR[s.stage] || brand.muted }}>{s.count}</div>
          <div style={{ width: "100%", background: `${PIPELINE_COLOR[s.stage] || brand.muted}22`, borderRadius: "var(--dispatch-radius-sm)", height: `${Math.max(4, (s.count / max) * 56)}px`, border: `1px solid ${PIPELINE_COLOR[s.stage] || brand.muted}44` }} />
          <div style={{ fontSize: 10, color: brand.muted, fontWeight: 600, whiteSpace: "nowrap" }}>{s.label}</div>
        </div>
      ))}
    </div>
  );
}

function LeadFollowUpRow({ lead, onSelect }) {
  const overdue = lead.follow_up_date && new Date(lead.follow_up_date + "T00:00:00") < new Date(new Date().toDateString());
  return (
    <div onClick={() => onSelect(lead)}
      style={{ display: "flex", alignItems: "center", gap: 12, padding: "11px 14px", borderBottom: `1px solid ${brand.border}`, cursor: "pointer", transition: "background 0.12s" }}
      onMouseEnter={e => e.currentTarget.style.background = brand.bg}
      onMouseLeave={e => e.currentTarget.style.background = "transparent"}
    >
      <div className="dispatch-pill" style={{ width: 10, height: 10, borderRadius: "50%", background: overdue ? brand.danger : brand.blue, flexShrink: 0 }} />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 600, fontSize: 13, color: brand.text, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {lead.business_name}
        </div>
        <div style={{ fontSize: 11, color: brand.muted, marginTop: 1 }}>
          {lead.contact_name || "—"} · {STAGE_LABEL[lead.stage] || lead.stage}
        </div>
      </div>
      <div style={{ flexShrink: 0, fontSize: 11, fontWeight: 700, color: overdue ? brand.danger : brand.muted, whiteSpace: "nowrap" }}>
        {overdue ? "Overdue" : "Due"} {new Date(lead.follow_up_date + "T00:00:00").toLocaleDateString()}
      </div>
    </div>
  );
}

const STAGE_LABEL = { new: "New", contacted: "Contacted", qualified: "Qualified", proposal: "Proposal", won: "Won", lost: "Lost" };

function StatusChart({ counts: serverCounts = {} }) {
  const statuses = ["Open", "In Progress", "Awaiting Client", "On Hold", "Resolved", "Closed"];
  const counts = Object.fromEntries(statuses.map(s => [s, serverCounts[s] ?? 0]));
  const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {statuses.filter(s => counts[s] > 0).map(s => (
        <div key={s} style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ width: 80, fontSize: 11, color: brand.muted, textAlign: "right" }}>{s}</div>
          <div style={{ flex: 1, height: 14, background: "#f3f4f6", borderRadius: "var(--dispatch-radius-sm)", overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${(counts[s] / total) * 100}%`, background: STATUS_COLOR[s] || brand.muted, borderRadius: "var(--dispatch-radius-sm)" }} />
          </div>
          <div style={{ width: 24, fontSize: 11, fontWeight: 700, color: brand.text }}>{counts[s]}</div>
        </div>
      ))}
    </div>
  );
}

// ─── Main page ────────────────────────────────────────────────────────────────
const ACTIVE_STATUSES = new Set(["Open", "In Progress", "Awaiting Client"]);

export default function DashboardPage({ user, onSelectTicket, onNavigate, showToast, features }) {
  const navigate = useNavigate();
  const [data,    setData]    = useState(null);
  const [loading, setLoading] = useState(true);
  const [error,   setError]   = useState(false);
  const [tick,    setTick]    = useState(0);

  // `silent` = background refresh: keep showing the last good data and don't toast on failure.
  const load = useCallback((silent = false) => {
    getDashboard()
      .then(d => { setData(d); setError(false); })
      .catch(() => {
        if (silent) return;
        setError(true);
        showToast("Failed to load dashboard.", "err");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const changeDuplicate = (request, group) => request(group.key)
    .catch(err => showToast(err.response?.data?.detail || "Failed to save.", "err"))
    .finally(() => load(true));

  // Re-render SLA countdowns every 60s; refetch the data every 2 min while the tab is visible.
  useEffect(() => {
    const countdown = setInterval(() => setTick(t => t + 1), 60000);
    const refetch = setInterval(() => { if (!document.hidden) load(true); }, 120000);
    return () => { clearInterval(countdown); clearInterval(refetch); };
  }, [load]);

  if (loading) return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "center", padding: "80px 0", color: brand.muted, fontSize: 14 }}>
      Loading dashboard…
    </div>
  );

  if (!data) return (
    <div style={{ padding: "80px 0", textAlign: "center", color: brand.muted, fontSize: 14 }}>
      {error ? "Couldn't load the dashboard." : ""}
      {error && (
        <div style={{ marginTop: 12 }}>
          <button onClick={() => { setLoading(true); load(); }} style={{ background: brand.blue, color: "#fff", border: "none", borderRadius: "var(--dispatch-radius-md)", padding: "8px 18px", fontSize: 13, fontWeight: 600, cursor: "pointer", fontFamily: "inherit" }}>
            Retry
          </button>
        </div>
      )}
    </div>
  );

  const {
    stats, funnel, my_active, sla_urgent, recent_open,
    priority_counts = {}, status_counts = {}, sla_breached_ids = [], sla_warning_ids = [],
    lead_stats = [], lead_pipeline = [], leads_follow_up = [],
  } = data;
  // Lifetime totals aren't actionable; the headline row is the four "needs attention" counts.
  const HEADLINE_STATS = ["Active", "Urgent", "SLA Breached", "SLA Warning (< 2h)"];
  const headlineStats = stats.filter(s => HEADLINE_STATS.includes(s.label));
  const breachedIds = new Set(sla_breached_ids);
  const warningIds = new Set(sla_warning_ids);

  const nav = (label, quick) => onNavigate && onNavigate({ quick: quick ? { label, fn: quick } : null });
  const leadStatNav = {
    "Total Leads":  () => navigate("/leads"),
    "Active Leads": () => navigate("/leads"),
    "Won":          () => navigate("/leads"),
    "Lost":         () => navigate("/leads"),
  };

  // Map each stat card label to a navigation action
  const statNav = {
    "Active":             () => nav("Active", t => ACTIVE_STATUSES.has(t.status)),
    "Urgent":             () => nav("Urgent", t => t.priority === "Urgent"),
    // Filter by the server's IDs so the list matches the card (paused SLA clocks are excluded).
    "SLA Breached":       () => nav("SLA Breached", t => breachedIds.has(t.id)),
    "SLA Warning (< 2h)": () => nav("SLA Warning", t => warningIds.has(t.id)),
  };

  return (
    <div>
      {/* Header */}
      <div style={{ marginBottom: 24, display: "flex", justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <div style={{ fontWeight: 800, fontSize: 22, color: brand.text, marginBottom: 2 }}>
            Welcome back, {user?.name?.split(" ")[0] || "there"}
          </div>
          <div style={{ fontSize: 13, color: brand.muted }}>
            {new Date().toLocaleDateString("en-CA", { weekday: "long", year: "numeric", month: "long", day: "numeric" })}
          </div>
        </div>
        <button onClick={() => load()} style={{ background: "none", border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)", padding: "6px 14px", fontSize: 12, color: brand.muted, cursor: "pointer", fontFamily: "inherit" }}>
          Refresh
        </button>
      </div>

      <DuplicatesWarning groups={data.duplicates} isAdmin={user?.role === "admin"}
        onHide={g => changeDuplicate(hideDuplicate, g)} onShowAgain={g => changeDuplicate(showDuplicateAgain, g)} onOpen={r => navigate(
        r.type === "client" ? `/clients/${r.id}`
          : r.type === "lead" ? `/leads?search=${encodeURIComponent(r.name)}`
          : "/settings?tab=materials"
      )} />

      {/* Headline counts */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 12, marginBottom: 24 }}>
        {headlineStats.map(s => <StatCard key={s.label} {...s} onClick={statNav[s.label]} />)}
      </div>

      {/* Work: what needs attention now */}
      <GroupLabel>Work</GroupLabel>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16, marginBottom: 16 }}>
        {/* SLA at risk */}
        <Section
          title={`SLA at Risk (${sla_urgent.length})`}
          accent={sla_urgent.some(t => {
            const s = slaCountdown(t.sla_resolution_due, t.created_at, t.sla_paused_at);
            return s?.breached;
          }) ? brand.danger : brand.amber}
          empty="No tickets with SLA warnings."
          onViewAll={() => nav("SLA at Risk", t => breachedIds.has(t.id) || warningIds.has(t.id))}
        >
          {sla_urgent.length > 0 && sla_urgent.map(t => <TicketRow key={t.id} ticket={t} onSelect={onSelectTicket} />)}
        </Section>

        {/* My active tickets */}
        <Section title={`My Active Tickets (${my_active.length})`} accent={brand.blue}
          empty="No active tickets assigned to you."
          onViewAll={() => nav("My Active Tickets", t => t.assigned_to === user?.id && ACTIVE_STATUSES.has(t.status))}>
          {my_active.length > 0 && my_active.map(t => <TicketRow key={t.id} ticket={t} onSelect={onSelectTicket} />)}
        </Section>
      </div>

      {/* Recent open */}
      <Section title={`Recent Open Tickets (${recent_open.length})`} accent={brand.muted}
        empty="No other open tickets."
        onViewAll={() => nav("Open Tickets", t => t.status === "Open")}>
        {recent_open.length > 0 && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 0 }}>
            {recent_open.map(t => (
              <div key={t.id} style={{ borderRight: `1px solid ${brand.border}` }}>
                <TicketRow ticket={t} onSelect={onSelectTicket} />
              </div>
            ))}
          </div>
        )}
      </Section>

      {/* Charts (counts come from the server, over every ticket) */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16, marginTop: 16 }}>
        <div style={{ background: brand.surface, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "16px 20px" }}>
          <div style={{ fontWeight: 700, fontSize: 13, color: brand.text, marginBottom: 14 }}>Active Tickets by Priority</div>
          <PriorityChart counts={priority_counts} />
        </div>
        <div style={{ background: brand.surface, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "16px 20px" }}>
          <div style={{ fontWeight: 700, fontSize: 13, color: brand.text, marginBottom: 14 }}>Tickets by Status</div>
          <StatusChart counts={status_counts} />
        </div>
      </div>

      {/* Finance: Quote -> Ticket -> Invoice funnel */}
      {features?.quotes !== false && funnel?.length > 0 && (
        <>
          <GroupLabel>Finance</GroupLabel>
          <FunnelWidget stages={funnel} onNewProject={() => navigate("/projects")} />
        </>
      )}

      {/* Customers: leads */}
      {features?.leads !== false && lead_stats.length > 0 && (
        <>
          <GroupLabel>Customers</GroupLabel>
          <div style={{ fontWeight: 800, fontSize: 16, color: brand.text, margin: "0 0 12px" }}>Leads</div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 12, marginBottom: 20 }}>
            {lead_stats.map(s => <StatCard key={s.label} {...s} onClick={leadStatNav[s.label]} />)}
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16 }}>
            <div style={{ background: brand.surface, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "16px 20px" }}>
              <div style={{ fontWeight: 700, fontSize: 13, color: brand.text, marginBottom: 14 }}>Pipeline by Stage</div>
              <LeadPipelineChart stages={lead_pipeline} />
            </div>

            <Section title={`Leads to Follow Up (${leads_follow_up.length})`} accent={brand.blue}
              empty="No follow-ups scheduled."
              onViewAll={() => navigate("/leads")}>
              {leads_follow_up.length > 0 && leads_follow_up.map(l => (
                <LeadFollowUpRow key={l.id} lead={l} onSelect={() => navigate("/leads")} />
              ))}
            </Section>
          </div>
        </>
      )}
    </div>
  );
}
