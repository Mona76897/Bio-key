"""
Basic EDA on the CMU keystroke dataset — confirms the data looks sane
before training anything, and gets a feel for per-user variation.

Usage:
    python explore_dataset.py
"""

import os
import pandas as pd

DATA_PATH = os.path.join(os.path.dirname(__file__), "DSL-StrongPasswordData.csv")


def main():
    df = pd.read_csv(DATA_PATH)

    print("=== Shape ===")
    print(df.shape, "\n")

    print("=== Columns ===")
    print(list(df.columns), "\n")

    print("=== Users ===")
    print(f"{df['subject'].nunique()} unique users, "
          f"{df.groupby('subject').size().min()}-{df.groupby('subject').size().max()} samples each\n")

    # H.* columns = Hold time (dwell) per key; DD.*/UD.* = Down-Down / Up-Down (flight) timings
    hold_cols = [c for c in df.columns if c.startswith("H.")]
    flight_cols = [c for c in df.columns if c.startswith("DD.") or c.startswith("UD.")]

    print("=== Hold (Dwell) time stats across all users, seconds ===")
    print(df[hold_cols].stack().describe(), "\n")

    print("=== Flight time stats across all users, seconds ===")
    print(df[flight_cols].stack().describe(), "\n")

    print("=== Per-user variation in mean hold time (evidence users ARE distinguishable) ===")
    per_user_mean_hold = df.groupby("subject")[hold_cols].mean().mean(axis=1)
    print(per_user_mean_hold.describe())
    print("\nFastest typist (lowest mean hold):", per_user_mean_hold.idxmin(),
          f"({per_user_mean_hold.min():.4f}s)")
    print("Slowest typist (highest mean hold):", per_user_mean_hold.idxmax(),
          f"({per_user_mean_hold.max():.4f}s)")


if __name__ == "__main__":
    main()
