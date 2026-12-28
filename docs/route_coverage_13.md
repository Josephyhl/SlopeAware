# Route coverage and last-mile analysis (Phase 13)

## Baseline and causes (13A)

Measured on `990ae7c` by replaying recorded provider answers, with one vehicle (SUV, AWD,
all-season tires, automatic, 30 km/h) and no maintenance. "Boston → driveway" is the reported
337 km route. It was still in the local history and replays exactly: same terrain, road intervals
and surface states. No data service failed on it.

| Route | km | Model estimate | Outside the domain | Insufficient data | Not analysed (mode) |
| --- | --- | --- | --- | --- | --- |
| Boston → driveway | 337.1 | 51.6 % | 48.4 % | 0 | 0 |
| Same driveway, short approach | 19.1 | 80.0 % | 20.0 % | 0 | 0 |
| Resort approach | 12.3 | 85.7 % | 14.3 % | 0 | 0 |
| Lincoln Gap (partly compacted gravel) | 14.9 | 37.5 % | 62.5 % | 0 | 0 |
| flat_5 (Boston) | 5.3 | 0 | 100 % | 0 | 0 |
| flat_20 (Boston) | 19.0 | 30.0 % | 70.0 % | 0 | 0 |
| mountain_12 | 12.0 | 100 % | 0 | 0 | 0 |
| mountain_32 | 32.3 | 94.1 % | 5.9 % | 0 | 0 |
| hills_42 | 42.3 | 95.4 % | 4.6 % | 0 | 0 |
| hills_49 | 49.2 | 84.6 % | 15.4 % | 0 | 0 |
| long_107 | 107.0 | 82.1 % | 17.9 % | 0 | 0 |
| Mount Snow, mountain mode | 224.0 | 23.2 % | 2.4 % | 0.7 % | 73.7 % |

Every estimate has limited confidence. Almost all distance outside the domain is stopped by one
of these inputs (Boston → driveway, km with the cause, and km where it is the only one):

| Cause | km | Alone |
| --- | --- | --- |
| Water film above 9.37 mm | 115.4 | 48.9 |
| Tightest curve gentler than 495 m (straight motorway) | 104.7 | 44.0 |
| Curve tighter than 15.06 m | 7.7 | 0 |
| Climb above 19.99 % | 3.8 | 0 |
| Descent above 19.99 % | 1.9 | 0 |

### Why the reported values appear

| Value | Place | Finding |
| --- | --- | --- |
| Water 13.4 mm (25.7 mm at most) | km 0–102 and 317–320 | Real forecast rain: 73 mm in 48 h near the start, up to 27 mm in one hour. Units are right; integrating the hourly rain by hand gives the same film. The film is that deep because the surface model of the training data drains with a rate of 0.5 per hour. A **model limitation**, not a data error |
| Water 11.7 mm | same rain, next analysis hour | Same |
| Climb 47.7 % | km 5.7 | **Processing artifact.** The bridge removed from the bare-earth DEM ends 10 m after the end of the mapped bridge, which leaves a 5.8 m step over 20 m |
| Descent 23.9 % and 17 % | km 13.0, 23.8, 214.2 | Steps of 1.5 to 3.5 m on a motorway, near ramps and walls. The road surface there is not what the DEM shows |
| Curvature 0.0861 1/m | km 3.9–5.8 | A real junction turn, 11.6 m radius on the smoothed map line; training stopped at 15 m |

### The final approach is a different case

The last 3.1 km of Boston → driveway are gravel, confirmed by OpenStreetMap and by VTrans, so the
black dashes there have nothing to do with unknown gravel. The two last windows are stopped by
short stretches: a 13.7 m bend at the turn onto the gravel road, and the last 147 m, a driveway
with a 7.5 m bend, a climb of up to 25 % (11 m of height, the same in two analyses) and no surface
tag. Because a window is judged as a whole, 200 m of difficult road removed the estimate for
3.8 km.

### Defects found

1. One short stretch (a junction turn, a 5 m gap in the road match, a driveway) blocks up to
   1.95 km, in the model and in the simulator. The simulator could evaluate 94 % of the blocked
   distance on Boston → driveway but none of the last two windows, because it stops at 5 m of
   unknown material.
2. A section whose terrain is known but whose roads or weather failed is missing from the
   coverage figures, which then add up to less than the route.
3. A gap in the elevation longer than 25 m fails the terrain of the whole section (up to 42 km).
4. Reasons are cut to four per section in the backend, and again in the hover card, the physics
   panel and the comparison. 15 of the 33 sections of Boston → driveway were at the limit.
5. One blocked window removes the route value, and with it the headline and the whole vehicle
   comparison, although values for the other windows are in the answer.
6. The simulator is never asked about sections that the model cannot judge.
7. VTrans names the material of a road (gravel, soil), but only "unpaved" was kept from it.
8. Clicking the map shows demonstration values for a 250 m segment, never the reason for a gap.
