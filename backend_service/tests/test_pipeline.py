"""
Unit & API contract tests for BioKey V2 backend_service.
"""

from __future__ import annotations

import os
import sys
import uuid

import numpy as np
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ML_DIR = os.path.abspath(os.path.join(BACKEND_DIR, "..", "ml_engine"))
for p in (BACKEND_DIR, ML_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.buffer import BufferStore, DEFAULT_MAXLEN
from app.core.features import FEATURE_NAMES as BACKEND_FEATURES, extract_window_features as backend_extract
from app.core.state_machine import (
    AUTHORIZED_THRESHOLD,
    MIN_SAMPLES_FOR_SCORING,
    WARNING_THRESHOLD,
    apply_ema,
    evaluate_state,
    score_session,
)
from app.main import app


def test_feature_contract_parity_with_ml_engine():
    """Verify backend_service and ml_engine feature extractors produce identical vectors."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("ml_features", os.path.join(ML_DIR, "features.py"))
    ml_features = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ml_features)

    assert BACKEND_FEATURES == ml_features.FEATURE_NAMES
    dwell = [0.08, 0.09, 0.10, 0.085, 0.095] * 4
    flight = [0.12, 0.14, 0.11, 0.13, 0.15] * 4
    v_be = backend_extract(dwell, flight)
    v_ml = ml_features.extract_window_features(dwell, flight)
    assert v_be.shape == (1, 14)
    assert v_be.dtype == np.float32
    assert np.allclose(v_be, v_ml)


def test_buffer_fifo_alignment_and_isolation():
    store = BufferStore(maxlen=10)
    b1 = store.get_or_create("s1")
    b2 = store.get_or_create("s2")

    # Mismatched lengths should align safely
    b1.extend([0.1] * 6, [0.2] * 4, [10.0])
    assert b1.sample_count() == 4
    assert b2.sample_count() == 0

    # FIFO eviction keeps only latest 10
    b1.extend([0.15] * 12, [0.25] * 12, [])
    d, f, _ = b1.as_lists()
    assert len(d) == 10
    assert len(f) == 10
    assert d[-1] == 0.15


def test_cold_start_warmup_and_state_transitions():
    sid = f"unit_{uuid.uuid4().hex[:8]}"

    # Below MIN_SAMPLES_FOR_SCORING -> WARMUP / COLLECTING
    warmup = score_session(sid, raw_model_score=0.05, samples_in_window=MIN_SAMPLES_FOR_SCORING - 1)
    assert warmup["state"] == "WARMUP"
    assert warmup["action"] == "COLLECTING"

    # High raw score -> AUTHORIZED
    auth = score_session(sid, raw_model_score=0.95, samples_in_window=MIN_SAMPLES_FOR_SCORING)
    assert auth["state"] == "AUTHORIZED"
    assert auth["action"] == "ALLOW_SESSION"

    # EMA math check
    expected_ema = apply_ema(100.0, 95.0)
    assert auth["score"] == round(expected_ema, 1)

    # Threshold boundary checks
    assert evaluate_state(AUTHORIZED_THRESHOLD) == ("AUTHORIZED", "ALLOW_SESSION")
    assert evaluate_state(WARNING_THRESHOLD) == ("WARNING", "SHADOW_AUDIT")
    assert evaluate_state(WARNING_THRESHOLD - 0.1) == ("ISOLATE", "HARD_LOCKDOWN")


def test_api_health_and_telemetry_contract():
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    h_json = health.json()
    assert h_json["status"] == "ok"
    assert "model_loaded" in h_json

    sid = f"api_{uuid.uuid4().hex[:8]}"
    # First burst: 5 samples -> WARMUP
    r1 = client.post(
        "/api/v1/telemetry/verify",
        json={
            "username": "mona_secure_01",
            "session_id": sid,
            "keystrokes": {"dwell_times": [0.09] * 5, "flight_times": [0.14] * 5},
            "mouse": {"velocities": []},
        },
    )
    assert r1.status_code == 200
    j1 = r1.json()
    assert set(j1.keys()) == {"username", "timestamp", "score", "state", "action", "samples_in_window"}
    assert "confidence_score" not in j1
    assert j1["state"] == "WARMUP"
    assert j1["action"] == "COLLECTING"
    assert j1["samples_in_window"] == 5

    # Second burst: +15 samples (total 20 >= 15) -> scored!
    r2 = client.post(
        "/api/v1/telemetry/verify",
        json={
            "username": "mona_secure_01",
            "session_id": sid,
            "keystrokes": {"dwell_times": [0.09] * 15, "flight_times": [0.14] * 15},
            "mouse": {"velocities": []},
        },
    )
    assert r2.status_code == 200
    j2 = r2.json()
    assert j2["state"] in {"AUTHORIZED", "WARNING", "ISOLATE"}
    assert j2["samples_in_window"] == 20

    # Reset session
    r_del = client.delete(f"/api/v1/sessions/{sid}")
    assert r_del.status_code == 200


def test_onnx_scorer_loads_and_scores_if_exported():
    """Verify ONNX Runtime scoring path works end-to-end when .onnx artifacts exist."""
    from app.core.onnx_scorer import evaluate_rhythm, is_model_loaded, scorer_registry

    scorer_registry.reload()
    if not is_model_loaded():
        pytest.skip("No .onnx artifacts exported yet in ml_engine/models/")

    dwell = [0.095, 0.091, 0.102, 0.088, 0.097] * 4
    flight = [0.13, 0.15, 0.12, 0.14, 0.16] * 4
    score = evaluate_rhythm(dwell, flight, username="s002")
    assert 0.0 <= score <= 1.0
