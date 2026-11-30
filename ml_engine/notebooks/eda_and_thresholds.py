"""
EDA & Threshold Sensitivity Experimentation Script (ml_engine/notebooks/).

Explores CMU keystroke timing separation across subjects and evaluates
how Isolation Forest calibration + EMA alpha affect FAR/FRR tradeoffs.

Usage:
    python ml_engine/notebooks/eda_and_thresholds.py
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

ML_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ML_DIR not in sys.path:
    sys.path.insert(0, ML_DIR)

from features import FEATURE_NAMES, extract_window_features

CMU_PATH = os.path.join(ML_DIR, "data", "DSL-StrongPasswordData.csv")


def main():
    df = pd.read_csv(CMU_PATH)
    hold_cols = [c for c in df.columns if c.startswith("H.")]
    flight_cols = [c for c in df.columns if c.startswith("UD.")]

    rows = []
    for subj in sorted(df["subject"].unique())[:10]:
        sub_df = df[df["subject"] == subj]
        H = sub_df[hold_cols].to_numpy(dtype=np.float32)
        F = sub_df[flight_cols].to_numpy(dtype=np.float32)
        feats = np.vstack([extract_window_features(H[i], F[i]) for i in range(len(sub_df))])
        rows.append(
            {
                "subject": subj,
                "dwell_mean": round(float(feats[:, 0].mean()), 4),
                "dwell_std": round(float(feats[:, 1].mean()), 4),
                "flight_mean": round(float(feats[:, 6].mean()), 4),
                "flight_std": round(float(feats[:, 7].mean()), 4),
                "ratio": round(float(feats[:, 12].mean()), 4),
            }
        )

    summary = pd.DataFrame(rows)
    print("=== Feature Separation Across First 10 Subjects ===")
    print(summary.to_string(index=False))
    print(f"\nCanonical feature count: {len(FEATURE_NAMES)}")


if __name__ == "__main__":
    main()
