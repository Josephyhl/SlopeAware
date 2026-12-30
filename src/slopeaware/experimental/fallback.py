"""What each stretch of a route can be judged by.

Each gets the first of these that applies: the frozen model's estimate (only with the scope
"without_estimate"), the phys-exp2 simulator's own result, results under each material the road
could have where it is unpaved or a driveway but not known of what, or the reasons why there is
nothing.

The simulator decides by its own friction data whether it can judge a stretch; that the model
cannot is no argument that the simulator can. The two kinds of result are never combined, and
results under an assumed material are neither averaged nor taken as bounds.
"""

from dataclasses import replace

from ..ml.frozen import BLOCKING, ModelUnavailable
from ..pipeline import model
from ..pipeline.section_estimates import assessed, coverage, estimate, unassessed, unnamed
from ..pipeline.wording import cause, describe
from . import route_simulation as rs

CANDIDATES = ("gravel", "dirt", "compacted", "fine_gravel", "asphalt")  # with friction data


def run(parts, total, basic, request, simulate):
    """The simulator's results for the route, or only where the model has no estimate, and the
    route's coverage for the first vehicle. `simulate` runs (where, payload) pairs (see
    api.simulation)."""
    gaps, only = unassessed({"basic": basic}), None
    if request["scope"] != "route":
        shown, gaps = assessed(parts, total, gaps)
        judged = _judged(parts, shown, request, total, gaps)
        values, only = iter(judged["window_values"]), {}
        for pi, wins in enumerate(shown):
            for w in wins:
                if next(values)["value"] is None:
                    only.setdefault(pi, []).append(_own(parts[pi], w))

    done = rs.simulated(parts, total, request, simulate, only)
    settled, rest = [], []
    for w, out in done:
        if w.get("vehicle", 0) == 0:
            (settled if out and rs.summarize(out) is None else rest).append(w)
    if only is None:  # the simulator's own windows
        judged = _without_value((w["start_m"], w["end_m"]) for w in settled + rest)
    conditional = _conditional(parts, total, request, simulate, rest)
    found = [(w["start_m"], w["end_m"], "physics") for w in settled]
    found += [
        (c["start_m"], c["end_m"], "conditional")
        for c in conditional
        if any((s["model"] or {}).get("value") is not None or s["physics"]["reason"] is None
               for s in c["scenarios"])
    ]  # fmt: skip
    return rs.combine(done, request, total, basic) | {
        "scope": request["scope"],
        "coverage": coverage(judged, total, gaps, sorted(found)),
        "conditional": conditional,
    }


def _own(part, shown):
    """The part's own window behind one in route distance."""
    return next(w for w in part["inputs"]["windows"] if w.index == shown.index)


def _without_value(windows, reasons=()):
    """(start, end) windows as those of a model scenario that has no value for any of them."""
    windows = [
        {"start_m": a, "end_m": b, "status": "insufficient", "value": None,
         "reasons": [*range(len(reasons))]}
        for a, b in windows
    ]  # fmt: skip
    return {"window_values": windows, "reasons": reasons}


def _judged(parts, shown, request, total, gaps):
    """The model's scenario for the first vehicle, or every window without a value when the model
    is not asked or not installed."""
    windows, surface = [(w.start_m, w.end_m) for wins in shown for w in wins], request["surface"]
    if request["scope"] == "route":
        return _without_value(windows)
    try:
        out = estimate(parts, request["vehicles"], surface["provider"], total, gaps)
    except ModelUnavailable as e:
        reason = {"status": "insufficient", "feature": "model", "message": str(e)}
        return _without_value(windows, [reason])
    scenarios = out["results"][0]["scenarios"]
    return next(s for s in scenarios if s["scenario"] == surface["scenario"])


def _conditional(parts, total, request, simulate, rest):
    """Every stretch of `unnamed` material in the windows of `rest`, which have no result, under
    each material it could have: the simulator's result for the first vehicle, and the model's
    estimate where it is asked, on the same road with all else unchanged."""
    request = request | {"vehicles": request["vehicles"][:1]}
    stretches = {}
    for w in rest:
        cut = rs.pieces(parts[w["part"]]["inputs"]["source"], *w["span"])
        if cut := [p for p in cut if all(unnamed(r) for r in p.rows)]:
            stretches.setdefault(w["part"], []).extend(cut)
    found = {}
    for material in CANDIDATES:
        changed = {}
        for pi, wins in stretches.items():
            inputs = parts[pi]["inputs"]
            wins = [w for w in wins if all(model.allows(r, material) for r in w.rows)]
            wins = [_of(material, inputs["source"], w, n) for n, w in enumerate(wins)]
            if wins:
                changed[pi] = parts[pi] | {"inputs": model.rebuilt(inputs, wins)}
        if not changed:
            continue
        mine = list(changed.values())
        shown, _ = assessed(mine, total)
        judged = _judged(mine, shown, request, total, ())
        tasks = rs.tasks(
            [changed.get(pi, p) for pi, p in enumerate(parts)],
            total,
            request,
            {pi: p["inputs"]["windows"] for pi, p in changed.items()},
        )
        physics = {}
        for w, out in simulate(tasks):
            reason = w["reason"] if out is None else rs.summarize(out)
            physics[w["start_m"], w["end_m"]] = rs.window(w, out, reason)
        for w, v in zip((w for wins in shown for w in wins), judged["window_values"]):
            certain = {r["surface_status"] for r in w.rows}
            status = next(s for s in ("unknown", "inferred", "confirmed") if s in certain)
            stretch = found.setdefault(
                (w.start_m, w.end_m),
                {"start_m": w.start_m, "end_m": w.end_m, "status": status, "scenarios": []},
            )
            why = [judged["reasons"][i] for i in v["reasons"]]
            if v["value"] is None:
                why = [r for r in why if r["status"] in BLOCKING]
            stretch["scenarios"].append(
                {
                    "material": material,
                    "model": None
                    if request["scope"] == "route"
                    else {
                        "status": v["status"],
                        "value": v["value"],
                        "reasons": [{"cause": cause(r), "text": describe(r)} for r in why],
                    },
                    "physics": physics.get((w.start_m, w.end_m)),
                }
            )
    return [found[k] for k in sorted(found)]


def _of(material, source, w, index):
    """The window as if its road were of `material`."""
    rows = [r | {"material": material, "assumed_material": material} for r in w.rows]
    [out] = model.windows_at(source, (w.start_m, w.end_m), rows)
    return replace(out, index=index)
