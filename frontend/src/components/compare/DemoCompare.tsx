import { Calculator } from "lucide-react";
import { useMemo } from "react";
import { label, pct } from "../../lib/format";
import { DEMO_RATE, demoBreakdown } from "../../services/demoFormula";
import type { Vehicle } from "../../types";
import { VEHICLE_OPTIONS } from "../Planner";
import { Disclosure, SEVERITY_CLASS, SimBadge } from "../ui";
import { type CompareProps, DEVICES, EMPTY, Helps, Meaning, type Option, points, type Row, same, SetupGrid, setupWords, SideBySide, TIRES, usePick } from "./setups";

const x2 = (n: number) => `×${n.toFixed(2)}`;

/** The demo formula is local and cheap, so every step is computed here and shown. */
export default function DemoCompare({ services, analysis, vehicle, onVehicle }: CompareProps) {
  const [picked, setPicked] = usePick(vehicle);
  const f = analysis?.features ?? null;
  const calc = useMemo(() => {
    if (!f) return null;
    const run = (v: Vehicle): Option => ({
      vehicle: v,
      value: demoBreakdown(f, v).value,
    });
    const alternatives = [
      ...TIRES.map((t) => ({ ...vehicle, tireType: t })),
      ...VEHICLE_OPTIONS.drivetrain.map((d) => ({ ...vehicle, drivetrain: d })),
      ...DEVICES.map((d) => ({ ...vehicle, tractionDevice: d })),
    ].filter((v) => !same(v, vehicle));
    return {
      run,
      base: run(vehicle),
      options: alternatives.map(run),
      mine: demoBreakdown(f, vehicle),
    };
  }, [f, vehicle]);

  if (!services.estimates) return <p className={EMPTY}>Vehicle comparison needs an exceedance estimate.</p>;
  if (!analysis || !f || !calc) return <p className={EMPTY}>Analyze the route first. The comparison reuses its terrain and surface conditions.</p>;

  const { run, base, options, mine } = calc;
  const best = options.filter((o) => points(o.value) < points(base.value)).sort((a, b) => a.value - b.value)[0] ?? null;
  const pickV = picked ?? best?.vehicle ?? null;
  const pick = pickV ? run(pickV) : null;
  const theirs = pickV ? demoBreakdown(f, pickV) : null;
  const multiplierRow = (name: string, key: keyof typeof mine.parts, text: (v: Vehicle) => string): Row => ({
    name,
    mine: `${text(vehicle)} ${x2(mine.parts[key])}`,
    theirs: theirs && pickV ? `${text(pickV)} ${x2(theirs.parts[key])}` : "—",
  });

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs leading-snug text-slate-500">
          Same route, departure and conditions. Your setup: {label(vehicle.vehicleType)}, {setupWords(vehicle)}.
        </p>
        <div className="flex shrink-0 items-center gap-1.5">
          <SimBadge>Demo heuristic</SimBadge>
          <Meaning>
            A synthetic score for how likely a simulated vehicle is to exceed its traction limit somewhere on this route. Lower is better. It comes
            from a hand-written demo formula, not the trained model, so use it to compare setups with each other, not as a real-world chance.
          </Meaning>
        </div>
      </div>

      <SetupGrid
        cell={(d, t) => ({
          value: run({ ...vehicle, drivetrain: d, tireType: t }).value,
        })}
        base={base.value}
        vehicle={vehicle}
        picked={pickV}
        onPick={setPicked}
        dots
      />
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
        {(["low", "moderate", "high"] as const).map((sev) => (
          <span key={sev} className="inline-flex items-center gap-1.5">
            <span className={`h-2 w-2 rounded-full ${SEVERITY_CLASS[sev]}`} />
            {label(sev)} {sev === "low" ? "(under 25%)" : sev === "moderate" ? "(25–45%)" : "(over 45%)"}
          </span>
        ))}
        <span>Small text: change from your setup</span>
      </div>

      <Helps base={base} options={options} picked={pickV} onPick={setPicked} />
      <SideBySide
        base={base}
        pick={pick}
        onUse={onVehicle}
        rows={[
          multiplierRow("Tires", "tire", (v) => label(v.tireType)),
          multiplierRow("Drivetrain", "drive", (v) => label(v.drivetrain)),
          multiplierRow("Traction devices", "device", (v) => (v.tractionDevice === "none" ? "None" : label(v.tractionDevice))),
          multiplierRow("Body", "body", (v) => label(v.vehicleType)),
          {
            name: "Vehicle multiplier m",
            mine: <b>{x2(mine.multiplier)}</b>,
            theirs: theirs ? <b>{x2(theirs.multiplier)}</b> : "—",
          },
        ]}
      />

      <Disclosure
        icon={<Calculator size={16} />}
        summary={
          <>
            How is this % calculated?
            <span className="block text-[11px] font-normal text-slate-500">
              1 − e<sup>−{DEMO_RATE} × H × m</sup>: route hazard H times vehicle multiplier m
            </span>
          </>
        }
      >
        <div className="space-y-3 text-xs leading-snug text-slate-600">
          <div>
            <h4 className="mb-1 font-semibold text-navy">1. Route hazard H (the same for every setup)</h4>
            <table className="w-full">
              <caption className="sr-only">Route hazard terms</caption>
              <thead>
                <tr className="text-left text-[11px] text-slate-400">
                  <th className="pb-1 font-medium">Term</th>
                  <th className="pb-1 font-medium">On this route</th>
                  <th className="pb-1 pr-3 text-right font-medium">Weight</th>
                  <th className="pb-1 text-right font-medium">Adds</th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {mine.hazard.terms.map((t) => (
                  <tr key={t.key} className={t.value === 0 ? "text-slate-400" : ""}>
                    <td className="py-0.5 pr-2">{t.label}</td>
                    <td className="py-0.5 pr-2">{t.input}</td>
                    <td className="py-0.5 pr-3 text-right">{t.weight}</td>
                    <td className="py-0.5 text-right font-medium text-navy">{t.value.toFixed(3)}</td>
                  </tr>
                ))}
                <tr className="border-t border-slate-200">
                  <td colSpan={3} className="pt-1 font-semibold text-navy">
                    H
                  </td>
                  <td className="pt-1 text-right font-semibold text-navy">{mine.hazard.total.toFixed(3)}</td>
                </tr>
              </tbody>
            </table>
            <p className="mt-1 text-[11px] text-slate-400">Ratios are shares of the route length, using the surface expected at departure.</p>
          </div>
          <div>
            <h4 className="mb-1 font-semibold text-navy">2. Vehicle multiplier m</h4>
            <p>
              Tires × drivetrain × traction devices × body type, from fixed tables. A smaller m means more grip, so the same route hazard counts for
              less. Yours: {x2(mine.parts.tire)} × {x2(mine.parts.drive)} × {x2(mine.parts.device)} × {x2(mine.parts.body)} ={" "}
              <b className="text-navy">{x2(mine.multiplier)}</b>.
            </p>
          </div>
          <div>
            <h4 className="mb-1 font-semibold text-navy">3. Result</h4>
            <p className="rounded-lg bg-canvas px-2.5 py-1.5 font-mono text-[11.5px] text-navy">
              1 − e^(−{DEMO_RATE} × {mine.hazard.total.toFixed(3)} × {mine.multiplier.toFixed(2)}) = {pct(mine.value)}
            </p>
            {theirs && pickV && (
              <p className="mt-1 rounded-lg bg-canvas px-2.5 py-1.5 font-mono text-[11.5px] text-primary">
                1 − e^(−{DEMO_RATE} × {theirs.hazard.total.toFixed(3)} × {theirs.multiplier.toFixed(2)}) = {pct(theirs.value)}
              </p>
            )}
            <p className="mt-1">
              The curve keeps the value between 0% and 100% and flattens as hazard grows, so the same change helps most on mid-risk routes.
            </p>
          </div>
        </div>
      </Disclosure>

      <p className="text-[11px] leading-snug text-slate-400">
        Values are synthetic exceedance shares from a demo formula, useful only for relative comparison. They are not crash probabilities or
        recommendations.
      </p>
    </div>
  );
}
