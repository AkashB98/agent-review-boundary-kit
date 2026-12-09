# agent-review-boundary-kit

**Design the human-review boundary for agent outputs as a measured trade-off — review burden against defect escape — and put the threshold at the knee of the curve, not at a guess.**

> This kit works on synthetic agent outputs with defects planted at known rates, so the boundary can be scored against ground truth. It makes no claim about any real agent or reviewer. Its risk weights and catch rates are stated constants, so the numbers show how the *boundary-design method* behaves — nothing more.

## Why this exists

- Teams shipping agent features keep hitting the same question from solutions and review-design work (e.g. the Ramp Solutions Consultant stack): *which outputs should a human see before they take effect?* Review everything and humans drown; review nothing and defects ship.
- The usual answer is a vibes-based threshold. This kit turns it into a measurement: score every output by deterministic risk signals, sweep the review threshold, and read the burden/escape frontier off planted ground truth.

## What it proves

About the builder: designing an evaluation with planted ground truth — a deterministic risk scorer, a fixed per-tier reviewer catch-rate model, a full burden/escape trade-off curve, and a knee-finding rule (maximum distance to the chord) whose answer is pinned by golden evals. That is forward-deployed / applied-AI work: set the review boundary from evidence, and say exactly what the boundary costs and what it lets through.

## How it works

- **Risk signals (all observable, deterministic):** `irreversible` (0.22), `pii_present` (0.16), `external_facing` (0.14), `novelty` (0.11), financial impact level 0–3 (0.09 per level), and low self-confidence (0.10 × (1 − confidence)). Weights sum to a maximum score of exactly 1.0.
- **Tiers:** `low` (≥ 0.00), `medium` (≥ 0.25), `high` (≥ 0.50), `critical` (≥ 0.75).
- **Synthetic outputs (300, seed 42):** signals drawn from a seeded RNG; 40 outputs carry a planted defect, with defect probability `0.05 + 0.70 × risk_score²` — defects concentrate where the risk is, which is what gives a score-based boundary something to separate.
- **Reviewers — one fixed catch rate per tier:** low 0.80, medium 0.85, high 0.90, critical 0.95. A reviewed defect is caught iff the output's seeded review roll beats its tier's rate. No reviewer-quality modelling, no fatigue, no queueing — a stated constant, not a simulation of people.
- **Boundary:** an output is reviewed iff `risk_score ≥ threshold`. A defect escapes if it is unreviewed, or reviewed and missed.
- **Trade-off curve:** the threshold is swept over a 0.00–1.00 grid (21 points); each point records review burden (share of outputs reviewed) and defect-escape rate (share of planted defects that get through).
- **Knee:** the curve point farthest (perpendicular distance) from the chord joining the review-everything and review-nothing endpoints. Golden evals pin the knee for the seed data — if the generator, weights, or catch rates drift, `check` fails.
- **Scope guard, deliberate:** no reviewer UI, no queue simulation. This kit decides *where the boundary sits*, not what happens behind it.

## Headline numbers (from the actual eval run)

From `eval_report.json` (`python3 run_evals.py`, 300 outputs, seed 42, 40 planted defects):

> **Knee at threshold 0.40: review 35.7% of outputs (107/300), defect escape 42.5% (17/40).**

| Policy | Review burden | Defect escape |
|---|---|---|
| review nothing (threshold 1.00) | 0.0% | 100.0% (40/40) |
| **knee (threshold 0.40)** | **35.7%** | **42.5% (17/40)** |
| review everything (threshold 0.00) | 100.0% | 25.0% (10/40) |

Two honest features of this frontier: reviewing everything still leaks 25% of defects, because the fixed catch rates are below 1 — burden alone cannot buy escape to zero. And the knee captures most of the achievable escape reduction (100% → 42.5%, against a 25% floor) at about a third of the full-review burden. The knee's distance to the chord is 0.246; the nearest rival thresholds (0.35 and 0.50) sit at 0.216, so the golden pin is not a tie artefact.

Per-tier picture at the knee threshold:

| Tier | Outputs | Defect rate | Reviewed at knee |
|---|---|---|---|
| low | 90 | 2.2% | 0.0% |
| medium | 158 | 13.3% | 34.8% |
| high | 49 | 32.7% | 100.0% |
| critical | 3 | 33.3% | 100.0% |

Recommended thresholds per tier (also printed by the demo): low — no routine review; medium — review at score ≥ 0.40; high — review all (≥ 0.50); critical — review all (≥ 0.75).

## Run it

```bash
python3 demo.py                  # summary + frontier CSV + markdown recommendation, exit 0
python3 run_evals.py             # writes byte-stable eval_report.json
python3 -m agent_review_boundary_kit run    # full report as JSON
python3 -m agent_review_boundary_kit demo
python3 -m agent_review_boundary_kit check  # invariant + golden-knee self-check, exit 0/1
python3 -m unittest discover -s tests -v     # 25 tests
```

Stdlib only. No network, no API keys, no personal data. Deterministic: `eval_report.json` is byte-stable across runs (sorted keys, no timestamps, rounded values).

## Honest limits

- The defect model is planted to rise with the risk score, so a score-based boundary is guaranteed to find signal here. In production, the defect-vs-score relationship is the thing you must *measure* (from reviewed samples), not assume — this kit shows the measurement design, not the relationship.
- Catch rates are fixed constants per tier. Real reviewers vary by person, defect type, and workload; none of that is modelled, by design.
- The knee rule (max distance to chord) is one principled choice among several — a team with a hard escape ceiling or a hard review budget should pick the frontier point meeting that constraint instead. The curve is the deliverable; the knee is a defensible default.
- The critical tier is thin in the seed data (3 outputs), so its per-tier rates are illustrative, not estimated.
- 300 synthetic outputs demonstrate the method; they estimate nothing about any real system.

## POC framing

This is a proof-of-concept boundary-design harness. To use the design on a real agent: replace the generator with logged outputs and their observable signals, replace planted defects with defect labels from your existing review sample, re-derive the weights and catch rates from that data, and publish the frontier — with the chosen threshold and its measured burden/escape — wherever the review policy is documented. The contribution is the protocol, not the simulated scores.

## License

MIT — see `LICENSE`.
