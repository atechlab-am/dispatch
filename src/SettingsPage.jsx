import { useState, useEffect, useRef, Fragment } from "react";
import { listUsers, createUser, updateUser, deactivateUser, changeOwnPassword } from "./api/users.js";
import { getSetupStatus } from "./api/setup.js";
import { listPortalAccounts, createPortalAccount, updatePortalAccount, deletePortalAccount } from "./api/portal.js";
import { listClients } from "./api/clients.js";
import { listCannedResponses, createCannedResponse, updateCannedResponse, deleteCannedResponse } from "./api/cannedResponses.js";
import {
  listMaterials, createMaterial, updateMaterial, deleteMaterial, importMaterialsCsv,
  listMaterialCategories, bulkSetMaterialCategory, bulkDeleteMaterials, bulkAdjustMaterialPrice,
} from "./api/materials.js";
import { listBackupRuns, triggerBackup, listAvailableBackups, restoreBackup } from "./api/backups.js";
import { me, setup2fa, enable2fa, disable2fa } from "./api/auth.js";
import { listApiKeys, createApiKey, revokeApiKey } from "./api/apiKeys.js";

const brand = {
  blue: "var(--dispatch-primary)",
  accent: "#F59E0B",
  bg: "var(--dispatch-bg)",
  surface: "var(--dispatch-surface)",
  border: "var(--dispatch-border)",
  text: "var(--dispatch-text)",
  muted: "var(--dispatch-muted)",
  success: "#1a8f4a",
  danger: "#c0392b",
};

const inp = {
  width: "100%",
  padding: "8px 11px",
  border: `1px solid ${brand.border}`,
  borderRadius: "var(--dispatch-radius-md)",
  fontSize: 13,
  color: brand.text,
  background: "#fff",
  outline: "none",
  fontFamily: "inherit",
  boxSizing: "border-box",
};

const FieldLabel = ({ children }) => (
  <div style={{ fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", marginBottom: 4 }}>
    {children}
  </div>
);

const Btn = ({ onClick, children, variant = "primary", small, disabled, type = "button" }) => {
  const s = {
    primary:   { background: brand.blue,    color: "var(--dispatch-on-color)",          border: "none" },
    secondary: { background: "#fff",         color: brand.blue,      border: `1.5px solid ${brand.blue}` },
    danger:    { background: "#fff",         color: brand.danger,    border: `1.5px solid ${brand.danger}` },
    accent:    { background: brand.accent,   color: "var(--dispatch-on-color)",          border: "none" },
    ghost:     { background: "transparent",  color: brand.muted,     border: `1px solid ${brand.border}` },
  }[variant];
  return (
    <button type={type} onClick={onClick} disabled={disabled}
      style={{ ...s, padding: small ? "5px 12px" : "8px 18px", borderRadius: "var(--dispatch-radius-md)", fontSize: small ? 12 : 13, fontWeight: 600, cursor: disabled ? "not-allowed" : "pointer", fontFamily: "inherit", opacity: disabled ? 0.6 : 1 }}>
      {children}
    </button>
  );
};

// ─── Add User form ────────────────────────────────────────────────────────────
function AddUserForm({ onAdded, showToast }) {
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "technician" });
  const [saving, setSaving] = useState(false);

  const up = (k, v) => setForm(p => ({ ...p, [k]: v }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.name || !form.email || !form.password) return;
    setSaving(true);
    try {
      const user = await createUser(form);
      onAdded(user);
      setForm({ name: "", email: "", password: "", role: "technician" });
      showToast("User created.", "ok");
    } catch (err) {
      const msg = err.response?.data?.detail ?? "Failed to create user.";
      showToast(msg, "err");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit}>
      <div style={{ background: brand.bg, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "16px 18px", marginTop: 24 }}>
        <div style={{ fontSize: 12, fontWeight: 700, color: brand.blue, textTransform: "uppercase", letterSpacing: "0.5px", marginBottom: 14 }}>
          Add User
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr auto auto", gap: 10, alignItems: "flex-end" }}>
          <div>
            <FieldLabel>Name</FieldLabel>
            <input style={inp} value={form.name} onChange={e => up("name", e.target.value)} placeholder="Full name" required />
          </div>
          <div>
            <FieldLabel>Email</FieldLabel>
            <input style={inp} type="email" value={form.email} onChange={e => up("email", e.target.value)} placeholder="user@example.com" required />
          </div>
          <div>
            <FieldLabel>Password</FieldLabel>
            <input style={inp} type="password" value={form.password} onChange={e => up("password", e.target.value)} placeholder="Temporary password" required />
          </div>
          <div>
            <FieldLabel>Role</FieldLabel>
            <select style={inp} value={form.role} onChange={e => up("role", e.target.value)}>
              <option value="technician">Technician</option>
              <option value="admin">Admin</option>
            </select>
          </div>
          <div style={{ paddingTop: 18 }}>
            <Btn type="submit" variant="accent" disabled={saving}>{saving ? "Adding…" : "+ Add"}</Btn>
          </div>
        </div>
      </div>
    </form>
  );
}

// ─── Edit User row ────────────────────────────────────────────────────────────
function UserRow({ user, currentUserId, onUpdated, onDeactivated, showToast }) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: user.name, email: user.email, role: user.role, password: "" });
  const [saving, setSaving] = useState(false);

  const up = (k, v) => setForm(p => ({ ...p, [k]: v }));

  const handleSave = async () => {
    setSaving(true);
    try {
      const updated = await updateUser(user.id, {
        name: form.name,
        email: form.email,
        role: form.role,
        active: user.active,
        password: form.password,
      });
      onUpdated(updated);
      setEditing(false);
      setForm(p => ({ ...p, password: "" }));
      showToast("User updated.", "ok");
    } catch (err) {
      const msg = err.response?.data?.detail ?? "Failed to update user.";
      showToast(msg, "err");
    } finally {
      setSaving(false);
    }
  };

  const handleDeactivate = async () => {
    if (!window.confirm(`Deactivate ${user.name}? They will no longer be able to sign in.`)) return;
    try {
      await deactivateUser(user.id);
      onDeactivated(user.id);
      showToast("User deactivated.", "ok");
    } catch (err) {
      const msg = err.response?.data?.detail ?? "Failed to deactivate user.";
      showToast(msg, "err");
    }
  };

  const handleActivate = async () => {
    try {
      onUpdated(await updateUser(user.id, { name: user.name, email: user.email, role: user.role, active: true, password: "" }));
      showToast("User activated. They can sign in again.", "ok");
    } catch (err) {
      showToast(err.response?.data?.detail ?? "Failed to activate user.", "err");
    }
  };

  const isSelf = user.id === currentUserId;

  const roleBadge = (role) => {
    const color = role === "admin" ? brand.blue : brand.muted;
    return (
      <span className="dispatch-pill" style={{ background: color, color: "#fff", borderRadius: 20, padding: "2px 10px", fontSize: 11, fontWeight: 700, textTransform: "uppercase" }}>
        {role}
      </span>
    );
  };

  const statusBadge = (active) => (
    <span className="dispatch-pill" style={{ background: active ? "#dcfce7" : "#f3f4f6", color: active ? brand.success : brand.muted, borderRadius: 20, padding: "2px 10px", fontSize: 11, fontWeight: 700, textTransform: "uppercase" }}>
      {active ? "Active" : "Inactive"}
    </span>
  );

  const cellStyle = { padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, verticalAlign: "middle" };

  if (editing) {
    return (
      <tr style={{ background: "#e8f0fe", boxShadow: `inset 3px 0 0 ${brand.blue}` }}>
        <td style={cellStyle}>
          <input style={{ ...inp, width: "100%" }} value={form.name} onChange={e => up("name", e.target.value)} />
        </td>
        <td style={cellStyle}>
          <input style={{ ...inp, width: "100%" }} type="email" value={form.email} onChange={e => up("email", e.target.value)} />
        </td>
        <td style={cellStyle}>
          <select style={inp} value={form.role} onChange={e => up("role", e.target.value)}>
            <option value="technician">Technician</option>
            <option value="admin">Admin</option>
          </select>
        </td>
        <td style={cellStyle}>
          <input style={{ ...inp, width: "100%" }} type="password" value={form.password} onChange={e => up("password", e.target.value)} placeholder="Leave blank to keep current" />
        </td>
        <td style={{ ...cellStyle, whiteSpace: "nowrap" }}>—</td>
        <td style={{ ...cellStyle, whiteSpace: "nowrap" }}>
          <div style={{ display: "flex", gap: 6 }}>
            <Btn onClick={handleSave} variant="accent" small disabled={saving}>{saving ? "Saving…" : "Save"}</Btn>
            <Btn onClick={() => { setEditing(false); setForm({ name: user.name, email: user.email, role: user.role, password: "" }); }} variant="ghost" small>Cancel</Btn>
          </div>
        </td>
      </tr>
    );
  }

  return (
    <tr style={{ background: user.active ? brand.surface : "#f9fafb" }}>
      <td style={{ ...cellStyle, fontWeight: 600, color: user.active ? brand.text : brand.muted }}>{user.name}{isSelf && <span style={{ marginLeft: 6, fontSize: 10, color: brand.muted }}>(you)</span>}</td>
      <td style={{ ...cellStyle, color: brand.muted, fontSize: 13 }}>{user.email}</td>
      <td style={cellStyle}>{roleBadge(user.role)}</td>
      <td style={cellStyle}>—</td>
      <td style={cellStyle}>{statusBadge(user.active)}</td>
      <td style={{ ...cellStyle, whiteSpace: "nowrap" }}>
        <div style={{ display: "flex", gap: 6 }}>
          <Btn onClick={() => setEditing(true)} variant="secondary" small>Edit</Btn>
          {!isSelf && user.active && (
            <Btn onClick={handleDeactivate} variant="danger" small>Deactivate</Btn>
          )}
          {!user.active && <Btn onClick={handleActivate} variant="ghost" small>Activate</Btn>}
        </div>
      </td>
    </tr>
  );
}

// ─── Users tab ────────────────────────────────────────────────────────────────
function UsersTab({ currentUserId, showToast }) {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    listUsers()
      .then(setUsers)
      .catch(() => showToast("Failed to load users.", "err"))
      .finally(() => setLoading(false));
  }, []);

  const handleAdded = (user) => setUsers(p => [...p, user]);
  const handleUpdated = (updated) => setUsers(p => p.map(u => u.id === updated.id ? updated : u));
  const handleDeactivated = (id) => setUsers(p => p.map(u => u.id === id ? { ...u, active: false } : u));

  if (loading) return <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>Loading…</div>;

  return (
    <div>
      <div style={{ fontSize: 13, color: brand.muted, marginBottom: 18 }}>
        Manage who can access Dispatch. Admins can manage users and settings. Technicians can create and edit tickets.
      </div>

      <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ background: brand.bg }}>
              {["Name", "Email", "Role", "New Password", "Status", "Actions"].map(h => (
                <th key={h} style={{ padding: "10px 14px", textAlign: "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {users.map(u => (
              <UserRow
                key={u.id}
                user={u}
                currentUserId={currentUserId}
                onUpdated={handleUpdated}
                onDeactivated={handleDeactivated}
                showToast={showToast}
              />
            ))}
          </tbody>
        </table>
      </div>

      <AddUserForm onAdded={handleAdded} showToast={showToast} />
    </div>
  );
}

// ─── Password tab ─────────────────────────────────────────────────────────────
function PasswordTab({ showToast }) {
  const [form, setForm] = useState({ current: "", next: "", confirm: "" });
  const [saving, setSaving] = useState(false);

  const up = (k, v) => setForm(p => ({ ...p, [k]: v }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.next !== form.confirm) {
      showToast("New passwords do not match.", "err");
      return;
    }
    if (form.next.length < 8) {
      showToast("New password must be at least 8 characters.", "err");
      return;
    }
    setSaving(true);
    try {
      await changeOwnPassword(form.current, form.next);
      setForm({ current: "", next: "", confirm: "" });
      showToast("Password changed successfully.", "ok");
    } catch (err) {
      const msg = err.response?.data?.detail ?? "Failed to change password.";
      showToast(msg, "err");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} style={{ maxWidth: 420 }}>
      <div style={{ fontSize: 13, color: brand.muted, marginBottom: 20 }}>
        Change your account password. You will remain signed in after changing it.
      </div>
      {[
        ["current", "Current Password", "Your current password"],
        ["next",    "New Password",     "At least 8 characters"],
        ["confirm", "Confirm New Password", "Repeat new password"],
      ].map(([key, label, ph]) => (
        <div key={key} style={{ marginBottom: 16 }}>
          <FieldLabel>{label}</FieldLabel>
          <input
            type="password"
            value={form[key]}
            onChange={e => up(key, e.target.value)}
            placeholder={ph}
            required
            style={inp}
          />
        </div>
      ))}
      <Btn type="submit" variant="accent" disabled={saving}>
        {saving ? "Changing…" : "Change Password"}
      </Btn>
    </form>
  );
}

// ─── Portal Accounts tab ──────────────────────────────────────────────────────
function PortalAccountsTab({ showToast }) {
  const [accounts, setAccounts] = useState([]);
  const [clients, setClients] = useState([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState({ client_id: "", name: "", email: "", password: "" });
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState(null); // { id, name, email, password, active }

  const up = (k, v) => setForm(p => ({ ...p, [k]: v }));

  useEffect(() => {
    Promise.all([listPortalAccounts(), listClients()])
      .then(([accts, cls]) => { setAccounts(accts); setClients(cls); })
      .catch(() => showToast("Failed to load portal accounts.", "err"))
      .finally(() => setLoading(false));
  }, []);

  const clientName = (id) => clients.find(c => c.id === id)?.name || `Client #${id}`;

  async function handleAdd(e) {
    e.preventDefault();
    if (!form.client_id || !form.name || !form.email || !form.password) return;
    setSaving(true);
    try {
      const acct = await createPortalAccount({ ...form, client_id: parseInt(form.client_id) });
      setAccounts(p => [...p, acct]);
      setForm({ client_id: "", name: "", email: "", password: "" });
      showToast("Portal account created.", "ok");
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to create account.", "err");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveEdit(id) {
    setSaving(true);
    try {
      const patch = {};
      if (editing.name) patch.name = editing.name;
      if (editing.email) patch.email = editing.email;
      if (editing.password) patch.password = editing.password;
      if (editing.active !== undefined) patch.active = editing.active;
      const updated = await updatePortalAccount(id, patch);
      setAccounts(p => p.map(a => a.id === id ? updated : a));
      setEditing(null);
      showToast("Portal account updated.", "ok");
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to update account.", "err");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id, name) {
    if (!window.confirm(`Delete portal account for ${name}? They will no longer be able to sign in.`)) return;
    try {
      await deletePortalAccount(id);
      setAccounts(p => p.filter(a => a.id !== id));
      showToast("Portal account deleted.", "ok");
    } catch {
      showToast("Failed to delete account.", "err");
    }
  }

  if (loading) return <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>Loading…</div>;

  const cellStyle = { padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, verticalAlign: "middle" };

  return (
    <div>
      <div style={{ fontSize: 13, color: brand.muted, marginBottom: 18 }}>
        Create login accounts for clients to access their portal at <strong>/p/[client-slug]</strong>. Set a slug on the client record first, then create a portal account. Each account is scoped to that client's tickets and invoices only.
      </div>

      <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ background: brand.bg }}>
              {["Client", "Portal URL", "Name", "Email", "Status", "Actions"].map(h => (
                <th key={h} style={{ padding: "10px 14px", textAlign: "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {accounts.length === 0 && (
              <tr>
                <td colSpan={6} style={{ ...cellStyle, color: brand.muted, textAlign: "center", fontSize: 13 }}>
                  No portal accounts yet.
                </td>
              </tr>
            )}
            {accounts.map(a => {
              const c = clients.find(cl => cl.id === a.client_id);
              const slug = c?.slug;
              return editing?.id === a.id ? (
              <tr key={a.id} style={{ background: "#f0f6ff" }}>
                <td style={cellStyle}>{clientName(a.client_id)}</td>
                <td style={{ ...cellStyle, fontSize: 12, color: brand.muted }}>{slug ? `/p/${slug}` : "—"}</td>
                <td style={cellStyle}>
                  <input style={{ ...inp, width: "100%" }} value={editing.name} onChange={e => setEditing(p => ({ ...p, name: e.target.value }))} />
                </td>
                <td style={cellStyle}>
                  <input style={{ ...inp, width: "100%" }} type="email" value={editing.email} onChange={e => setEditing(p => ({ ...p, email: e.target.value }))} />
                </td>
                <td style={cellStyle}>
                  <input style={{ ...inp, width: "100%" }} type="password" value={editing.password} onChange={e => setEditing(p => ({ ...p, password: e.target.value }))} placeholder="New password (leave blank to keep)" />
                </td>
                <td style={{ ...cellStyle, whiteSpace: "nowrap" }}>
                  <div style={{ display: "flex", gap: 6 }}>
                    <Btn onClick={() => handleSaveEdit(a.id)} variant="accent" small disabled={saving}>{saving ? "Saving…" : "Save"}</Btn>
                    <Btn onClick={() => setEditing(null)} variant="ghost" small>Cancel</Btn>
                  </div>
                </td>
              </tr>
            ) : (
              <tr key={a.id} style={{ background: a.active ? brand.surface : "#f9fafb" }}>
                <td style={{ ...cellStyle, fontWeight: 600, color: brand.text }}>{clientName(a.client_id)}</td>
                <td style={{ ...cellStyle, fontSize: 12, color: slug ? brand.blue : brand.muted }}>
                  {slug ? <code style={{ background: "#f0f6ff", padding: "2px 6px", borderRadius: "var(--dispatch-radius-sm)" }}>/p/{slug}</code> : <span style={{ color: "#e67e22" }}>no slug set</span>}
                </td>
                <td style={{ ...cellStyle, color: brand.text }}>{a.name}</td>
                <td style={{ ...cellStyle, color: brand.muted, fontSize: 13 }}>{a.email}</td>
                <td style={cellStyle}>
                  <span className="dispatch-pill" style={{ background: a.active ? "#dcfce7" : "#f3f4f6", color: a.active ? brand.success : brand.muted, borderRadius: 20, padding: "2px 10px", fontSize: 11, fontWeight: 700, textTransform: "uppercase" }}>
                    {a.active ? "Active" : "Inactive"}
                  </span>
                </td>
                <td style={{ ...cellStyle, whiteSpace: "nowrap" }}>
                  <div style={{ display: "flex", gap: 6 }}>
                    <Btn onClick={() => setEditing({ id: a.id, name: a.name, email: a.email, password: "" })} variant="secondary" small>Edit</Btn>
                    {a.active ? (
                      <Btn onClick={() => updatePortalAccount(a.id, { active: false }).then(u => setAccounts(p => p.map(x => x.id === a.id ? u : x))).catch(() => showToast("Failed.", "err"))} variant="ghost" small>Disable</Btn>
                    ) : (
                      <Btn onClick={() => updatePortalAccount(a.id, { active: true }).then(u => setAccounts(p => p.map(x => x.id === a.id ? u : x))).catch(() => showToast("Failed.", "err"))} variant="secondary" small>Enable</Btn>
                    )}
                    <Btn onClick={() => handleDelete(a.id, a.name)} variant="danger" small>Delete</Btn>
                  </div>
                </td>
              </tr>
            );
            })}
          </tbody>
        </table>
      </div>

      <form onSubmit={handleAdd}>
        <div style={{ background: brand.bg, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", padding: "16px 18px", marginTop: 24 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: brand.blue, textTransform: "uppercase", letterSpacing: "0.5px", marginBottom: 14 }}>
            Add Portal Account
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr 1fr auto", gap: 10, alignItems: "flex-end" }}>
            <div>
              <FieldLabel>Client</FieldLabel>
              <select style={inp} value={form.client_id} onChange={e => up("client_id", e.target.value)} required>
                <option value="">Select client…</option>
                {clients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
            <div>
              <FieldLabel>Name</FieldLabel>
              <input style={inp} value={form.name} onChange={e => up("name", e.target.value)} placeholder="Contact name" required />
            </div>
            <div>
              <FieldLabel>Email</FieldLabel>
              <input style={inp} type="email" value={form.email} onChange={e => up("email", e.target.value)} placeholder="client@example.com" required />
            </div>
            <div>
              <FieldLabel>Password</FieldLabel>
              <input style={inp} type="password" value={form.password} onChange={e => up("password", e.target.value)} placeholder="Min 8 characters" required minLength={8} />
            </div>
            <div style={{ paddingTop: 18 }}>
              <Btn type="submit" variant="accent" disabled={saving}>{saving ? "Adding…" : "+ Add"}</Btn>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}

// ─── Canned Responses tab ─────────────────────────────────────────────────────
function CannedResponsesTab({ showToast }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null); // null | {} | existing row
  const [saving, setSaving] = useState(false);

  const load = () => {
    setLoading(true);
    listCannedResponses()
      .then(setItems)
      .catch(() => showToast("Failed to load canned responses.", "err"))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const handleSave = async () => {
    setSaving(true);
    try {
      if (editing.id) {
        await updateCannedResponse(editing.id, { name: editing.name, body: editing.body });
      } else {
        await createCannedResponse({ name: editing.name, body: editing.body });
      }
      showToast("Saved.", "ok");
      setEditing(null);
      load();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Save failed.", "err");
    } finally { setSaving(false); }
  };

  const handleDelete = async (id) => {
    if (!window.confirm("Delete this canned response?")) return;
    try {
      await deleteCannedResponse(id);
      showToast("Deleted.", "ok");
      load();
    } catch { showToast("Delete failed.", "err"); }
  };

  if (editing !== null) {
    return (
      <div style={{ maxWidth: 560 }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 16 }}>{editing.id ? "Edit Canned Response" : "New Canned Response"}</div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Name</FieldLabel>
          <input style={inp} value={editing.name} onChange={e => setEditing(p => ({ ...p, name: e.target.value }))} placeholder="e.g. Password Reset" />
        </div>
        <div style={{ marginBottom: 20 }}>
          <FieldLabel>Body</FieldLabel>
          <textarea style={{ ...inp, minHeight: 120, resize: "vertical" }} value={editing.body} onChange={e => setEditing(p => ({ ...p, body: e.target.value }))} placeholder="The text inserted into the comment box…" />
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Btn onClick={handleSave} disabled={saving || !editing.name?.trim()}>{saving ? "Saving…" : "Save"}</Btn>
          <Btn variant="ghost" onClick={() => setEditing(null)}>Cancel</Btn>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginBottom: 18 }}>
        <div style={{ fontSize: 13, color: brand.muted }}>
          Reusable snippets technicians can insert into ticket comments.
        </div>
        <Btn variant="accent" small onClick={() => setEditing({ name: "", body: "" })}>+ New Response</Btn>
      </div>
      {loading ? (
        <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>Loading…</div>
      ) : items.length === 0 ? (
        <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>No canned responses yet.</div>
      ) : (
        <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: brand.bg }}>
                {["Name", "Body", ""].map(h => (
                  <th key={h} style={{ padding: "10px 14px", textAlign: "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map(r => (
                <tr key={r.id}>
                  <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, fontWeight: 600 }}>{r.name}</td>
                  <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, color: brand.muted, maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.body}</td>
                  <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, whiteSpace: "nowrap" }}>
                    <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                      <Btn small variant="secondary" onClick={() => setEditing(r)}>Edit</Btn>
                      <Btn small variant="danger" onClick={() => handleDelete(r.id)}>Delete</Btn>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ─── Materials tab ─────────────────────────────────────────────────────────────
function MaterialsTab({ showToast }) {
  const [items, setItems] = useState([]);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null); // null | {} | existing row
  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState("");
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null); // { created, errors } after a run
  const fileInputRef = useRef(null);

  const [selectedIds, setSelectedIds] = useState(new Set());
  const [bulkAction, setBulkAction] = useState(null); // null | "category" | "delete" | "price"
  const [bulkCategory, setBulkCategory] = useState("");
  const [bulkPriceMode, setBulkPriceMode] = useState("percent");
  const [bulkPriceValue, setBulkPriceValue] = useState("");
  const [bulkBusy, setBulkBusy] = useState(false);

  const load = () => {
    setLoading(true);
    listMaterials()
      .then(setItems)
      .catch(() => showToast("Failed to load materials.", "err"))
      .finally(() => setLoading(false));
  };

  const loadCategories = () => {
    listMaterialCategories().then(setCategories).catch(() => {});
  };

  useEffect(() => { load(); loadCategories(); }, []);

  const handleImportClick = () => fileInputRef.current?.click();

  const handleImportFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow re-selecting the same file next time
    if (!file) return;
    setImporting(true);
    setImportResult(null);
    try {
      const result = await importMaterialsCsv(file);
      setImportResult(result);
      if (result.errors.length === 0) {
        showToast(`Imported ${result.created} material${result.created === 1 ? "" : "s"}.`, "ok");
      } else {
        showToast(`Imported ${result.created}, ${result.errors.length} row${result.errors.length === 1 ? "" : "s"} skipped — see details below.`, "err");
      }
      load();
      loadCategories();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Import failed.", "err");
    } finally {
      setImporting(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const payload = { name: editing.name, category: editing.category || "", description: editing.description, unit_price: Number(editing.unit_price) || 0 };
      if (editing.id) {
        await updateMaterial(editing.id, payload);
      } else {
        await createMaterial(payload);
      }
      showToast("Saved.", "ok");
      setEditing(null);
      load();
      loadCategories();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Save failed.", "err");
    } finally { setSaving(false); }
  };

  const handleDelete = async (id) => {
    if (!window.confirm("Delete this material?")) return;
    try {
      await deleteMaterial(id);
      showToast("Deleted.", "ok");
      load();
    } catch { showToast("Delete failed.", "err"); }
  };

  const filtered = search.trim()
    ? items.filter(m => {
        const q = search.trim().toLowerCase();
        return m.name.toLowerCase().includes(q) || (m.category || "").toLowerCase().includes(q);
      })
    : items;

  const allFilteredSelected = filtered.length > 0 && filtered.every(m => selectedIds.has(m.id));

  const toggleSelectAll = () => {
    setSelectedIds(prev => {
      if (allFilteredSelected) return new Set();
      const next = new Set(prev);
      filtered.forEach(m => next.add(m.id));
      return next;
    });
  };

  const toggleSelect = (id) => {
    setSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const clearBulk = () => {
    setSelectedIds(new Set());
    setBulkAction(null);
    setBulkCategory("");
    setBulkPriceMode("percent");
    setBulkPriceValue("");
  };

  const handleBulkCategory = async () => {
    setBulkBusy(true);
    try {
      const result = await bulkSetMaterialCategory([...selectedIds], bulkCategory);
      showToast(`Updated ${result.updated} material${result.updated === 1 ? "" : "s"}.`, "ok");
      clearBulk();
      load();
      loadCategories();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Bulk category update failed.", "err");
    } finally { setBulkBusy(false); }
  };

  const handleBulkDelete = async () => {
    if (!window.confirm(`Delete ${selectedIds.size} selected material${selectedIds.size === 1 ? "" : "s"}? This cannot be undone.`)) return;
    setBulkBusy(true);
    try {
      const result = await bulkDeleteMaterials([...selectedIds]);
      showToast(`Deleted ${result.updated} material${result.updated === 1 ? "" : "s"}.`, "ok");
      clearBulk();
      load();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Bulk delete failed.", "err");
    } finally { setBulkBusy(false); }
  };

  const handleBulkPrice = async () => {
    const value = Number(bulkPriceValue);
    if (Number.isNaN(value)) { showToast("Enter a valid number.", "err"); return; }
    setBulkBusy(true);
    try {
      const result = await bulkAdjustMaterialPrice([...selectedIds], bulkPriceMode, value);
      showToast(`Updated ${result.updated} material${result.updated === 1 ? "" : "s"}.`, "ok");
      clearBulk();
      load();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Bulk price adjustment failed.", "err");
    } finally { setBulkBusy(false); }
  };

  if (editing !== null) {
    return (
      <div style={{ maxWidth: 560 }}>
        <datalist id="material-categories">
          {categories.map(c => <option key={c} value={c} />)}
        </datalist>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 16 }}>{editing.id ? "Edit Material" : "New Material"}</div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Name</FieldLabel>
          <input style={inp} value={editing.name} onChange={e => setEditing(p => ({ ...p, name: e.target.value }))} placeholder="e.g. Cat6 Cable (per box)" />
        </div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Category (optional)</FieldLabel>
          <input style={inp} list="material-categories" value={editing.category || ""} onChange={e => setEditing(p => ({ ...p, category: e.target.value }))} placeholder="e.g. Networking" />
        </div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Description (optional)</FieldLabel>
          <input style={inp} value={editing.description} onChange={e => setEditing(p => ({ ...p, description: e.target.value }))} placeholder="Extra detail shown alongside the name" />
        </div>
        <div style={{ marginBottom: 20, maxWidth: 200 }}>
          <FieldLabel>Default Unit Price</FieldLabel>
          <input style={inp} type="number" min="0" step="0.01" value={editing.unit_price} onChange={e => setEditing(p => ({ ...p, unit_price: e.target.value }))} placeholder="0.00" />
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Btn onClick={handleSave} disabled={saving || !editing.name?.trim()}>{saving ? "Saving…" : "Save"}</Btn>
          <Btn variant="ghost" onClick={() => setEditing(null)}>Cancel</Btn>
        </div>
      </div>
    );
  }

  let lastCategory = Symbol("none"); // sentinel guarantees the first row's subheader always renders

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginBottom: 18, gap: 12 }}>
        <div style={{ fontSize: 13, color: brand.muted }}>
          Frequently used materials/parts, grouped by category. Searchable from quote line items to autofill description and price.
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <input ref={fileInputRef} type="file" accept=".csv,text/csv" onChange={handleImportFile} style={{ display: "none" }} />
          <Btn variant="secondary" small onClick={handleImportClick} disabled={importing}>{importing ? "Importing…" : "Import CSV"}</Btn>
          <Btn variant="accent" small onClick={() => setEditing({ name: "", category: "", description: "", unit_price: 0 })}>+ New Material</Btn>
        </div>
      </div>
      {importResult && importResult.errors.length > 0 && (
        <div style={{ background: "#fef2f2", border: "1px solid #fecaca", borderRadius: "var(--dispatch-radius-md)", padding: "12px 16px", marginBottom: 14, fontSize: 13 }}>
          <div style={{ fontWeight: 700, color: "#991b1b", marginBottom: 6 }}>
            Imported {importResult.created}, {importResult.errors.length} row{importResult.errors.length === 1 ? "" : "s"} skipped:
          </div>
          <ul style={{ margin: 0, paddingLeft: 18, color: "#991b1b" }}>
            {importResult.errors.map((e, i) => (
              <li key={i}>Row {e.row}: {e.message}</li>
            ))}
          </ul>
        </div>
      )}
      {!loading && items.length > 0 && (
        <input style={{ ...inp, maxWidth: 280, marginBottom: 14 }} value={search} onChange={e => setSearch(e.target.value)} placeholder="Search materials or categories…" />
      )}

      {selectedIds.size > 0 && (
        <div style={{ background: brand.bg, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)", padding: "10px 14px", marginBottom: 14, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span style={{ fontSize: 13, fontWeight: 700, color: brand.text }}>{selectedIds.size} selected</span>
          {bulkAction === null && (
            <div style={{ display: "flex", gap: 8 }}>
              <Btn small variant="secondary" onClick={() => setBulkAction("category")}>Set Category</Btn>
              <Btn small variant="secondary" onClick={() => setBulkAction("price")}>Adjust Price</Btn>
              <Btn small variant="danger" onClick={handleBulkDelete} disabled={bulkBusy}>Delete Selected</Btn>
              <Btn small variant="ghost" onClick={clearBulk}>Clear</Btn>
            </div>
          )}
          {bulkAction === "category" && (
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <datalist id="material-categories-bulk">
                {categories.map(c => <option key={c} value={c} />)}
              </datalist>
              <input style={{ ...inp, width: 200 }} list="material-categories-bulk" value={bulkCategory} onChange={e => setBulkCategory(e.target.value)} placeholder="New category" autoFocus />
              <Btn small onClick={handleBulkCategory} disabled={bulkBusy}>{bulkBusy ? "Applying…" : "Apply"}</Btn>
              <Btn small variant="ghost" onClick={clearBulk}>Cancel</Btn>
            </div>
          )}
          {bulkAction === "price" && (
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <select style={{ ...inp, width: 160 }} value={bulkPriceMode} onChange={e => setBulkPriceMode(e.target.value)}>
                <option value="percent">Adjust by %</option>
                <option value="flat">Adjust by $</option>
                <option value="set">Set to $</option>
              </select>
              <input style={{ ...inp, width: 120 }} type="number" step="0.01" value={bulkPriceValue} onChange={e => setBulkPriceValue(e.target.value)} placeholder={bulkPriceMode === "percent" ? "e.g. 10" : "e.g. 5.00"} autoFocus />
              <Btn small onClick={handleBulkPrice} disabled={bulkBusy || bulkPriceValue === ""}>{bulkBusy ? "Applying…" : "Apply"}</Btn>
              <Btn small variant="ghost" onClick={clearBulk}>Cancel</Btn>
            </div>
          )}
        </div>
      )}

      {loading ? (
        <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>Loading…</div>
      ) : items.length === 0 ? (
        <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>
          No materials yet. Add one, or import a CSV with <code>name</code>, <code>category</code>, <code>description</code>, <code>unit_price</code> columns.
        </div>
      ) : (
        <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: brand.bg }}>
                <th style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}`, width: 32 }}>
                  <input type="checkbox" checked={allFilteredSelected} onChange={toggleSelectAll} aria-label="Select all materials" />
                </th>
                {["Name", "Description", "Unit Price", ""].map((h, i) => (
                  <th key={h} style={{ padding: "10px 14px", textAlign: i === 2 ? "right" : "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map(r => {
                const showCategoryHeader = r.category !== lastCategory;
                lastCategory = r.category;
                return (
                  <Fragment key={r.id}>
                    {showCategoryHeader && (
                      <tr>
                        <td colSpan={5} style={{ padding: "8px 14px", background: brand.bg, borderBottom: `1px solid ${brand.border}`, fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px" }}>
                          {r.category || "Uncategorized"}
                        </td>
                      </tr>
                    )}
                    <tr>
                      <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}` }}>
                        <input type="checkbox" checked={selectedIds.has(r.id)} onChange={() => toggleSelect(r.id)} aria-label={`Select ${r.name}`} />
                      </td>
                      <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, fontWeight: 600 }}>{r.name}</td>
                      <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, color: brand.muted, maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.description}</td>
                      <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, textAlign: "right", fontWeight: 600 }}>${Number(r.unit_price || 0).toFixed(2)}</td>
                      <td style={{ padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, whiteSpace: "nowrap" }}>
                        <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                          <Btn small variant="secondary" onClick={() => setEditing(r)}>Edit</Btn>
                          <Btn small variant="danger" onClick={() => handleDelete(r.id)}>Delete</Btn>
                        </div>
                      </td>
                    </tr>
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ─── Backup tab ────────────────────────────────────────────────────────────────
const STATUS_BADGE = {
  running: { bg: "#dbeafe", color: "#1e40af", label: "Running" },
  success: { bg: "#d1fae5", color: "#065f46", label: "Success" },
  failed:  { bg: "#fee2e2", color: "#991b1b", label: "Failed" },
};

function fmtBytes(n) {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function BackupTab({ showToast }) {
  const [runs, setRuns] = useState([]);
  const [loadingRuns, setLoadingRuns] = useState(true);
  const [running, setRunning] = useState(false);
  const [available, setAvailable] = useState(null); // null = not loaded yet
  const [loadingAvailable, setLoadingAvailable] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState(null); // the backup being restored
  const [restorePassword, setRestorePassword] = useState("");
  const [restoring, setRestoring] = useState(false);

  const loadRuns = () => {
    setLoadingRuns(true);
    listBackupRuns()
      .then(d => setRuns(d.items))
      .catch(() => showToast?.("Failed to load backup history.", "err"))
      .finally(() => setLoadingRuns(false));
  };

  useEffect(() => { loadRuns(); }, []);

  const handleBackupNow = async () => {
    setRunning(true);
    try {
      await triggerBackup();
      showToast?.("Backup started.", "ok");
      setTimeout(loadRuns, 1500);
    } catch (err) {
      showToast?.(err?.response?.data?.detail || "Failed to start backup.", "err");
    } finally {
      setRunning(false);
    }
  };

  const loadAvailable = () => {
    setLoadingAvailable(true);
    listAvailableBackups()
      .then(setAvailable)
      .catch(() => showToast?.("Failed to list backups on the NAS.", "err"))
      .finally(() => setLoadingAvailable(false));
  };

  const handleRestoreConfirm = async (e) => {
    e.preventDefault();
    setRestoring(true);
    try {
      await restoreBackup(restoreTarget.filename, restorePassword);
      showToast?.("Backup restored. The app restarts and this page reloads by itself.", "ok");
      setRestorePassword("");
      // The answer comes just before the server restarts, so give it time to go down before asking.
      await new Promise(r => setTimeout(r, 8000));
      for (let i = 0; i < 60 && !(await getSetupStatus().then(() => true, () => false)); i++) {
        await new Promise(r => setTimeout(r, 3000));
      }
      window.location.reload();
    } catch (err) {
      showToast?.(err?.response?.data?.detail || "Failed to restore backup.", "err");
      setRestoring(false);
    }
  };

  return (
    <div style={{ maxWidth: 720 }}>
      {restoreTarget && (
        <div style={{ position: "fixed", inset: 0, background: "rgba(13,27,42,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center" }}>
          <div style={{ background: "#fff", borderRadius: "var(--dispatch-radius-lg)", padding: "28px 32px", width: 480, maxWidth: "95vw", boxShadow: "0 8px 32px rgba(0,0,0,0.18)" }}>
            <div style={{ fontWeight: 800, fontSize: 17, color: brand.text, marginBottom: 6 }}>Restore from Backup?</div>
            <div style={{ fontSize: 13, color: brand.muted, marginBottom: 16 }}>
              This will overwrite <strong>all current data</strong> (database and uploaded files) with the backup from{" "}
              <strong>{new Date(restoreTarget.created_at).toLocaleString()}</strong> ({fmtBytes(restoreTarget.size_bytes)}).
              The app will briefly restart and be unavailable. This cannot be undone.
            </div>
            <form onSubmit={handleRestoreConfirm}>
              <FieldLabel>Confirm your password to restore</FieldLabel>
              <input type="password" style={inp} value={restorePassword} onChange={e => setRestorePassword(e.target.value)} required autoFocus disabled={restoring} />
              <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", marginTop: 16 }}>
                <Btn variant="ghost" onClick={() => { setRestoreTarget(null); setRestorePassword(""); }} disabled={restoring}>Cancel</Btn>
                <Btn type="submit" variant="danger" disabled={restoring || !restorePassword}>{restoring ? "Restoring…" : "Restore & Overwrite"}</Btn>
              </div>
            </form>
          </div>
        </div>
      )}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginBottom: 18, gap: 12 }}>
        <div style={{ fontSize: 13, color: brand.muted }}>
          Database and file backups are pushed to your configured NAS share on a schedule, plus on demand.
        </div>
        <Btn variant="accent" small onClick={handleBackupNow} disabled={running}>{running ? "Starting…" : "Backup Now"}</Btn>
      </div>

      <div style={{ fontWeight: 700, fontSize: 14, color: brand.text, marginBottom: 10 }}>Recent Backups</div>
      {loadingRuns ? (
        <div style={{ color: brand.muted, padding: "20px 0", textAlign: "center" }}>Loading…</div>
      ) : runs.length === 0 ? (
        <div style={{ color: brand.muted, padding: "20px 0", textAlign: "center" }}>No backups yet.</div>
      ) : (
        <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden", marginBottom: 28 }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: brand.bg }}>
                {["Started", "Status", "Triggered By", "Filename", "Size"].map(h => (
                  <th key={h} style={{ padding: "9px 14px", textAlign: "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.map(r => {
                const badge = STATUS_BADGE[r.status] || STATUS_BADGE.running;
                return (
                  <tr key={r.id}>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}` }}>{new Date(r.started_at).toLocaleString()}</td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}` }}>
                      <span className="dispatch-pill" style={{ background: badge.bg, color: badge.color, borderRadius: 20, padding: "2px 10px", fontSize: 11, fontWeight: 700 }}>{badge.label}</span>
                    </td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}`, textTransform: "capitalize" }}>{r.triggered_by}</td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}`, fontFamily: "monospace", fontSize: 12 }}>{r.filename || "—"}</td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}` }}>{fmtBytes(r.size_bytes)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
        <div style={{ fontWeight: 700, fontSize: 14, color: brand.text }}>Restore from Backup</div>
        <Btn variant="secondary" small onClick={loadAvailable} disabled={loadingAvailable}>{loadingAvailable ? "Loading…" : "List Backups on NAS"}</Btn>
      </div>
      {available !== null && (
        available.length === 0 ? (
          <div style={{ color: brand.muted, padding: "20px 0", textAlign: "center" }}>No backups found on the NAS share.</div>
        ) : (
          <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "hidden" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr style={{ background: brand.bg }}>
                  {["Created", "Filename", "Size", ""].map(h => (
                    <th key={h} style={{ padding: "9px 14px", textAlign: "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {available.map(b => (
                  <tr key={b.filename}>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}` }}>{new Date(b.created_at).toLocaleString()}</td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}`, fontFamily: "monospace", fontSize: 12 }}>{b.filename}</td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}` }}>{fmtBytes(b.size_bytes)}</td>
                    <td style={{ padding: "10px 14px", borderBottom: `1px solid ${brand.border}` }}>
                      <Btn small variant="danger" onClick={() => setRestoreTarget(b)}>Restore</Btn>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </div>
  );
}

// ─── Security (2FA) tab ────────────────────────────────────────────────────────
function SecurityTab({ showToast }) {
  const [totpEnabled, setTotpEnabled] = useState(null); // null = loading
  const [codesLeft, setCodesLeft] = useState(null); // unused backup codes; null = unknown
  const [setupData, setSetupData] = useState(null); // { secret, qr_code } while enrolling
  const [code, setCode] = useState("");
  const [backupCodes, setBackupCodes] = useState(null); // shown once right after enabling
  const [disablePassword, setDisablePassword] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [showDisableForm, setShowDisableForm] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    me().then(u => { setTotpEnabled(u.totp_enabled); setCodesLeft(u.backup_codes_remaining ?? null); }).catch(() => setTotpEnabled(false));
  }, []);

  const handleStartSetup = async () => {
    setBusy(true);
    try {
      setSetupData(await setup2fa());
    } catch (err) {
      showToast(err?.response?.data?.detail || "Failed to start 2FA setup.", "err");
    } finally { setBusy(false); }
  };

  const handleEnable = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { backup_codes } = await enable2fa(code.trim());
      setBackupCodes(backup_codes);
      setCodesLeft(backup_codes.length);
      setSetupData(null);
      setCode("");
      setTotpEnabled(true);
      showToast("Two-factor authentication enabled.", "ok");
    } catch (err) {
      showToast(err?.response?.data?.detail || "Invalid code.", "err");
    } finally { setBusy(false); }
  };

  const handleDisable = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await disable2fa(disablePassword, disableCode.trim());
      setTotpEnabled(false);
      setShowDisableForm(false);
      setDisablePassword("");
      setDisableCode("");
      showToast("Two-factor authentication disabled.", "ok");
    } catch (err) {
      showToast(err?.response?.data?.detail || "Couldn't disable two-factor authentication.", "err");
    } finally { setBusy(false); }
  };

  if (totpEnabled === null) {
    return <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>Loading…</div>;
  }

  // Just enabled — show the one-time backup codes and nothing else until dismissed.
  if (backupCodes) {
    return (
      <div style={{ maxWidth: 480 }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 10 }}>Save Your Backup Codes</div>
        <div style={{ fontSize: 13, color: brand.muted, marginBottom: 16 }}>
          Each code can be used once instead of your authenticator app if you lose access to it. Store them somewhere safe — they will not be shown again.
        </div>
        <div style={{ background: brand.bg, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)", padding: "16px 20px", fontFamily: "monospace", fontSize: 14, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginBottom: 20 }}>
          {backupCodes.map(c => <div key={c}>{c}</div>)}
        </div>
        <Btn onClick={() => setBackupCodes(null)}>Done</Btn>
      </div>
    );
  }

  if (totpEnabled) {
    return (
      <div style={{ maxWidth: 480 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 16 }}>
          <span className="dispatch-pill" style={{ background: "#d1fae5", color: "#065f46", borderRadius: 20, padding: "3px 12px", fontSize: 12, fontWeight: 700 }}>Enabled</span>
          <span style={{ fontSize: 13, color: brand.muted }}>Two-factor authentication is protecting your account.</span>
        </div>
        {codesLeft !== null && (
          <div style={{ fontSize: 13, marginBottom: 16, color: codesLeft <= 3 ? brand.danger : brand.muted }}>
            Backup codes remaining: <strong>{codesLeft}</strong>
            {codesLeft <= 3 && " — running low. Disable and re-enable two-factor auth to get a fresh set of 10."}
          </div>
        )}
        {!showDisableForm ? (
          <Btn variant="danger" small onClick={() => setShowDisableForm(true)}>Disable Two-Factor Auth</Btn>
        ) : (
          <form onSubmit={handleDisable} style={{ background: brand.bg, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)", padding: "16px 18px" }}>
            <FieldLabel>Confirm your password to disable</FieldLabel>
            <input type="password" style={inp} value={disablePassword} onChange={e => setDisablePassword(e.target.value)} required autoFocus />
            <div style={{ marginTop: 12 }}>
              <FieldLabel>Authenticator code (or a backup code)</FieldLabel>
              <input style={{ ...inp, maxWidth: 200 }} value={disableCode} onChange={e => setDisableCode(e.target.value)} placeholder="123456" autoComplete="one-time-code" required />
            </div>
            <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
              <Btn type="submit" variant="danger" small disabled={busy}>{busy ? "…" : "Confirm Disable"}</Btn>
              <Btn variant="ghost" small onClick={() => { setShowDisableForm(false); setDisablePassword(""); setDisableCode(""); }}>Cancel</Btn>
            </div>
          </form>
        )}
      </div>
    );
  }

  if (setupData) {
    return (
      <div style={{ maxWidth: 480 }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 10 }}>Scan this QR code</div>
        <div style={{ fontSize: 13, color: brand.muted, marginBottom: 16 }}>
          Use an authenticator app (Google Authenticator, Authy, 1Password, etc.) to scan the code below, or enter the secret manually.
        </div>
        <img src={setupData.qr_code} alt="2FA QR code" width={220} height={220} style={{ display: "block", marginBottom: 12, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)" }} />
        <div style={{ fontSize: 12, color: brand.muted, marginBottom: 20 }}>
          Secret: <code style={{ background: brand.bg, padding: "2px 6px", borderRadius: "var(--dispatch-radius-sm)" }}>{setupData.secret}</code>
        </div>
        <form onSubmit={handleEnable}>
          <FieldLabel>Enter the 6-digit code to confirm</FieldLabel>
          <input style={{ ...inp, maxWidth: 160, letterSpacing: "2px", textAlign: "center" }} value={code} onChange={e => setCode(e.target.value)} placeholder="123456" required autoFocus />
          <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
            <Btn type="submit" variant="accent" disabled={busy}>{busy ? "Verifying…" : "Enable"}</Btn>
            <Btn variant="ghost" onClick={() => setSetupData(null)}>Cancel</Btn>
          </div>
        </form>
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 480 }}>
      <div style={{ fontSize: 13, color: brand.muted, marginBottom: 18 }}>
        Two-factor authentication adds a second step to sign-in using a code from an authenticator app on your phone.
      </div>
      <Btn variant="accent" onClick={handleStartSetup} disabled={busy}>{busy ? "…" : "Enable Two-Factor Auth"}</Btn>
    </div>
  );
}

// ─── Settings page shell ──────────────────────────────────────────────────────
// ─── API Keys tab ──────────────────────────────────────────────────────────────
const API_KEY_SCOPES = [
  { id: "read",  label: "Read",  help: "Look only: GET requests. Best for AI agents and reporting scripts." },
  { id: "write", label: "Write", help: "Create and update (tickets, comments, time…), but never delete." },
  { id: "full",  label: "Full",  help: "Everything your account can do, including deletes." },
];
const API_KEY_EXPIRY = [30, 90, 180, 365];
const fmtDate = (v) => (v ? new Date(v).toLocaleDateString() : "—");
const fmtDateTime = (v) => (v ? new Date(v).toLocaleString() : "Never");

function ApiKeysTab({ isAdmin, showToast }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showAll, setShowAll] = useState(false);
  const [form, setForm] = useState(null); // null | { name, scope, expires_in_days, allowed_ips }
  const [created, setCreated] = useState(null); // the new key, shown once
  const [saving, setSaving] = useState(false);

  const load = (all = showAll) => {
    setLoading(true);
    listApiKeys(all)
      .then(setItems)
      .catch(() => showToast("Failed to load API keys.", "err"))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, [showAll]);

  const handleCreate = async () => {
    setSaving(true);
    try {
      const ips = form.allowed_ips.split(",").map(x => x.trim()).filter(Boolean);
      const k = await createApiKey({
        name: form.name.trim(),
        scope: form.scope,
        expires_in_days: Number(form.expires_in_days),
        allowed_ips: ips.length ? ips : null,
      });
      setCreated(k);
      setForm(null);
      load();
    } catch (err) {
      showToast(err?.response?.data?.detail || "Could not create the key.", "err");
    } finally { setSaving(false); }
  };

  const handleRevoke = async (k) => {
    if (!window.confirm(`Revoke the key "${k.name}"? Anything using it stops working immediately.`)) return;
    try {
      await revokeApiKey(k.id);
      showToast("Key revoked.", "ok");
      load();
    } catch { showToast("Revoke failed.", "err"); }
  };

  const copyKey = () => {
    navigator.clipboard?.writeText(created.key)
      .then(() => showToast("Copied.", "ok"))
      .catch(() => showToast("Copy failed — select the key and copy it by hand.", "err"));
  };

  if (created) {
    return (
      <div style={{ maxWidth: 620 }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 10 }}>Copy Your New API Key</div>
        <div style={{ fontSize: 13, color: brand.danger, fontWeight: 600, marginBottom: 12 }}>
          This is the only time the key is shown. Store it somewhere safe (a password manager or a secrets file with restricted permissions).
        </div>
        <div data-testid="new-api-key" style={{ fontFamily: "monospace", fontSize: 13, padding: "10px 12px", background: brand.bg, border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-md)", wordBreak: "break-all", userSelect: "all", marginBottom: 12 }}>
          {created.key}
        </div>
        <div style={{ fontSize: 12, color: brand.muted, marginBottom: 16 }}>
          Send it as a header: <code>Authorization: Bearer {created.prefix}…</code>. Scope: <strong>{created.scope}</strong>, expires {fmtDate(created.expires_at)}.
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Btn onClick={copyKey}>Copy</Btn>
          <Btn variant="ghost" onClick={() => setCreated(null)}>Done</Btn>
        </div>
      </div>
    );
  }

  if (form) {
    return (
      <div style={{ maxWidth: 560 }}>
        <div style={{ fontWeight: 700, fontSize: 16, marginBottom: 16 }}>New API Key</div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Name</FieldLabel>
          <input style={inp} value={form.name} maxLength={100} onChange={e => setForm(p => ({ ...p, name: e.target.value }))} placeholder="e.g. nightly report script, Claude agent" />
        </div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Scope</FieldLabel>
          {API_KEY_SCOPES.map(sc => (
            <label key={sc.id} style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13, marginBottom: 6, cursor: "pointer" }}>
              <input type="radio" name="api-key-scope" value={sc.id} checked={form.scope === sc.id} onChange={() => setForm(p => ({ ...p, scope: sc.id }))} />
              <span><strong>{sc.label}</strong> — <span style={{ color: brand.muted }}>{sc.help}</span></span>
            </label>
          ))}
        </div>
        <div style={{ marginBottom: 14 }}>
          <FieldLabel>Expires after</FieldLabel>
          <select style={inp} aria-label="Expires after" value={form.expires_in_days} onChange={e => setForm(p => ({ ...p, expires_in_days: e.target.value }))}>
            {API_KEY_EXPIRY.map(d => <option key={d} value={d}>{d} days</option>)}
          </select>
        </div>
        <div style={{ marginBottom: 20 }}>
          <FieldLabel>Allowed IP addresses (optional)</FieldLabel>
          <input style={inp} value={form.allowed_ips} onChange={e => setForm(p => ({ ...p, allowed_ips: e.target.value }))} placeholder="e.g. 192.0.2.21, 192.0.2.0/24 — leave empty for any address" />
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Btn onClick={handleCreate} disabled={saving || !form.name.trim()}>{saving ? "Creating…" : "Create Key"}</Btn>
          <Btn variant="ghost" onClick={() => setForm(null)}>Cancel</Btn>
        </div>
      </div>
    );
  }

  const headers = ["Name", ...(showAll ? ["Owner"] : []), "Key", "Scope", "Expires", "Last used", "Status", ""];
  const cell = { padding: "12px 14px", borderBottom: `1px solid ${brand.border}`, fontSize: 13 };
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 12, marginBottom: 18, flexWrap: "wrap" }}>
        <div style={{ fontSize: 13, color: brand.muted, maxWidth: 560 }}>
          Personal keys for scripts and AI agents. A key acts as you, limited by its scope. It can't change passwords, 2FA, user accounts, backups or other keys.
          Endpoint list: <code>/api/openapi.json</code>.
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          {isAdmin && (
            <label style={{ fontSize: 12, color: brand.muted, display: "flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
              <input type="checkbox" checked={showAll} onChange={e => setShowAll(e.target.checked)} /> All users
            </label>
          )}
          <Btn variant="accent" small onClick={() => setForm({ name: "", scope: "read", expires_in_days: 90, allowed_ips: "" })}>+ New Key</Btn>
        </div>
      </div>
      {loading ? (
        <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>Loading…</div>
      ) : items.length === 0 ? (
        <div style={{ color: brand.muted, padding: "40px 0", textAlign: "center" }}>No API keys yet.</div>
      ) : (
        <div style={{ border: `1px solid ${brand.border}`, borderRadius: "var(--dispatch-radius-lg)", overflow: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: brand.bg }}>
                {headers.map(h => (
                  <th key={h} style={{ padding: "10px 14px", textAlign: "left", fontSize: 11, fontWeight: 700, color: brand.muted, textTransform: "uppercase", letterSpacing: "0.5px", borderBottom: `1px solid ${brand.border}` }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map(k => (
                <tr key={k.id} style={{ opacity: k.status === "active" ? 1 : 0.55 }}>
                  <td style={{ ...cell, fontWeight: 600 }}>
                    {k.name}
                    {k.allowed_ips.length > 0 && <div style={{ fontSize: 11, color: brand.muted, fontWeight: 400 }}>IPs: {k.allowed_ips.join(", ")}</div>}
                  </td>
                  {showAll && <td style={cell}>{k.user_name}</td>}
                  <td style={{ ...cell, fontFamily: "monospace" }}>{k.prefix}…</td>
                  <td style={cell}>{k.scope}</td>
                  <td style={cell}>{fmtDate(k.expires_at)}</td>
                  <td style={cell}>{fmtDateTime(k.last_used_at)}{k.last_used_ip ? <div style={{ fontSize: 11, color: brand.muted }}>{k.last_used_ip}</div> : null}</td>
                  <td style={{ ...cell, fontWeight: 600, color: k.status === "active" ? brand.success : brand.muted }}>{k.status}</td>
                  <td style={{ ...cell, whiteSpace: "nowrap", textAlign: "right" }}>
                    {k.status === "active" && <Btn small variant="danger" onClick={() => handleRevoke(k)}>Revoke</Btn>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function SettingsPage({ user, showToast, features }) {
  const isAdmin = user?.role === "admin";
  const showCanned = isAdmin && features?.canned_responses !== false;
  const show2fa = features?.two_factor_auth !== false;
  const showMaterials = isAdmin && features?.materials !== false;
  // /settings?tab=materials: the duplicates warning on the dashboard links there
  const [tab, setTab] = useState(() =>
    showMaterials && new URLSearchParams(window.location.search).get("tab") === "materials" ? "materials"
      : isAdmin ? "users" : "password");
  const showBackup = isAdmin && features?.backups !== false;
  // Off by default on the server (FEATURE_API_KEYS), so only show it when explicitly enabled.
  const showApiKeys = features?.api_keys === true;

  const tabs = [
    ...(isAdmin ? [{ id: "users", label: "Users" }] : []),
    { id: "password", label: "Change Password" },
    ...(show2fa ? [{ id: "security", label: "Security" }] : []),
    ...(showApiKeys ? [{ id: "apikeys", label: "API Keys" }] : []),
    ...(showCanned ? [{ id: "canned", label: "Canned Responses" }] : []),
    ...(showMaterials ? [{ id: "materials", label: "Materials" }] : []),
    ...(showBackup ? [{ id: "backup", label: "Backup" }] : []),
  ];

  return (
    <div>
      <div style={{ marginBottom: 24 }}>
        <div style={{ fontWeight: 800, fontSize: 22, color: brand.text, marginBottom: 4 }}>Settings</div>
        <div style={{ fontSize: 13, color: brand.muted }}>Manage users and account preferences.</div>
      </div>

      <div style={{ display: "flex", gap: 4, borderBottom: `2px solid ${brand.border}`, marginBottom: 24 }}>
        {tabs.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)}
            style={{ padding: "8px 20px", background: "none", border: "none", borderBottom: `3px solid ${tab === t.id ? brand.blue : "transparent"}`, marginBottom: -2, fontWeight: 700, fontSize: 13, color: tab === t.id ? brand.blue : brand.muted, cursor: "pointer", fontFamily: "inherit", transition: "color 0.15s" }}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === "users" && isAdmin && (
        <UsersTab currentUserId={user.id} showToast={showToast} />
      )}
      {tab === "password" && (
        <PasswordTab showToast={showToast} />
      )}
      {tab === "security" && show2fa && (
        <SecurityTab showToast={showToast} />
      )}
      {tab === "apikeys" && showApiKeys && (
        <ApiKeysTab isAdmin={isAdmin} showToast={showToast} />
      )}
      {tab === "canned" && showCanned && (
        <CannedResponsesTab showToast={showToast} />
      )}
      {tab === "materials" && showMaterials && (
        <MaterialsTab showToast={showToast} />
      )}
      {tab === "backup" && showBackup && (
        <BackupTab showToast={showToast} />
      )}
    </div>
  );
}
