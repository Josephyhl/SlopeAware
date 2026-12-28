"""Road ownership from OSM tags, shared by dataset generation and live inference (Phase 10C.6D).

The dataset (real windows) has always marked a way private when access is private, no or
customers, when service=driveway, or when highway=track. Live inference took ownership from the
VTrans responsibility only, so an OSM driveway without a VTrans centreline was "unknown" live but
"private" in training. OWNERSHIP_POLICY selects the live rule: "vtrans" (the frozen model's
deployed behaviour, unchanged) or "osm" (the training rule, for a model trained after 10C.6D).
"""

PRIVATE_ACCESS = ("private", "no", "customers")
OWNERSHIP_POLICIES = ("vtrans", "osm")
OWNERSHIP_POLICY = "vtrans"


def is_driveway(tags, highway=None):
    return (highway or tags.get("highway")) == "service" and tags.get("service") == "driveway"


def osm_private(tags, highway=None):
    """The training rule; `highway` overrides tags["highway"] (graph edges carry it apart)."""
    highway = highway or tags.get("highway")
    return bool(
        tags.get("access") in PRIVATE_ACCESS
        or tags.get("service") == "driveway"
        or highway == "track"
    )


def vtrans_private(responsibility):
    return {"private": True, "state": False, "municipal": False}.get(responsibility)


def ownership(row, policy=None):
    """Live is_private for one matched route row: True, False or None (unknown)."""
    policy = policy or OWNERSHIP_POLICY
    if policy not in OWNERSHIP_POLICIES:
        raise ValueError(f"Unknown ownership policy {policy!r}")
    if policy == "vtrans":
        return vtrans_private(row["winter"]["responsibility"])
    if not row.get("osm_tags"):
        return None
    return osm_private(row["osm_tags"], row.get("highway"))
