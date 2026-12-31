"""phys-exp2 on the windows of an analysed real route (Phases 10C.6E and 13.6).

Experimental demo only: the frozen model, production defaults and datasets are untouched. Every
window of the route's analysed sections is calculated by `direct.window`. All windows and vehicles
share its scenarios, so scenario i has the same snow and the same level of grip everywhere, and a
route exceeds a limit where any of its windows does. Values are simulated constraint exceedance,
not crash or access probabilities.
"""

import json
from dataclasses import replace

import numpy as np

from ..dataset.features import interior
from ..risk.constraints import ROAD
from ..surface.state import SurfaceParameters, SurfaceState
from . import direct, integrated, material_map
from .direct import KEYS, PHYSICS

VEHICLE_KEYS = ("vehicle_type", "drivetrain", "tire_type", "traction_device", "transmission",
                "speed_kmh")  # fmt: skip
DENSITY = {"light": 80.0, "typical": 125.0, "dense": 200.0}  # midpoints of snow-exp2's classes
CONDITIONS = ("dry", "wet", "fresh_snow", "packed_snow", "ice", "wet_ice", "slush")
CRITICAL_RATE = 0.05
MAX_CRITICAL = 8
UNSUPPORTED = {
    "basic": "Not analysed in detail in this analysis mode",
    "failed": "Section analysis failed",
    "no_state": "No surface state for this maintenance scenario",
    "elevation": "Elevation has gaps",
    "unresolved": "Road material or surface outside the simulator's friction data",
    "partial": "The snow is deeper or denser than the measurements the simulator rests on",
    "error": "Simulation failed",
    "other_vehicle": "Not simulated for every compared vehicle",
}
LIMITATIONS = (
    "Simulated constraint exceedance under assumed physics, not a crash, accident or "
    "accessibility probability.",
    "Tyre-on-ice and snow coefficients come from a small set of published tests; a result is the "
    "share of their range in which a limit is exceeded, and is not validated on these roads.",
    "Automatic snow compaction is off; maintenance and snow density are scenarios, not "
    "observations.",
    "Each traffic signal is red half of the time; signal timing is unknown.",
)


def manual_state(spec, t):
    """One surface state for a manual condition, applied to the whole route."""
    c = spec["condition"]
    if c not in CONDITIONS:
        raise ValueError(f"Unknown condition {c!r}")
    params = SurfaceParameters(hourly_compaction_fraction=0, timestep_minutes=10)
    if c == "fresh_snow":
        rho, depth = float(spec["density_kg_m3"]), float(spec["depth_cm"])
        params = replace(params, fresh_density_kg_m3=rho, packed_density_kg_m3=max(300.0, rho))
        return SurfaceState(t, -5.0, depth * rho / 100, 0, 0, 0, parameters=params)
    temp, fresh, packed, water, ice = {
        "dry": (-2.0, 0, 0, 0, 0),
        "wet": (3.0, 0, 0, 1.0, 0),
        "packed_snow": (-8.0, 0, 6.0, 0, 0),  # 2 cm at 300 kg/m3
        "ice": (-5.0, 0, 0, 0, 1.0),
        "wet_ice": (0.0, 0, 0, 0.5, 1.0),
        "slush": (0.0, 5.0, 0, 3.0, 0),
    }[c]
    return SurfaceState(t, temp, fresh, packed, water, ice, parameters=params)


def density_of(surface):
    """The density of fresh snow in kg/m3."""
    if surface["mode"] == "manual":
        return float(surface.get("density_kg_m3", DENSITY["typical"]))
    return DENSITY[surface.get("density", "typical")]


def vehicle_row(v):
    return {k: v[k] for k in VEHICLE_KEYS}


def tasks(parts, total, request, only=None):
    """(where, payload) per window and vehicle; `where` holds the window's route position.

    A payload of None marks a window that cannot run, with its reason in `where`. `only` names
    the windows to run by part instead of the equal ones over every part.
    """
    from ..pipeline import model as mi
    from ..pipeline.section_estimates import section_windows
    from ..pipeline.sections import at

    surface = request["surface"]
    density = density_of(surface)
    out = []
    for pi, p in enumerate(parts):
        src = p["inputs"]["source"]
        d, z = src["points"].distance_m, src["z"]
        if only is None:
            wins = mi.windows_at(src, d[mi.window_edges(d, z=z)])
        else:
            wins = only.get(pi, ())
        shown = {w.index: w for w in section_windows(p, total, wins)}
        own = [w for w in wins if w.index in shown]
        scenario = "none" if surface["mode"] == "manual" else surface["scenario"]
        provider = surface.get("provider", "open_meteo")
        phys = {
            k[3]: ph
            for k, ph in mi.physical(
                src["points"],
                src["frame"],
                z,
                own,
                src["units"],
                p["inputs"]["departure"],
                src["events"],
                scenario,
            )
            if k[0] == provider and k[2] == mi.SMOOTHING_M[0]
        }
        for w in own:
            r = shown[w.index]
            where = dict(
                part=pi, window=w.index, span=(w.start_m, w.end_m),
                materials=[x["material"] for x in w.rows],
                start_m=r.start_m, end_m=r.end_m,
                lo=float(at(p, w.start_m)), k=p.get("k", 1.0), core=p["core"],
            )  # fmt: skip
            ph = phys.get(w.index)
            if ph is None:
                i, j = np.searchsorted(d, [w.start_m, w.end_m])
                reason = "no_state" if np.isfinite(z[i : j + 1]).all() else "elevation"
                out.append((where | {"reason": reason}, None))
                continue
            states = ph.states
            if surface["mode"] == "manual":
                state = manual_state(surface, ph.end)
                states = {i.start_distance_m: state for i in ph.surface.intervals}
            elif ph.unknown_state_share > 0.5:
                out.append((where | {"reason": "no_state"}, None))
                continue
            road = (ph.geometry, ph.profile, ph.surface, states, ph.end)
            lights = interior(w.info.get("signal_positions_m") or (), ph.profile.distance_m[-1])
            for vi, v in enumerate(request["vehicles"]):
                payload = (vehicle_row(v), *road, density, lights, (pi, w.index))
                out.append((where | {"vehicle": vi}, payload))
    return out


def pieces(src, a, b):
    """The window from a to b cut wherever the road turns from paved to another material, or its
    material or weather cell changes there.

    Mapped changes are moved to the nearest sample (at most half of the 5 m spacing), so that a
    piece holds one kind of road only.
    """
    from ..pipeline import model as mi

    d = src["points"].distance_m

    def snap(x):
        i = int(np.clip(np.searchsorted(d, x), 1, len(d) - 1))
        return float(d[i - 1] if x - d[i - 1] < d[i] - x else d[i])

    rows = [r | {"start_m": snap(r["start_m"]), "end_m": snap(r["end_m"])} for r in src["rows"]]
    rows = [r for r in rows if r["end_m"] > r["start_m"]]
    [w] = mi.windows_at(src, (a, b), rows)
    kinds = [
        "paved" if r["material"] in mi.PAVED else (r["material"], r["surface_type"], u)
        for r, u in zip(w.rows, w.units)
    ]
    cuts = [x for x, p, q in zip(w.cuts[1:], kinds, kinds[1:]) if p != q]
    return mi.windows_at(src, (a, *cuts, b), rows)


def simulated(parts, total, request, simulate, only=None):
    """(where, output) of every window, run by `simulate`.

    A window that the simulator lacks friction data for on some road is cut by kind of road and
    run again, so that only the stretch without data has no result, also where the rest of the
    window alone already exceeds a limit. Every vehicle gets the same windows.
    """
    done = simulate(tasks(parts, total, request, only))
    cut, again = set(), {}
    for where, out in done:
        if out is None or not out.get("unsupported") or _wkey(where) in cut:
            continue
        found = pieces(parts[where["part"]]["inputs"]["source"], *where["span"])
        if [[r["material"] for r in w.rows] for w in found] != [where["materials"]]:
            cut.add(_wkey(where))
            mine = again.setdefault(where["part"], [])
            mine += [replace(w, index=len(mine) + n) for n, w in enumerate(found)]
    if again:
        done = [x for x in done if _wkey(x[0]) not in cut]
        done += simulate(tasks(parts, total, request, again))
        done.sort(key=lambda x: (x[0]["start_m"], x[0].get("vehicle", 0)))
    return done


def run_safe(payload):
    try:
        return direct.window(payload)
    except Exception as exc:  # reported per window, like generation.worker
        return dict(error=f"{type(exc).__name__}: {exc}")


def _route_m(where, x):
    """Route distance of window-local distance x, kept inside the section's core."""
    a, b = where["core"]
    return float(min(b, max(a, where["lo"] + where["k"] * x)))


def summarize(out):
    """None for a usable window, else why it is left out of the route values."""
    if "error" in out:
        return "error"
    if out["rates"]["route"] is not None:
        return None
    return "unresolved" if out["unsupported"] else "partial"


def combine(items, request, total, basic=()):
    """Route summary per vehicle from (where, output) pairs; `basic` are the sections without
    model inputs."""
    vehicles = request["vehicles"]
    mine = [[(w, o) for w, o in items if w.get("vehicle", vi) == vi] for vi in range(len(vehicles))]
    # Vehicles are compared on the same road: only windows every vehicle could simulate.
    usable = [{_wkey(w) for w, o in m if o is not None and summarize(o) is None} for m in mine]
    common = set.intersection(*usable) if len(vehicles) > 1 else None
    results = [_vehicle(v, m, total, basic, common) for v, m in zip(vehicles, mine, strict=True)]
    return dict(
        physics=PHYSICS,
        versions={k: integrated.PHYSICS[PHYSICS][k] for k in integrated.NAMES},
        surface=request["surface"],
        distance_m=total,
        results=results,
        limitations=list(LIMITATIONS),
    )


def _wkey(where):
    return where["part"], where["start_m"], where["end_m"]


def _missing(materials, detail):
    """What the friction data lacks for a window the simulator could not resolve."""
    found = ["no source names the road material"] if "unknown" in materials else []
    keys = [(m, "*") for m in sorted(set(materials))]
    if set(materials) & set(material_map.UNPAVED):
        keys += [("unpaved", k) for k, seen in (("wet", "wet:"), ("dry+device", "dry:"))
                 if seen in detail]  # fmt: skip
    found += [material_map.UNSUPPORTED[k] for k in keys if k in material_map.UNSUPPORTED]
    text = "; ".join(found)
    return text[:1].upper() + text[1:]


def window(where, out, reason=None):
    """One window as the results list it: its rate, or why it has none."""
    detail = (out or {}).get("unsupported") or (out or {}).get("error") or ""
    missing = _missing(where["materials"], detail) if reason == "unresolved" else ""
    return dict(
        start_m=round(where["start_m"], 1),
        end_m=round(where["end_m"], 1),
        status="simulated" if reason is None else "unsupported",
        reason=reason,
        rate=None if out is None or "rates" not in out else out["rates"]["route"],
        text=missing or UNSUPPORTED.get(reason),
        detail=" | ".join(dict.fromkeys(detail.split(" | ")))[:160],
    )


def _vehicle(v, items, total, basic, common=None):
    sections, used, windows = [], [], []
    for where, out in items:
        a, b = where["start_m"], where["end_m"]
        reason = where.get("reason") if out is None else summarize(out)
        if reason is None and common is not None and _wkey(where) not in common:
            reason = "other_vehicle"
        if reason is None:
            used.append((where, out))
        windows.append(window(where, out, reason))
        sections.append([a, b, windows[-1]["status"], UNSUPPORTED.get(reason, "")])
    for g in basic:
        why = g.get("reason") or UNSUPPORTED["failed" if g.get("failed") else "basic"]
        sections.append([float(g["start_m"]), float(g["end_m"]), "unsupported", why])
    return dict(
        vehicle=v,
        route=_route(used),
        largest=_largest(used),
        critical=_critical(used),
        windows=sorted(windows, key=lambda w: w["start_m"]),
        coverage=_coverage(sections, total),
        length=_length(used),
        mapped_share=_share(used, "mapped"),
        lights=sum(o["lights"] for _, o in used),
        compute_s=round(sum(o.get("elapsed_s", 0) for _, o in items if o), 2),
    )


def _route(used):
    """By limit the rate of the whole route, None where too little can be decided, and the share
    that is certainly over the limit. A hill start needs a stop to be `applicable`."""
    if not used:
        return {k: None for k in KEYS}
    out = {}
    for k in KEYS:
        found = [o["limits"][k] for _, o in used if o["limits"][k] is not None]
        rate = minimum = None
        if found:
            hit, doubt = np.max(np.broadcast_arrays(*found), axis=0)
            rate, minimum = direct.rate(hit, doubt), round(float(hit.mean()), 4)
        out[k] = dict(rate=rate, minimum=minimum, applicable=bool(found))
    return out


def _largest(used):
    out = {}
    for k in KEYS:
        best = max(
            ((o["rates"][k], w) for w, o in used if o["rates"][k] is not None),
            key=lambda x: x[0],
            default=None,
        )
        out[k] = None if best is None else dict(
            value=best[0], start_m=round(best[1]["start_m"], 1), end_m=round(best[1]["end_m"], 1)
        )  # fmt: skip
    return out


def _kind(by):
    """The limit behind an interval's rate: the specific one unless combined grip is clearly
    higher (combined always includes cornering). Unknown (NaN) rates are ignored."""
    by = np.nan_to_num(np.asarray(by, float), nan=-1.0)
    i = int(np.argmax(by[:3]))
    return "combined" if by[3] - by[i] > 0.05 else ROAD[i]


def _critical(used):
    """Stretches and stops exceeded in at least CRITICAL_RATE of trials, worst and longest first."""
    found = []
    for where, o in used:
        run = None
        for s, e, rate, *by in o["segments"] + [[0, 0, -1] + [0] * len(ROAD)]:
            if rate >= CRITICAL_RATE:
                k = _kind(by)
                if run and abs(s - run["e"]) < 1:
                    run["e"] = e
                    if rate > run["rate"]:
                        run.update(rate=rate, peak=(s + e) / 2, kind=k)
                else:
                    run = dict(s=s, e=e, rate=rate, peak=(s + e) / 2, kind=k)
                continue
            if run:
                found.append(dict(
                    kind=run["kind"], rate=run["rate"],
                    start_m=round(_route_m(where, run["s"]), 1),
                    end_m=round(_route_m(where, run["e"]), 1),
                    peak_m=round(_route_m(where, run["peak"]), 1),
                ))  # fmt: skip
                run = None
        for x, rate in o["stops"]:
            if rate >= CRITICAL_RATE:
                m = round(_route_m(where, x), 1)
                found.append(dict(kind="hill_start", rate=rate, start_m=m, end_m=m, peak_m=m))
    found = [c for c in found if c["end_m"] >= c["start_m"]]
    return sorted(found, key=lambda c: (-c["rate"], c["start_m"] - c["end_m"]))[:MAX_CRITICAL]


def _coverage(sections, total):
    sections.sort(key=lambda x: x[0])
    merged = []
    for a, b, status, why in sections:
        last = merged[-1] if merged else None
        if last and last["status"] == status and a - last["end_m"] < 1:
            last["end_m"] = max(last["end_m"], b)
            if why and why not in last["reasons"]:
                last["reasons"].append(why)
        else:
            merged.append(dict(start_m=a, end_m=b, status=status, reasons=[why] if why else []))
    simulated = sum(s["end_m"] - s["start_m"] for s in merged if s["status"] == "simulated")
    for s in merged:
        s["start_m"], s["end_m"] = round(s["start_m"], 1), round(s["end_m"], 1)
    return dict(
        simulated_m=round(simulated, 1),
        share=round(min(1.0, simulated / total), 4) if total else 0.0,
        sections=merged,
    )


def _length(used):
    """Expected simulated distance over any limit, summed over windows, and its share. It is
    `at_least` that much if a window cannot be decided along its whole length."""
    if not used:
        return None
    part = [o["exceeded_m"] is None for _, o in used]
    exceeded = sum(o["certain_m" if p else "exceeded_m"] for p, (_, o) in zip(part, used))
    length = sum(o["length_m"] for _, o in used)
    return dict(
        exceeded_m=round(exceeded, 1), share=round(exceeded / length, 4), at_least=any(part)
    )


def _share(used, key):
    return round(float(np.mean([o[key] for _, o in used])), 4) if used else None


def request_key(analysis_id, request):
    return analysis_id + ":" + json.dumps(request, sort_keys=True)
