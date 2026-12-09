#!/usr/bin/env python3
"""Run evals and write byte-stable eval_report.json (sorted keys, no timestamps)."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent_review_boundary_kit.core import run_all


def main():
    report = run_all()
    out = pathlib.Path(__file__).parent / "eval_report.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {out}")
    knee = report["knee"]
    print(f"outputs={report['num_outputs']} defects={report['num_defects']}")
    print(f"knee_threshold={knee['threshold']} review_burden={knee['review_burden']} "
          f"defect_escape_rate={knee['defect_escape_rate']} distance_to_chord={knee['distance_to_chord']}")
    print(f"golden_knee={report['golden_knee']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
