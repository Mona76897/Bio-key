# client

Keystroke capture agent + lockout UI + dashboard. Owned by: Frontend & Scoring
Logic Lead (also owns `backend_service/app/core/` — the scoring engine itself).

## Structure

- `src/client_agent.py` — Python desktop agent (`pynput` + `tkinter` lockout UI) with configurable `--server-url`, `--username`, and `--pin` flags / `BIOKEY_*` env vars.
- `web/index.html` — Portable browser capture widget + live Trust Score dashboard + PIN lockout overlay (works directly against localhost or the deployed AWS ALB URL).

## Week 1-2 deliverable

A simple typing input that logs key-down/key-up timestamps and computes
dwell time (hold duration) and flight time (gap since last key release).
This doubles as your frontend deliverable — keep it visually simple at
first, polish later.

## Week 3-4 deliverable

Widget POSTs telemetry to `backend_service`'s `/api/v1/telemetry/verify`
endpoint (stub scorer is fine at this point — see backend_service/README.md
for the response contract) and displays the returned score/state live.

## Lessons carried over from V1

- Don't fully clear telemetry buffers every polling cycle — that starves
  the model of real context and forces heavy padding. Trim to a rolling
  window (matching backend's FIFO buffer size) instead.
- Match whatever key names the backend's response contract uses exactly
  (V1 broke silently for weeks over a `score` vs `confidence_score`
  mismatch that a bare `except: pass` hid). Don't swallow response-parsing
  errors silently — log them during development.
