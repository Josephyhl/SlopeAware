import { ChevronDown, FlaskConical, Sigma } from "lucide-react";
import { createContext, useContext, useState, type ReactNode, type SelectHTMLAttributes } from "react";
import type { Severity } from "../types";

export function SimBadge({ children = "Simulated" }: { children?: ReactNode }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200">
      <FlaskConical size={11} aria-hidden />
      {children}
    </span>
  );
}

/** Model output from real inputs: neither observed nor invented. */
export function EstimateBadge({ children = "Estimate" }: { children?: ReactNode }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-white px-2 py-0.5 text-[11px] font-medium text-primary border border-dashed border-blue-300">
      <Sigma size={11} aria-hidden />
      {children}
    </span>
  );
}

export function RealBadge({ children = "OSRM" }: { children?: ReactNode }) {
  return (
    <span className="inline-flex shrink-0 items-center whitespace-nowrap rounded-full bg-ice px-2 py-0.5 text-[11px] font-medium text-primary ring-1 ring-blue-200">
      {children}
    </span>
  );
}

export function Stat(props: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{props.label}</div>
      <div className="mt-0.5 truncate text-[17px] font-semibold tabular-nums text-navy">{props.value}</div>
      {props.sub && <div className="text-xs text-slate-500">{props.sub}</div>}
    </div>
  );
}

/** True inside a collapsible section, whose header already carries the title. */
export const InDetailSection = createContext(false);

export function SectionTitle(props: { children: ReactNode; aside?: ReactNode }) {
  if (useContext(InDetailSection)) return null;
  return (
    <div className="mb-2 flex items-center justify-between gap-2">
      <h3 className="text-[13px] font-semibold text-navy">{props.children}</h3>
      {props.aside}
    </div>
  );
}

export const SEVERITY_CLASS: Record<Severity, string> = {
  low: "bg-sev-low",
  moderate: "bg-sev-moderate",
  high: "bg-sev-high",
};

export function SeverityDot({ severity }: { severity: Severity }) {
  return <span className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full ${SEVERITY_CLASS[severity]}`} aria-hidden />;
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-slate-100 ${className}`} />;
}

export function Bar({ value, className = "bg-primary" }: { value: number; className?: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
      <div className={`h-full rounded-full ${className}`} style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
    </div>
  );
}

/* ---- Shared form controls: every select, segmented switch, chip row and disclosure uses these. ---- */

const SELECT_SIZE = {
  md: "rounded-lg px-2.5 py-1.5 text-[13px]",
  sm: "rounded-lg px-2 py-1 text-xs",
};

export function Select({ size = "md", className = "", ...rest }: Omit<SelectHTMLAttributes<HTMLSelectElement>, "size"> & { size?: keyof typeof SELECT_SIZE }) {
  return (
    <select
      {...rest}
      className={`min-w-0 cursor-pointer bg-white font-medium text-navy ring-1 ring-slate-200 outline-none transition hover:ring-slate-300 focus:ring-2 focus:ring-primary/40 disabled:cursor-not-allowed disabled:opacity-50 ${SELECT_SIZE[size]} ${className}`}
    />
  );
}

export interface Option<T> {
  value: T;
  label: ReactNode;
  title?: string;
}

/** A track with a white pill on the chosen option: tabs, modes and small exclusive choices. */
export function Segmented<T extends string | number>({ options, value, onChange, label, size = "sm", stretch = false, activeClass = "bg-white text-navy shadow-sm" }: {
  options: Option<T>[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  size?: "sm" | "md";
  stretch?: boolean;
  activeClass?: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className={`${stretch ? "flex" : "inline-flex"} rounded-lg bg-canvas p-0.5 ring-1 ring-slate-200/70`}>
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          title={o.title}
          onClick={() => o.value !== value && onChange(o.value)}
          className={`${stretch ? "flex-1" : ""} inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition ${size === "md" ? "px-3 py-1.5 text-[13px]" : "px-2.5 py-1 text-xs"} ${o.value === value ? activeClass : "text-slate-500 hover:text-navy"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Wrapping pills for picking one of several places. */
export function Chips<T extends string | number>({ options, value, onChange, label }: { options: Option<T>[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div className="flex flex-wrap gap-1" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          onClick={() => onChange(o.value)}
          className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition ${o.value === value ? "bg-primary text-white" : "bg-canvas text-slate-600 ring-1 ring-slate-200/70 hover:text-navy"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** The grey rounded box every planner input sits in. */
export const FIELD = "rounded-xl bg-canvas ring-1 ring-slate-200/70";

/** A field that opens to show more inputs, with a one-line summary when closed. */
export function Disclosure({ icon, summary, defaultOpen = false, children }: { icon: ReactNode; summary: ReactNode; defaultOpen?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={FIELD}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-3 py-2.5 text-left">
        <span className="shrink-0 text-slate-500" aria-hidden>
          {icon}
        </span>
        <span className="min-w-0 flex-1 text-[13px] font-medium leading-snug text-navy">{summary}</span>
        <ChevronDown size={16} className={`shrink-0 text-slate-400 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && <div className="animate-fade-up px-3 pb-3">{children}</div>}
    </div>
  );
}
