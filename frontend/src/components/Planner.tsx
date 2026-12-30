import { ArrowUpDown, CalendarClock, Car, Info, Layers, Loader2, Plus, Route as RouteIcon, Wrench, X } from "lucide-react";
import { label } from "../lib/format";
import { utcToZonedInput, zonedToUtc } from "../lib/time";
import { type AnalysisMode, type CustomEventInput, LAST_MILE_KM, type LastMileKm, type ModeChoice } from "../services/types";
import type { Drivetrain, LonLat, Place, TireType, TractionDevice, Transmission, Vehicle, VehicleType } from "../types";
import { DateTimeFields } from "./DateTimeFields";
import LocationField from "./LocationField";
import { Disclosure, FIELD, Select } from "./ui";

export const VEHICLE_OPTIONS = {
  vehicleType: ["sedan", "hatchback", "crossover", "suv", "pickup", "van"] as VehicleType[],
  // AWD and 4WD use the same traction in the simulator, so the planner offers one choice for both.
  drivetrain: ["fwd", "rwd", "awd"] as Drivetrain[],
  tireType: ["summer", "all_season", "all_weather", "winter", "studded_winter"] as TireType[],
  tractionDevice: ["none", "snow_socks", "snow_chains"] as TractionDevice[],
};

/** The model and the simulator use these; the model's training speeds were 5–40 km/h. */
export const MODEL_OPTIONS = {
  transmission: ["automatic", "manual"] as Transmission[],
  speedKmh: [10, 15, 20, 25, 30, 35, 40],
};

const FIELD_LABELS: Record<keyof Vehicle, string> = {
  vehicleType: "Vehicle",
  drivetrain: "Drivetrain",
  tireType: "Tires",
  tractionDevice: "Traction devices",
  transmission: "Transmission",
  speedKmh: "Assumed steady speed",
};

interface Props {
  places: Place[];
  search?: (query: string) => Promise<Place[]>;
  suggest?: (query: string, near: LonLat | null, signal?: AbortSignal) => Promise<Place[]>;
  /** Suggestions prefer the other endpoint, or else what the map shows. */
  mapCenter?: LonLat | null;
  origin: Place | null;
  destination: Place | null;
  /** Wall-clock "YYYY-MM-DDTHH:mm" in `timeZone`, with the allowed range. */
  departure: string;
  departureMin: string;
  departureMax: string;
  timeZone: string;
  vehicle: Vehicle;
  /** Show transmission and assumed speed, which the demo does not use. */
  modelInputs?: boolean;
  /** Live mode: which stretches get the full analysis. */
  mode?: ModeChoice;
  onMode?: (mode: ModeChoice) => void;
  routeKm?: number | null;
  /** Null hides the editor (the offline demo has its own saved events). */
  events: CustomEventInput[] | null;
  busy: boolean;
  blockedReason: string | null;
  /** The reason is a missing choice, not an error: show it as a quiet hint. */
  blockedHint?: boolean;
  onOrigin: (place: Place | null) => void;
  onDestination: (place: Place | null) => void;
  onSwap: () => void;
  onDeparture: (value: string) => void;
  onVehicle: (vehicle: Vehicle) => void;
  onEvents: (events: CustomEventInput[]) => void;
  onAnalyze: () => void;
}

const ACTIONS: CustomEventInput["action"][] = ["plowing", "salting", "sanding"];

function EventsEditor({ events, departure, timeZone, onEvents }: { events: CustomEventInput[]; departure: string; timeZone: string; onEvents: (e: CustomEventInput[]) => void }) {
  const set = (i: number, patch: Partial<CustomEventInput>) => onEvents(events.map((e, j) => (j === i ? { ...e, ...patch } : e)));
  const add = () => {
    const at = zonedToUtc(departure, timeZone) - 2 * 3600_000;
    onEvents([...events, { timeUtc: new Date(at).toISOString(), action: "plowing", note: "" }]);
  };
  const summary = events.length ? `${events.length} assumed maintenance event${events.length > 1 ? "s" : ""}` : "Maintenance events (optional)";
  return (
    <Disclosure icon={<Wrench size={15} />} summary={summary} defaultOpen={events.length > 0}>
      <div className="space-y-2">
        <p className="text-[11px] leading-snug text-slate-500">
          Your own assumed plowing or treatment times, applied to the whole route as a separate scenario. They are not
          records of service.
        </p>
        {events.map((e, i) => (
          <div key={i} className="flex items-center gap-1.5">
            <DateTimeFields
              label={`Event ${i + 1}`}
              stepMinutes={10}
              value={utcToZonedInput(Date.parse(e.timeUtc), timeZone)}
              onChange={(v) => set(i, { timeUtc: new Date(zonedToUtc(v, timeZone)).toISOString() })}
            />
            <Select size="md" aria-label={`Event ${i + 1} action`} value={e.action} onChange={(x) => set(i, { action: x.target.value as CustomEventInput["action"] })}>
              {ACTIONS.map((a) => (
                <option key={a} value={a}>
                  {label(a)}
                </option>
              ))}
            </Select>
            <button type="button" aria-label={`Remove event ${i + 1}`} onClick={() => onEvents(events.filter((_, j) => j !== i))} className="rounded-md p-1 text-slate-400 hover:text-red-600">
              <X size={14} />
            </button>
          </div>
        ))}
        <button type="button" onClick={add} disabled={events.length >= 50} className="inline-flex items-center gap-1 text-[12px] font-medium text-primary hover:text-primary-dark disabled:opacity-50">
          <Plus size={13} /> Add event
        </button>
      </div>
    </Disclosure>
  );
}

export function vehicleSummary(v: Vehicle, withSpeed = false) {
  const device = v.tractionDevice === "none" ? "no devices" : label(v.tractionDevice).toLowerCase();
  return `${label(v.vehicleType)} · ${label(v.drivetrain)} · ${label(v.tireType)} tires · ${device}${withSpeed ? ` · ${v.speedKmh} km/h` : ""}`;
}

export function VehicleSelect<K extends keyof Vehicle>({ field, vehicle, options, format = label, onVehicle }: { field: K; vehicle: Vehicle; options: Vehicle[K][]; format?: (v: string) => string; onVehicle: (v: Vehicle) => void }) {
  return (
    <label className="min-w-0">
      <span className="mb-1 block text-[11px] font-medium text-slate-500">{FIELD_LABELS[field]}</span>
      <Select
        className="w-full"
        value={String(vehicle[field])}
        onChange={(e) => onVehicle({ ...vehicle, [field]: typeof vehicle[field] === "number" ? Number(e.target.value) : e.target.value })}
      >
        {options.map((o) => (
          <option key={String(o)} value={String(o)}>
            {format(String(o))}
          </option>
        ))}
      </Select>
    </label>
  );
}

const MODES: { id: AnalysisMode; label: string; hint: string }[] = [
  { id: "full", label: "Full route", hint: "Every kilometre gets the full terrain, road, weather and surface analysis." },
  { id: "mountain", label: "Mountain sections", hint: "Steep climbs, sharp curves, high relief and the destination approach get the full analysis; the rest gets basic terrain only." },
  { id: "last_mile", label: "Last mile", hint: "Only the final stretch to the destination gets the full analysis; the rest gets basic terrain only." },
];

function ModeField({ mode, routeKm, onMode }: { mode: ModeChoice; routeKm?: number | null; onMode: (m: ModeChoice) => void }) {
  const current = MODES.find((m) => m.id === mode.mode) ?? MODES[0];
  return (
    <Disclosure icon={<Layers size={15} />} summary={`Analysis: ${current.label.toLowerCase()}${mode.mode === "last_mile" ? `, ${mode.lastMileKm} km` : ""}${routeKm && routeKm > 50 && mode.mode === "full" ? ` · ${Math.ceil(routeKm / 40)} sections` : ""}`} defaultOpen={!!routeKm && routeKm > 50}>
      <div className="space-y-2">
        <div role="radiogroup" aria-label="Analysis mode" className="grid grid-cols-3 gap-1 rounded-xl bg-slate-100 p-1">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              role="radio"
              aria-checked={m.id === mode.mode}
              onClick={() => onMode({ ...mode, mode: m.id })}
              className={`rounded-lg px-1.5 py-1.5 text-[12px] font-medium transition ${m.id === mode.mode ? "bg-white text-primary shadow-sm" : "text-slate-600 hover:text-navy"}`}
            >
              {m.label}
            </button>
          ))}
        </div>
        {mode.mode === "last_mile" && (
          <label className="flex items-center gap-2 text-[12px] text-slate-600">
            Final
            <Select size="md" aria-label="Last mile distance" value={String(mode.lastMileKm)} onChange={(e) => onMode({ ...mode, lastMileKm: Number(e.target.value) as LastMileKm })}>
              {LAST_MILE_KM.map((k) => (
                <option key={k} value={k}>
                  {k} km
                </option>
              ))}
            </Select>
            to the destination
          </label>
        )}
        <p className="text-[11px] leading-snug text-slate-500">
          {current.hint}
          {routeKm && routeKm > 50 ? ` Routes over 50 km are analysed in sections, which takes longer.` : ""} Stretches without the full analysis are marked
          on the map; they are not assumed to be safe.
        </p>
      </div>
    </Disclosure>
  );
}

function zoneName(timeZone: string, at: string) {
  const part = new Intl.DateTimeFormat("en-US", { timeZone, timeZoneName: "short" }).formatToParts(new Date(zonedToUtc(at, timeZone))).find((x) => x.type === "timeZoneName");
  return part?.value ?? timeZone;
}

export default function Planner(p: Props) {
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        p.onAnalyze();
      }}
    >
      <div className={`relative ${FIELD} rounded-2xl`}>
        <LocationField label="Origin" icon="start" places={p.places} search={p.search} suggest={p.suggest} near={p.destination?.requested ?? p.mapCenter ?? null} value={p.origin} onChange={p.onOrigin} />
        <div className="mx-3 h-px bg-slate-200/80" />
        <LocationField label="Destination" icon="end" places={p.places} search={p.search} suggest={p.suggest} near={p.origin?.requested ?? p.mapCenter ?? null} value={p.destination} onChange={p.onDestination} />
        <button
          type="button"
          onClick={p.onSwap}
          aria-label="Swap origin and destination"
          title="Swap origin and destination"
          className="absolute right-2 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-full bg-white text-navy shadow-float ring-1 ring-slate-100 transition hover:text-primary active:scale-95"
        >
          <ArrowUpDown size={15} />
        </button>
      </div>

      <div className={`${FIELD} px-3 py-2.5`}>
        <div className="mb-2 flex items-center gap-3">
          <CalendarClock size={15} className="shrink-0 text-slate-500" aria-hidden />
          <span className="flex-1 text-[13px] font-medium text-navy">Departure</span>
          <span className="text-[11px] text-slate-500" title={p.timeZone}>
            {zoneName(p.timeZone, p.departure)}
          </span>
        </div>
        <DateTimeFields label="Departure" value={p.departure} min={p.departureMin} max={p.departureMax} onChange={p.onDeparture} />
      </div>

      <Disclosure icon={<Car size={15} />} summary={vehicleSummary(p.vehicle, p.modelInputs)}>
        <div className="grid grid-cols-2 gap-2">
          {(Object.keys(VEHICLE_OPTIONS) as (keyof typeof VEHICLE_OPTIONS)[]).map((key) => (
            <VehicleSelect key={key} field={key} vehicle={p.vehicle} options={VEHICLE_OPTIONS[key]} onVehicle={p.onVehicle} />
          ))}
          {p.modelInputs && (
            <>
              <VehicleSelect field="transmission" vehicle={p.vehicle} options={MODEL_OPTIONS.transmission} onVehicle={p.onVehicle} />
              {p.vehicle.transmission === "manual" && (
                <p className="col-span-2 rounded-lg bg-sky-50 px-2.5 py-1.5 text-[11px] leading-snug text-slate-600">
                  Starting on a steep uphill, especially on snow or ice, takes careful clutch control with a manual. The simulator has no
                  transmission physics, so this choice does not change any simulated limit.
                </p>
              )}
              <VehicleSelect field="speedKmh" vehicle={p.vehicle} options={MODEL_OPTIONS.speedKmh} format={(o) => `${o} km/h`} onVehicle={p.onVehicle} />
              <p className="col-span-2 text-[11px] leading-snug text-slate-500">
                An assumption, not the posted limit or a recommended speed. The simulator slows down for sharp curves and stops; the ML
                model holds this speed everywhere.
              </p>
            </>
          )}
        </div>
      </Disclosure>

      {p.mode && p.onMode && <ModeField mode={p.mode} routeKm={p.routeKm} onMode={p.onMode} />}

      {p.events && <EventsEditor events={p.events} departure={p.departure} timeZone={p.timeZone} onEvents={p.onEvents} />}

      {p.blockedReason &&
        (p.blockedHint ? (
          <p className="flex items-start gap-2 px-1 text-xs leading-snug text-slate-500">
            <Info size={13} className="mt-px shrink-0" aria-hidden />
            {p.blockedReason}
          </p>
        ) : (
          <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-xs leading-snug text-red-700 ring-1 ring-red-100">
            {p.blockedReason}
          </p>
        ))}

      <button
        type="submit"
        disabled={p.busy || !!p.blockedReason}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-[14px] font-semibold text-white shadow-sm transition hover:bg-primary-dark active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-50"
      >
        {p.busy ? <Loader2 size={16} className="animate-spin" /> : <RouteIcon size={16} />}
        {p.busy ? "Analyzing…" : "Analyze route"}
      </button>
    </form>
  );
}
