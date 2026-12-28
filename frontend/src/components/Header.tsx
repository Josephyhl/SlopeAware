import { BarChart3, Navigation } from "lucide-react";
import type { ReactNode } from "react";
import type { Services } from "../services/types";
import { Segmented, SimBadge } from "./ui";

export type Tab = "plan" | "compare";
const TABS: { id: Tab; label: string; icon: ReactNode }[] = [
  { id: "plan", label: "Plan", icon: <Navigation size={14} /> },
  { id: "compare", label: "Compare", icon: <BarChart3 size={14} /> },
];

export function Logo() {
  return (
    <div className="flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="h-7 w-7" aria-hidden>
        <rect width="32" height="32" rx="8" fill="#2563EB" />
        <path d="M5 24 L13 12 L18 18 L21 14 L27 24 Z" fill="#fff" />
      </svg>
      <span className="text-[15px] font-semibold tracking-tight text-navy">SlopeAware</span>
    </div>
  );
}

export function ModeSwitch({ mode, onMode }: { mode: Services["mode"]; onMode?: (m: Services["mode"]) => void }) {
  if (!onMode) return mode === "demo" ? <SimBadge>Offline demo</SimBadge> : null;
  return (
    <Segmented
      label="Data mode"
      value={mode}
      onChange={onMode}
      activeClass={mode === "demo" ? "bg-amber-100 text-amber-800" : "bg-white text-primary shadow-sm"}
      options={[
        { value: "live", label: "Live", title: "Real data from the local backend" },
        { value: "demo", label: "Offline demo", title: "Saved Stowe study, no network" },
      ]}
    />
  );
}

export function Nav({ tab, onTab }: { tab: Tab; onTab: (t: Tab) => void }) {
  return (
    <nav aria-label="Sections" className="flex rounded-xl bg-canvas p-0.5 ring-1 ring-slate-200/70">
      {TABS.map((t) => (
        <button
          key={t.id}
          type="button"
          aria-current={tab === t.id ? "page" : undefined}
          onClick={() => onTab(t.id)}
          className={`flex flex-1 items-center justify-center gap-1.5 rounded-[10px] px-3 py-1.5 text-[13px] font-medium transition ${tab === t.id ? "bg-white text-navy shadow-sm" : "text-slate-500 hover:text-navy"}`}
        >
          {t.icon}
          {t.label}
        </button>
      ))}
    </nav>
  );
}
