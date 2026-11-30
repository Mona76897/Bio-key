"""
Interactive CLI recorder for self-collected genuine & adversarial keystroke sessions.

Per ml_engine/README.md & test_harness/README.md:
Teammates record short free-text typing sessions (1) as their own enrolled
profile ("genuine") and (2) typing into another teammate's profile ("impostor")
so test_harness/ can measure realistic FAR, FRR, and detection latency.

Output JSON files are saved to ml_engine/data/sessions/ (gitignored if *.csv,
or tracked cleanly as lightweight anonymized timing telemetry).

Usage:
    python collect_session.py --subject mona_secure_01 --label genuine
    python collect_session.py --subject mona_secure_01 --label impostor --impostor-name teammate1
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone

from pynput import keyboard

SESSIONS_DIR = os.path.join(os.path.dirname(__file__), "sessions")


def record_session(min_keystrokes: int = 80) -> tuple[list[float], list[float]]:
    dwell_times: list[float] = []
    flight_times: list[float] = []
    press_times: dict = {}
    last_release = time.perf_counter()
    done = False

    print(f"\nType naturally in any window for at least {min_keystrokes} keystrokes.")
    print("Press ESC when finished.\n")

    def on_press(key):
        nonlocal done
        if key == keyboard.Key.esc:
            done = True
            return False
        if key not in press_times:
            press_times[key] = time.perf_counter()

    def on_release(key):
        nonlocal last_release
        if key in press_times:
            t_press = press_times.pop(key)
            t_rel = time.perf_counter()
            dwell = t_rel - t_press
            flight = t_press - last_release
            last_release = t_rel
            dwell_times.append(round(float(dwell), 5))
            flight_times.append(round(float(flight), 5))
            if len(dwell_times) % 20 == 0:
                print(f"  Recorded {len(dwell_times)} keystrokes...")

    with keyboard.Listener(on_press=on_press, on_release=on_release) as listener:
        listener.join()

    return dwell_times, flight_times


def main():
    parser = argparse.ArgumentParser(description="Record BioKey V2 keystroke session.")
    parser.add_argument("--subject", required=True, help="Enrolled username/subject ID")
    parser.add_argument(
        "--label",
        required=True,
        choices=["genuine", "impostor"],
        help="Whether the typist is the genuine enrolled user or an impostor",
    )
    parser.add_argument("--impostor-name", default="", help="Optional label for who typed")
    parser.add_argument("--min-keystrokes", type=int, default=80)
    args = parser.parse_args()

    dwell_times, flight_times = record_session(min_keystrokes=args.min_keystrokes)
    if len(dwell_times) < 15:
        print(f"Too few keystrokes recorded ({len(dwell_times)} < 15). Discarding.")
        return

    os.makedirs(SESSIONS_DIR, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    fname = f"{args.subject}_{args.label}_{ts}.json"
    out_path = os.path.join(SESSIONS_DIR, fname)

    payload = {
        "subject": args.subject,
        "label": args.label,
        "actual_typist": args.subject if args.label == "genuine" else (args.impostor_name or "unknown_impostor"),
        "recorded_at_utc": ts,
        "num_keystrokes": len(dwell_times),
        "dwell_times": dwell_times,
        "flight_times": flight_times,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"\nSaved {len(dwell_times)} keystrokes -> {out_path}")


if __name__ == "__main__":
    main()
