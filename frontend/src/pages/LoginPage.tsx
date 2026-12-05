import React, { useEffect, useState } from "react";
import { ArrowLeft, Eye, EyeOff, KeyRound, UserPlus } from "lucide-react";
import { api } from "../api/client";
import { RoyalShieldEmblem } from "../components/RoyalPrimitives";
import { useAuth } from "../context/AuthContext";

const DEMO_ACCOUNTS = [
  { label: "Admin", email: "admin@corecutters.local", pass: "Admin@1234", desc: "Full Control (6 tabs)" },
  { label: "Operator", email: "operator@corecutters.local", pass: "Operator@1234", desc: "Ops & Alerts (5 tabs)" },
  { label: "Viewer", email: "viewer@corecutters.local", pass: "Viewer@1234", desc: "Read-Only (3 tabs)" },
];

export function LoginPage({
  initialMode = "login",
  onBackToLanding,
}: {
  initialMode?: "login" | "register";
  onBackToLanding?: () => void;
}) {
  const { login, register, sessionMessage, clearSessionMessage } = useAuth();
  const [mode, setMode] = useState<"login" | "register" | "forgot">(initialMode);

  // Login fields
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPass, setShowPass] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [demoMode, setDemoMode] = useState(false);

  // Register fields
  const [fullName, setFullName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [orgName, setOrgName] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirm, setRegConfirm] = useState("");

  // Forgot/Reset fields
  const [forgotIdent, setForgotIdent] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newResetPass, setNewResetPass] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .getSystemInfo()
      .then((info) => setDemoMode(info.demo_mode))
      .catch(() => {});
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    clearSessionMessage();
    if (!identifier.trim() || !password) {
      setError("Enter your email, username, or 8-character user ID and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login(identifier.trim(), password, rememberMe);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    if (regPassword.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (regPassword !== regConfirm) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      await register({
        full_name: fullName.trim(),
        email: regEmail.trim(),
        organization_name: orgName.trim(),
        password: regPassword,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const res = await api.forgotPassword(forgotIdent.trim());
      setInfoMsg(
        res.dev_reset_token
          ? `${res.message} Dev recovery token: ${res.dev_reset_token}`
          : res.message
      );
      if (res.dev_reset_token) setResetToken(res.dev_reset_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not process reset request.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const res = await api.resetPassword(resetToken.trim(), newResetPass);
      setInfoMsg(res.message);
      setMode("login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Password reset failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 py-8 bg-[#FAF8F2] dark:bg-[#070B19]">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 dark:border-violet-500/30 bg-white dark:bg-[#0F172A]/95 p-7 shadow-xl space-y-5 animate-modal-enter">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <RoyalShieldEmblem size="md" />
            <div>
              <h1 className="text-xl font-bold tracking-tight">CORE CUTTERS</h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Multi-Tenant Mine Monitoring SaaS
              </p>
            </div>
          </div>
          {onBackToLanding && (
            <button
              type="button"
              onClick={onBackToLanding}
              className="royal-btn flex items-center gap-1 text-xs text-slate-500 hover:text-amber-500"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Home
            </button>
          )}
        </div>

        {/* Auth mode switcher */}
        <div className="grid grid-cols-3 gap-1 p-1 rounded-xl bg-slate-100 dark:bg-[#070B19] text-xs font-semibold">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`royal-btn py-2 rounded-lg ${
              mode === "login"
                ? "bg-white dark:bg-[#1E293B] shadow text-amber-600 dark:text-amber-400 border border-amber-500/30"
                : "text-slate-500"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`royal-btn py-2 rounded-lg ${
              mode === "register"
                ? "bg-white dark:bg-[#1E293B] shadow text-amber-600 dark:text-amber-400 border border-amber-500/30"
                : "text-slate-500"
            }`}
          >
            Register Org
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("forgot");
              setError(null);
            }}
            className={`royal-btn py-2 rounded-lg ${
              mode === "forgot"
                ? "bg-white dark:bg-[#1E293B] shadow text-amber-600 dark:text-amber-400 border border-amber-500/30"
                : "text-slate-500"
            }`}
          >
            Recover
          </button>
        </div>

        {sessionMessage && !error && (
          <div className="p-3 rounded-lg bg-amber-500/15 border border-amber-500/30 text-xs text-amber-600 dark:text-amber-300 font-medium">
            {sessionMessage}
          </div>
        )}
        {error && (
          <div key={error} className="animate-error-shake p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500 font-medium">
            {error}
          </div>
        )}
        {infoMsg && (
          <div className="animate-safe-pulse p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-500 break-all">
            {infoMsg}
          </div>
        )}

        {mode === "login" && (
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold mb-1.5">
                Email, Username, or 8-Char User ID
              </label>
              <input
                type="text"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                placeholder="e.g. king@mine.com or CC8X4K2P"
                autoComplete="username"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1.5">Password</label>
              <div className="relative">
                <input
                  type={showPass ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full px-3.5 py-2.5 pr-10 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  placeholder="Enter password"
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPass((s) => !s)}
                  className="absolute right-3 top-2.5 text-slate-400 hover:text-slate-200"
                  aria-label="Toggle password visibility"
                >
                  {showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between text-xs">
              <label className="inline-flex items-center gap-2 text-slate-600 dark:text-slate-300">
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                />
                Remember me
              </label>
              <button
                type="button"
                onClick={() => setMode("forgot")}
                className="text-indigo-500 hover:underline font-medium"
              >
                Forgot password?
              </button>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold transition"
            >
              {submitting ? "Signing in..." : "Sign In"}
            </button>
          </form>
        )}

        {mode === "register" && (
          <form onSubmit={handleRegister} className="space-y-3">
            <div>
              <label className="block text-xs font-semibold mb-1">Full Name</label>
              <input
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="King Mining"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">Work Email</label>
              <input
                required
                type="email"
                value={regEmail}
                onChange={(e) => setRegEmail(e.target.value)}
                placeholder="king@mine.com"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">Organization / Mine Name</label>
              <input
                required
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="King Coal Operations"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-semibold mb-1">Password (8+)</label>
                <input
                  required
                  type="password"
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">Confirm</label>
                <input
                  required
                  type="password"
                  value={regConfirm}
                  onChange={(e) => setRegConfirm(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full flex items-center justify-center gap-2 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold"
            >
              <UserPlus className="w-4 h-4" />
              {submitting ? "Creating Organization..." : "Create Organization & Sign In"}
            </button>
          </form>
        )}

        {mode === "forgot" && (
          <div className="space-y-4">
            <form onSubmit={handleForgot} className="space-y-2.5">
              <label className="block text-xs font-semibold">
                Email, Username, or 8-Char User ID
              </label>
              <input
                required
                value={forgotIdent}
                onChange={(e) => setForgotIdent(e.target.value)}
                placeholder="king@mine.com"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
              />
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-semibold"
              >
                Request Recovery Token
              </button>
            </form>

            <form onSubmit={handleReset} className="space-y-2.5 pt-3 border-t border-slate-200 dark:border-slate-800">
              <label className="block text-xs font-semibold">Reset Token & New Password (8+)</label>
              <input
                required
                value={resetToken}
                onChange={(e) => setResetToken(e.target.value)}
                placeholder="Paste reset token"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs font-mono"
              />
              <input
                required
                type="password"
                value={newResetPass}
                onChange={(e) => setNewResetPass(e.target.value)}
                placeholder="New password (min 8 chars)"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-sm"
              />
              <button
                type="submit"
                disabled={submitting}
                className="w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
              >
                <KeyRound className="w-3.5 h-3.5" />
                Reset Password
              </button>
            </form>
          </div>
        )}

        {demoMode && mode === "login" && (
          <div className="pt-4 border-t border-slate-200 dark:border-slate-800">
            <p className="text-xs font-semibold text-slate-500 mb-2">
              Quick-Fill Role Comparison (Evaluation Mode):
            </p>
            <div className="grid grid-cols-3 gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.label}
                  type="button"
                  onClick={() => {
                    setIdentifier(acc.email);
                    setPassword(acc.pass);
                  }}
                  className="p-2 rounded-lg text-left border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <div className="text-xs font-bold">{acc.label}</div>
                  <div className="text-[10px] text-slate-500">{acc.desc}</div>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
