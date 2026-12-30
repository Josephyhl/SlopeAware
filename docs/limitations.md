# Limitations

SlopeAware approximates a synthetic simulator. It has not been validated against real driving
outcomes and is not safety advice. How the inputs compare with road sensors is in
[external_validation_10c4c.md](external_validation_10c4c.md).

## Weather inputs

In the offline demo the weather is a saved snapshot, not live data; live analyses retrieve it per
request but are still model output, not road observations. Model history is not an observation, ERA5
is a coarse 0.1° cell at about 470 m, Open-Meteo has no freezing rain, NWS precipitation comes in 6
h blocks split evenly across hours, and the nearest station does not report snowfall.

## Road and terrain

Forecasts alone cannot establish whether a road is icy, plowed, or passable, and a maintenance
policy does not say when a road was last treated. Terrain data can also misrepresent the driving
surface on bridges and in tunnels.

## Surface reconstruction

The surface reconstruction is uncalibrated: it has been compared with public road sensors (Phase
10C.4C) but not tuned to them, so its ranges are scenario ranges, not confidence intervals, and on
maintained roads it overstates snow and ice. The simulator's default, [usual
maintenance](treated_roads_13_9.md), roughly halves these false alarms on Vermont state highways, misses more of the real
ice, and is untested on other roads. The version behind the frozen model drains water at 0.5
per hour, so heavy rain leaves films of 10–25 mm, deeper than the 9.37 mm in the training data; a
later drainage law gives thinner films ([10C.5B](surface_water_10c5b.md)) but is not used by v1.0. That version has no longwave radiation, conduction,
traffic or salt chemistry, so sunshine can melt snow below freezing and the 0.5 mm of water retained
after rain refreezes into ice overnight. One ERA5 cell covers the whole route for past events, and
the grid cells do not match the road elevation.

## Frozen model

The frozen model inherits all of this and adds its own error. Its window error on real routes is
about three times its synthetic test error. On ice it follows the friction of its training data, which
is higher than vehicle tests show: 21 points below the app's simulator on bare ice at the same speed, and
lower on wet ice than on cold ice ([details](ice_discrepancy_13_3.md)). It therefore gives no value on ice
without snow on it or above −1 °C, nor on gravel or dirt without snow, which no training road had. Other
[untrained combinations](model_applicability.md#other-combinations-absent-from-training) are not
stopped. It assumes one steady speed, and it is withheld on junctions, wide arterials, very steep or
untrained surfaces. The app
therefore shows the experimental simulator by default, which has its own gaps: no friction data for sand, paving
stones, unknown material, or wet unpaved roads other than gravel on all-season tires
([coverage](route_coverage_13.md)). Results under an assumed material describe that assumption, not
the road.

## Use

Any estimates should be used for trip planning alongside current road reports and local advisories.
