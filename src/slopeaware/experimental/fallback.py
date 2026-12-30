"""What can still be said about the stretches that have no model estimate.

Each stretch gets the first of these that applies: the frozen model's estimate (with full or
limited confidence), the phys-exp2 simulator's own result, results under each material the road
could have where it is known to be unpaved but not of what, or the reasons why there is nothing.

The simulator decides by its own friction data whether it can judge a stretch; that the model
cannot is no argument that the simulator can. The two kinds of result are never combined, and
results under an assumed material are neither averaged nor taken as bounds.
"""

from dataclasses import replace

from ..ml.frozen import BLOCKING, ModelUnavailable
from ..pipeline import model
from ..pipeline.section_estimates import assessed, coverage, estimate, unassessed
from ..pipeline.wording import cause, describe
from . import route_simulation as rs

AUTOMATIC = 100  # windows simulated without being asked, those nearest the destination first
CANDIDATES = ("gravel", "dirt", "compacted", "fine_gravel")  # unpaved kinds with friction data


def run(parts, total, basic, request, simulate):
    """The simulator's results where one vehicle has no model estimate, and the route's coverage
    by every method. `simulate` runs (where, payload) pairs (see api.simulation)."""
    [vehicle], surface = request["vehicles"], request["surface"]
    shown, gaps = assessed(parts, total, unassessed({"basic": basic}))
    judged = _judged(parts, shown, vehicle, surface, total, gaps)
    values = iter(judged["window_values"])
    open_ = [
        (pi, w) for pi, wins in enumerate(shown) for w in wins if next(values)["value"] is None
    ]
    open_.sort(key=lambda x: -x[1].end_m)
    keep = len(open_) if request["complete"] else AUTOMATIC
    only = {}
    for pi, w in open_[:keep]:
        only.setdefault(pi, []).append(_own(parts[pi], w))

    done = rs.simulated(parts, total, request, simulate, only)
    settled = [w for w, out in done if out is not None and rs.summarize(out) is None]
    conditional = _conditional(parts, total, vehicle, request, simulate, only, settled)
    found = [(w["start_m"], w["end_m"], "physics") for w in settled]
    found += [
        (c["start_m"], c["end_m"], "conditional")
        for c in conditional
        if any(s["model"]["value"] is not None or s["physics"]["reason"] is None
               for s in c["scenarios"])
    ]  # fmt: skip
    left = open_[keep:]
    done += [
        (dict(part=pi, start_m=w.start_m, end_m=w.end_m, reason="not_run"), None) for pi, w in left
    ]
    return rs.combine(done, request, total, basic) | {
        "scope": request["scope"],
        "coverage": coverage(judged, total, gaps, sorted(found)),
        "conditional": conditional,
        "not_run": {
            "windows": len(left),
            "distance_m": round(sum(w.end_m - w.start_m for _, w in left), 1),
        },
    }


def _own(part, shown):
    """The part's own window behind one in route distance."""
    return next(w for w in part["inputs"]["windows"] if w.index == shown.index)


def _judged(parts, shown, vehicle, surface, total, gaps):
    """The model's scenario for this vehicle, or every window without a value when the model is
    not installed."""
    try:
        out = estimate(parts, [vehicle], surface["provider"], total, gaps)
    except ModelUnavailable as e:
        reason = {"status": "insufficient", "feature": "model", "message": str(e)}
        windows = [
            {"start_m": w.start_m, "end_m": w.end_m, "status": "insufficient", "value": None,
             "reasons": [0]}
            for wins in shown for w in wins
        ]  # fmt: skip
        return {"window_values": windows, "reasons": [reason]}
    scenarios = out["results"][0]["scenarios"]
    return next(s for s in scenarios if s["scenario"] == surface["scenario"])


def _conditional(parts, total, vehicle, request, simulate, only, settled):
    """Every stretch that is unpaved without a named material, under each material it could
    have: the model's estimate and the simulator's, on the same road with all else unchanged.
    The windows in `settled` have a result whatever that material is."""
    unnamed = {}
    for pi in sorted(only):  # `only` starts at the destination; the model reads a road forwards
        source = parts[pi]["inputs"]["source"]
        known = {w["span"] for w in settled if w["part"] == pi}
        spans = sorted({(w.start_m, w.end_m) for w in only[pi]} - known)
        cut = [p for span in spans for p in rs.pieces(source, *span)]
        cut = [p for p in cut if all(_unnamed(r) for r in p.rows)]
        if cut:
            unnamed[pi] = cut
    found = {}
    for material in CANDIDATES if unnamed else ():
        assumed = dict(enumerate(parts))
        for pi, wins in unnamed.items():
            inputs = parts[pi]["inputs"]
            wins = [_of(material, inputs["source"], w, n) for n, w in enumerate(wins)]
            assumed[pi] = parts[pi] | {"inputs": model.rebuilt(inputs, wins)}
        mine = [assumed[pi] for pi in unnamed]
        shown, _ = assessed(mine, total)
        judged = _judged(mine, shown, vehicle, request["surface"], total, ())
        tasks = rs.tasks(
            list(assumed.values()),
            total,
            request,
            {pi: assumed[pi]["inputs"]["windows"] for pi in unnamed},
        )
        physics = {}
        for w, out in simulate(tasks):
            reason = w["reason"] if out is None else rs.summarize(out)
            physics[w["start_m"], w["end_m"]] = rs.window(w, out, request["trials"], reason)
        for w, v in zip((w for wins in shown for w in wins), judged["window_values"]):
            status = (
                "confirmed"
                if all(r["surface_status"] == "confirmed" for r in w.rows)
                else "inferred"
            )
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
                    "model": {
                        "status": v["status"],
                        "value": v["value"],
                        "reasons": [{"cause": cause(r), "text": describe(r)} for r in why],
                    },
                    "physics": physics.get((w.start_m, w.end_m)),
                }
            )
    return [found[k] for k in sorted(found)]


def _unnamed(row):
    return row["material"] == "unknown" and row["surface_type"] == "unpaved"


def _of(material, source, w, index):
    """The window as if its road were of `material`."""
    rows = [r | {"material": material, "assumed_material": material} for r in w.rows]
    [out] = model.windows_at(source, (w.start_m, w.end_m), rows)
    return replace(out, index=index)
