"""phys-exp2 on one stretch of road without random trials (Phase 13.6).

In a trial of the simulator one draw sets the grip of every tire and surface within its range. So
the share of trials over a limit is the share of that range below the grip the vehicle needs, and
it can be solved for at every place on the road. What else decides a trial is spread evenly: the
snow's drag and depth and the contact of mixed surfaces over SCENARIOS, and red traffic lights over
LIGHTS patterns. All other assumptions have their central value. docs/direct_calculation_13_6.md
compares the results with those of random trials.
"""

from dataclasses import replace
from functools import cache
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import qmc

from ..dataset.generation import unsupported_reasons
from ..friction.mixed_surface import contact_indices
from ..friction.model import friction_profile
from ..friction.parameters import DIRECTIONS
from ..friction.tires import TireConfiguration
from ..risk.constraints import CATEGORIES, PHYSICAL, ROAD
from ..risk.monte_carlo import Physics
from ..vehicle.forces import kmh_to_mps
from ..vehicle.speed_profile import DRIVERS
from . import integrated
from .friction_need import along
from .material_map import mapped_share
from .vehicle_dynamics import _Vehicle

ROOT = Path(__file__).resolve().parents[3]
BASE = "configs/dataset_v2_dynamic_50k.json"
PHYSICS = "phys-exp2"
KEYS = (*CATEGORIES, "route")
SCENARIOS = 64
DRAWS = qmc.Sobol(6, seed=0).random(SCENARIOS)  # five about snow (see `along`), one of the contact
LIGHTS = 16  # patterns of red lights, each with every scenario
HALVES = (1, 2, 4, 8, 7, 11, 13, 14)  # splits of the patterns in halves, any three independent
MINIMUM_KNOWN = 0.9  # share of the scenarios and grip that must be decided for a result


@cache
def config():
    return integrated.compose({"base": BASE, "physics": PHYSICS}, ROOT)


def red_lights(lights, seed):
    """Patterns of red lights, each light red in half of them: every combination of up to four
    lights. Their order depends on `seed`, so that the windows of a route do not change together."""
    if not lights:
        return [()]
    order = np.random.default_rng(seed).permutation(LIGHTS).tolist()
    masks = [HALVES[i % len(HALVES)] for i in range(len(lights))]
    return [tuple(x for x, m in zip(lights, masks) if (k & m).bit_count() % 2) for k in order]


def rate(hit, doubt):
    """The share of what can be decided that is over a limit; None if that is too little. In a
    scenario with `doubt` only the grip that is certainly too low is decided."""
    known = np.where(doubt, hit, 1.0)
    return round(float(hit.sum() / known.sum()), 4) if known.mean() >= MINIMUM_KNOWN else None


def grip(sections, contacts, draws):
    """Lower end and width of the friction range by direction, scenario and interval."""
    ends = []
    for section, group in zip(sections, contacts, strict=True):
        found = [c.estimate for c in group] or [section.estimate]
        bands = [[getattr(e, d) for d in DIRECTIONS] for e in found]
        bands = np.array([[(b.lower_bound, b.upper_bound) for b in row] for row in bands], float)
        ends.append(bands[contact_indices(group, draws) if group else np.zeros(len(draws), int)])
    low, high = np.array(ends).T
    return low, high - low


def shares(n, low, wide):
    """For each limit the share of the grip range that is too low, by scenario and place, and where
    the rest is in doubt. `n` are the needs of `along`."""
    at, stop, unmeasured = n["at"], n["at_stop"], ~n["measured"]
    missing, start = np.isnan(low[0]), (n["start"] - low[0][:, stop]) / wide[0][:, stop]
    low, wide = low[:, :, at], wide[:, :, at]

    def below(need, direction):
        return np.clip((need - low[direction]) / wide[direction], 0, 1)

    under, over = np.zeros_like(low[0]), np.ones_like(low[0])
    for _ in range(10):  # combined grip has no closed form: halve the range that holds the answer
        middle = (under + over) / 2
        drive, brake, side = low + wide * middle
        exceeded = (n["drive"] / drive + n["slow"] / brake) ** 2 + (n["side"] / side) ** 2 > 1
        under, over = np.where(exceeded, middle, under), np.where(exceeded, over, middle)
    found = {
        "traction": (below(n["drive"], 0), unmeasured[:, at]),
        "cornering": (below(n["side"], 2), False),
        "combined": (under / (1 - 0.5**10), unmeasured[:, at]),  # exactly 1 if all is too low
        "hill_start": (np.clip(start, 0, 1), unmeasured[:, stop]),
    }
    # Where the drag is only known to be at least so much, more of it might also brake enough.
    for k, need in (("braking", n["brake"]), ("no_finite_stop", n["hold"])):
        hit = below(need, 1)
        found[k] = np.where(unmeasured[:, at], 0, hit), unmeasured[:, at] & (hit > 0)
    found = {
        k: (np.nan_to_num(hit), doubt | missing[:, stop if k == "hill_start" else at])
        for k, (hit, doubt) in found.items()
    }
    touching = n["clearance_mm"] < 0
    return found | {"clearance": (touching.astype(float), np.zeros_like(touching))}


def window(payload):
    """What `route_simulation` needs to know of one window and vehicle: by limit the share of the
    grip range that is too low and whether the rest is in doubt, for every pattern of lights and
    scenario, and the results by place."""
    vehicle, geometry, profile, surface, states, end, density, lights, seed = payload
    began, cfg, speed = perf_counter(), config(), kmh_to_mps(vehicle["speed_kmh"])
    names = integrated.PHYSICS[PHYSICS]
    physics = integrated.extend(Physics(), names, _Vehicle(vehicle), density)
    given = dict(registry=physics.registry(cfg["friction_registry"]), speed_mps=speed)
    tire = TireConfiguration(vehicle["tire_type"], vehicle["traction_device"])
    sections = friction_profile("live", surface, states, tire, end, mode="synthetic", **given)
    contacts = [physics.contacts(s, speed, "equal", None, given["registry"]) for s in sections]
    states = [s.state for s in sections]
    clearance_mm = cfg["presets"][vehicle["vehicle_type"]][1]
    assumed = (DRIVERS[cfg["speed_profile"]], density, clearance_mm)

    patterns = red_lights(lights, seed)
    varied = any(contacts) or any(s.fresh_snow_swe_mm or s.packed_snow_swe_mm for s in states)
    draws = DRAWS if varied else np.full((1, 6), 0.5)
    snow, friction = 2 * draws[:, :5].T - 1, grip(sections, contacts, draws[:, 5])

    @cache
    def driven(red):
        """The shares over every limit in total and by place, with these lights red. The lengths,
        summed over the scenarios: over any limit within the share of grip that decides every
        place, that share, and what is certainly over a limit."""
        stops = tuple(sorted({*(surface.stop_locations_m or ()), *red}))
        road = (geometry, profile, replace(surface, stop_locations_m=stops), states)
        n = along(vehicle, *road, *assumed, snow, lights)
        found = shares(n, *friction)
        over = {k: (hit.max(1, initial=0), doubt.any(1)) for k, (hit, doubt) in found.items()}
        over["route"] = [np.max([over[k][i] for k in PHYSICAL], axis=0) for i in (0, 1)]
        by_place = [found[k][0] for k in ROAD]
        anywhere = np.max(by_place, axis=0)
        decided = np.where(found["combined"][1], anywhere, 1).min(1)
        step = np.diff(n["distance"])
        length = np.minimum(anywhere, decided[:, None]) @ step, decided, anywhere @ step
        by_place = np.mean([anywhere, *by_place], axis=1)
        by_stop = dict(zip(stops, found["hill_start"][0].mean(0)))
        return over, n["distance"], by_place, by_stop, np.sum(length, axis=1)

    limits, places, starts, lengths = {k: [] for k in KEYS}, 0, {}, 0
    for red in patterns:
        over, distance, by_place, by_stop, length = driven(red)
        lengths += length
        for k, x in over.items():
            limits[k].append(x)
        places += by_place / len(patterns)
        for x, share in by_stop.items():
            starts[x] = starts.get(x, 0) + share / len(patterns)
    limits = {k: np.stack(v, axis=1) for k, v in limits.items()}
    if not starts:
        limits["hill_start"] = None

    length, decided, certain = lengths / len(patterns) / len(draws)
    policy = {
        "mixed_surface_policy": "synthetic_mixture",
        "unsupported_candidate_count": sum(not c.supported for group in contacts for c in group),
    }
    return dict(
        limits=limits,
        rates={k: None if v is None else rate(*v) for k, v in limits.items()},
        unsupported=" | ".join(unsupported_reasons(sections, policy)),
        mapped=mapped_share(sections)[0],
        lights=len(lights),
        segments=np.c_[distance[:-1], distance[1:], places.T].round(4).tolist(),
        stops=[[float(x), round(float(v), 4)] for x, v in sorted(starts.items())],
        exceeded_m=round(float(length / decided), 4) if decided >= MINIMUM_KNOWN else None,
        certain_m=round(float(certain), 4),
        length_m=round(float(profile.distance_m[-1]), 1),
        elapsed_s=round(perf_counter() - began, 4),
    )
