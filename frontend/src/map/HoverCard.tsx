import { label } from "../lib/format";
import { SEVERITY_CLASS } from "../components/ui";
import type { Concern, HoverInfo } from "./hoverInfo";

const MARK: Record<Concern, string> = { 2: "bg-sev-high", 1: "bg-sev-moderate", 0: "bg-slate-300" };

/** Small card that follows the pointer along the route: how demanding this spot is and why. */
export default function HoverCard({ info }: { info: HoverInfo }) {
  const concerns = info.reasons.filter((r) => r.concern > 0).length;
  return (
    <div role="tooltip" className="w-[248px] rounded-xl bg-white/97 p-3 text-navy shadow-panel ring-1 ring-slate-200/80 backdrop-blur">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          {info.level ? (
            <div className="flex items-center gap-1.5 text-[13px] font-semibold">
              <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${SEVERITY_CLASS[info.level]}`} aria-hidden />
              {label(info.level)} demand <span className="font-normal text-slate-400">(demo)</span>
            </div>
          ) : (
            <div className="flex items-center gap-1.5 text-[13px] font-semibold">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: info.condition.color }} aria-hidden />
              <span className="truncate">{info.condition.label}</span>
            </div>
          )}
          <div className="mt-0.5 text-[11px] text-slate-500">
            {info.level ? `${info.condition.label} · ` : ""}
            {concerns ? `${concerns} concern${concerns > 1 ? "s" : ""} here` : "Nothing notable here"}
          </div>
        </div>
        <span className="shrink-0 rounded-md bg-canvas px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-slate-600">km {(info.distanceM / 1000).toFixed(2)}</span>
      </div>

      {info.segment && (
        <p className="mt-1.5 text-[11px] leading-snug text-slate-500">
          This stretch (km {(info.segment.startM / 1000).toFixed(1)}–{(info.segment.endM / 1000).toFixed(1)}): max grade {Math.abs(info.segment.maxGradePct).toFixed(1)}%, ice on{" "}
          {Math.round(info.segment.iceCoverage * 100)}%, snow on {Math.round(info.segment.snowCoverage * 100)}%
        </p>
      )}

      {info.reasons.length > 0 && (
        <ul className="mt-2 space-y-1 border-t border-slate-100 pt-2" aria-label="At this point">
          <li className="text-[10.5px] font-medium uppercase tracking-wide text-slate-400">At this point</li>
          {info.reasons.map((r) => (
            <li key={r.label} className="flex items-center gap-2 text-[12px]">
              <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${MARK[r.concern]}`} aria-label={r.concern === 2 ? "main concern" : r.concern === 1 ? "concern" : undefined} />
              <span className={`flex-1 ${r.concern ? "text-navy" : "text-slate-500"}`}>{r.label}</span>
              <span className={`tabular-nums ${r.concern === 2 ? "font-semibold text-navy" : "text-slate-600"}`}>{r.value}</span>
            </li>
          ))}
        </ul>
      )}

      {info.judged && <p className="mt-2 text-[11px] text-slate-600">Analysis: {info.judged}</p>}
      <p className="mt-2 truncate text-[10.5px] text-slate-400" title={info.context}>
        {info.context}
      </p>
      <p className="text-[10.5px] text-slate-400">Surface values are estimates. Click for details.</p>
    </div>
  );
}
