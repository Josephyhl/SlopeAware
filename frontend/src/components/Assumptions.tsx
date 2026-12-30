import { X } from "lucide-react";
import { useState } from "react";
import { km, label, span } from "../lib/format";
import type { Span } from "../lib/coverage";
import type { Assumption, UnnamedStretch } from "../services/types";
import type { Material } from "../types";
import type { OnFocusRange } from "./Coverage";
import { scenarioLabel } from "./ModelCard";
import { DetailSection } from "./Summary";
import { Select } from "./ui";

/** One list for "nothing assumed", so that memoized requests do not start again. */
export const NO_ASSUMPTIONS: Assumption[] = [];
const MATERIAL: Material[] = ["gravel", "compacted", "fine_gravel", "dirt", "ground", "asphalt", "concrete"];
const MAINTENANCE = ["none", "plowed_1h", "plowed_3h", "plowed_6h", "plowed_12h"];
const MAX = 20;

const words = (a: Assumption) => [a.material && label(a.material), a.maintenance && scenarioLabel(a.maintenance)].filter(Boolean).join(", ");

/** What the user takes for true on a chosen stretch, instead of an unknown material or maintenance. */
export default function Assumptions({
  stretch,
  unspecified,
  assumptions,
  assumed,
  onChange,
  onFocusRange,
}: {
  /** The stretch selected on the map or in a list. */
  stretch: Span | null;
  unspecified: UnnamedStretch[];
  assumptions: Assumption[];
  /** Where they took effect, from the last estimate. */
  assumed: Assumption[] | null;
  onChange: (a: Assumption[]) => void;
  onFocusRange?: OnFocusRange;
}) {
  const [material, setMaterial] = useState("");
  const [maintenance, setMaintenance] = useState("");
  const add = () => {
    if (!stretch) return;
    onChange([...assumptions, { startM: stretch.startM, endM: stretch.endM, material: (material || null) as Material | null, maintenance: maintenance || null }]);
    setMaterial("");
    setMaintenance("");
  };
  const effect = (a: Assumption) => assumed?.reduce((m, x) => m + Math.max(0, Math.min(a.endM, x.endM) - Math.max(a.startM, x.startM)), 0) ?? null;

  return (
    <DetailSection title="Your assumptions" summary={assumptions.length ? `${assumptions.length} set; estimates below use them` : "None; unknown material and maintenance stay unknown"}>
      <div className="space-y-3 text-xs">
        <p className="leading-snug text-slate-500">
          Select a stretch on the map or in a list, then say what to assume there. A material counts only where no source confirms one. The source data does not
          change, and removing an assumption restores the original result.
        </p>
        {unspecified.length > 0 && (
          <div>
            <p className="text-slate-600">Unpaved or a driveway, and no source names the material:</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {unspecified.map((u) => (
                <button key={u.startM} type="button" onClick={() => onFocusRange?.(u.startM, u.endM, false)} className="rounded-full bg-canvas px-2.5 py-0.5 font-medium text-navy ring-1 ring-slate-200/70 hover:text-primary">
                  km {span(u.startM, u.endM)}
                  {u.status !== "confirmed" && ` (${u.status === "unknown" ? "driveway" : "inferred"})`}
                </button>
              ))}
            </div>
          </div>
        )}
        <p className="font-medium text-navy">{stretch ? `Selected: km ${span(stretch.startM, stretch.endM)}` : "No stretch selected"}</p>
        <div className="grid grid-cols-2 gap-2">
          <Select aria-label="Assumed material" size="sm" disabled={!stretch} value={material} onChange={(e) => setMaterial(e.target.value)}>
            <option value="">Material as in the sources</option>
            {MATERIAL.map((m) => (
              <option key={m} value={m}>
                {label(m)}
              </option>
            ))}
          </Select>
          <Select aria-label="Assumed maintenance" size="sm" disabled={!stretch} value={maintenance} onChange={(e) => setMaintenance(e.target.value)}>
            <option value="">Maintenance as chosen</option>
            {MAINTENANCE.map((m) => (
              <option key={m} value={m}>
                {scenarioLabel(m)}
              </option>
            ))}
          </Select>
        </div>
        <button type="button" onClick={add} disabled={!stretch || (!material && !maintenance) || assumptions.length >= MAX} className="rounded-lg bg-primary px-3 py-1.5 font-semibold text-white hover:bg-primary-dark disabled:opacity-50">
          Assume this
        </button>
        {assumptions.length > 0 && (
          <>
            <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80" aria-label="Active assumptions">
              {assumptions.map((a, i) => (
                <li key={i} className="flex items-center gap-2 px-3 py-2">
                  <span className="min-w-0 flex-1 text-slate-600">
                    <span className="font-medium text-navy">km {span(a.startM, a.endM)}</span> · {words(a)}
                    {effect(a) !== null && <span className="block text-slate-500">Took effect on {km(effect(a)!)}</span>}
                  </span>
                  <button type="button" aria-label={`Remove the assumption on km ${span(a.startM, a.endM)}`} onClick={() => onChange(assumptions.filter((_, j) => j !== i))} className="rounded p-1 text-slate-400 hover:text-navy">
                    <X size={14} />
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => onChange([])} className="font-medium text-primary hover:text-primary-dark">
              Remove all
            </button>
          </>
        )}
      </div>
    </DetailSection>
  );
}
