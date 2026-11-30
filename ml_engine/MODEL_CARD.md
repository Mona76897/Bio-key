# BioKey V2 — Model Card & Handoff Contract (`ml_engine` -> `backend_service`)

This document locks the exact inference contract between `ml_engine/` and
`backend_service/app/core/onnx_scorer.py` so V1-style silent shape mismatches
cannot happen.

## 1. Model Family & Versioning

- **Architecture**: Per-user `sklearn.pipeline.Pipeline` (`StandardScaler` + `IsolationForest`) exported to ONNX (`ai.onnx.ml` opset 3, core opset 15).
- **Tracking**: Every training run is logged to MLflow (`mlruns/` or `MLFLOW_TRACKING_URI`).
- **Artifacts (`ml_engine/models/` or `BIOKEY_MODEL_DIR`)**:
  - `biokey_default.onnx` — default/fallback enrolled profile (e.g., `s002` baseline).
  - `<username>.onnx` — optional user-specific model loaded automatically when `payload.username` matches.
  - `model_manifest.json` — summary of trained users, validation FAR/FRR, and parity checks.

## 2. Exact Input Contract

- **Input tensor name**: `float_input`
- **Input shape**: `[batch_size, 14]` (`[None, 14]`)
- **Input dtype**: `float32`
- **Normalization**: Applied **inside** the ONNX graph (`StandardScaler`). Do **not** pre-normalize in `backend_service`.
- **Window source**: Aligned `(dwell_times, flight_times)` window of `15 <= N <= 30` keystrokes (below 15 samples, `backend_service` must return `WARMUP` and must **not** call ONNX inference).
- **Feature extraction & exact order (`extract_window_features` — dwell first, flight second)**:

| Index | Feature Name | Definition (units: seconds) |
|---|---|---|
| 0 | `dwell_mean` | `mean(dwell_times)` (clipped to `[0.001, 2.0]`) |
| 1 | `dwell_std` | `std(dwell_times)` |
| 2 | `dwell_median` | `median(dwell_times)` |
| 3 | `dwell_p25` | 25th percentile of `dwell_times` |
| 4 | `dwell_p75` | 75th percentile of `dwell_times` |
| 5 | `dwell_iqr` | `dwell_p75 - dwell_p25` |
| 6 | `flight_mean` | `mean(flight_times)` (clipped to `[-0.5, 5.0]`) |
| 7 | `flight_std` | `std(flight_times)` |
| 8 | `flight_median` | `median(flight_times)` |
| 9 | `flight_p25` | 25th percentile of `flight_times` |
| 10 | `flight_p75` | 75th percentile of `flight_times` |
| 11 | `flight_iqr` | `flight_p75 - flight_p25` |
| 12 | `dwell_flight_ratio` | `dwell_mean / (abs(flight_mean) + 1e-4)` |
| 13 | `flight_jitter` | `std(diff(flight_times))` (0.0 if `N < 2`) |

## 3. Output Contract & Score Calibration

- **ONNX outputs**:
  - `outputs[0]` (`label`): `int64` (`+1` inlier / `-1` outlier)
  - `outputs[1]` (`scores`): `float32` shape `[batch_size, 1]` — raw anomaly score matching `IsolationForest.decision_function(X)` (verified at export time with `atol <= 1e-4`).
- **Trust Score Mapping (`0.0` to `1.0`)**:
  - `raw_score = float(outputs[1][0][0])`
  - Calibration metadata is embedded in ONNX `custom_metadata_map`:
    - `biokey_calib_scale` (float, e.g. `14.0`)
    - `biokey_calib_offset` (float, calibrated so genuine median maps ~0.90)
  - `trust_0_1 = 1.0 / (1.0 + exp(-scale * (raw_score - offset)))`
  - `backend_service` passes `trust_0_1` into `score_session()` -> EMA (`alpha = 0.3`) -> `0-100%` `TrustResponse.score`.
