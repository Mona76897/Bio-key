"""
BioKey V2 Evaluation & Regression Harness (test_harness/evaluate.py).

Replays labeled sessions (genuine, pure impostor, and mid-session takeover)
through the real scoring pipeline (BufferStore + ONNX/stub scorer + EMA state
machine) OR against a live HTTP backend URL, and computes:
  - FAR (False Acceptance Rate): impostor evaluations scored AUTHORIZED
  - FRR (False Rejection Rate): genuine evaluations scored ISOLATE
  - Detection Latency: keystroke steps & simulated wall-clock seconds from
    "impostor starts typing" to first ISOLATE verdict (including rolling window
    transition + EMA smoothing lag).

Outputs:
  - test_harness/reports/evaluation_results.csv
  - test_harness/reports/evaluation_report.md

Usage:
    python test_harness/evaluate.py
    python test_harness/evaluate.py --mode http --server-url http://127.0.0.1:8000
    python test_harness/evaluate.py --max-far 0.25 --max-frr 0.25
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend_service")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.buffer import BufferStore
from app.core.onnx_scorer import evaluate_rhythm, is_model_loaded
from app.core.state_machine import TrustStateStore, apply_ema, evaluate_state, MIN_SAMPLES_FOR_SCORING

ML_DATA_DIR = os.path.join(REPO_ROOT, "ml_engine", "data")
FREETEXT_PATH = os.path.join(ML_DATA_DIR, "freetext_sessions.jsonl")
CMU_PATH = os.path.join(ML_DATA_DIR, "DSL-StrongPasswordData.csv")
CUSTOM_SESSIONS_DIR = os.path.join(ML_DATA_DIR, "sessions")
REPORTS_DIR = os.path.join(os.path.dirname(__file__), "reports")


@dataclass
class LabeledSession:
    session_id: str
    enrolled_user: str
    scenario: str  # "genuine" | "impostor" | "takeover"
    dwell_times: List[float]
    flight_times: List[float]
    takeover_index: Optional[int] = None  # index where impostor starts typing


def build_sessions(subjects: List[str], seed: int = 42) -> List[LabeledSession]:
    """Load free-text + recorded JSON sessions, or build from CMU if JSONL is absent."""
    rng = np.random.default_rng(seed)
    by_subj: dict[str, List[Tuple[List[float], List[float]]]] = {}

    if os.path.exists(FREETEXT_PATH):
        with open(FREETEXT_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                by_subj.setdefault(rec["subject"], []).append(
                    (rec["dwell_times"], rec["flight_times"])
                )
    elif os.path.exists(CMU_PATH):
        df = pd.read_csv(CMU_PATH)
        hold_cols = [c for c in df.columns if c.startswith("H.")]
        flight_cols = [c for c in df.columns if c.startswith("UD.")]
        for subj in subjects:
            sub_df = df[df["subject"] == subj]
            if sub_df.empty:
                continue
            H = sub_df[hold_cols].to_numpy(dtype=float).ravel()
            F = sub_df[flight_cols].to_numpy(dtype=float).ravel()
            for idx in range(2):
                i_d = rng.integers(0, len(H), size=120)
                i_f = rng.integers(0, len(F), size=120)
                by_subj.setdefault(subj, []).append((H[i_d].tolist(), F[i_f].tolist()))

    sessions: List[LabeledSession] = []

    # Include any self-collected JSON sessions recorded by teammates
    if os.path.isdir(CUSTOM_SESSIONS_DIR):
        for fp in sorted(glob.glob(os.path.join(CUSTOM_SESSIONS_DIR, "*.json"))):
            with open(fp, "r", encoding="utf-8") as f:
                rec = json.load(f)
            sessions.append(
                LabeledSession(
                    session_id=f"custom_{os.path.basename(fp)}",
                    enrolled_user=rec["subject"],
                    scenario=rec["label"],
                    dwell_times=rec["dwell_times"],
                    flight_times=rec["flight_times"],
                )
            )

    available = [s for s in subjects if s in by_subj]
    if not available:
        available = sorted(by_subj.keys())[:5]

    for subj in available:
        gen_list = by_subj[subj]
        # Hold out last session(s) as genuine eval
        eval_gen = gen_list[-1]
        sessions.append(
            LabeledSession(
                session_id=f"gen_{subj}",
                enrolled_user=subj,
                scenario="genuine",
                dwell_times=eval_gen[0],
                flight_times=eval_gen[1],
            )
        )

        # Pick an impostor subject
        others = [o for o in by_subj.keys() if o != subj]
        if not others:
            continue
        imp_subj = others[0]
        imp_d, imp_f = by_subj[imp_subj][0]
        sessions.append(
            LabeledSession(
                session_id=f"imp_{subj}_by_{imp_subj}",
                enrolled_user=subj,
                scenario="impostor",
                dwell_times=imp_d,
                flight_times=imp_f,
            )
        )

        # Mid-session takeover: 45 genuine keystrokes followed by 90 impostor keystrokes
        takeover_idx = min(45, len(eval_gen[0]) // 2)
        combined_d = eval_gen[0][:takeover_idx] + imp_d[:90]
        combined_f = eval_gen[1][:takeover_idx] + imp_f[:90]
        sessions.append(
            LabeledSession(
                session_id=f"takeover_{subj}_by_{imp_subj}",
                enrolled_user=subj,
                scenario="takeover",
                dwell_times=combined_d,
                flight_times=combined_f,
                takeover_index=takeover_idx,
            )
        )

    return sessions


def make_local_runner() -> Callable[[str, str, List[float], List[float]], dict]:
    buf_store = BufferStore()
    state_store = TrustStateStore()

    def step(session_id: str, username: str, d_chunk: List[float], f_chunk: List[float]) -> dict:
        buf = buf_store.get_or_create(session_id)
        buf.extend(d_chunk, f_chunk, [])
        samples = buf.sample_count()
        d_win, f_win, _ = buf.as_lists()

        state_obj = state_store.get_or_create(session_id)
        if samples < MIN_SAMPLES_FOR_SCORING:
            return {
                "score": round(state_obj.smoothed_score, 1),
                "state": "WARMUP",
                "action": "COLLECTING",
                "samples_in_window": samples,
            }

        raw = evaluate_rhythm(d_win, f_win, username=username)
        new_smoothed = apply_ema(state_obj.smoothed_score, raw * 100.0)
        state_obj.smoothed_score = new_smoothed
        state_obj.initialized = True
        st, act = evaluate_state(new_smoothed)
        return {
            "score": round(new_smoothed, 1),
            "state": st,
            "action": act,
            "samples_in_window": samples,
        }

    return step


def make_http_runner(server_url: str) -> Callable[[str, str, List[float], List[float]], dict]:
    import requests

    endpoint = server_url.rstrip("/") + "/api/v1/telemetry/verify"

    def step(session_id: str, username: str, d_chunk: List[float], f_chunk: List[float]) -> dict:
        resp = requests.post(
            endpoint,
            json={
                "username": username,
                "session_id": session_id,
                "keystrokes": {"dwell_times": d_chunk, "flight_times": f_chunk},
                "mouse": {"velocities": []},
            },
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json()

    return step


def replay_session(
    sess: LabeledSession,
    runner: Callable[[str, str, List[float], List[float]], dict],
    chunk_size: int = 5,
    poll_interval_s: float = 3.0,
) -> dict:
    run_sid = f"{sess.session_id}_{uuid.uuid4().hex[:6]}"
    n = min(len(sess.dwell_times), len(sess.flight_times))

    post_warmup_states: List[str] = []
    scores: List[float] = []
    takeover_detect_keystrokes: Optional[int] = None
    takeover_detect_latency_s: Optional[float] = None
    takeover_polls: Optional[int] = None

    t0 = time.perf_counter()
    poll_after_takeover = 0

    for start in range(0, n, chunk_size):
        end = min(start + chunk_size, n)
        d_chunk = sess.dwell_times[start:end]
        f_chunk = sess.flight_times[start:end]

        res = runner(run_sid, sess.enrolled_user, d_chunk, f_chunk)
        state = res["state"]
        scores.append(float(res["score"]))

        if state != "WARMUP":
            post_warmup_states.append(state)

        if sess.scenario == "takeover" and sess.takeover_index is not None:
            if end > sess.takeover_index:
                poll_after_takeover += 1
                if state == "ISOLATE" and takeover_detect_keystrokes is None:
                    takeover_detect_keystrokes = end - sess.takeover_index
                    takeover_polls = poll_after_takeover
                    # Simulated live detection latency = polls * poll_interval + inference overhead
                    takeover_detect_latency_s = round(
                        (poll_after_takeover * poll_interval_s) + (time.perf_counter() - t0),
                        2,
                    )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    total_scored = max(1, len(post_warmup_states))

    far = (
        sum(1 for s in post_warmup_states if s == "AUTHORIZED") / total_scored
        if sess.scenario == "impostor"
        else None
    )
    frr = (
        sum(1 for s in post_warmup_states if s == "ISOLATE") / total_scored
        if sess.scenario == "genuine"
        else None
    )

    return {
        "session_id": sess.session_id,
        "enrolled_user": sess.enrolled_user,
        "scenario": sess.scenario,
        "total_keystrokes": n,
        "scored_polls": len(post_warmup_states),
        "final_score": scores[-1] if scores else 0.0,
        "final_state": post_warmup_states[-1] if post_warmup_states else "WARMUP",
        "far": round(far, 4) if far is not None else "",
        "frr": round(frr, 4) if frr is not None else "",
        "detect_keystrokes": takeover_detect_keystrokes if takeover_detect_keystrokes is not None else "",
        "detect_polls": takeover_polls if takeover_polls is not None else "",
        "detect_latency_s": takeover_detect_latency_s if takeover_detect_latency_s is not None else "",
        "replay_wall_ms": round(elapsed_ms, 2),
    }


def write_reports(rows: List[dict], model_loaded: bool) -> Tuple[float, float, Optional[float]]:
    os.makedirs(REPORTS_DIR, exist_ok=True)
    csv_path = os.path.join(REPORTS_DIR, "evaluation_results.csv")
    md_path = os.path.join(REPORTS_DIR, "evaluation_report.md")

    fieldnames = list(rows[0].keys()) if rows else []
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    far_vals = [float(r["far"]) for r in rows if r["far"] != ""]
    frr_vals = [float(r["frr"]) for r in rows if r["frr"] != ""]
    lat_vals = [float(r["detect_latency_s"]) for r in rows if r["detect_latency_s"] != ""]
    ks_vals = [int(r["detect_keystrokes"]) for r in rows if r["detect_keystrokes"] != ""]

    mean_far = float(np.mean(far_vals)) if far_vals else 0.0
    mean_frr = float(np.mean(frr_vals)) if frr_vals else 0.0
    mean_lat = float(np.mean(lat_vals)) if lat_vals else None
    mean_ks = float(np.mean(ks_vals)) if ks_vals else None

    detected_takeovers = sum(1 for r in rows if r["scenario"] == "takeover" and r["detect_latency_s"] != "")
    total_takeovers = sum(1 for r in rows if r["scenario"] == "takeover")

    lines = [
        "# BioKey V2 — Evaluation & Security Harness Report",
        "",
        f"- **Scorer mode**: `{'ONNX Runtime' if model_loaded else 'Stub Scorer'}`",
        f"- **Sessions evaluated**: {len(rows)}",
        f"- **Mean FAR (False Acceptance Rate)**: `{mean_far:.4f}` ({mean_far * 100:.2f}%)",
        f"- **Mean FRR (False Rejection Rate)**: `{mean_frr:.4f}` ({mean_frr * 100:.2f}%)",
        f"- **Takeover detection rate**: `{detected_takeovers}/{total_takeovers}`",
        (
            f"- **Mean Detection Latency**: `{mean_lat:.2f}s` (~`{mean_ks:.1f}` impostor keystrokes)"
            if mean_lat is not None and mean_ks is not None
            else "- **Mean Detection Latency**: `N/A (no takeover triggered ISOLATE)`"
        ),
        "",
        "## Per-Session Results",
        "",
        "| Session | User | Scenario | Final Score | Final State | FAR | FRR | Detect Keys | Detect Latency (s) |",
        "|---|---|---|---:|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['session_id']} | {r['enrolled_user']} | {r['scenario']} | "
            f"{r['final_score']} | {r['final_state']} | {r['far']} | {r['frr']} | "
            f"{r['detect_keystrokes']} | {r['detect_latency_s']} |"
        )

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"CSV report -> {csv_path}")
    print(f"Markdown report -> {md_path}")
    return mean_far, mean_frr, mean_lat


def main():
    parser = argparse.ArgumentParser(description="Run BioKey V2 FAR/FRR/Latency evaluation harness.")
    parser.add_argument("--mode", choices=["local", "http"], default="local")
    parser.add_argument("--server-url", default="http://127.0.0.1:8000")
    parser.add_argument("--subjects", nargs="+", default=["s002", "s003", "s004", "s005", "s007"])
    parser.add_argument("--chunk-size", type=int, default=5)
    parser.add_argument("--poll-interval", type=float, default=3.0)
    parser.add_argument("--max-far", type=float, default=None, help="Optional CI regression gate for FAR")
    parser.add_argument("--max-frr", type=float, default=None, help="Optional CI regression gate for FRR")
    args = parser.parse_args()

    sessions = build_sessions(args.subjects)
    if not sessions:
        raise RuntimeError("No evaluation sessions available. Run ml_engine/data/prepare_freetext.py first.")

    runner = make_local_runner() if args.mode == "local" else make_http_runner(args.server_url)
    rows = [
        replay_session(s, runner, chunk_size=args.chunk_size, poll_interval_s=args.poll_interval)
        for s in sessions
    ]

    mean_far, mean_frr, mean_lat = write_reports(rows, model_loaded=is_model_loaded())
    print(f"\nSummary: Mean FAR={mean_far:.4f} | Mean FRR={mean_frr:.4f} | Mean Latency={mean_lat}")

    if args.max_far is not None and mean_far > args.max_far:
        raise SystemExit(f"Regression gate failed: FAR {mean_far:.4f} > max {args.max_far:.4f}")
    if args.max_frr is not None and mean_frr > args.max_frr:
        raise SystemExit(f"Regression gate failed: FRR {mean_frr:.4f} > max {args.max_frr:.4f}")


if __name__ == "__main__":
    main()
