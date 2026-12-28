"""Model estimates, coverage and assumed speed over the analysed sections of a route."""

import re
from dataclasses import replace

import numpy as np

from .sections import at
from .wording import describe

CLASSES = {
    "supported": "Model supported",
    "limited": "Limited confidence",
    "outside": "Outside model domain",
    "insufficient": "Insufficient data",
    "basic": "Basic analysis only",
}
BASIC_REASON = "Not analysed in detail in this mode; terrain only"
FAILED_REASON = (
    "The full analysis failed here because a data service did not respond; "
    "nothing is known about this stretch beyond any terrain shown. Try again later."
)


def _key(a, b):
    return f"km {a / 1000:.1f}–{b / 1000:.1f}"


def section_windows(part, total):
    """The part's windows that reach into its core, in route distance and cut at the core's
    ends, so neighbouring sections tile the route without overlap. A cut window keeps the value
    of the whole window it came from."""
    a, b = part["core"]
    out = []
    for w in part["inputs"]["windows"]:
        s, e = max(a, float(at(part, w.start_m))), min(b, float(at(part, w.end_m)))
        if e - s > 1.0:
            where = {k: float(at(part, v)) for k, v in w.info.get("at_m", {}).items()}
            out.append(replace(w, start_m=s, end_m=e, info=w.info | {"at_m": where}))
    return out


def estimate(parts, vehicles, provider, total, basic=()):
    """Frozen-model estimates over every analysed section, with section coverage.

    Window values are never combined beyond the frozen release's own route bounds (largest
    window value to the capped sum), and only when every part of the route is supported.
    """
    from ..ml import frozen

    outs = []
    for p in parts:
        wins = section_windows(p, total)
        if not wins:
            continue
        rows = p["inputs"]["rows"]
        rows = rows[rows.index.get_level_values("window").isin({w.index for w in wins})]
        outs.append(frozen.estimate(rows, wins, vehicles, provider))
    if not outs:
        raise ValueError("No analysed section has model inputs")
    why = {True: FAILED_REASON, False: BASIC_REASON}
    basic = [(float(g["start_m"]), float(g["end_m"]), why[bool(g.get("failed"))]) for g in basic]
    if len(outs) == 1 and not basic:
        out = outs[0]
    else:
        out = outs[0] | {
            "windows": [w for o in outs for w in o["windows"]],
            "inference_s": round(sum(o["inference_s"] for o in outs), 4),
            "results": [
                _combine([o["results"][n] for o in outs], total, basic)
                for n in range(len(vehicles))
            ],
        }
    for r in out["results"]:
        for s in r["scenarios"]:
            for reason in s["reasons"]:
                reason["text"] = describe(reason)
            s["coverage"] = coverage(s, total, basic)
    return out


def _combine(results, total, basic):
    from ..ml import frozen

    scenarios = []
    for name in [s["scenario"] for s in results[0]["scenarios"]]:
        ss = [next(x for x in r["scenarios"] if x["scenario"] == name) for r in results]
        values = [w for s in ss for w in s["window_values"]]
        status = frozen.worst([s["status"] for s in ss])
        whole = all(s["lower"] is not None for s in ss) and not basic
        reasons = {}
        for s in ss:
            for r in s["reasons"]:
                k = (r["status"], r["message"])
                reasons.setdefault(k, r | {"where": []})["where"] += r["where"].split(", ")
        merged = sorted(reasons.values(), key=lambda r: -frozen.STATUSES.index(r["status"]))
        merged = [r | {"where": ", ".join(dict.fromkeys(r["where"]))} for r in merged]
        usable = [w for w in values if w["value"] is not None]
        excluded = [
            {"start_m": w["start_m"], "end_m": w["end_m"],
             "reasons": [describe(r) for r in merged if r["status"] in frozen.BLOCKING
                         and _key(w["start_m"], w["end_m"]) in r["where"].split(", ")]}
            for w in values if w["value"] is None
        ] + [{"start_m": a, "end_m": b, "reasons": [why]} for a, b, why in basic]  # fmt: skip
        covered = sum(w["end_m"] - w["start_m"] for w in usable)
        if basic and status not in frozen.BLOCKING:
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


AT_KM = re.compile(r" at km [\d.]+")


def coverage(scenario, total, basic=()):
    """Distance in each section class and the sections themselves, with plain reasons."""
    from ..ml.frozen import BLOCKING

    reasons = scenario["reasons"]
    items = []
    for w in scenario["window_values"]:
        k = _key(w["start_m"], w["end_m"])
        if w["value"] is None and w["status"] not in BLOCKING:  # blocked for the whole route
            c = "outside"
            why = [r for r in reasons if r["where"] == "route" and r["status"] in BLOCKING]
        else:
            c = w["status"]
            why = [r for r in reasons if r["status"] == c and k in r["where"].split(", ")]
        # The section gives the place, so its reasons drop "at km" and repeat once.
        items.append([w["start_m"], w["end_m"], c, [AT_KM.sub("", describe(r)) for r in why]])
    items += [[a, b, "basic", [why]] for a, b, why in basic]
    items.sort(key=lambda x: x[0])
    sections = []
    for a, b, c, why in items:
        last = sections[-1] if sections else None
        if last and last["class"] == c and a - last["end_m"] < 1:
            last["end_m"] = b
            last["reasons"] = list(dict.fromkeys(last["reasons"] + why))[:4]
        else:
            sections.append({"start_m": a, "end_m": b, "class": c, "label": CLASSES[c],
                             "reasons": list(dict.fromkeys(why))[:4]})  # fmt: skip
    dist = {c: 0.0 for c in CLASSES}
    for s in sections:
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
    from .model import route_speed

    d, v, stops, summaries = [], [], [], []
    slow_m = core_m = 0.0
    for p in parts:
        out = route_speed(p["inputs"]["source"], cruise_kmh, driver)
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
