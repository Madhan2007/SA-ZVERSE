import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Eye,
  EyeOff,
  FlaskConical,
  KeyRound,
  Loader2,
  LockKeyhole,
  Mail,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useEvaluatorAuth } from "../../context/EvaluatorAuthContext";
import { InlineAlert } from "../../components/evaluator/EvaluatorUI";

export default function EvaluatorLogin() {
  const { login, isMockMode } = useEvaluatorAuth();
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [mockConfig, setMockConfig] = useState(null);

  useEffect(() => {
    if (!import.meta.env.DEV || !isMockMode) return undefined;
    let active = true;
    import("../../services/mock/evaluatorMockConfig.js")
      .then((config) => {
        if (active) setMockConfig(config);
      })
      .catch((error) => {
        if (active) setSubmitError(error?.message || "Development mock configuration could not load.");
      });
    return () => {
      active = false;
    };
  }, [isMockMode]);

  const validate = () => {
    const errors = {};
    if (!identifier.trim()) {
      errors.identifier = "Email or username is required.";
    } else if (identifier.trim().length < 3) {
      errors.identifier = "Enter a valid email or username.";
    }
    if (!password) {
      errors.password = "Password is required.";
    } else if (password.length < 6) {
      errors.password = "Password must be at least 6 characters.";
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSubmitError("");
    if (!validate()) return;
    setSubmitting(true);
    try {
      await login(identifier.trim(), password);
      navigate("/evaluator/dashboard", { replace: true });
    } catch (error) {
      setSubmitError(error?.message || "Authentication failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const fillDevCredentials = () => {
    if (!mockConfig?.MOCK_DEV_ACCOUNT) return;
    setIdentifier(mockConfig.MOCK_DEV_ACCOUNT.identifier);
    setPassword(mockConfig.MOCK_DEV_ACCOUNT.password);
    setFieldErrors({});
    setSubmitError("");
  };

  return (
    <div className="app-backdrop app-grid relative flex min-h-screen items-center justify-center overflow-hidden px-4 py-8 sm:px-6">
      <div className="pointer-events-none absolute -left-32 top-10 h-96 w-96 rounded-full bg-blue-600/12 blur-[110px]" />
      <div className="pointer-events-none absolute -bottom-40 right-0 h-96 w-96 rounded-full bg-violet-500/10 blur-[110px]" />

      <div className="relative grid w-full max-w-5xl overflow-hidden rounded-2xl border border-blue-400/18 bg-[#070e1f]/90 shadow-[0_30px_90px_-30px_rgba(0,0,0,0.95)] lg:grid-cols-[1.05fr_1fr]">
        {/* Institutional brand panel */}
        <div className="relative flex flex-col justify-between border-b border-blue-400/12 bg-gradient-to-br from-[#0c1936] via-[#081226] to-[#050b19] p-7 sm:p-10 lg:border-b-0 lg:border-r">
          <div className="pointer-events-none absolute inset-0 opacity-40 [background-image:radial-gradient(circle_at_25%_20%,rgba(34,211,238,0.14),transparent_45%)]" />
          <div className="relative">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-purple-400/35 bg-gradient-to-br from-blue-600/35 to-violet-500/15 text-violet-300">
                <ShieldCheck className="h-6 w-6" strokeWidth={1.7} />
              </div>
              <div>
                <p className="font-display text-base font-bold tracking-wide text-white">
                  SA-ZVERSE<span className="text-purple-400">-AI</span>
                </p>
                <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">
                  Official Evaluation Portal
                </p>
              </div>
            </div>

            <div className="mt-10">
              <div className="inline-flex items-center gap-2 rounded-full border border-purple-400/25 bg-violet-500/8 px-3 py-1 text-[11px] font-medium text-violet-300">
                <Sparkles className="h-3.5 w-3.5" />
                AI Agent Event Management Platform
              </div>
              <h1 className="font-display mt-5 text-2xl font-semibold leading-tight tracking-tight text-white sm:text-3xl">
                Evaluator Console for Technical Assessment &amp; Ranking
              </h1>
              <p className="mt-3 max-w-md text-sm leading-relaxed text-slate-400">
                A single authorized evaluator account manages both Level 1 technical evaluation and
                Level 2 provisional ranking with auditable, rubric-driven workflows.
              </p>
            </div>

            <div className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
              {[
                { icon: ShieldCheck, title: "Unified Evaluator Identity", desc: "One account across Level 1 and Level 2" },
                { icon: LockKeyhole, title: "Backend-Authorized Access", desc: "Authentication delegated to FastAPI" },
                { icon: Sparkles, title: "Dynamic Rubric & Audit Trail", desc: "Criteria and tie-break rules from backend" },
              ].map(({ icon: Icon, title, desc }) => (
                <div
                  key={title}
                  className="flex items-start gap-3 rounded-xl border border-blue-400/12 bg-white/[0.02] p-3"
                >
                  <Icon className="mt-0.5 h-4 w-4 shrink-0 text-purple-400" strokeWidth={1.8} />
                  <div>
                    <p className="text-xs font-semibold text-slate-100">{title}</p>
                    <p className="mt-0.5 text-[11px] text-slate-400">{desc}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <p className="relative mt-8 text-[11px] text-slate-500">
            Institutional evaluation workspace · Authorized panel members only
          </p>
        </div>

        {/* Login form */}
        <div className="relative flex flex-col justify-center p-7 sm:p-10">
          <div className="mx-auto w-full max-w-sm">
            <p className="section-label">Evaluator Sign In</p>
            <h2 className="font-display mt-2 text-xl font-semibold text-white">Welcome back</h2>
            <p className="mt-1.5 text-sm text-slate-400">
              Sign in with your institutional evaluator credentials.
            </p>

            {isMockMode && mockConfig && (
              <div className="mt-5 rounded-xl border border-amber-400/25 bg-amber-500/8 p-3.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-amber-200">
                  <FlaskConical className="h-4 w-4" />
                  {mockConfig.MOCK_MODE_LABEL} · Development Access
                </div>
                <p className="mt-1.5 text-[11px] leading-relaxed text-amber-100/75">
                  {mockConfig.MOCK_MODE_NOTICE} Production authentication is handled exclusively by FastAPI.
                </p>
                <div className="mt-2.5 rounded-lg border border-amber-400/20 bg-black/25 px-2.5 py-2 font-mono text-[11px] text-amber-100">
                  <div>ID: {mockConfig.MOCK_DEV_ACCOUNT.identifier}</div>
                  <div>Pass: {mockConfig.MOCK_DEV_ACCOUNT.password}</div>
                </div>
                <button
                  type="button"
                  onClick={fillDevCredentials}
                  className="mt-2.5 text-[11px] font-semibold text-violet-300 underline-offset-2 hover:underline"
                >
                  Autofill development credentials
                </button>
              </div>
            )}

            {submitError && (
              <InlineAlert tone="danger" title="Sign in failed" className="mt-5">
                {submitError}
              </InlineAlert>
            )}

            <form onSubmit={handleSubmit} noValidate className="mt-6 space-y-4">
              <div>
                <label htmlFor="identifier" className="mb-1.5 block text-xs font-medium text-slate-300">
                  Email or username
                </label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                  <input
                    id="identifier"
                    type="text"
                    autoComplete="username"
                    value={identifier}
                    onChange={(e) => {
                      setIdentifier(e.target.value);
                      if (fieldErrors.identifier) setFieldErrors((p) => ({ ...p, identifier: "" }));
                    }}
                    placeholder="evaluator@institution.edu"
                    className={`input-field pl-9 ${fieldErrors.identifier ? "!border-rose-400/60" : ""}`}
                    aria-invalid={Boolean(fieldErrors.identifier)}
                  />
                </div>
                {fieldErrors.identifier && (
                  <p className="mt-1 text-[11px] text-rose-300">{fieldErrors.identifier}</p>
                )}
              </div>

              <div>
                <label htmlFor="password" className="mb-1.5 block text-xs font-medium text-slate-300">
                  Password
                </label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                  <input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (fieldErrors.password) setFieldErrors((p) => ({ ...p, password: "" }));
                    }}
                    placeholder="Enter your password"
                    className={`input-field pl-9 pr-10 ${fieldErrors.password ? "!border-rose-400/60" : ""}`}
                    aria-invalid={Boolean(fieldErrors.password)}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-500 transition hover:text-violet-300"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {fieldErrors.password && (
                  <p className="mt-1 text-[11px] text-rose-300">{fieldErrors.password}</p>
                )}
              </div>

              <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Authenticating...
                  </>
                ) : (
                  <>
                    Login to Evaluator Portal
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>
            </form>

            {!isMockMode && (
              <div className="mt-6 flex items-start gap-2 rounded-lg border border-blue-400/18 bg-blue-500/8 p-3 text-[11px] text-slate-400">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-purple-400" />
                <span>
                  Connected to FastAPI mode. Configure the official authentication endpoint in{" "}
                  <code className="text-violet-300">src/services/evaluatorService.js</code> before use.
                </span>
              </div>
            )}

            <p className="mt-7 text-center text-[11px] text-slate-600">
              Single evaluator account · Level 1 &amp; Level 2 access
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
