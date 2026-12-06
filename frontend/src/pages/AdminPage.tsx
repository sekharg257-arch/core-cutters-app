import React, { useEffect, useState } from "react";
import { Building2, Copy, Cpu, KeyRound, MapPin, RefreshCw, ShieldCheck, Sparkles, Users } from "lucide-react";
import { api } from "../api/client";
import { GmailQuickDispatchPanel } from "../components/GmailQuickDispatchPanel";
import { useAuth } from "../context/AuthContext";
import type { GeneratedCredentials, RoleType, SiteItem, User } from "../types";

export function AdminPage({
  nodeCount,
  onDataChanged,
}: {
  nodeCount: number;
  onDataChanged: () => Promise<void>;
}) {
  const { user, organization } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [sites, setSites] = useState<SiteItem[]>([]);

  // 8-char credential generator
  const [genName, setGenName] = useState("");
  const [genEmail, setGenEmail] = useState("");
  const [genRole, setGenRole] = useState<RoleType>("viewer");
  const [generated, setGenerated] = useState<GeneratedCredentials | null>(null);

  // Manual user create
  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newFullName, setNewFullName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<RoleType>("operator");
  const [userDrafts, setUserDrafts] = useState<
    Record<number, { role: RoleType; is_active: boolean }>
  >({});
  const [savingUserId, setSavingUserId] = useState<number | null>(null);

  // Site create
  const [siteName, setSiteName] = useState("");
  const [siteLocation, setSiteLocation] = useState("");
  const [siteDesc, setSiteDesc] = useState("");

  // Change own password
  const [currPass, setCurrPass] = useState("");
  const [nextPass, setNextPass] = useState("");

  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mlStats, setMlStats] = useState<{ metrics: Record<string, unknown>; feedback_samples: number } | null>(null);
  const [auditIntegrity, setAuditIntegrity] = useState<{
    status: "VERIFIED" | "TAMPERED";
    total_entries: number;
    chain_head_hash: string;
    broken_ids: number[];
  } | null>(null);
  const [retraining, setRetraining] = useState(false);

  const loadAdminData = async () => {
    const [u, s, m, audit] = await Promise.all([
      api.listUsers(),
      api.listSites(),
      api.getMlMetrics(),
      api.verifyAuditLedger().catch(() => null),
    ]);
    setUsers(u);
    setSites(s);
    setMlStats(m);
    if (audit) setAuditIntegrity(audit);
  };

  const handleRetrainMl = async () => {
    setRetraining(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await api.retrainMlModel();
      await loadAdminData();
      setFeedback(
        res.swapped
          ? `Model hot-swapped! F1 improved ${res.active_f1.toFixed(4)} -> ${res.new_f1.toFixed(4)} (${res.feedback_samples_used} feedback samples).`
          : `Retrain evaluated (${res.feedback_samples_used} feedback samples): F1 ${res.new_f1.toFixed(4)} did not beat active F1 ${res.active_f1.toFixed(4)}; kept active model.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retrain RF model");
    } finally {
      setRetraining(false);
    }
  };

  useEffect(() => {
    loadAdminData().catch(() => {});
  }, []);

  const handleGenerate8Char = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      const res = await api.generateUserCredentials({
        full_name: genName.trim(),
        email: genEmail.trim() || undefined,
        role: genRole,
      });
      setGenerated(res);
      setGenName("");
      setGenEmail("");
      await loadAdminData();
      setFeedback("Generated 8-character User ID and 8-character password.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate credentials");
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      await api.createUser({
        username: newUsername.trim(),
        email: newEmail.trim() || undefined,
        full_name: newFullName.trim(),
        password: newPassword,
        role: newRole,
      });
      setNewUsername("");
      setNewEmail("");
      setNewFullName("");
      setNewPassword("");
      await loadAdminData();
      setFeedback("Created user account.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    }
  };

  const saveUser = async (target: User) => {
    const draft = userDrafts[target.id];
    if (!draft) return;
    setSavingUserId(target.id);
    setError(null);
    setFeedback(null);
    try {
      await api.updateUser(target.id, { role: draft.role, is_active: draft.is_active });
      await loadAdminData();
      setFeedback(`Updated user ${target.username}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    } finally {
      setSavingUserId(null);
    }
  };

  const handleCreateSite = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      await api.createSite({
        name: siteName.trim(),
        location: siteLocation.trim(),
        description: siteDesc.trim(),
      });
      setSiteName("");
      setSiteLocation("");
      setSiteDesc("");
      await loadAdminData();
      await onDataChanged();
      setFeedback("Created new monitoring site.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create site");
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      const res = await api.changePassword(currPass, nextPass);
      setCurrPass("");
      setNextPass("");
      setFeedback(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to change password");
    }
  };

  const copyCredentials = () => {
    if (!generated) return;
    const text = `CORE CUTTERS Login\nUser ID: ${generated.generated_user_id}\nPassword: ${generated.generated_password}\nRole: ${generated.user.role}`;
    navigator.clipboard.writeText(text).then(() => setFeedback("Copied credentials to clipboard."));
  };

  return (
    <div className="space-y-6">
      {feedback && (
        <div className="p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-500">
          {feedback}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500">
          {error}
        </div>
      )}

      {/* Organization Summary */}
      {organization && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-indigo-500/15 text-indigo-500">
              <Building2 className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold">{organization.name}</h2>
              <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
                Tenant Slug: <code className="font-mono">{organization.slug}</code> • Plan:{" "}
                <strong className="uppercase text-indigo-500">{organization.plan}</strong>
              </p>
            </div>
          </div>
          <div className="text-xs font-mono">
            Node Capacity: <strong>{nodeCount}</strong> / {organization.max_nodes}
          </div>
        </div>
      )}

      {/* 8-Char User ID & Password Generator */}
      <div className="rounded-xl border border-indigo-500/30 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-2">
          <Sparkles className="w-5 h-5 text-indigo-500" />
          <div>
            <h3 className="text-base font-bold">8-Character User ID & Password Generator</h3>
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
              Instantly generate an isolated 8-char User ID and 8-char password to share with a friend, tester, or customer.
            </p>
          </div>
        </div>

        <form onSubmit={handleGenerate8Char} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
          <input
            required
            placeholder="Person / Client Name"
            value={genName}
            onChange={(e) => setGenName(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          />
          <input
            type="email"
            placeholder="Optional Email (e.g. king@mine.com)"
            value={genEmail}
            onChange={(e) => setGenEmail(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          />
          <select
            value={genRole}
            onChange={(e) => setGenRole(e.target.value as RoleType)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          >
            <option value="viewer">Viewer (Read-Only)</option>
            <option value="operator">Operator (Control Room)</option>
            <option value="admin">Admin (Full Access)</option>
          </select>
          <button
            type="submit"
            className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold"
          >
            Generate 8-Char Login
          </button>
        </form>

        {generated && (
          <div className="p-4 rounded-lg bg-emerald-500/10 border border-emerald-500/30 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="space-y-1">
              <div className="font-bold text-emerald-500">
                Credentials Ready for {generated.user.full_name} ({generated.user.role.toUpperCase()})
              </div>
              <div className="font-mono">
                User ID: <strong>{generated.generated_user_id}</strong> • Password:{" "}
                <strong>{generated.generated_password}</strong>
              </div>
              <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                Save now — the plain password is shown only once and stored hashed with bcrypt.
              </div>
            </div>
            <button
              type="button"
              onClick={copyCredentials}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold"
            >
              <Copy className="w-3.5 h-3.5" /> Copy
            </button>
          </div>
        )}
      </div>

      {/* User & Role Management */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-2">
          <Users className="w-5 h-5 text-indigo-500" />
          <h3 className="text-base font-bold">Organization Users ({users.length})</h3>
        </div>

        <form onSubmit={handleCreateUser} className="grid grid-cols-1 sm:grid-cols-6 gap-2 text-xs">
          <input
            required
            placeholder="Username"
            value={newUsername}
            onChange={(e) => setNewUsername(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          />
          <input
            type="email"
            placeholder="Email (optional)"
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          />
          <input
            required
            placeholder="Full Name"
            value={newFullName}
            onChange={(e) => setNewFullName(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          />
          <input
            required
            type="password"
            placeholder="Password (6+)"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          />
          <select
            value={newRole}
            onChange={(e) => setNewRole(e.target.value as RoleType)}
            className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
          >
            <option value="viewer">Viewer</option>
            <option value="operator">Operator</option>
            <option value="admin">Admin</option>
          </select>
          <button
            type="submit"
            className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold"
          >
            Add User
          </button>
        </form>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#F1F5F9] dark:bg-[#162033] text-[#1E293B] dark:text-[#E2E8F0] uppercase">
              <tr>
                <th className="px-3 py-2">8-Char ID</th>
                <th className="px-3 py-2">Username / Email</th>
                <th className="px-3 py-2">Full Name</th>
                <th className="px-3 py-2">Role</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="px-3 py-2 font-mono font-bold text-indigo-500">
                    {u.user_code ?? "—"}
                  </td>
                  <td className="px-3 py-2">
                    <div className="font-mono">{u.username}</div>
                    {u.email && <div className="text-[#334155] dark:text-[#CBD5E1]">{u.email}</div>}
                  </td>
                  <td className="px-3 py-2">{u.full_name}</td>
                  <td className="px-3 py-2">
                    <select
                      aria-label={`Role for ${u.username}`}
                      value={(userDrafts[u.id] ?? u).role}
                      disabled={u.id === user?.id}
                      onChange={(e) =>
                        setUserDrafts((current) => ({
                          ...current,
                          [u.id]: {
                            ...(current[u.id] ?? { role: u.role, is_active: u.is_active }),
                            role: e.target.value as RoleType,
                          },
                        }))
                      }
                      className="px-2 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] uppercase font-semibold text-indigo-500"
                    >
                      <option value="admin">Admin</option>
                      <option value="operator">Operator</option>
                      <option value="viewer">Viewer</option>
                    </select>
                  </td>
                  <td className="px-3 py-2">
                    <label className="inline-flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={(userDrafts[u.id] ?? u).is_active}
                        disabled={u.id === user?.id}
                        onChange={(e) =>
                          setUserDrafts((current) => ({
                            ...current,
                            [u.id]: {
                              ...(current[u.id] ?? { role: u.role, is_active: u.is_active }),
                              is_active: e.target.checked,
                            },
                          }))
                        }
                      />
                      {(userDrafts[u.id] ?? u).is_active ? "Active" : "Disabled"}
                    </label>
                  </td>
                  <td className="px-3 py-2">
                    <button
                      type="button"
                      disabled={
                        savingUserId === u.id ||
                        ((userDrafts[u.id] ?? u).role === u.role &&
                          (userDrafts[u.id] ?? u).is_active === u.is_active)
                      }
                      onClick={() => saveUser(u)}
                      className="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold"
                    >
                      {savingUserId === u.id ? "Saving..." : "Save"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Site Management + Change Password */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
          <div className="flex items-center gap-2">
            <MapPin className="w-4 h-4 text-emerald-500" />
            <h3 className="text-base font-bold">Mine Sites ({sites.length})</h3>
          </div>
          <form onSubmit={handleCreateSite} className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
            <input
              required
              placeholder="Site Name"
              value={siteName}
              onChange={(e) => setSiteName(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <input
              required
              placeholder="Location / Sector"
              value={siteLocation}
              onChange={(e) => setSiteLocation(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <button
              type="submit"
              className="px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold"
            >
              Add Site
            </button>
          </form>
          <div className="space-y-2 text-xs">
            {sites.map((s) => (
              <div
                key={s.id}
                className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#1E293B]/60"
              >
                <div className="font-bold">
                  #{s.id} — {s.name}
                </div>
                <div className="text-[#334155] dark:text-[#CBD5E1]">{s.location}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
          <div className="flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-amber-500" />
            <h3 className="text-base font-bold">Change My Password</h3>
          </div>
          <form onSubmit={handleChangePassword} className="space-y-3 text-xs">
            <input
              required
              type="password"
              placeholder="Current Password"
              value={currPass}
              onChange={(e) => setCurrPass(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <input
              required
              type="password"
              placeholder="New Password (min 8 chars)"
              value={nextPass}
              onChange={(e) => setNextPass(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold"
            >
              Update Password
            </button>
          </form>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-indigo-500" />
            <h3 className="text-base font-bold">Active Learning & TinyML Firmware Export</h3>
          </div>
          {mlStats && (
            <span className="text-xs font-mono text-[#334155] dark:text-[#CBD5E1]">
              Active F1: {String(mlStats.metrics.f1_macro ?? "N/A")} • Operator Feedback Samples:{" "}
              {mlStats.feedback_samples}
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <button
            type="button"
            disabled={retraining}
            onClick={() => void handleRetrainMl()}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-semibold"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${retraining ? "animate-spin" : ""}`} />
            {retraining ? "Retraining Random Forest..." : "Retrain RF Model with Feedback"}
          </button>
          <button
            type="button"
            onClick={() => void api.downloadEsp32Header()}
            className="px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
          >
            Export ESP32 TinyML Header (.h)
          </button>
        </div>
      </div>

      <GmailQuickDispatchPanel />

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
            <h3 className="text-base font-bold">Tamper-Evident Audit Ledger (SHA-256 Chain)</h3>
          </div>
          {auditIntegrity && (
            <span
              className={`px-2.5 py-0.5 rounded-full text-xs font-bold ${
                auditIntegrity.status === "VERIFIED"
                  ? "bg-emerald-500/15 text-emerald-500 border border-emerald-500/30"
                  : "bg-rose-500/15 text-rose-500 border border-rose-500/30"
              }`}
            >
              {auditIntegrity.status}
            </span>
          )}
        </div>
        {auditIntegrity && (
          <div className="text-xs text-[#334155] dark:text-[#CBD5E1] flex flex-wrap items-center justify-between gap-2">
            <span>
              Total Verified Entries: <strong>{auditIntegrity.total_entries}</strong> • Chain Head:{" "}
              <code className="font-mono">{auditIntegrity.chain_head_hash.slice(0, 18)}…</code>
              {auditIntegrity.broken_ids.length > 0 && (
                <span className="text-rose-500 ml-2">
                  Broken IDs: {auditIntegrity.broken_ids.join(", ")}
                </span>
              )}
            </span>
            <button
              type="button"
              onClick={() => void loadAdminData()}
              className="px-3 py-1 rounded border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
            >
              Re-Verify Chain
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
