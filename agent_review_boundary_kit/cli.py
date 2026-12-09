"""CLI: python -m agent_review_boundary_kit run|demo|check"""
from __future__ import annotations

import argparse
import json
import sys

from .core import check_report, run_all


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agent-review-boundary-kit", description="Design a risk-tiered human-review boundary for agent outputs and locate the knee of the burden/escape trade-off curve.")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("run", help="Run the full evaluation and print the report as JSON")
    sub.add_parser("demo", help="Print a short human-readable demo summary")
    sub.add_parser("check", help="Verify report invariants; exit 0 only if all pass")
    args = parser.parse_args(argv)
    if args.cmd == "check":
        ok, problems = check_report()
        if ok:
            print("check: OK — curve endpoints and monotonicity hold; knee matches the golden knee; report deterministic.")
            return 0
        for p in problems:
            print(f"check: FAIL — {p}")
        return 1
    report = run_all()
    if args.cmd == "demo":
        knee = report["knee"]
        curve = report["tradeoff_curve"]
        print("Agent review boundary kit — demo (synthetic outputs, planted defects)")
        print(f"  outputs={report['num_outputs']} planted_defects={report['num_defects']}")
        print(f"  HEADLINE: knee at threshold {knee['threshold']:.2f} — review "
              f"{knee['review_burden'] * 100:.1f}% of outputs, defect escape "
              f"{knee['defect_escape_rate'] * 100:.1f}% "
              f"({knee['defects_escaped']}/{report['num_defects']} defects escape)")
        print(f"  Extremes: review everything = burden 100.0% / escape "
              f"{curve[0]['defect_escape_rate'] * 100:.1f}% (fixed catch rates leak even "
              f"at full review); review nothing = burden 0.0% / escape 100.0%")
        print("  Per-tier picture at the knee threshold:")
        for name, t in report["tier_summary_at_knee"].items():
            print(f"    {name}: {t['outputs']} outputs, defect_rate={t['defect_rate']:.3f}, "
                  f"review_share={t['review_share']:.3f}")
        print()
        print("Frontier (CSV):")
        print("threshold,review_burden,defect_escape_rate,defects_caught,defects_escaped")
        for row in curve:
            print(f"{row['threshold']:.2f},{row['review_burden']:.6f},"
                  f"{row['defect_escape_rate']:.6f},{row['defects_caught']},"
                  f"{row['defects_escaped']}")
        print()
        print("Recommendation (markdown):")
        print()
        print(f"**Set the global review threshold to {knee['threshold']:.2f}.** "
              f"At the knee of the burden/escape frontier, humans review "
              f"{knee['review_burden'] * 100:.1f}% of outputs and the defect-escape "
              f"rate is {knee['defect_escape_rate'] * 100:.1f}% — the best trade "
              f"against the review-everything / review-nothing straight line.")
        print()
        print("| Tier | Recommended threshold | Action |")
        print("|---|---|---|")
        for name, rec in report["tier_recommendations_at_knee"].items():
            thr = ("—" if rec["recommended_threshold"] is None
                   else f"{rec['recommended_threshold']:.2f}")
            print(f"| {name} | {thr} | {rec['action']} |")
        return 0
    # default / run
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
