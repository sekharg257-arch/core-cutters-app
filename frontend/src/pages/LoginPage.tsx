import React, { useEffect, useState } from "react";
import { ArrowLeft, Eye, EyeOff, KeyRound, Mail, UserPlus } from "lucide-react";
import { api } from "../api/client";
import { RoyalShieldEmblem } from "../components/RoyalPrimitives";
import { useAuth } from "../context/AuthContext";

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
  const [googleConfig, setGoogleConfig] = useState<{
    enabled: boolean;
    message: string;
  }>({ enabled: false, message: "" });

  // Register fields
  const [fullName, setFullName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [orgName, setOrgName] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirm, setRegConfirm] = useState("");

  // OTP Recovery fields
  const [forgotIdent, setForgotIdent] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [newResetPass, setNewResetPass] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .getGoogleAuthConfig()
      .then((cfg) => setGoogleConfig({ enabled: cfg.enabled, message: cfg.message }))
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

  const handleGoogleOAuth = () => {
    setError(null);
    setInfoMsg(null);
    if (!googleConfig.enabled) {
      setInfoMsg(
        googleConfig.message ||
          "Google OAuth2 sign-in requires GOOGLE_CLIENT_ID in backend .env. Use Email / 8-Char ID or Gmail OTP recovery meanwhile."
      );
      return;
    }
    setInfoMsg(
      "Google OAuth2 client ID is active. Complete sign-in via your organization's configured Google Identity flow."
    );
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

  const handleRequestOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const res = await api.requestRecoveryOtp(forgotIdent.trim());
      if (res.demo_otp) {
        setOtpCode(res.demo_otp);
        setInfoMsg(`${res.message} OTP: ${res.demo_otp}`);
      } else {
        setInfoMsg(res.message);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send recovery OTP.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    if (newResetPass.length < 8) {
      setError("New password must be at least 8 characters.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.verifyRecoveryOtp(forgotIdent.trim(), otpCode.trim(), newResetPass);
      setInfoMsg(res.message);
      setOtpCode("");
      setNewResetPass("");
      setMode("login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "OTP verification failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="min-h-screen relative overflow-hidden flex items-center justify-center px-4 py-8 bg-[#070B19] text-slate-100"
      style={{
        backgroundImage:
          "radial-gradient(circle at 18% 12%, rgba(139, 92, 246, 0.24), transparent 42%), radial-gradient(circle at 82% 85%, rgba(245, 158, 11, 0.16), transparent 38%)",
      }}
    >
      {/* Subtle animated ambient orbs */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="animate-ambient-float absolute top-10 left-[12%] w-64 h-64 rounded-full bg-violet-600/15 blur-3xl" />
        <div
          className="animate-ambient-float absolute bottom-12 right-[12%] w-64 h-64 rounded-full bg-amber-500/10 blur-3xl"
          style={{ animationDelay: "1.6s" }}
        />
      </div>

      <div className="relative z-10 w-full max-w-md rounded-2xl border border-amber-500/35 bg-[#0F172A]/90 backdrop-blur-xl p-7 shadow-2xl shadow-violet-950/60 space-y-5 animate-modal-enter royal-glass-sweep">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-3 whitespace-nowrap">
            <RoyalShieldEmblem size="md" floating />
            <div>
              <h1 className="text-xl font-bold tracking-tight text-white">CORE CUTTERS</h1>
              <p className="text-xs text-slate-300">
                Luminous Royal Mine Safety Console
              </p>
            </div>
          </div>
          {onBackToLanding && (
            <button
              type="button"
              onClick={onBackToLanding}
              className="royal-btn flex items-center gap-1 text-xs text-slate-300 hover:text-amber-400 whitespace-nowrap shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Home
            </button>
          )}
        </div>

        {/* Auth mode switcher */}
        <div className="grid grid-cols-3 gap-1 p-1 rounded-xl bg-[#070B19]/90 border border-slate-800 text-xs font-semibold">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`royal-btn whitespace-nowrap py-2 px-2 rounded-lg ${
              mode === "login"
                ? "bg-[#1E293B] shadow text-amber-400 border border-amber-500/35"
                : "text-slate-400 hover:text-slate-200"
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
            className={`royal-btn whitespace-nowrap py-2 px-2 rounded-lg ${
              mode === "register"
                ? "bg-[#1E293B] shadow text-amber-400 border border-amber-500/35"
                : "text-slate-400 hover:text-slate-200"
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
            className={`royal-btn whitespace-nowrap py-2 px-2 rounded-lg ${
              mode === "forgot"
                ? "bg-[#1E293B] shadow text-amber-400 border border-amber-500/35"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Recover
          </button>
        </div>

        {sessionMessage && !error && (
          <div className="p-3 rounded-lg bg-amber-500/15 border border-amber-500/35 text-xs text-amber-300 font-medium">
            {sessionMessage}
          </div>
        )}
        {error && (
          <div
            key={error}
            className="animate-error-shake p-3 rounded-lg bg-rose-500/15 border border-rose-500/40 text-xs text-rose-300 font-medium"
          >
            {error}
          </div>
        )}
        {infoMsg && (
          <div className="animate-safe-pulse p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-xs text-emerald-300 break-words">
            {infoMsg}
          </div>
        )}

        {mode === "login" && (
          <div className="space-y-4">
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5">
                  Email, Username, or 8-Char User ID
                </label>
                <input
                  type="text"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
                  placeholder="e.g. operator@corecutters.local or CC8X4K2P"
                  autoComplete="username"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5">Password</label>
                <div className="relative">
                  <input
                    type={showPass ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full px-3.5 py-2.5 pr-10 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
                    placeholder="Enter password"
                    autoComplete="current-password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPass((s) => !s)}
                    className="absolute right-3 top-2.5 text-slate-400 hover:text-amber-300"
                    aria-label="Toggle password visibility"
                  >
                    {showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between text-xs">
                <label className="inline-flex items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="accent-amber-500"
                  />
                  Remember me
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setError(null);
                    setMode("forgot");
                  }}
                  className="text-amber-400 hover:text-amber-300 hover:underline font-medium"
                >
                  Forgot password?
                </button>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="royal-btn w-full py-2.5 rounded-xl bg-gradient-to-r from-violet-600 via-purple-600 to-amber-500 hover:from-violet-500 hover:to-amber-400 disabled:opacity-50 text-white text-sm font-semibold shadow-lg shadow-violet-900/40"
              >
                {submitting ? "Signing in..." : "Sign In"}
              </button>
            </form>

            <div className="relative flex items-center py-0.5">
              <div className="flex-grow border-t border-slate-800" />
              <span className="mx-3 text-[11px] uppercase tracking-wider text-slate-400">or</span>
              <div className="flex-grow border-t border-slate-800" />
            </div>

            <button
              type="button"
              onClick={handleGoogleOAuth}
              className="royal-btn w-full flex items-center justify-center gap-2.5 py-2.5 rounded-xl border border-slate-700 bg-[#1E293B]/70 hover:bg-[#1E293B] hover:border-amber-500/40 text-xs font-semibold text-slate-100"
            >
              <Mail className="w-4 h-4 text-amber-400" />
              <span>Continue with Google / Gmail</span>
              <span
                className={`ml-1 px-1.5 py-0.5 rounded text-[10px] font-mono ${
                  googleConfig.enabled
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-slate-800 text-slate-400"
                }`}
              >
                {googleConfig.enabled ? "ACTIVE" : "SETUP"}
              </span>
            </button>
          </div>
        )}

        {mode === "register" && (
          <form onSubmit={handleRegister} className="space-y-3">
            <div>
              <label className="block text-xs font-semibold text-slate-200 mb-1">Full Name</label>
              <input
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Mine Safety Engineer"
                className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-200 mb-1">Work / Gmail Email</label>
              <input
                required
                type="email"
                value={regEmail}
                onChange={(e) => setRegEmail(e.target.value)}
                placeholder="operator@gmail.com"
                className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-200 mb-1">
                Organization / Mine Name
              </label>
              <input
                required
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder="Jharia Collieries Sector A"
                className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">Password (8+)</label>
                <input
                  required
                  type="password"
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">Confirm</label>
                <input
                  required
                  type="password"
                  value={regConfirm}
                  onChange={(e) => setRegConfirm(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="royal-btn w-full flex items-center justify-center gap-2 py-2.5 rounded-xl bg-gradient-to-r from-violet-600 to-amber-500 hover:from-violet-500 hover:to-amber-400 disabled:opacity-50 text-white text-sm font-semibold"
            >
              <UserPlus className="w-4 h-4" />
              {submitting ? "Creating Organization..." : "Create Organization & Sign In"}
            </button>
          </form>
        )}

        {mode === "forgot" && (
          <div className="space-y-4">
            <form onSubmit={handleRequestOtp} className="space-y-2.5">
              <label className="block text-xs font-semibold text-slate-200">
                Gmail, Username, or 8-Char User ID
              </label>
              <input
                required
                value={forgotIdent}
                onChange={(e) => setForgotIdent(e.target.value)}
                placeholder="operator@gmail.com"
                className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
              />
              <button
                type="submit"
                disabled={submitting}
                className="royal-btn w-full flex items-center justify-center gap-1.5 py-2 rounded-lg border border-amber-500/40 bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 text-xs font-semibold"
              >
                <Mail className="w-3.5 h-3.5" />
                Send 6-Digit Recovery OTP via Gmail
              </button>
            </form>

            <form onSubmit={handleVerifyOtp} className="space-y-2.5 pt-3 border-t border-slate-800">
              <label className="block text-xs font-semibold text-slate-200">
                6-Digit OTP Code &amp; New Password (8+)
              </label>
              <input
                required
                maxLength={6}
                pattern="\d{6}"
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value)}
                placeholder="6-digit OTP (e.g. 482910)"
                className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-amber-300 placeholder-slate-400 text-xs font-mono tracking-widest focus:outline-none focus:ring-2 focus:ring-violet-500"
              />
              <input
                required
                type="password"
                value={newResetPass}
                onChange={(e) => setNewResetPass(e.target.value)}
                placeholder="New password (min 8 chars)"
                className="w-full px-3 py-2 rounded-lg border border-slate-700 bg-[#1E293B]/90 text-slate-100 placeholder-slate-400 text-sm focus:outline-none focus:ring-2 focus:ring-violet-500"
              />
              <button
                type="submit"
                disabled={submitting}
                className="royal-btn w-full flex items-center justify-center gap-1.5 py-2.5 rounded-xl bg-gradient-to-r from-violet-600 to-amber-500 hover:from-violet-500 hover:to-amber-400 text-white text-xs font-semibold"
              >
                <KeyRound className="w-3.5 h-3.5" />
                Verify OTP &amp; Reset Password
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}
