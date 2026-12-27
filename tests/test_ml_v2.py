import numpy as np
import pandas as pd
import pytest

from slopeaware.ml import v2 as ex


def test_metrics_and_high_target_underestimation():
    y = np.array([0.0, 0.2, 0.6, 1.0])
    p = np.array([0.1, 0.2, 0.3, 1.0])
    m = ex.metrics(y, p)
    assert m["mae"] == pytest.approx(0.1)
    assert m["high_underestimation"] == pytest.approx(0.15)
    assert m["large_errors"] == 1 and m["n"] == 4


def test_grouped_bootstrap_brackets_estimate_and_difference():
    rng = np.random.default_rng(0)
    y = rng.random(200)
    groups = np.repeat(np.arange(20), 10)
    preds = {"a": y + 0.1, "b": y + rng.normal(0, 0.02, 200)}
    t = ex.bootstrap(y, preds, groups, [("a", "b")], repeats=300).set_index("model")
    assert t.loc["a", "estimate"] == pytest.approx(0.1)
    assert t.loc["a - b", "lo"] > 0
    assert (t.groups == 20).all()


def test_coverage_allows_imputed_missing_values():
    train = pd.DataFrame({"g": [0.0, 10.0], "vehicle_type": ["sedan", "suv"]})
    dom = ex.domain(train, ["g", "vehicle_type"])
    x = pd.DataFrame({"g": [5.0, 11.0, np.nan]})
    assert ex.covered(x, dom).tolist() == [True, False, True]


def test_ordering_counts_only_distinct_pairs():
    f = pd.DataFrame({"k": [0, 0, 0], "sim": [0.1, 0.5, 0.52], "m": [0.2, 0.4, 0.3]})
    agree, pairs = ex.ordering(f, "m", ["k"])
    assert pairs == 2 and agree == 1.0
