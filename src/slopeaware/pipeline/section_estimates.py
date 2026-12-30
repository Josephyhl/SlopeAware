"""Model estimates, coverage and assumed speed over the analysed sections of a route."""

from dataclasses import replace

import numpy as np

from . import model
from .sections import at
from .wording import cause, describe, summary

CLASSES = {
    "supported": "Model supported",
    "limited": "Limited confidence",
    "physics": "Physics simulator",
    "conditional": "Depends on the assumed material",
    "outside": "Outside model domain",
    "insufficient": "Insufficient data",
    "basic": "Basic analysis only",
}
BASIC_REASON = "Not analysed in detail in this mode; terrain only"
FAILED_REASON = (
    "The full analysis failed here because a data service did not respond; "
    "nothing is known about this stretch beyond any terrain shown. Try again later."
)
NO_ELEVATION = "No elevation data here, so grades are unknown"


def _in_core(part, start_m, end_m):
    """A stretch of the part in route distance, cut at the ends of its core."""
    a, b = part["core"]
    return max(a, float(at(part, start_m))), min(b, float(at(part, end_m)))


def section_windows(part, total, windows=None):
    """The part's windows that reach into its core, in route distance and cut at the core's
    ends, so neighbouring sections tile the route without gap or overlap. A cut window keeps the
    value of the whole window it came from; one that leaves less than a metre goes to the next."""
    a, b = part["core"]
    out = []
    for w in part["inputs"]["windows"] if windows is None else windows:
        s, e = _in_core(part, w.start_m, w.end_m)
        if e - s > 1.0:
            s, e = a if s - a <= 1.0 else s, b if b - e <= 1.0 else e
            where = {k: float(at(part, v)) for k, v in w.info.get("at_m", {}).items()}
            out.append(replace(w, start_m=s, end_m=e, info=w.info | {"at_m": where}))
    return out


def assume(parts, assumptions):
    """The parts under assumed materials and maintenance (stretches in route distance), and the
    stretches where they took effect. Nothing in the given parts changes."""
    from ..ml.frozen import road_limits

    out, applied = [], []
    for p in parts:
        lo, k = p["lo"], p.get("k", 1.0)
        local = [
            x | {"start_m": (x["start_m"] - lo) / k, "end_m": (x["end_m"] - lo) / k}
            for x in assumptions
        ]
        inputs, where = model.assume(p["inputs"], local, road_limits())
        out.append(p | {"inputs": inputs})
        for x in where:
            s, e = _in_core(p, x["start_m"], x["end_m"])
            if e > s:
                applied.append(x | {"start_m": s, "end_m": e})
    return out, applied


def unnamed(row):
    """Whether a road is unpaved, or a driveway that may be, and no source names its material."""
    driveway = (row.get("osm_tags") or {}).get("service") == "driveway"
    return row["material"] == "unknown" and (
        row["surface_type"] == "unpaved" or (row["surface_type"] == "unknown" and driveway)
    )


def unspecified(parts):
    """Stretches of `unnamed` material, and how certain it is that they are unpaved."""
    out = []
    for p in parts:
        for r in p["inputs"]["source"]["rows"]:
            s, e = _in_core(p, r["start_m"], r["end_m"])
            if not unnamed(r) or e <= s:
                continue
            if out and s - out[-1]["end_m"] < 1 and out[-1]["status"] == r["surface_status"]:
                out[-1]["end_m"] = e
            else:
                out.append({"start_m": s, "end_m": e, "status": r["surface_status"]})
    return out


def assessed(parts, total, gaps=()):
    """Each part's windows with model inputs, in route distance, and `gaps` together with the
    windows that have none."""
    out, gaps = [], list(gaps)
    for p in parts:
        has = set(p["inputs"]["rows"].index.get_level_values("window"))
        wins = section_windows(p, total)
        out.append([w for w in wins if w.index in has])
        gaps += [(w.start_m, w.end_m, "insufficient", NO_ELEVATION)
                 for w in wins if w.index not in has]  # fmt: skip
    return out, gaps


def unassessed(sections):
    """(start, end, class, reason) of every stretch without model inputs, from the `sections`
    of an analysis."""
    out = []
    for g in [*sections["basic"], *sections.get("incomplete", ())]:
        why = g.get("reason")
        kind = "insufficient" if why else "basic"
        why = why or (FAILED_REASON if g.get("failed") else BASIC_REASON)
        out.append((g["start_m"], g["end_m"], kind, why))
    return out


def estimate(parts, vehicles, provider, total, gaps=()):
    """Frozen-model estimates over every analysed section, with section coverage.

    Window values are never combined beyond the frozen release's own route bounds (largest
    window value to the capped sum), and only when every part of the route is supported.
    `gaps` are the stretches without model inputs (`unassessed`).
    """
    from ..ml import frozen

    shown, gaps = assessed(parts, total, gaps)
    outs = []
    for p, wins in zip(parts, shown):
        if wins:
            rows = p["inputs"]["rows"]
            rows = rows[rows.index.get_level_values("window").isin({w.index for w in wins})]
            outs.append(frozen.estimate(rows, wins, vehicles, provider))
    if not outs:
        raise ValueError("No analysed section has model inputs")
    if len(outs) == 1 and not gaps:
        out = outs[0]
    else:
        out = outs[0] | {
            "windows": [w for o in outs for w in o["windows"]],
            "inference_s": round(sum(o["inference_s"] for o in outs), 4),
            "results": [
                _combine([o["results"][n] for o in outs], total, gaps) for n in range(len(vehicles))
            ],
        }
    for r in out["results"]:
        for s in r["scenarios"]:
            for reason in s["reasons"]:
                reason |= {"text": describe(reason), "cause": cause(reason)}
            s["coverage"] = coverage(s, total, gaps)
    if len(vehicles) > 1:
        out["comparison"] = comparison(out["results"], total, gaps)
    return out


def comparison(results, total, gaps=()):
    """Per maintenance scenario, every vehicle's window values on the road where all of them have
    one, so that a difference comes from the vehicles; and the road left out, with its reasons."""
    from ..ml import frozen

    out = []
    for same in zip(*(r["scenarios"] for r in results), strict=True):
        common, excluded = [], [(a, b, [why]) for a, b, _, why in gaps]
        for ws in zip(*(s["window_values"] for s in same), strict=True):
            if all(w["value"] is not None for w in ws):
                common.append(ws)
            else:
                why = [
                    s["reasons"][i]
                    for s, w in zip(same, ws) if w["value"] is None for i in w["reasons"]
                ]  # fmt: skip
                why = {r["message"]: r for r in why if r["status"] in frozen.BLOCKING}
                excluded.append((ws[0]["start_m"], ws[0]["end_m"], list(why.values())))
        joined = []
        for a, b, why in sorted(excluded, key=lambda x: x[0]):
            if joined and a - joined[-1]["end_m"] < 1:
                joined[-1]["end_m"] = b
                joined[-1]["reasons"] += why
            else:
                joined.append({"start_m": a, "end_m": b, "reasons": why})
        compared = sum(ws[0]["end_m"] - ws[0]["start_m"] for ws in common)
        out.append(
            {
                "scenario": same[0]["scenario"],
                "windows": len(common),
                "compared_m": round(compared, 1),
                "compared_share": round(compared / total, 4),
                "values": [
                    {
                        "lower": max(w["value"] for w in own),
                        "upper": min(1.0, sum(w["value"] for w in own)),
                        "status": frozen.worst([w["status"] for w in own]),
                    }
                    for own in zip(*common)
                ],
                "excluded": [x | {"reasons": summary(x["reasons"])} for x in joined],
            }
        )
    return out


def _combine(results, total, gaps):
    from ..ml import frozen

    scenarios = []
    for name in [s["scenario"] for s in results[0]["scenarios"]]:
        ss = [next(x for x in r["scenarios"] if x["scenario"] == name) for r in results]
        status = frozen.worst([s["status"] for s in ss])
        whole = all(s["lower"] is not None for s in ss) and not gaps
        merged, place = frozen.merge_reasons(
            r | {"where": w} for s in ss for r in s["reasons"] for w in r["where"].split(", ")
        )
        values = [
            w | {"reasons": [place[frozen.same_reason(s["reasons"][i])] for i in w["reasons"]]}
            for s in ss for w in s["window_values"]
        ]  # fmt: skip
        usable = [w for w in values if w["value"] is not None]
        excluded = [
            {"start_m": w["start_m"], "end_m": w["end_m"],
             "reasons": [describe(merged[i]) for i in w["reasons"]
                         if merged[i]["status"] in frozen.BLOCKING]}
            for w in values if w["value"] is None
        ] + [{"start_m": a, "end_m": b, "reasons": [why]} for a, b, _, why in gaps]  # fmt: skip
        covered = sum(w["end_m"] - w["start_m"] for w in usable)
        if gaps and status not in frozen.BLOCKING:
            status = "insufficient"
        scenarios.append(
            {
                "scenario": name,
                "status": status,
                "lower": max(s["lower"] for s in ss) if whole else None,
                "upper": min(1.0, sum(s["upper"] for s in ss)) if whole else None,
                "windows": len(values),
                "window_status": {
                    k: sum(s["window_status"].get(k, 0) for s in ss) for k in frozen.STATUSES
                },
                "window_values": values,
                "partial": None
                if whole or not usable
                else {
                    "lower": max(w["value"] for w in usable),
                    "upper": min(1.0, sum(w["value"] for w in usable)),
                    "covered_m": covered,
                    "covered_share": round(covered / total, 3),
                    "excluded": excluded,
                },
                "completeness": min(s["completeness"] for s in ss),
                "smoothing_spread": max(s["smoothing_spread"] for s in ss),
                "reasons": merged,
            }
        )
    preset = [s for s in scenarios if s["scenario"] != "custom"]
    ok = [s for s in preset if s["lower"] is not None]
    return {
        "vehicle": results[0]["vehicle"],
        "scenarios": scenarios,
        "maintenance_range": {
            "lower": min(s["lower"] for s in ok) if ok else None,
            "upper": max(s["upper"] for s in ok) if ok else None,
            "included": [s["scenario"] for s in ok],
            "excluded": [s["scenario"] for s in preset if s["lower"] is None],
        },
    }


def coverage(scenario, total, gaps=(), found=()):
    """Distance in each section class and the sections themselves, with one plain sentence per
    cause. The reasons of a single window are in `window_values`.

    `found` are (start, end, class) of stretches without an estimate that were judged in another
    way: they take that class, and their reasons still say why there is no estimate.
    """
    from ..ml.frozen import BLOCKING

    items = []
    for w in scenario["window_values"]:
        # A window that is fine by itself has no value when the whole route is blocked.
        c = "outside" if w["value"] is None and w["status"] not in BLOCKING else w["status"]
        why = [scenario["reasons"][i] for i in w["reasons"]]
        why = [r for r in why if r["status"] in (BLOCKING if c in BLOCKING else (c,))]
        at = w["start_m"]
        for a, b, other in found if w["value"] is None else ():
            if w["start_m"] <= a < b <= w["end_m"]:
                items += [(at, a, c, why)] if a > at else []
                items.append((a, b, other, why))
                at = b
        if w["end_m"] > at:
            items.append((at, w["end_m"], c, why))
    items += [(a, b, c, [why]) for a, b, c, why in gaps]
    sections = []
    for a, b, c, why in sorted(items, key=lambda x: x[0]):
        last = sections[-1] if sections else None
        if last and last["class"] == c and a - last["end_m"] < 1:
            last["end_m"] = b
            last["reasons"] += why
        else:
            sections.append({"start_m": a, "end_m": b, "class": c, "label": CLASSES[c],
                             "reasons": [*why]})  # fmt: skip
    dist = dict.fromkeys(CLASSES, 0.0)
    for s in sections:
        s["reasons"] = summary(s["reasons"])
        dist[s["class"]] += s["end_m"] - s["start_m"]
    return {
        "distance_m": total,
        "classes": {
            c: {"label": CLASSES[c], "m": round(m, 1), "share": round(m / total, 4)}
            for c, m in dist.items()
        },
        "sections": sections,
    }


def speed(parts, cruise_kmh, driver, total):
    """The modelled speed along every analysed section, joined in route distance."""
    d, v, stops, summaries = [], [], [], []
    slow_m = core_m = 0.0
    for p in parts:
        out = model.route_speed(p["inputs"]["source"], cruise_kmh, driver)
        x = at(p, out.pop("distance_m"))
        y = np.asarray(out.pop("local_kmh"))
        a, b = p["core"]
        m = (x >= a) & ((x < b) | (b >= total))
        d.append(x[m])
        v.append(y[m])
        # Slowed share over core distance only, so each section counts by its own length and
        # its pads (the neighbours' cores) are not counted twice.
        step = np.diff(x[m])
        slow_m += step[(y[m][1:] + y[m][:-1]) / 2 < 0.9 * cruise_kmh].sum()
        core_m += step.sum()
        stops += [float(at(p, s)) for s in out.pop("stops_m") if a <= at(p, s) < b]
        summaries.append(out)
    out = summaries[0] | {
        "min_local_speed_mps": min(s["min_local_speed_mps"] for s in summaries),
        "slowed_distance_ratio": float(slow_m / core_m)
        if len(summaries) > 1 and core_m
        else summaries[0]["slowed_distance_ratio"],
    }
    return out | {"distance_m": np.concatenate(d), "local_kmh": np.concatenate(v), "stops_m": stops}
