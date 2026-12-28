"""Phase 10C.2.2: V1 versus the literature-anchored unpaved registry on matched configurations.

Rebuilds the refined pilot plan (cached screening, identical seeds), reruns every configuration
that touches an unpaved section or was not eligible, under each registry, and replays the
Vermont Phase 10A routes offline. Simulator outputs only; nothing is compared with driving.

    # every registry, about 12 min on an M1 Pro
    python scripts/physics/unpaved_friction_experiments.py
    python scripts/physics/unpaved_friction_experiments.py --versions unpaved-v2-evidence
    python scripts/physics/unpaved_friction_experiments.py --versions ""  # saved runs only
"""

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from slopeaware.dataset.pipeline import execute, pool
from slopeaware.dataset.v2_plan import make_plan_v2
from slopeaware.dataset.v2_screening import screen
from slopeaware.dataset.v2_windows import load_real
from slopeaware.friction.evidence import COVER, DRY, SOURCES, registry, unpaved_rows

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/datasets/v2_refined"
OUT = ROOT / "data/experiments/unpaved_friction"
UNPAVED = {"gravel", "compacted", "fine_gravel", "dirt", "ground", "sand"}
VERSIONS = ("v1", "unpaved-v2-evidence", "unpaved-v2")
POLICIES = {"evidence_only": "unpaved-v2-evidence", "extrapolation": "unpaved-v2"}
BOUNDS = ("unpaved-v2-lower", "unpaved-v2-upper")
VERMONT = ("lincoln_gap", "app_gap", "stowe")


def section_materials(pieces):
    return {p[2] for p in json.loads(pieces)} if isinstance(pieces, str) else set()


def plan():
    cfg = json.loads((DATA / "config.json").read_text())
    windows = load_real(
        [ROOT / f for f in cfg["real_folders"]],
        cfg["real_configurations"],
        cfg["seed"],
        cfg.get("subregions", False),
    )
    rows, roads = make_plan_v2(cfg, windows)
    rows = screen(cfg, rows, roads, DATA, 6)
    saved = pd.read_csv(DATA / "scenario_manifest.csv", low_memory=False)
    same = saved.set_index("scenario_id").simulation_seed.to_dict()
    if {r["scenario_id"]: r["simulation_seed"] for r in rows} != same:
        raise RuntimeError("Rebuilt plan differs from the refined pilot manifest")
    return cfg, rows, roads


def run(cfg, rows, roads, version):
    out = []
    with pool(6) as ex:
        for i in range(0, len(rows), 600):
            out += execute(cfg | {"friction_registry": version}, rows[i : i + 600], roads, ex)
    return pd.DataFrame(
        dict(
            scenario_id=r["scenario_id"],
            registry=version,
            quality=r["metadata"].get("quality"),
            reason=r["metadata"].get("unsupported_reason", ""),
            rate=r["targets"].get("route_exceedance_rate", np.nan),
            conditions=r["metadata"].get("surface_condition", ""),
        )
        for r in out
    )


def reason_kinds(text):
    kinds = []
    for part in str(text or "").split(" | "):
        if not part:
            continue
        if part == "unsupported dominant contact":
            kinds.append(part)
            continue
        head = next((x for x in part.split(",") if ":" in x), part + ":")
        label, cause = head.split(":", 1)
        kinds.append(" ".join(label.split()[1:]) + ":" + cause.strip())
    return kinds


def merged(path, frame, versions):
    if path.exists():
        old = pd.read_csv(path, low_memory=False)
        frame = pd.concat([old[~old.registry.isin(versions)], frame], ignore_index=True)
    frame.to_csv(path, index=False)
    return frame


def pilot(versions):
    cfg, rows, roads = (
        plan()
        if versions
        else (
            None,
            pd.read_csv(DATA / "scenario_manifest.csv", low_memory=False).to_dict("records"),
            None,
        )
    )
    meta = pd.read_csv(DATA / "metadata.csv", usecols=["scenario_id", "quality"])
    labels = pd.concat(
        pd.read_csv(DATA / f"labels_{s}.csv", usecols=["scenario_id", "route_exceedance_rate"])
        for s in ("train", "validation")
    )
    stored = meta.merge(labels, on="scenario_id", how="left").set_index("scenario_id")
    affected = [
        r
        for r in rows
        if section_materials(r.get("pieces")) & UNPAVED
        or r.get("material") in UNPAVED
        or stored.quality[r["scenario_id"]] != "eligible"
    ]
    print(f"{len(affected)} of {len(rows)} configurations affected", flush=True)
    runs = {}
    for version in versions:
        t = time.perf_counter()
        runs[version] = run(cfg, affected, roads, version)
        print(f"{version}: {time.perf_counter() - t:.0f}s", flush=True)
    if "unpaved-v2" in runs:
        resolved = set(runs["unpaved-v2"].query("quality in ('eligible', 'partial')").scenario_id)
        pick = [r for r in affected if r["scenario_id"] in resolved]
        for version in BOUNDS:
            runs[version] = run(cfg, pick, roads, version)
    if runs:
        info = pd.DataFrame(affected)[
            ["scenario_id", "material", "tire_type", "traction_device", "source", "cohort", "split"]
        ]
        frame = pd.concat(runs.values(), ignore_index=True).merge(info, on="scenario_id")
        frame = merged(OUT / "pilot_runs.csv", frame, list(runs))
    else:
        frame = pd.read_csv(OUT / "pilot_runs.csv", low_memory=False)
    v1 = frame[frame.registry == "v1"].set_index("scenario_id")
    check = v1.join(stored, rsuffix="_stored")
    repro = dict(
        quality_match=float((check.quality == check.quality_stored).mean()),
        rate_max_abs_diff=float((check.rate - check.route_exceedance_rate).abs().max(skipna=True)),
    )
    return summarize(frame, stored, len(rows), repro)


def policy(wide, stored, version):
    q = stored.quality.copy()
    q.loc[wide.index] = wide[version]
    was = wide.v1 == "unresolved"
    gained = was & wide[version].isin(["eligible", "partial"])
    return dict(
        quality=q.value_counts().to_dict(),
        unresolved_share=float((q == "unresolved").mean()),
        v1_unresolved_after=wide.loc[was, version].value_counts().to_dict(),
        recovered_share_of_v1_unresolved=float(gained.sum() / was.sum()),
        lost=int((~was & (wide[version] == "unresolved")).sum()),
    )


def summarize(frame, stored, total, repro):
    wide = frame.pivot(index="scenario_id", columns="registry", values="quality")
    rate = frame.pivot(index="scenario_id", columns="registry", values="rate")
    info = frame.drop_duplicates("scenario_id").set_index("scenario_id")
    base = stored.quality.value_counts().to_dict()

    by = {}
    for key in ("material", "tire_type", "source", "cohort"):
        g = pd.DataFrame(
            dict(v1=wide.v1, ev=wide["unpaved-v2-evidence"], v2=wide["unpaved-v2"], k=info[key])
        )
        by[key] = {
            str(k): dict(
                n=int(len(x)),
                unresolved_v1=int((x.v1 == "unresolved").sum()),
                unresolved_evidence=int((x.ev == "unresolved").sum()),
                unresolved_v2=int((x.v2 == "unresolved").sum()),
            )
            for k, x in g.groupby("k")
        }
    both = rate[["v1", "unpaved-v2"]].dropna()
    changed = both[(both.v1 - both["unpaved-v2"]).abs() > 1e-12]
    newly = wide.index[(wide.v1 == "unresolved") & wide["unpaved-v2"].isin(["eligible", "partial"])]
    band = rate.loc[newly, ["unpaved-v2", *BOUNDS]].dropna()
    reasons = {}
    for version in VERSIONS:
        rows = frame[(frame.registry == version) & (frame.quality == "unresolved")]
        s = pd.Series([k for t in rows.reason for k in set(reason_kinds(t))])
        reasons[version] = s.value_counts().to_dict()
    mixed = {
        v: int(frame[(frame.registry == v)].reason.str.contains("dominant contact").sum())
        for v in VERSIONS
    }
    mixed_rows = frame[(frame.registry == "unpaved-v2") & frame.conditions.str.contains("mixed")]
    return dict(
        configurations=total,
        affected=int(len(wide)),
        reproduction=repro,
        stored_quality=base,
        v1=policy(wide, stored, "v1"),
        policies={k: policy(wide, stored, v) for k, v in POLICIES.items()},
        by=by,
        exceedance_both_resolved=dict(
            n=int(len(both)),
            changed=int(len(changed)),
            mean_v1=float(both.v1.mean()),
            mean_v2=float(both["unpaved-v2"].mean()),
            changed_by={
                "/".join(k): int(v)
                for k, v in info.loc[changed.index]
                .groupby(["material", "tire_type"])
                .size()
                .items()
            },
            mean_abs_change_changed=float((changed.v1 - changed["unpaved-v2"]).abs().mean())
            if len(changed)
            else 0.0,
        ),
        newly_resolved=dict(
            n=int(len(newly)),
            mean_rate=float(rate.loc[newly, "unpaved-v2"].mean()),
            share_any_exceedance=float((rate.loc[newly, "unpaved-v2"] > 0).mean()),
        ),
        sensitivity=dict(
            n=int(len(band)),
            mean={c: float(band[c].mean()) for c in band},
            mean_spread=float((band[BOUNDS[0]] - band[BOUNDS[1]]).mean()),
            share_spread_over_0_1=float(((band[BOUNDS[0]] - band[BOUNDS[1]]) > 0.1).mean()),
            monotone_share=float((band[BOUNDS[0]] >= band[BOUNDS[1]] - 1e-9).mean()),
        ),
        evidence_only_rate_changes=int(
            (rate.v1.fillna(-1) != rate["unpaved-v2-evidence"].fillna(-1)).sum()
        ),
        unresolved_reasons=reasons,
        dominant_contact_unresolved=mixed,
        mixed_condition_rows_v2=dict(
            n=int(len(mixed_rows)),
            unresolved=int((mixed_rows.quality == "unresolved").sum()),
        ),
    )


def vermont_task(task):
    from slopeaware.friction.model import friction_profile
    from slopeaware.friction.tires import TireConfiguration
    from slopeaware.risk.monte_carlo import Settings, simulate
    from slopeaware.vehicle.configuration import Assumptions, VehicleConfiguration
    from slopeaware.vehicle.forces import kmh_to_mps
    from slopeaware.vehicle.parameters import SYNTHETIC_UTILIZATION
    from slopeaware.vehicle.snow_resistance import SnowModel

    name, ph, config, seed, version, presets = task
    vt, dt, tire, device, tr, kmh = config
    vehicle = VehicleConfiguration(vt, dt, TireConfiguration(tire, device), tr, *presets[vt])
    table, speed = registry(version), kmh_to_mps(kmh)
    sections = friction_profile(
        name,
        ph.surface,
        ph.states,
        vehicle.tire,
        ph.end,
        mode="synthetic",
        speed_mps=speed,
        registry=table,
    )
    r = simulate(
        vehicle,
        sections,
        ph.surface,
        ph.profile,
        ph.geometry,
        ph.end,
        speed,
        parameters=Assumptions(SYNTHETIC_UTILIZATION[dt], 0.012, rolling_basis="background"),
        snow_model=SnowModel("synthetic_depth", k_underbody=0.1),
        mode="synthetic",
        mixed_surface_policy="synthetic_mixture",
        weighting="equal",
        config=Settings(1000, seed, 128, "combined"),
        registry=table,
    ).route
    length = sum(s.end_distance_m - s.start_distance_m for s in sections)
    unpaved = sum(
        s.end_distance_m - s.start_distance_m
        for s in sections
        if s.surface_material.value in UNPAVED
    )
    return dict(
        window=name,
        registry=version,
        tire=tire,
        device=device,
        rate=float(r["route_exceedance_rate"]),
        unpaved_share=unpaved / length,
        materials="|".join(sorted({s.surface_material.value for s in sections})),
        conditions="|".join(sorted({s.as_record()["condition"] for s in sections})),
    )


def vermont(versions):
    from concurrent.futures import ProcessPoolExecutor

    from slopeaware.pipeline import model as mi
    from slopeaware.research.live_routes import CONFIGS, PRESETS, ROUTES, physical, prepare

    tasks = []
    with ProcessPoolExecutor(6) as ex:
        for route in VERMONT if versions else ():
            m, _, _ = prepare(ROUTES[route], ex)
            for (scenario, w), ph in physical(m).items():
                for c, config in enumerate(CONFIGS):
                    seed = 1000 * c + 10 * w + mi.SCENARIOS.index(scenario)
                    for version in versions:
                        key = f"{route}:{w}:{scenario}"
                        tasks.append((key, ph, config, seed, version, PRESETS))
        rows = list(ex.map(vermont_task, tasks, chunksize=8))
    if rows:
        frame = pd.DataFrame(rows)
        frame["route"] = frame.window.str.split(":").str[0]
        frame = merged(OUT / "vermont_runs.csv", frame, list(versions))
    else:
        frame = pd.read_csv(OUT / "vermont_runs.csv")
    summary = {}
    for route, g in frame.groupby("route"):
        unpaved = g[g.unpaved_share > 0]
        summary[route] = dict(
            windows=int(g.window.nunique()),
            unpaved_windows=int(unpaved.window.nunique()),
            unpaved_share_mean=float(unpaved.drop_duplicates("window").unpaved_share.mean()),
            materials=sorted({m for x in unpaved.materials for m in x.split("|")}),
        )
        for version, x in g.groupby("registry"):
            u = unpaved[unpaved.registry == version]
            summary[route][version] = dict(
                runs=int(len(x)),
                resolved=float(np.isfinite(x.rate).mean()),
                mean_rate=float(x.rate.mean()),
                unpaved_runs=int(len(u)),
                unpaved_resolved=int(np.isfinite(u.rate).sum()),
                unpaved_resolved_by_tire={
                    f"{t}/{d}": int(np.isfinite(y.rate).sum())
                    for (t, d), y in u.groupby(["tire", "device"])
                },
            )
    return summary


def evidence_table():
    rows = [
        dict(
            material=p.material.value,
            condition=p.condition,
            tire=p.tire_type,
            direction=p.direction,
            lower=p.band.lower_bound,
            central=p.band.central,
            upper=p.band.upper_bound,
            tier=p.parameter_source,
            source=p.source_reference,
            speed_kmh_max=None if p.speed_range_mps is None else round(p.speed_range_mps[1] * 3.6),
        )
        for p in unpaved_rows()
    ]
    pd.DataFrame(rows).to_csv(OUT / "evidence_rows.csv", index=False)
    return dict(
        rows=len(rows),
        sources={k: s.__dict__ for k, s in SOURCES.items()},
        dry=list(DRY),
        cover=[list(k) for k in COVER],
    )


def main():
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--versions", default=",".join(VERSIONS))
    versions = [v for v in ap.parse_args().versions.split(",") if v]
    OUT.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    result = dict(evidence=evidence_table(), pilot=pilot(versions))
    result["vermont"] = vermont(versions)
    result["seconds"] = time.perf_counter() - start
    (OUT / "summary.json").write_text(json.dumps(result, indent=1, default=str))
    print(json.dumps({k: v["quality"] for k, v in result["pilot"]["policies"].items()}))


if __name__ == "__main__":
    main()
