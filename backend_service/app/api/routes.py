import logging
import time

from fastapi import APIRouter, HTTPException

from app.api.schemas import HealthResponse, SecurityPayload, SessionStatusResponse, TrustResponse
from app.core.buffer import buffer_store
from app.core.onnx_scorer import evaluate_rhythm, is_model_loaded, scorer_registry
from app.core.state_machine import score_session, trust_state_store

logger = logging.getLogger("biokey")

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    loaded = is_model_loaded()
    return HealthResponse(
        status="ok",
        model_loaded=loaded,
        version="v2-onnx" if loaded else "v2-stub",
        loaded_models=scorer_registry.loaded_models(),
    )


@router.post("/api/v1/telemetry/verify", response_model=TrustResponse)
async def verify_telemetry(payload: SecurityPayload):
    buf = buffer_store.get_or_create(payload.session_id)

    # --- LENGTH ALIGNMENT GUARD ---
    # Carried over from V1's fix: dwell/flight can legitimately arrive
    # mismatched in length. Align before storing, don't let it propagate.
    min_len = min(len(payload.keystrokes.dwell_times), len(payload.keystrokes.flight_times))
    dwell = payload.keystrokes.dwell_times[:min_len]
    flight = payload.keystrokes.flight_times[:min_len]

    buf.extend(dwell, flight, payload.mouse.velocities)

    samples = buf.sample_count()
    dwell_window, flight_window, _ = buf.as_lists()

    try:
        raw_score = evaluate_rhythm(dwell_window, flight_window, username=payload.username)
    except Exception as e:
        # Log loudly — a silently swallowed exception here is what hid the V1 bug for weeks.
        logger.exception(f"[SCORING ERROR] session={payload.session_id}: {e}")
        raw_score = 0.5  # conservative fallback, explicitly logged

    result = score_session(
        session_id=payload.session_id,
        raw_model_score=raw_score,
        samples_in_window=samples,
    )

    return TrustResponse(
        username=payload.username,
        timestamp=time.strftime("%H:%M:%S"),
        score=result["score"],
        state=result["state"],
        action=result["action"],
        samples_in_window=samples,
    )


@router.get("/api/v1/sessions/{session_id}", response_model=SessionStatusResponse)
async def get_session_status(session_id: str):
    """Inspect current rolling buffer & trust score state for a session (dashboard/debug)."""
    buf = buffer_store.get_or_create(session_id)
    state_obj = trust_state_store.get_or_create(session_id)
    return SessionStatusResponse(
        session_id=session_id,
        samples_in_window=buf.sample_count(),
        smoothed_score=round(state_obj.smoothed_score, 1),
        initialized=state_obj.initialized,
    )


@router.delete("/api/v1/sessions/{session_id}")
async def reset_session(session_id: str):
    """Reset rolling buffer and EMA state for a session (useful after PIN unlock or in test_harness)."""
    buf_cleared = buffer_store.delete(session_id)
    state_cleared = trust_state_store.delete(session_id)
    if not buf_cleared and not state_cleared:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "reset", "session_id": session_id}
