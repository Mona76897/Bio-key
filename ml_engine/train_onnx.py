"""
Train per-user and default BioKey V2 Isolation Forest models, track runs in MLflow,
export to ONNX, and verify sklearn <-> ONNX Runtime prediction parity.

Supports both:
  1. CMU Keystroke Dynamics Benchmark (`data/DSL-StrongPasswordData.csv`)
  2. Free-text sessions (`data/freetext_sessions.jsonl` + `data/sessions/*.json`)

Usage:
    python train_onnx.py
    python train_onnx.py --subjects s002 s003 s004 --default-subject s002
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from typing import Dict, List, Tuple

os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow
import numpy as np
import onnx
import onnxruntime as ort
import pandas as pd
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

HERE = os.path.dirname(__file__)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from features import NUM_FEATURES, extract_window_features

DATA_DIR = os.path.join(HERE, "data")
CMU_PATH = os.path.join(DATA_DIR, "DSL-StrongPasswordData.csv")
FREETEXT_PATH = os.path.join(DATA_DIR, "freetext_sessions.jsonl")
CUSTOM_SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
MODELS_DIR = os.path.join(HERE, "models")

WINDOW_SIZE = 30
WINDOW_STEP = 5


def windows_from_series(
    dwell_times: List[float],
    flight_times: List[float],
    window_size: int = WINDOW_SIZE,
    step: int = WINDOW_STEP,
) -> np.ndarray:
    """Slice a continuous session into overlapping (N, 14) feature matrices."""
    n = min(len(dwell_times), len(flight_times))
    if n < 15:
        return np.empty((0, NUM_FEATURES), dtype=np.float32)

    rows = []
    if n <= window_size:
        rows.append(extract_window_features(dwell_times[:n], flight_times[:n])[0])
    else:
        for start in range(0, n - 15 + 1, step):
            end = min(start + window_size, n)
            if end - start < 15:
                break
            rows.append(extract_window_features(dwell_times[start:end], flight_times[start:end])[0])
    return np.asarray(rows, dtype=np.float32)


def load_cmu_window_features(cmu_path: str) -> Dict[str, np.ndarray]:
    """
    Convert CMU password rows into canonical 14-dim feature vectors per subject.
    Each row has 11 H.* (hold/dwell) and 10 UD.* (up-down flight) timings.
    """
    df = pd.read_csv(cmu_path)
    hold_cols = [c for c in df.columns if c.startswith("H.")]
    flight_cols = [c for c in df.columns if c.startswith("UD.")]

    per_subject: Dict[str, np.ndarray] = {}
    for subj, grp in df.groupby("subject"):
        H = grp[hold_cols].to_numpy(dtype=np.float32)
        F = grp[flight_cols].to_numpy(dtype=np.float32)
        feats = np.vstack([extract_window_features(H[i], F[i]) for i in range(len(grp))])
        per_subject[str(subj)] = feats
    return per_subject


def load_freetext_features(jsonl_path: str, custom_dir: str) -> Dict[str, np.ndarray]:
    """Load windowed features from prepared free-text JSONL and recorded JSON sessions."""
    per_subject: Dict[str, List[np.ndarray]] = {}

    if os.path.exists(jsonl_path):
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                mat = windows_from_series(rec["dwell_times"], rec["flight_times"])
                if len(mat) > 0:
                    per_subject.setdefault(rec["subject"], []).append(mat)

    if os.path.isdir(custom_dir):
        for fp in sorted(glob.glob(os.path.join(custom_dir, "*.json"))):
            with open(fp, "r", encoding="utf-8") as f:
                rec = json.load(f)
            if rec.get("label") != "genuine":
                continue
            mat = windows_from_series(rec["dwell_times"], rec["flight_times"])
            if len(mat) > 0:
                per_subject.setdefault(rec["subject"], []).append(mat)

    return {k: np.vstack(v) for k, v in per_subject.items() if v}


def export_pipeline_to_onnx(
    pipeline: Pipeline,
    X_sample: np.ndarray,
    out_path: str,
    calib_scale: float,
    calib_offset: float,
    subject: str,
) -> float:
    """
    Export sklearn Pipeline([StandardScaler, IsolationForest]) to ONNX and verify
    prediction parity against sklearn's decision_function. Returns max abs diff.
    """
    initial_type = [("float_input", FloatTensorType([None, NUM_FEATURES]))]
    onnx_model = convert_sklearn(
        pipeline,
        initial_types=initial_type,
        target_opset={"": 15, "ai.onnx.ml": 3},
    )

    # Embed calibration parameters + metadata directly into ONNX metadata_props
    meta = {
        "biokey_subject": subject,
        "biokey_num_features": str(NUM_FEATURES),
        "biokey_calib_scale": f"{calib_scale:.6f}",
        "biokey_calib_offset": f"{calib_offset:.6f}",
    }
    for k, v in meta.items():
        p = onnx_model.metadata_props.add()
        p.key = k
        p.value = v

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    onnx.save(onnx_model, out_path)

    # Verify prediction parity with ONNX Runtime
    sess = ort.InferenceSession(out_path, providers=["CPUExecutionProvider"])
    input_name = sess.get_inputs()[0].name
    ort_labels, ort_scores = sess.run(None, {input_name: X_sample.astype(np.float32)})
    ort_scores_flat = np.asarray(ort_scores, dtype=np.float64).ravel()

    sk_labels = pipeline.predict(X_sample)
    sk_decision = pipeline.decision_function(X_sample)

    # skl2onnx TreeEnsembleRegressor / IsolationForest outputs score_samples or decision_function;
    # check exact relationship so we store an unambiguous parity check.
    diff_decision = float(np.max(np.abs(ort_scores_flat - sk_decision)))
    label_match = bool(np.array_equal(ort_labels.ravel(), sk_labels.ravel()))
    if not label_match:
        raise AssertionError(f"ONNX label parity failed for {subject}!")
    if diff_decision > 1e-3:
        # Some skl2onnx versions output raw score_samples (= decision_function - offset_);
        # verify against score_samples if needed and adjust calib_offset accordingly.
        sk_samples = pipeline.score_samples(X_sample)
        diff_samples = float(np.max(np.abs(ort_scores_flat - sk_samples)))
        if diff_samples <= 1e-3:
            offset_shift = float(pipeline.named_steps["iforest"].offset_)
            # Re-save with adjusted calib_offset so ONNX output maps identically to trust score
            for prop in onnx_model.metadata_props:
                if prop.key == "biokey_calib_offset":
                    prop.value = f"{(calib_offset + offset_shift):.6f}"
            onnx.save(onnx_model, out_path)
            return diff_samples
        raise AssertionError(
            f"ONNX score parity failed for {subject}: max diff decision={diff_decision:.6f}, "
            f"score_samples={diff_samples:.6f}"
        )
    return diff_decision


def train_subject_model(
    subject: str,
    X_genuine: np.ndarray,
    X_impostor: np.ndarray,
    out_path: str,
    n_estimators: int = 150,
    contamination: float = 0.05,
) -> dict:
    X_train, X_val_gen = train_test_split(X_genuine, test_size=0.3, random_state=42)

    pipeline = Pipeline([
        ("scaler", StandardScaler()),
        (
            "iforest",
            IsolationForest(
                n_estimators=n_estimators,
                contamination=contamination,
                random_state=42,
            ),
        ),
    ])
    pipeline.fit(X_train)

    val_gen_dec = pipeline.decision_function(X_val_gen)
    val_imp_dec = pipeline.decision_function(X_impostor)

    frr = float(np.mean(pipeline.predict(X_val_gen) == -1))
    far = float(np.mean(pipeline.predict(X_impostor) == 1))

    # Calibrate sigmoid so genuine 25th-percentile decision score maps cleanly around ~0.75-0.88
    # and decision = 0.0 boundary maps near ~0.55.
    calib_scale = 14.0
    calib_offset = float(np.quantile(val_gen_dec, 0.15)) - 0.08

    X_parity = np.vstack([X_val_gen[:16], X_impostor[:16]])
    max_diff = export_pipeline_to_onnx(
        pipeline=pipeline,
        X_sample=X_parity,
        out_path=out_path,
        calib_scale=calib_scale,
        calib_offset=calib_offset,
        subject=subject,
    )

    return {
        "subject": subject,
        "train_samples": int(len(X_train)),
        "val_genuine_samples": int(len(X_val_gen)),
        "val_impostor_samples": int(len(X_impostor)),
        "val_frr": round(frr, 4),
        "val_far": round(far, 4),
        "parity_max_diff": round(max_diff, 7),
        "calib_scale": calib_scale,
        "calib_offset": round(calib_offset, 5),
        "onnx_path": out_path,
    }


def main():
    parser = argparse.ArgumentParser(description="Train & export BioKey V2 ONNX models with MLflow.")
    parser.add_argument(
        "--subjects",
        nargs="+",
        default=["s002", "s003", "s004", "s005", "s007"],
        help="CMU subject IDs to train per-user ONNX models for.",
    )
    parser.add_argument("--default-subject", default="s002", help="Subject exported as biokey_default.onnx")
    parser.add_argument("--n-estimators", type=int, default=150)
    parser.add_argument("--contamination", type=float, default=0.05)
    args = parser.parse_args()

    if not os.path.exists(CMU_PATH):
        raise FileNotFoundError(f"CMU dataset not found at {CMU_PATH}. Run data/download_dataset.py first.")

    mlflow_runs = os.path.abspath(os.path.join(HERE, "mlruns")).replace(os.sep, "/")
    mlflow_uri = os.environ.get("MLFLOW_TRACKING_URI", f"file:///{mlflow_runs}")
    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("biokey-v2-keystroke-iforest")

    cmu_feats = load_cmu_window_features(CMU_PATH)
    freetext_feats = load_freetext_features(FREETEXT_PATH, CUSTOM_SESSIONS_DIR)

    os.makedirs(MODELS_DIR, exist_ok=True)
    manifest: List[dict] = []

    for subj in args.subjects:
        if subj not in cmu_feats:
            print(f"[WARN] Subject {subj} not found in CMU dataset, skipping.")
            continue

        X_gen = cmu_feats[subj]
        if subj in freetext_feats:
            X_gen = np.vstack([X_gen, freetext_feats[subj]])

        other_mats = [v[:40] for k, v in cmu_feats.items() if k != subj][:15]
        X_imp = np.vstack(other_mats)

        out_path = os.path.join(MODELS_DIR, f"{subj}.onnx")
        with mlflow.start_run(run_name=f"iforest_{subj}"):
            mlflow.log_params({
                "subject": subj,
                "n_estimators": args.n_estimators,
                "contamination": args.contamination,
                "num_features": NUM_FEATURES,
                "window_size": WINDOW_SIZE,
                "has_freetext": subj in freetext_feats,
            })
            metrics = train_subject_model(
                subject=subj,
                X_genuine=X_gen,
                X_impostor=X_imp,
                out_path=out_path,
                n_estimators=args.n_estimators,
                contamination=args.contamination,
            )
            mlflow.log_metrics({
                "val_frr": metrics["val_frr"],
                "val_far": metrics["val_far"],
                "parity_max_diff": metrics["parity_max_diff"],
            })
            mlflow.log_artifact(out_path)
            manifest.append(metrics)
            print(
                f"[{subj}] val_FRR={metrics['val_frr']:.4f} | val_FAR={metrics['val_far']:.4f} "
                f"| parity_diff={metrics['parity_max_diff']:.2e} -> {out_path}"
            )

        if subj == args.default_subject:
            default_path = os.path.join(MODELS_DIR, "biokey_default.onnx")
            with open(out_path, "rb") as src, open(default_path, "wb") as dst:
                dst.write(src.read())
            print(f"Copied default model -> {default_path}")

    # Also export a model for the default demo client username "mona_secure_01" if default exists
    default_path = os.path.join(MODELS_DIR, "biokey_default.onnx")
    if os.path.exists(default_path):
        demo_path = os.path.join(MODELS_DIR, "mona_secure_01.onnx")
        with open(default_path, "rb") as src, open(demo_path, "wb") as dst:
            dst.write(src.read())

    manifest_path = os.path.join(MODELS_DIR, "model_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump({"models": manifest}, f, indent=2)
    print(f"\nSaved manifest -> {manifest_path}")


if __name__ == "__main__":
    main()
