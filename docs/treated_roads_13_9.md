# Plowed and salted roads (Phase 13.9)

The app assumed that nobody plows or salts. On Vermont highways it then saw snow or ice in half of
the hours in which a road sensor saw none. By default the simulator now treats each road as it
usually is, with the pavement and salt model that Phases 10C.5A–C calibrated or tested but never used.

## What is assumed

| Road | Treatment |
|---|---|
| Public and paved, or of unknown surface | Plowed every 2 h from 1 h after snow or freezing rain starts, and once when it ends. 200 lb of salt per lane-mile with each pass above −9.4 °C |
| Public and unpaved | Plowed on the same schedule, no salt |
| Private roads, driveways, tracks, and roads tagged as not maintained in winter | None: the surface of the "No maintenance" scenario |

Schedule and dose are those of [Phase 10C.5C](winter_maintenance_10c5c.md), which found that they
hardly matter. Salt on paved roads, sand on gravel and no service on private roads is what town
policies in Vermont say ([Waitsfield](https://www.waitsfieldvt.gov/fileadmin/files/Policies/Winter_Maintenance_Policy_-_11.26.07.pdf),
[Calais](https://www.calaisvermont.gov/uploads/dm/76326/CalaisWinterOperationsPlan20171.pdf)). None of
it is a record of what was done on a road. The scenario is called "Usual maintenance"; the
others are still there, and a stretch with an assumed maintenance keeps it.

## Against the road sensors

Six stations on Vermont state highways, winters 2024–26 (development) and 2019–24 (calibration of the
pavement temperature; the treatment was never fitted). Every hour is computed from its own 72 h of
weather, as in the app.

| | Development: before | now | Calibration: before | now |
|---|---|---|---|---|
| Snow or ice where the sensor has none | 56 % | **31 %** | 50 % | **26 %** |
| Snow or ice found where the sensor has it | 91 % | 77 % | 90 % | 80 % |
| Balanced accuracy, frozen or not | 0.67 | 0.73 | 0.70 | 0.77 |
| Balanced accuracy, wet or dry | 0.55 | 0.74 | 0.55 | 0.74 |
| Pavement temperature, mean error | 3.0 °C | 2.1 °C | 2.9 °C | 2.0 °C |

The fall in false alarms is 25 points in both (95 % intervals 21–29 and 21–28). Plowing and salting in the
old surface model does not help: 50 % of the hours stay false alarms, because its road never
dries and the film freezes again.

**What it means for a vehicle.** Two recorded state highways (12 and 42 km), driven at 50 km/h by an
all-wheel-drive SUV at 90 random hours per reported surface. The share of cases over any limit:

| The sensor reports | Tires | Before | Now | On the reported surface |
|---|---|---|---|---|
| Dry | All-season | 52 % | **14 %** | 0 % |
| Dry | Winter | 45 % | **13 %** | 0 % |
| Wet | All-season | 67 % | 54 % | 0 % |
| Wet | Winter | 51 % | 46 % | 0 % |
| Snow or ice | All-season | 84 % | 78 % | not known |
| Snow or ice | Winter | 61 % | 61 % | not known |

## On recorded routes

With a snowfall of 36 h at −8 °C the expected length over a limit falls, for all-season tires, from 91 to
15 km of 337, from 28 to 7 km of 107, and from 4.7 to 2.2 km of 19. The share of cases over any limit
stays near 100 %, since one bad place on a route is enough. On one route of 15 km the length rises from
1.2 to 3.1 km: at −8 °C salt melts little and leaves ice under brine, which the simulator takes for wet
ice, the lowest grip of all. In dry weather nothing changes.

## Plow trucks that were seen (Phase 13.11)

[Plow Finder](https://plowtrucks.vtrans.vermont.gov/), the state's public map, keeps the last 90 minutes
of its plow trucks. For a trip in Vermont within two hours of now, an analysis reads the file behind the
map once. Where a truck drove along the route, in its direction, in the two hours before the trip, that
pass takes the place of the one assumed at that time, with its salt. The app shows the length and the
times, rounded down to ten minutes.

- **What the map gives.** Position, heading and time, about once a minute. On one quiet evening (9 trucks,
  215 positions on the move) 98 % were within 10 m of a road centerline and 93 % on state highways. Nothing
  says whether the blade was down or salt was spread, so the salt stays an assumption.
- **What it changes.** At most the snow of one hour, since a pass is assumed every two hours anyway. It
  mainly shows that somebody came.
- **No truck proves nothing.** Some trucks have no transmitter, and town and private plows are not on the
  map. Those stretches keep the assumption.
- **Not an official interface.** It may change or stop, and the analysis then goes on without it. No terms
  of use were found that allow or forbid this (2026-12-30); ask VTrans before offering it to others.

The frozen model does not see these passes.

## Limits

- **State highways only.** No sensor stands on a town, gravel or private road.
- **Misses more ice.** A fifth to a quarter of the observed frozen hours now pass as bare. "No
  maintenance" is the cautious choice.
- **Still too icy on wet roads.** Most remaining false alarms are thin ice in brine. Laboratory work
  suggests that such ice is too weak to last under traffic. A rule for it (bare from 40 % brine on) lowered
  the false alarms by 5 points but found 7 to 10 points less of the real ice, and the balanced accuracy
  fell. It is not used.
- **Nobody removes ice.** Plows leave ice, and traffic does not wear it off.
- **The frozen model** does not know this scenario; it keeps its own.

## Code

- [treated.py](../src/slopeaware/surface/treated.py): the rule for each road and the surface model, one
  run for all weather units of a section (0.2 to 0.4 s).
- [plow_trucks.py](../src/slopeaware/roads/plow_trucks.py): from truck positions to stretches of the route.
- `python scripts/surface/treated_roads_13_9.py sensors` and `roads` give the tables above.
