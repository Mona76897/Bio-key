"""
ONNX Runtime inference scorer for BioKey V2.

Replaces stub_scorer.py once ml_engine/models/*.onnx artifacts exist, while
preserving the exact `evaluate_rhythm(dwell_times, flight_times, ...)`
interface so routes.py and state_machine.py stay decoupled from ML details.

Contract: see ml_engine/MODEL_CARD.md.
"""

from __future__ import annotations

import logging
import math
import os
from threading import Lock
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from app.core.features import extract_window_features
from app.core.stub_scorer import evaluate_rhythm as stub_evaluate_rhythm

logger = logging.getLogger("biokey.onnx")

try:
    import onnxruntime as ort
except ImportError:
    ort = None  # type: ignore[assignment]


DEFAULT_CALIB_SCALE = 14.0
DEFAULT_CALIB_OFFSET = -0.02


def _resolve_model_dir() -> str:
    env_dir = os.environ.get("BIOKEY_MODEL_DIR", "").strip()
    if env_dir:
        return env_dir

    # Inside Docker image: /app/models
    docker_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models"))
    if os.path.isdir(docker_dir):
        return docker_dir

    # Local dev repo layout: biokey-v2/ml_engine/models
    repo_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml_engine", "models")
    )
    return repo_dir


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


class OnnxModelRegistry:
    """Thread-safe lazy loader and cache for per-user and default ONNX models."""

    def __init__(self, model_dir: Optional[str] = None, mode: Optional[str] = None):
        self._model_dir = model_dir or _resolve_model_dir()
        self._mode = (mode or os.environ.get("BIOKEY_SCORER_MODE", "auto")).lower()
        self._lock = Lock()
        self._sessions: Dict[str, Tuple["ort.InferenceSession", float, float, str]] = {}
        self._initialized = False
        self._has_any_model = False

    def reload(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._initialized = False
            self._has_any_model = False
            self._discover_locked()

    def _discover_locked(self) -> None:
        if self._initialized:
            return
        self._initialized = True

        if self._mode == "stub":
            logger.info("BIOKEY_SCORER_MODE=stub — using stub scorer.")
            return

        if ort is None:
            msg = "onnxruntime is not installed; cannot run ONNX inference."
            if self._mode == "onnx":
                raise RuntimeError(msg)
            logger.warning(f"{msg} Falling back to stub scorer.")
            return

        if not os.path.isdir(self._model_dir):
            msg = f"Model directory not found: {self._model_dir}"
            if self._mode == "onnx":
                raise RuntimeError(msg)
            logger.warning(f"{msg} Falling back to stub scorer.")
            return

        onnx_files = [f for f in sorted(os.listdir(self._model_dir)) if f.endswith(".onnx")]
        if not onnx_files:
            msg = f"No .onnx model artifacts found in {self._model_dir}"
            if self._mode == "onnx":
                raise RuntimeError(msg)
            logger.warning(f"{msg} Falling back to stub scorer.")
            return

        for fname in onnx_files:
            key = os.path.splitext(fname)[0]
            fpath = os.path.join(self._model_dir, fname)
            try:
                sess = ort.InferenceSession(fpath, providers=["CPUExecutionProvider"])
                meta = sess.get_modelmeta().custom_metadata_map
                scale = float(meta.get("biokey_calib_scale", DEFAULT_CALIB_SCALE))
                offset = float(meta.get("biokey_calib_offset", DEFAULT_CALIB_OFFSET))
                input_name = sess.get_inputs()[0].name
                self._sessions[key] = (sess, scale, offset, input_name)
                logger.info(f"Loaded ONNX model '{key}' from {fpath} (scale={scale}, offset={offset:.4f})")
            except Exception as e:
                logger.exception(f"Failed loading ONNX model {fpath}: {e}")

        self._has_any_model = len(self._sessions) > 0
        if not self._has_any_model and self._mode == "onnx":
            raise RuntimeError(f"BIOKEY_SCORER_MODE=onnx but zero valid ONNX models loaded from {self._model_dir}")

    @property
    def model_loaded(self) -> bool:
        with self._lock:
            self._discover_locked()
            return self._mode != "stub" and self._has_any_model

    def loaded_models(self) -> List[str]:
        with self._lock:
            self._discover_locked()
            return sorted(self._sessions.keys())

    def _select_session(self, username: Optional[str]):
        with self._lock:
            self._discover_locked()
            if not self._has_any_model:
                return None
            if username and username in self._sessions:
                return self._sessions[username]
            if "biokey_default" in self._sessions:
                return self._sessions["biokey_default"]
            # Fall back to first loaded model deterministically
            first_key = sorted(self._sessions.keys())[0]
            return self._sessions[first_key]

    def evaluate_rhythm(
        self,
        dwell_times: Sequence[float],
        flight_times: Sequence[float],
        username: Optional[str] = None,
    ) -> float:
        if self._mode == "stub":
            return stub_evaluate_rhythm(list(dwell_times), list(flight_times))

        entry = self._select_session(username)
        if entry is None:
            if self._mode == "onnx":
                raise RuntimeError("No ONNX model available for inference.")
            return stub_evaluate_rhythm(list(dwell_times), list(flight_times))

        sess, scale, offset, input_name = entry
        features = extract_window_features(dwell_times, flight_times)
        outputs = sess.run(None, {input_name: features})

        # outputs[1] is float32 anomaly score [batch, 1] per MODEL_CARD.md
        raw_score = float(np.asarray(outputs[1]).ravel()[0])
        trust = _sigmoid(scale * (raw_score - offset))
        return max(0.0, min(1.0, trust))


scorer_registry = OnnxModelRegistry()


def evaluate_rhythm(
    dwell_times: Sequence[float],
    flight_times: Sequence[float],
    username: Optional[str] = None,
) -> float:
    """Module-level scoring entry point matching stub_scorer's signature."""
    return scorer_registry.evaluate_rhythm(dwell_times, flight_times, username=username)


def is_model_loaded() -> bool:
    return scorer_registry.model_loaded
