"""Capacity residual calibration helper for replay/real pass results."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


def train(input_path: str, output_path: str) -> dict:
    frame = pd.read_csv(input_path)
    if "actual_bytes" not in frame or "predicted_bytes" not in frame:
        raise ValueError("dataset must contain actual_bytes and predicted_bytes")
    ratio = frame["actual_bytes"] / frame["predicted_bytes"].clip(lower=1)
    metrics = {
        "rows": int(len(frame)),
        "ratio_mean": float(ratio.mean()),
        "ratio_p10": float(ratio.quantile(0.1)),
        "ratio_p50": float(ratio.quantile(0.5)),
        "ratio_p90": float(ratio.quantile(0.9)),
    }
    Path(output_path).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    parser.add_argument("output")
    args = parser.parse_args()
    print(json.dumps(train(args.input, args.output), indent=2))

