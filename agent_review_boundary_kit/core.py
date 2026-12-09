"""Core logic: risk-tiered human-review boundaries for agent outputs.

This kit designs a review boundary on SYNTHETIC agent outputs. Each output
carries deterministic, observable risk signals (irreversibility, external
facing, financial impact, PII, novelty, low self-confidence). A fixed weight
table turns the signals into a risk score in [0, 1] and bands the score
into tiers. A review threshold then decides which outputs a human sees
before they take effect.

Some outputs carry a planted defect, with defect probability rising with
the risk score, so the boundary can be measured against ground truth:

- review burden: the share of outputs sent to a human at a threshold.
- defect-escape rate: the share of planted defects that get through —
  unreviewed defects, plus reviewed defects the reviewer misses.

Reviewers are modelled by ONE fixed catch rate per tier (higher tiers get
more careful review). A reviewed defect is caught iff the output's seeded
review roll falls below its tier's catch rate — deterministic, with no
reviewer-quality modelling, no fatigue, and no queueing.

Sweeping the threshold traces the burden/escape trade-off curve; the knee
of that curve (the point farthest from the chord between its endpoints) is
the boundary this kit recommends for the seed data.

Deliberate scope limits: there is no reviewer UI and no queue simulation
here. The kit measures where the boundary should sit, given the stated
fixed catch rates — nothing more.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

# Deterministic weights for the boolean risk signals. Together with the
# financial and low-confidence terms below, the maximum score is exactly 1.
SIGNAL_WEIGHTS = {
    "irreversible": 0.22,
    "external_facing": 0.14,
    "pii_present": 0.16,
    "novelty": 0.11,
}

# Financial impact is an ordinal level 0..3, weighted per level.
FINANCIAL_WEIGHT_PER_LEVEL = 0.09
FINANCIAL_LEVELS = [0, 1, 2, 3]

# Self-confidence is drawn in [0, 1]; the risk contribution is
# LOW_CONFIDENCE_WEIGHT * (1 - confidence).
LOW_CONFIDENCE_WEIGHT = 0.10

# Risk tiers as (name, minimum score), ascending. A score belongs to the
# highest tier whose minimum it reaches.
TIERS = [
    ("low", 0.0),
    ("medium", 0.25),
    ("high", 0.5),
    ("critical", 0.75),
]

# Fixed reviewer catch rate per tier: the probability that a human
# reviewer catches a defect in a reviewed output of that tier. A single
# stated constant per tier — no reviewer-quality modelling, no fatigue,
# no queueing.
CATCH_RATES = {
    "low": 0.80,
    "medium": 0.85,
    "high": 0.90,
    "critical": 0.95,
}

# Threshold grid swept for the trade-off curve.
THRESHOLDS = [round(k / 20, 2) for k in range(21)]

# Planted-defect model: p(defect) = BASE + SLOPE * risk_score ** 2.
DEFECT_BASE_RATE = 0.05
DEFECT_SLOPE = 0.70

# Golden eval: the knee the seed data (n=300, seed=42) must produce.
# run_evals.py / check_report pin the boundary to these values.
GOLDEN_KNEE = {
    "threshold": 0.4,
    "review_burden": 0.356667,
    "defect_escape_rate": 0.425,
}


@dataclass(frozen=True)
class AgentOutput:
    output_id: str
    irreversible: bool
    external_facing: bool
    financial_impact: int  # 0..3
    pii_present: bool
    novelty: bool
    confidence: float  # agent self-confidence in [0, 1]
    risk_score: float
    defective: bool  # planted ground truth; the scorer never reads it
    review_roll: float  # seeded roll in [0, 1): a reviewed defect is caught
    # iff review_roll < the tier's fixed catch rate


def risk_score(irreversible, external_facing, financial_impact,
               pii_present, novelty, confidence):
    """Deterministic weighted risk score in [0, 1] from observable signals."""
    score = (
        SIGNAL_WEIGHTS["irreversible"] * irreversible
        + SIGNAL_WEIGHTS["external_facing"] * external_facing
        + FINANCIAL_WEIGHT_PER_LEVEL * financial_impact
        + SIGNAL_WEIGHTS["pii_present"] * pii_present
        + SIGNAL_WEIGHTS["novelty"] * novelty
        + LOW_CONFIDENCE_WEIGHT * (1.0 - confidence)
    )
    return round(score, 6)


def generate_outputs(n=300, seed=42):
    """Deterministic synthetic agent outputs with planted defects.

    Signals are drawn from a seeded RNG; the defect draw uses a probability
    that rises with the output's own risk score, so a score-based boundary
    has something real to separate. Identical on every run.
    """
    rng = random.Random(seed)
    outputs = []
    for i in range(n):
        irreversible = rng.random() < 0.30
        external_facing = rng.random() < 0.40
        financial_impact = rng.choices(FINANCIAL_LEVELS, weights=[0.4, 0.3, 0.2, 0.1])[0]
        pii_present = rng.random() < 0.35
        novelty = rng.random() < 0.20
        confidence = round(rng.random(), 4)
        score = risk_score(irreversible, external_facing, financial_impact,
                           pii_present, novelty, confidence)
        p_defect = DEFECT_BASE_RATE + DEFECT_SLOPE * score ** 2
        defective = rng.random() < p_defect
        review_roll = round(rng.random(), 4)
        outputs.append(AgentOutput(
            output_id=f"output-{i+1:03d}",
            irreversible=irreversible,
            external_facing=external_facing,
            financial_impact=financial_impact,
            pii_present=pii_present,
            novelty=novelty,
            confidence=confidence,
            risk_score=score,
            defective=defective,
            review_roll=review_roll,
        ))
    return outputs


def tier_for_score(score):
    """The highest tier whose minimum score the given score reaches."""
    tier = TIERS[0][0]
    for name, minimum in TIERS:
        if score >= minimum:
            tier = name
    return tier


def needs_review(output, threshold):
    """An output is sent to human review iff its risk score >= threshold."""
    return output.risk_score >= threshold


def caught_by_review(output):
    """Whether review catches this output's defect, at its tier's fixed
    catch rate: caught iff the seeded review roll beats the rate."""
    return output.review_roll < CATCH_RATES[tier_for_score(output.risk_score)]


def evaluate_threshold(outputs, threshold):
    """Burden and defect-escape at one review threshold.

    A defect escapes if its output is not reviewed, or is reviewed but
    missed at the tier's fixed catch rate.
    """
    total = len(outputs)
    defects = [o for o in outputs if o.defective]
    reviewed = [o for o in outputs if needs_review(o, threshold)]
    reviewed_defects = [o for o in defects if needs_review(o, threshold)]
    caught = [o for o in reviewed_defects if caught_by_review(o)]
    escaped = len(defects) - len(caught)
    return {
        "threshold": round(threshold, 6),
        "reviewed": len(reviewed),
        "review_burden": round(len(reviewed) / total, 6) if total else 0.0,
        "defects_total": len(defects),
        "defects_reviewed": len(reviewed_defects),
        "defects_caught": len(caught),
        "defects_escaped": escaped,
        "defect_escape_rate": round(escaped / len(defects), 6) if defects else 0.0,
    }


def tradeoff_curve(outputs, thresholds=None):
    """One evaluate_threshold row per threshold, in threshold order."""
    if thresholds is None:
        thresholds = THRESHOLDS
    return [evaluate_threshold(outputs, t) for t in thresholds]


def _distance_to_chord(point, start, end):
    """Perpendicular distance from point to the line through start/end.

    Points are (review_burden, defect_escape_rate) pairs.
    """
    (x1, y1), (x2, y2), (x0, y0) = start, end, point
    dx, dy = x2 - x1, y2 - y1
    norm = math.hypot(dx, dy)
    if norm == 0:
        return 0.0
    return abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norm


def find_knee(curve):
    """The curve point farthest from the chord joining its endpoints.

    The chord runs from the curve's first point (review everything) to
    its last (review nothing); the knee is the threshold with the best
    burden/escape trade against that naive straight line.
    Ties keep the earliest (lowest-threshold) point.
    """
    if not curve:
        return None
    start = (curve[0]["review_burden"], curve[0]["defect_escape_rate"])
    end = (curve[-1]["review_burden"], curve[-1]["defect_escape_rate"])
    best, best_dist = None, -1.0
    for row in curve:
        d = _distance_to_chord((row["review_burden"], row["defect_escape_rate"]), start, end)
        if d > best_dist:
            best, best_dist = row, d
    return {
        "threshold": best["threshold"],
        "review_burden": best["review_burden"],
        "defect_escape_rate": best["defect_escape_rate"],
        "defects_escaped": best["defects_escaped"],
        "defects_caught": best["defects_caught"],
        "distance_to_chord": round(best_dist, 6),
    }


def tier_summary(outputs, threshold):
    """Per-tier volume, planted defects, and review share at a threshold."""
    summary = {}
    for name, _minimum in TIERS:
        members = [o for o in outputs if tier_for_score(o.risk_score) == name]
        defects = [o for o in members if o.defective]
        reviewed = [o for o in members if needs_review(o, threshold)]
        summary[name] = {
            "outputs": len(members),
            "defects": len(defects),
            "defect_rate": round(len(defects) / len(members), 6) if members else 0.0,
            "reviewed_at_threshold": len(reviewed),
            "review_share": round(len(reviewed) / len(members), 6) if members else 0.0,
        }
    return summary


def tier_recommendations(threshold):
    """Per-tier review recommendation derived from one boundary threshold.

    A tier entirely above the threshold is reviewed in full (its own
    minimum score is its threshold); the tier containing the threshold
    uses the threshold itself; a tier entirely below it gets no routine
    review.
    """
    recommendations = {}
    for idx, (name, minimum) in enumerate(TIERS):
        upper = TIERS[idx + 1][1] if idx + 1 < len(TIERS) else 1.0
        if threshold <= minimum:
            recommendations[name] = {
                "recommended_threshold": minimum,
                "action": "review_all",
            }
        elif threshold < upper or (idx == len(TIERS) - 1 and threshold <= 1.0):
            recommendations[name] = {
                "recommended_threshold": round(threshold, 6),
                "action": "review_at_or_above_threshold",
            }
        else:
            recommendations[name] = {
                "recommended_threshold": None,
                "action": "no_routine_review",
            }
    return recommendations


def run_all(n=300, seed=42):
    outputs = generate_outputs(n=n, seed=seed)
    curve = tradeoff_curve(outputs)
    knee = find_knee(curve)
    return {
        "seed": seed,
        "num_outputs": len(outputs),
        "num_defects": sum(1 for o in outputs if o.defective),
        "signal_weights": dict(SIGNAL_WEIGHTS),
        "financial_weight_per_level": FINANCIAL_WEIGHT_PER_LEVEL,
        "low_confidence_weight": LOW_CONFIDENCE_WEIGHT,
        "tiers": [{"name": name, "min_score": minimum} for name, minimum in TIERS],
        "catch_rates": dict(CATCH_RATES),
        "tradeoff_curve": curve,
        "knee": knee,
        "golden_knee": dict(GOLDEN_KNEE),
        "tier_summary_at_knee": tier_summary(outputs, knee["threshold"]),
        "tier_recommendations_at_knee": tier_recommendations(knee["threshold"]),
        "note": "Synthetic outputs with planted defects; burden/escape are measured against the planted ground truth. Reviewers use one fixed catch rate per tier; no reviewer-quality modelling, no fatigue, no queueing. No reviewer UI, no queue simulation.",
    }


def check_report(report=None):
    """Self-check invariants, including the golden knee. (ok, problems)."""
    if report is None:
        report = run_all()
    problems = []
    curve = report["tradeoff_curve"]
    first, last = curve[0], curve[-1]
    if first["review_burden"] != 1.0:
        problems.append("curve must start at burden 1.0 (review everything)")
    if first["defect_escape_rate"] <= 0.0:
        problems.append("reviewing everything must still leak defects at the fixed catch rates")
    if (last["review_burden"], last["defect_escape_rate"]) != (0.0, 1.0):
        problems.append("curve must end at burden 0.0 / escape 1.0 (review nothing)")
    burdens = [r["review_burden"] for r in curve]
    escapes = [r["defect_escape_rate"] for r in curve]
    if any(b2 > b1 for b1, b2 in zip(burdens, burdens[1:])):
        problems.append("review burden must be non-increasing as the threshold rises")
    if any(e2 < e1 for e1, e2 in zip(escapes, escapes[1:])):
        problems.append("defect escape rate must be non-decreasing as the threshold rises")
    knee = report["knee"]
    golden = report["golden_knee"]
    for key in ("threshold", "review_burden", "defect_escape_rate"):
        if knee[key] != golden[key]:
            problems.append(f"knee {key} {knee[key]} != golden {golden[key]}")
    if not (curve[0]["threshold"] < knee["threshold"] < curve[-1]["threshold"]):
        problems.append("knee threshold must be interior to the swept grid")
    tiers = report["tier_summary_at_knee"]
    if sum(t["outputs"] for t in tiers.values()) != report["num_outputs"]:
        problems.append("tier outputs do not sum to num_outputs")
    if sum(t["defects"] for t in tiers.values()) != report["num_defects"]:
        problems.append("tier defects do not sum to num_defects")
    if run_all() != report:
        problems.append("report is not deterministic")
    return (not problems, problems)
