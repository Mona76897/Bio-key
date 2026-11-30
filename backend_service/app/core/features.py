"""
Canonical keystroke feature extraction for BioKey V2.

Must match ml_engine/features.py and ml_engine/MODEL_CARD.md exactly.
"""

from __future__ import annotations

from typing import Sequence
import numpy as np

FEATURE_NAMES: tuple[str, ...] = (
    "dwell_mean",
    "dwell_std",
    "dwell_median",
    "dwell_p25",
    "dwell_p75",
    "dwell_iqr",
    "flight_mean",
    "flight_std",
    "flight_median",
    "flight_p25",
    "flight_p75",
    "flight_iqr",
    "dwell_flight_ratio",
    "flight_jitter",
)

NUM_FEATURES = len(FEATURE_NAMES)

DWELL_MIN_S = 0.001
DWELL_MAX_S = 2.0
FLIGHT_MIN_S = -0.5
FLIGHT_MAX_S = 5.0


def extract_window_features(
    dwell_times: Sequence[float],
    flight_times: Sequence[float],
) -> np.ndarray:
    """
    Convert a window of aligned dwell_times and flight_times into a (1, 14) float32 array.

    Raises ValueError if either input is empty after alignment.
    """
    n = min(len(dwell_times), len(flight_times))
    if n == 0:
        raise ValueError("Cannot extract features from an empty keystroke window.")

    dwell = np.clip(
        np.asarray(dwell_times[:n], dtype=np.float32),
        DWELL_MIN_S,
        DWELL_MAX_S,
    )
    flight = np.clip(
        np.asarray(flight_times[:n], dtype=np.float32),
        FLIGHT_MIN_S,
        FLIGHT_MAX_S,
    )

    d_mean = float(np.mean(dwell))
    d_std = float(np.std(dwell))
    d_med = float(np.median(dwell))
    d_p25, d_p75 = np.percentile(dwell, [25, 75])
    d_iqr = float(d_p75 - d_p25)

    f_mean = float(np.mean(flight))
    f_std = float(np.std(flight))
    f_med = float(np.median(flight))
    f_p25, f_p75 = np.percentile(flight, [25, 75])
    f_iqr = float(f_p75 - f_p25)

    ratio = float(d_mean / (abs(f_mean) + 1e-4))
    jitter = float(np.std(np.diff(flight))) if n >= 2 else 0.0

    return np.array(
        [[
            d_mean,
            d_std,
            d_med,
            float(d_p25),
            float(d_p75),
            d_iqr,
            f_mean,
            f_std,
            f_med,
            float(f_p25),
            float(f_p75),
            f_iqr,
            ratio,
            jitter,
        ]],
        dtype=np.float32,
    )
