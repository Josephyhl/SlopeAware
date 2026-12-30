import { Crosshair } from "lucide-react";
import { useState } from "react";
import type { RouteCoverage } from "../hooks/useModelRequests";
import { clipCoverage } from "../lib/coverage";
import { grade, km, label, span } from "../lib/format";
import { roadClass, surfaceLabel } from "../lib/road";
import type { Approach, ForecastProvider } from "../services/types";
import type { Place } from "../types";
import { CoverageBar, CoverageClasses, type OnFocusRange, SectionList } from "./Coverage";
import { DetailSection } from "./Summary";
import { Segmented, Stat } from "./ui";

const MISSING: Record<Approach["missing"][number]["what"], string> = {
  elevation: "Elevation and grade",
  road: "Road attributes",
  material: "Road material",
  surface_state: "Snow, ice and water",
  winter_policy: "Winter maintenance policy",
};
const RESTRICTION = { private: "Private", seasonal_closure: "Seasonal closure", conditional: "Conditional restriction" };
/** Beyond this the requested point is clearly not on the routed road. */
const OFF_ROUTE_M = 10;

const at = (m: number) => `km ${(m / 1000).toFixed(2)}`;
const lengthLabel = (a: Approach) => (a.wholeRoute ? `Whole route (${km(a.lengthM)})` : `${a.lengthM / 1000} km`);

/** The range over all maintenance scenarios, none of which is weighted. */
function surfaceRange(a: Approach, provider: ForecastProvider, key: "snowCm" | "iceMm" | "waterMm" | "temperatureC", unit: string) {
  const runs = Object.entries(a.surface?.[provider] ?? {}).flatMap(([name, s]) => (name !== "custom" && s[key] ? [s[key]] : []));
  if (!runs.length) return "Unknown";
  const [low, high] = [Math.min(...runs.map((r) => r[0])), Math.max(...runs.map((r) => r[1]))].map((v) => v.toFixed(v > 0 && v < 0.1 ? 2 : 1));
  return low === high ? `${low} ${unit}` : `${low} to ${high} ${unit}`;
}

function factorText(f: Approach["demanding"][number]["factors"][number]) {
  if (f.kind === "steep_uphill") return `${grade(Number(f.value))} uphill`;
  if (f.kind === "steep_downhill") return `${grade(Math.abs(Number(f.value)))} downhill`;
  if (f.kind === "sharp_curve") return `${f.turn} turn of ${Math.round(Number(f.value))} m radius`;
  if (f.kind === "hill_start") return "uphill start after a stop";
  return f.value === "unknown" ? "surface unknown" : surfaceLabel(String(f.value)).toLowerCase();
}

export const approachSummary = (a: Approach) =>
  [
    a.wholeRoute ? "Whole route" : `Last ${km(a.lengthM)}`,
    a.terrain && `up to ${grade(a.terrain.maxUphillGradePct)} uphill`,
    a.road && a.road.unpavedM > 0 && `${km(a.road.unpavedM)} unpaved`,
    a.demanding.length > 0 && `${a.demanding.length} demanding stretch${a.demanding.length > 1 ? "es" : ""}`,
  ]
    .filter(Boolean)
    .join(" · ");

/** The last kilometres by themselves: what is known, what each method says and what is missing. */
export default function ApproachSection({
  approach,
  destination,
  provider,
  judged,
  open,
  onOpen,
  onFocusRange,
}: {
  approach: Approach[];
  destination: Place;
  provider: ForecastProvider;
  judged: RouteCoverage | null;
  open: boolean;
  onOpen: (open: boolean) => void;
  onFocusRange?: OnFocusRange;
}) {
  const [index, setIndex] = useState(0);
  const a = approach[Math.min(index, approach.length - 1)];
  const t = a.terrain;
  const coverage = judged && clipCoverage(judged.coverage, a.startM, a.endM);
  const facts: [string, string[]][] = [
    ["Sharpest curves", a.curves.map((c) => `${Math.round(c.radiusM)} m radius ${c.turn} at ${at(c.atM)}`)],
    ["Road surface", a.road?.surfaces.map((s) => `${surfaceLabel(s.type)}${s.type === "unknown" ? "" : ` (${s.status})`}, ${km(s.distanceM)}`) ?? []],
    ["Road class", a.road?.classes.map((c) => `${roadClass(c)}, ${km(c.distanceM)}`) ?? []],
    ["Unpaved distance", a.road ? [km(a.road.unpavedM)] : []],
    ["Stops", a.stops.map((s) => `${label(s.kind)} at ${at(s.atM)}${s.gradeAheadPct === null ? "" : `, ${grade(s.gradeAheadPct)} ahead${s.hillStart ? " (hill start)" : ""}`}`)],
    ["Snow at arrival", [surfaceRange(a, provider, "snowCm", "cm")]],
    ["Ice at arrival", [surfaceRange(a, provider, "iceMm", "mm")]],
    ["Water at arrival", [surfaceRange(a, provider, "waterMm", "mm")]],
    ["Surface temperature", [surfaceRange(a, provider, "temperatureC", "°C")]],
    ["Maintained by", Object.entries(a.road?.responsibilityM ?? {}).map(([who, m]) => `${label(who)}, ${km(m)}`)],
    ["Access and closures", a.road?.restrictions.map((r) => `${RESTRICTION[r.kind]}${r.value ? ` (${r.value})` : ""}, km ${span(r.startM, r.endM)}, ${r.source ?? "unknown source"}`) ?? []],
  ];

  return (
    <DetailSection title="Final approach" summary={approachSummary(approach[0])} open={open} onOpen={onOpen}>
      <div className="space-y-3 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          {approach.length > 1 ? (
            <Segmented
              label="Length of the final approach"
              value={a.lengthM}
              onChange={(m) => {
                const next = approach.findIndex((x) => x.lengthM === m);
                setIndex(next);
                onFocusRange?.(approach[next].startM, approach[next].endM, false);
              }}
              options={approach.map((x) => ({ value: x.lengthM, label: lengthLabel(x) }))}
            />
          ) : (
            <span className="font-medium text-navy">{lengthLabel(a)}</span>
          )}
          {onFocusRange && (
            <button type="button" onClick={() => onFocusRange(a.startM, a.endM)} className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 font-medium text-primary ring-1 ring-slate-200 hover:bg-canvas">
              <Crosshair size={13} aria-hidden /> Show on map
            </button>
          )}
        </div>

        <p className={`rounded-xl px-3 py-2 leading-snug ${destination.snapDistanceM >= OFF_ROUTE_M ? "bg-amber-50 text-amber-900 ring-1 ring-amber-200" : "bg-canvas text-slate-600"}`}>
          {destination.snapDistanceM >= OFF_ROUTE_M
            ? `The routed road ends about ${Math.round(destination.snapDistanceM)} m (straight line) from the requested destination. What lies between was not assessed.`
            : "The routed road ends at the requested destination."}{" "}
          A driveway or parking area that is not on the route is not part of this analysis.
        </p>

        {t ? (
          <div className="grid grid-cols-3 gap-x-3 gap-y-3">
            <Stat label="Max uphill" value={grade(t.maxUphillGradePct)} sub={at(t.maxUphillAtM)} />
            <Stat label="Max downhill" value={grade(t.maxDownhillGradePct)} sub={at(t.maxDownhillAtM)} />
            <Stat label="Mean |grade|" value={grade(t.meanAbsGradePct)} />
            <Stat label="Net grade" value={grade(t.netGradePct)} />
            <Stat label="Gain" value={`${Math.round(t.elevationGainM)} m`} />
            <Stat label="Loss" value={`${Math.round(t.elevationLossM)} m`} />
          </div>
        ) : (
          <p className="text-slate-500">No elevation data here, so grades are unknown.</p>
        )}

        <dl className="space-y-1.5">
          {facts.map(([name, lines]) => (
            <div key={name} className="grid grid-cols-[112px_1fr] gap-2">
              <dt className="text-slate-500">{name}</dt>
              <dd className="font-medium text-navy">
                {lines.length ? lines.map((line) => <span key={line} className="block">{line}</span>) : <span className="font-normal text-slate-500">{a.road || name === "Sharpest curves" ? "None mapped" : "Unknown"}</span>}
              </dd>
            </div>
          ))}
        </dl>
        <p className="leading-snug text-slate-500">
          Snow, ice, water and temperature are reconstructed from the forecast. Their ranges span usual maintenance, one plow pass 1–12 h before and none; no case is more
          likely than another here.
        </p>

        <Part title="Demanding stretches">
          {a.demanding.length ? (
            <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-200/80">
              {a.demanding.map((d) => (
                <li key={d.startM}>
                  <button type="button" onClick={() => onFocusRange?.(d.startM, d.endM)} className="w-full px-3 py-2 text-left hover:bg-canvas">
                    <span className="block font-medium text-navy">km {span(d.startM, d.endM)}</span>
                    <span className="block text-slate-500">{d.factors.map(factorText).join(" · ")}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-slate-500">No grade of 8% or more and no curve under 60 m radius.</p>
          )}
        </Part>

        {coverage && judged && (
          <Part title={judged.engine === "ml" ? "Model and simulator" : "Physics simulator"}>
            <div className="space-y-2">
              <CoverageBar coverage={coverage} />
              <CoverageClasses coverage={coverage} />
              <SectionList sections={judged.within(a)} onFocusRange={onFocusRange} />
            </div>
          </Part>
        )}

        {a.missing.length > 0 && (
          <Part title="Not known">
            <ul className="space-y-0.5 text-slate-600">
              {a.missing.map((m) => (
                <li key={m.what}>
                  {MISSING[m.what]}: {km(m.distanceM)}
                </li>
              ))}
            </ul>
          </Part>
        )}
      </div>
    </DetailSection>
  );
}

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h4 className="mb-1.5 font-semibold text-navy">{title}</h4>
      {children}
    </div>
  );
}
