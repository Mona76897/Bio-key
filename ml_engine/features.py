"""
Canonical keystroke feature extraction for BioKey V2.

SINGLE SOURCE OF TRUTH for feature order and preprocessing between
ml_engine/ (training & ONNX export) and backend_service/ (live inference).

Feature contract (14 float32 features, dwell first, flight second):
  0: dwell_mean          mean hold duration (seconds)
  1: dwell_std           std dev of hold duration
  2: dwell_median        median hold duration
  3: dwell_p25           25th percentile hold duration
  4: dwell_p75           75th percentile hold duration
  5: dwell_iqr           interquartile range (p75 - p25) of hold duration
  6: flight_mean         mean inter-key flight time (seconds)
  7: flight_std          std dev of flight time
  8: flight_median       median flight time
  9: flight_p25          25th percentile flight time
 10: flight_p75          75th percentile flight time
 11: flight_iqr          interquartile range (p75 - p25) of flight time
 12: dwell_flight_ratio  dwell_mean / (abs(flight_mean) + 1e-4)
 13: flight_jitter       std dev of successive flight-time deltas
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

# Defensive bounds (seconds) to prevent extreme OS pause / sleep outliers
# from blowing up window statistics.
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

    vec = np.array(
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
    return vec
