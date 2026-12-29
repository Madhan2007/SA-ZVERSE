import { useEffect } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Clock3,
  Inbox,
  Loader2,
  RefreshCw,
  ShieldAlert,
  X,
} from "lucide-react";
import { cn } from "../../utils/cn";

const TONE_STYLES = {
  success: {
    badge: "bg-emerald-500/10 text-emerald-300 border-emerald-400/25",
    dot: "bg-emerald-400",
    icon: CircleCheck,
  },
  info: {
    badge: "bg-sky-500/10 text-sky-300 border-sky-400/25",
    dot: "bg-sky-400",
    icon: null,
  },
  cyan: {
    badge: "bg-violet-500/10 text-violet-300 border-purple-400/25",
    dot: "bg-purple-400",
    icon: null,
  },
  warning: {
    badge: "bg-amber-500/10 text-amber-300 border-amber-400/25",
    dot: "bg-amber-400",
    icon: Clock3,
  },
  danger: {
    badge: "bg-rose-500/10 text-rose-300 border-rose-400/25",
    dot: "bg-rose-400",
    icon: ShieldAlert,
  },
  neutral: {
    badge: "bg-slate-500/10 text-slate-300 border-slate-400/25",
    dot: "bg-slate-400",
    icon: null,
  },
};

export function StatusBadge({ label, tone = "neutral", dot = true, className }) {
  const style = TONE_STYLES[tone] || TONE_STYLES.neutral;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium whitespace-nowrap",
        style.badge,
        className
      )}
    >
      {dot && <span className={cn("h-1.5 w-1.5 rounded-full", style.dot)} />}
      {label}
    </span>
  );
}

export function SectionHeader({ eyebrow, title, subtitle, actions, className }) {
  return (
    <div className={cn("flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between", className)}>
      <div className="min-w-0">
        {eyebrow && <div className="section-label mb-1.5">{eyebrow}</div>}
        <h1 className="font-display text-xl font-semibold tracking-tight text-white sm:text-2xl">
          {title}
        </h1>
        {subtitle && <p className="mt-1.5 max-w-3xl text-sm text-slate-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({ label, value, sublabel, icon: Icon, tone = "blue", onClick }) {
  const accent = {
    blue: "from-blue-500/20 to-purple-400/5 text-blue-300 border-blue-400/25",
    cyan: "from-violet-500/20 to-sky-400/5 text-violet-300 border-purple-400/25",
    emerald: "from-emerald-500/20 to-teal-400/5 text-emerald-300 border-emerald-400/25",
    amber: "from-amber-500/20 to-orange-400/5 text-amber-300 border-amber-400/25",
    violet: "from-violet-500/20 to-indigo-400/5 text-violet-300 border-violet-400/25",
  }[tone] || "from-blue-500/20 to-purple-400/5 text-blue-300 border-blue-400/25";

  const Wrapper = onClick ? "button" : "div";
  return (
    <Wrapper
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={cn(
        "glass-panel glass-panel-hover glow-edge animate-enter rounded-xl p-4 text-left sm:p-5",
        onClick && "cursor-pointer"
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-medium uppercase tracking-[0.1em] text-slate-400">
            {label}
          </p>
          <p className="font-display mt-2.5 text-2xl font-semibold text-white sm:text-3xl">
            {value}
          </p>
        </div>
        <div className={cn("rounded-lg border bg-gradient-to-br p-2.5", accent)}>
          <Icon className="h-5 w-5" strokeWidth={1.8} />
        </div>
      </div>
      {sublabel && <p className="mt-3 text-xs leading-relaxed text-slate-400">{sublabel}</p>}
    </Wrapper>
  );
}

export function LoadingState({ label = "Loading data...", rows = 4 }) {
  return (
    <div className="space-y-3 p-6" role="status" aria-label={label}>
      <div className="flex items-center gap-2 text-xs text-violet-300">
        <Loader2 className="h-4 w-4 animate-spin" />
        <span>{label}</span>
      </div>
      <div className="space-y-2.5">
        {Array.from({ length: rows }).map((_, index) => (
          <div key={index} className="grid grid-cols-12 gap-3">
            <div className="skeleton col-span-2 h-8" />
            <div className="skeleton col-span-4 h-8" />
            <div className="skeleton col-span-3 h-8" />
            <div className="skeleton col-span-3 h-8" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function ErrorState({ message, onRetry, title = "Unable to load data" }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="rounded-xl border border-rose-400/25 bg-rose-500/10 p-3 text-rose-300">
        <AlertTriangle className="h-6 w-6" />
      </div>
      <h3 className="mt-4 font-display text-base font-semibold text-white">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm text-slate-400">{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn-secondary mt-5">
          <RefreshCw className="h-4 w-4" />
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title = "No records found",
  description = "Try adjusting your search or filters.",
  icon: Icon = Inbox,
  action,
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="rounded-xl border border-blue-400/20 bg-blue-500/8 p-3 text-blue-300">
        <Icon className="h-6 w-6" strokeWidth={1.7} />
      </div>
      <h3 className="mt-4 font-display text-base font-semibold text-white">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm text-slate-400">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPageChange }) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);
  return (
    <div className="flex flex-col gap-3 border-t border-blue-400/10 px-4 py-3 text-xs text-slate-400 sm:flex-row sm:items-center sm:justify-between sm:px-5">
      <span>
        Showing <span className="font-medium text-slate-200">{start}</span>–
        <span className="font-medium text-slate-200">{end}</span> of{" "}
        <span className="font-medium text-slate-200">{total}</span> records
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="btn-secondary px-2.5 py-1.5 text-xs"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          aria-label="Previous page"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
          Prev
        </button>
        <span className="px-1.5 tabular-nums text-slate-300">
          Page {page} / {totalPages}
        </span>
        <button
          type="button"
          className="btn-secondary px-2.5 py-1.5 text-xs"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          aria-label="Next page"
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}

export function Modal({ open, onClose, title, subtitle, children, footer, maxWidth = "max-w-lg" }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-black/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className={cn(
          "glass-panel glow-edge animate-enter w-full rounded-2xl shadow-2xl",
          maxWidth
        )}
      >
        <div className="flex items-start justify-between gap-4 border-b border-blue-400/12 px-5 py-4">
          <div>
            <h2 className="font-display text-base font-semibold text-white">{title}</h2>
            {subtitle && <p className="mt-1 text-xs text-slate-400">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/5 hover:text-white"
            aria-label="Close dialog"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4">{children}</div>
        {footer && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-blue-400/12 px-5 py-3.5">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

export function InlineAlert({ tone = "info", title, children, className }) {
  const styles = {
    info: "border-blue-400/25 bg-blue-500/10 text-blue-200",
    warning: "border-amber-400/25 bg-amber-500/10 text-amber-200",
    danger: "border-rose-400/25 bg-rose-500/10 text-rose-200",
    success: "border-emerald-400/25 bg-emerald-500/10 text-emerald-200",
    cyan: "border-purple-400/25 bg-violet-500/10 text-violet-100",
  }[tone] || "border-blue-400/25 bg-blue-500/10 text-blue-200";

  return (
    <div className={cn("flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-xs", styles, className)}>
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 opacity-80" />
      <div className="min-w-0 leading-relaxed">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={cn(title && "mt-0.5", "opacity-90")}>{children}</div>}
      </div>
    </div>
  );
}
