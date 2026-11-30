"""
Standalone ONNX export & parity verification utility for BioKey V2.

Usage:
    python ml_engine/export_to_onnx.py --subject s002
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(__file__)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import train_onnx  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Export and verify ONNX model for a subject.")
    parser.add_argument("--subject", default="s002")
    args = parser.parse_args()

    sys.argv = [
        "train_onnx.py",
        "--subjects",
        args.subject,
        "--default-subject",
        args.subject,
    ]
    train_onnx.main()


if __name__ == "__main__":
    main()
