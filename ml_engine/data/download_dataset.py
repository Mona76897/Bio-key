"""
Downloads the CMU Keystroke Dynamics Benchmark (Killourhy & Maxion, DSN 2009).

51 users each typed the password ".tie5Roanl" 400 times across 8 sessions.
Columns are Hold (H), Down-Down (DD), and Up-Down (UD) timings per keystroke
transition — directly analogous to BioKey's own Dwell Time (H) and Flight
Time (DD/UD) features, which is exactly why this is a reasonable baseline
dataset despite being fixed-text rather than free-text.

NOTE (per ml_engine/README.md): this is for baseline model sanity-checking
only. It does NOT represent BioKey's actual free-text, continuous-session
use case — do not report final FAR/FRR numbers from this dataset alone.
A free-text dataset (e.g. Buffalo) and a self-collected adversarial set are
both still needed for representative evaluation.

Usage:
    python download_dataset.py
"""

import os
import urllib.request

# Primary source: CMU's own hosting.
PRIMARY_URL = "https://www.cs.cmu.edu/~keystroke/DSL-StrongPasswordData.csv"

# Fallback mirror, in case the primary is unreachable from your network
# (university/college networks sometimes block unfamiliar domains).
FALLBACK_URL = "https://raw.githubusercontent.com/bikramb98/Keystroke-dynamics/master/DSL-StrongPasswordData.csv"

OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "DSL-StrongPasswordData.csv")


def download(url: str) -> bool:
    try:
        print(f"Trying: {url}")
        urllib.request.urlretrieve(url, OUTPUT_PATH)
        size_kb = os.path.getsize(OUTPUT_PATH) / 1024
        if size_kb < 100:  # a failed/error-page download would be tiny
            print(f"  Downloaded file looks too small ({size_kb:.1f} KB) — likely not the real dataset.")
            return False
        print(f"  Success: {size_kb:.0f} KB saved to {OUTPUT_PATH}")
        return True
    except Exception as e:
        print(f"  Failed: {e}")
        return False


if __name__ == "__main__":
    if download(PRIMARY_URL) or download(FALLBACK_URL):
        print("\nDataset ready. Run explore_dataset.py next.")
    else:
        print("\nBoth sources failed. Download manually from:")
        print(f"  {PRIMARY_URL}")
        print(f"and place it at: {OUTPUT_PATH}")
