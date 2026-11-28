"""
Baseline Isolation Forest model — one per user, trained only on that user's
genuine typing samples, per the anomaly-detection framing used throughout
BioKey's design (per-user "does this look like them" rather than a single
multi-class classifier trying to recognize all 51 users at once).

This deliberately mirrors backend_service's evaluate_rhythm(dwell, flight)
interface, so swapping the stub scorer for this later is a straightforward
export step, not a redesign.

Usage:
    python train_baseline.py
"""

import os
import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split

DATA_PATH = os.path.join(os.path.dirname(__file__), "DSL-StrongPasswordData.csv")
MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "models")


def load_features(df: pd.DataFrame) -> pd.DataFrame:
    """H.* (dwell) + DD.*/UD.* (flight) columns are the feature set — same
    conceptual features as BioKey's live dwell_times/flight_times."""
    feature_cols = [c for c in df.columns if c.startswith(("H.", "DD.", "UD."))]
    return df[feature_cols]


def train_and_evaluate_one_user(df: pd.DataFrame, user_id: str) -> dict:
    genuine = df[df["subject"] == user_id]
    impostors = df[df["subject"] != user_id].sample(n=len(genuine), random_state=42)

    X_genuine = load_features(genuine)
    X_train, X_test_genuine = train_test_split(X_genuine, test_size=0.3, random_state=42)
    X_test_impostor = load_features(impostors)

    # contamination='auto' since training data is (assumed) all-genuine —
    # we're not telling the model to expect outliers in its own training set
    model = IsolationForest(n_estimators=100, contamination=0.05, random_state=42)
    model.fit(X_train)

    # IsolationForest: +1 = inlier (genuine-looking), -1 = outlier (impostor-looking)
    genuine_preds = model.predict(X_test_genuine)
    impostor_preds = model.predict(X_test_impostor)

    frr = float(np.mean(genuine_preds == -1))   # genuine user wrongly flagged
    far = float(np.mean(impostor_preds == 1))    # impostor wrongly accepted

    return {"user": user_id, "FRR": round(frr, 4), "FAR": round(far, 4), "model": model}


def main():
    df = pd.read_csv(DATA_PATH)
    users = sorted(df["subject"].unique())

    print(f"Training one Isolation Forest per user across {len(users)} users...\n")
    results = [train_and_evaluate_one_user(df, u) for u in users]

    results_df = pd.DataFrame([{"user": r["user"], "FRR": r["FRR"], "FAR": r["FAR"]} for r in results])
    print(results_df.to_string(index=False))
    print(f"\nMean FRR: {results_df['FRR'].mean():.4f}  |  Mean FAR: {results_df['FAR'].mean():.4f}")

    print(
        "\nNOTE: these numbers are a fixed-text (password re-typing) baseline on "
        "CMU data only — per ml_engine/README.md, this is a sanity check, not "
        "BioKey's representative free-text performance. Do not report these as "
        "final results."
    )

    # Save one representative model (first user) as a concrete artifact,
    # so the export-to-ONNX step has something real to work from.
    os.makedirs(MODELS_DIR, exist_ok=True)
    import joblib
    example_path = os.path.join(MODELS_DIR, f"isolation_forest_{users[0]}.joblib")
    joblib.dump(results[0]["model"], example_path)
    print(f"\nSaved example model: {example_path}")
    print("Next step: export_to_onnx.py (TODO — see ml_engine/README.md handoff contract)")


if __name__ == "__main__":
    main()
