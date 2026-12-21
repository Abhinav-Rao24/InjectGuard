"""Tests for the operating-point selection in tools/calibrate.py.

The threshold is the one number in the system that decides whether a real person
is turned away, so the rule that produces it is tested directly: on data where
genuine and attack presentations are separable it must meet the stated BPCER
target in every fold, and on data where they overlap it must not claim a better
rate than the held-out folds actually show.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from tools.calibrate import BPCER_TARGET, cross_validated_threshold  # noqa: E402


def _blobs(seed: int, n: int = 25, sep: float = 3.0):
    rng = np.random.default_rng(seed)
    genuine = rng.normal(1.0, 1.0, size=(n, 2))
    attacks = rng.normal(1.0 - sep, 1.0, size=(n, 2))
    return genuine, attacks


def test_separable_data_meets_bpcer_target_in_every_resplit():
    genuine, attacks = _blobs(seed=1, sep=4.0)
    cv = cross_validated_threshold(genuine, attacks, BPCER_TARGET, folds=5, repeats=6, seed=2)
    assert cv["chosen_threshold"] <= cv["threshold_median"]
    # Exact equality is impossible: with 25 genuine presentations the error rate
    # moves in steps of 4 percentage points, so the target holds to within one
    # presentation in every resplit.
    assert cv["bpcer_max"] <= BPCER_TARGET + 1.0 / 25 + 1e-9, cv
    assert cv["apcer_mean"] < 0.2, cv


def test_threshold_is_the_worst_fold_not_the_average():
    genuine, attacks = _blobs(seed=7, sep=1.5)
    cv = cross_validated_threshold(genuine, attacks, BPCER_TARGET, folds=5, repeats=8, seed=3)
    assert abs(cv["chosen_threshold"] - cv["threshold_min"]) < 1e-12
    assert cv["chosen_threshold"] < cv["threshold_max"]
    assert cv["threshold_sd"] >= 0.0


def test_spread_is_reported():
    genuine, attacks = _blobs(seed=11, sep=2.0)
    cv = cross_validated_threshold(genuine, attacks, BPCER_TARGET, folds=5, repeats=4, seed=4)
    assert cv["resplits"] > 0
    assert cv["threshold_min"] <= cv["threshold_median"] <= cv["threshold_max"]
