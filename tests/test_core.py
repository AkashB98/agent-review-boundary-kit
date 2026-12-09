import unittest
from agent_review_boundary_kit.core import (
    SIGNAL_WEIGHTS, FINANCIAL_WEIGHT_PER_LEVEL, LOW_CONFIDENCE_WEIGHT,
    TIERS, CATCH_RATES, THRESHOLDS, GOLDEN_KNEE, risk_score, generate_outputs,
    tier_for_score, needs_review, caught_by_review, evaluate_threshold,
    tradeoff_curve, find_knee, tier_summary, tier_recommendations,
    run_all, check_report,
)


class TestScoring(unittest.TestCase):
    def test_weights_sum_to_max_score_one(self):
        total = (sum(SIGNAL_WEIGHTS.values())
                 + FINANCIAL_WEIGHT_PER_LEVEL * 3
                 + LOW_CONFIDENCE_WEIGHT)
        self.assertAlmostEqual(total, 1.0, places=9)

    def test_score_bounds(self):
        self.assertEqual(risk_score(False, False, 0, False, False, 1.0), 0.0)
        self.assertEqual(risk_score(True, True, 3, True, True, 0.0), 1.0)

    def test_score_hand_computed(self):
        # irreversible .22 + financial 2*.09 + zero-confidence .10 = .50
        self.assertEqual(risk_score(True, False, 2, False, False, 0.0), 0.5)
        # pii .16 + novelty .11 + confidence .5 -> .05 = .32
        self.assertEqual(risk_score(False, False, 0, True, True, 0.5), 0.32)

    def test_score_monotonic_in_signals(self):
        base = risk_score(False, False, 0, False, False, 0.5)
        self.assertGreater(risk_score(True, False, 0, False, False, 0.5), base)
        self.assertGreater(risk_score(False, False, 1, False, False, 0.5), base)
        self.assertGreater(risk_score(False, False, 0, False, False, 0.0), base)


class TestTiers(unittest.TestCase):
    def test_tier_bands(self):
        self.assertEqual(tier_for_score(0.0), "low")
        self.assertEqual(tier_for_score(0.249999), "low")
        self.assertEqual(tier_for_score(0.25), "medium")
        self.assertEqual(tier_for_score(0.5), "high")
        self.assertEqual(tier_for_score(0.75), "critical")
        self.assertEqual(tier_for_score(1.0), "critical")

    def test_tier_names_exact(self):
        self.assertEqual([name for name, _ in TIERS],
                         ["low", "medium", "high", "critical"])


class TestGeneration(unittest.TestCase):
    def test_deterministic_outputs(self):
        self.assertEqual(generate_outputs(), generate_outputs())

    def test_counts(self):
        outputs = generate_outputs()
        self.assertEqual(len(outputs), 300)
        self.assertEqual(sum(1 for o in outputs if o.defective), 40)

    def test_output_fields_in_range(self):
        for o in generate_outputs():
            self.assertTrue(0.0 <= o.risk_score <= 1.0)
            self.assertTrue(0.0 <= o.confidence <= 1.0)
            self.assertIn(o.financial_impact, (0, 1, 2, 3))
            self.assertEqual(
                o.risk_score,
                risk_score(o.irreversible, o.external_facing, o.financial_impact,
                           o.pii_present, o.novelty, o.confidence),
            )

    def test_defect_rate_rises_with_tier(self):
        summary = tier_summary(generate_outputs(), GOLDEN_KNEE["threshold"])
        self.assertGreater(summary["critical"]["defect_rate"],
                           summary["low"]["defect_rate"])
        self.assertGreater(summary["high"]["defect_rate"],
                           summary["medium"]["defect_rate"])


class TestBoundary(unittest.TestCase):
    def setUp(self):
        self.outputs = generate_outputs()

    def test_review_at_score_equal_threshold(self):
        o = self.outputs[0]
        self.assertTrue(needs_review(o, o.risk_score))
        self.assertFalse(needs_review(o, o.risk_score + 0.000001))

    def test_endpoints(self):
        review_all = evaluate_threshold(self.outputs, 0.0)
        self.assertEqual(review_all["review_burden"], 1.0)
        # Reviewing everything still leaks: fixed catch rates are < 1.
        self.assertEqual(review_all["defect_escape_rate"], 0.25)
        review_none = evaluate_threshold(self.outputs, 1.0)
        self.assertEqual(review_none["review_burden"], 0.0)
        self.assertEqual(review_none["defect_escape_rate"], 1.0)

    def test_catch_rates_fixed_per_tier(self):
        self.assertEqual(CATCH_RATES, {"low": 0.80, "medium": 0.85,
                                       "high": 0.90, "critical": 0.95})
        for o in self.outputs:
            rate = CATCH_RATES[tier_for_score(o.risk_score)]
            self.assertEqual(caught_by_review(o), o.review_roll < rate)

    def test_reviewed_defects_can_still_escape(self):
        review_all = evaluate_threshold(self.outputs, 0.0)
        self.assertEqual(review_all["defects_reviewed"], 40)
        self.assertEqual(review_all["defects_caught"], 30)
        self.assertEqual(review_all["defects_escaped"], 10)

    def test_caught_plus_escaped_equals_total(self):
        for t in THRESHOLDS:
            row = evaluate_threshold(self.outputs, t)
            self.assertEqual(row["defects_caught"] + row["defects_escaped"],
                             row["defects_total"])

    def test_curve_monotonic(self):
        curve = tradeoff_curve(self.outputs)
        self.assertEqual(len(curve), 21)
        burdens = [r["review_burden"] for r in curve]
        escapes = [r["defect_escape_rate"] for r in curve]
        self.assertEqual(burdens, sorted(burdens, reverse=True))
        self.assertEqual(escapes, sorted(escapes))


class TestKnee(unittest.TestCase):
    def test_knee_matches_golden(self):
        knee = find_knee(tradeoff_curve(generate_outputs()))
        for key in ("threshold", "review_burden", "defect_escape_rate"):
            self.assertEqual(knee[key], GOLDEN_KNEE[key])

    def test_knee_is_interior(self):
        knee = find_knee(tradeoff_curve(generate_outputs()))
        self.assertGreater(knee["threshold"], THRESHOLDS[0])
        self.assertLess(knee["threshold"], THRESHOLDS[-1])
        self.assertGreater(knee["distance_to_chord"], 0.0)

    def test_knee_on_handmade_curve(self):
        # Chord from (1, 0) to (0, 1) is the line burden + escape = 1;
        # the middle point (0.5, 0.1) sits farthest below it.
        curve = [
            {"threshold": 0.0, "review_burden": 1.0, "defect_escape_rate": 0.0,
             "defects_escaped": 0, "defects_caught": 10},
            {"threshold": 0.5, "review_burden": 0.5, "defect_escape_rate": 0.1,
             "defects_escaped": 1, "defects_caught": 9},
            {"threshold": 1.0, "review_burden": 0.0, "defect_escape_rate": 1.0,
             "defects_escaped": 10, "defects_caught": 0},
        ]
        knee = find_knee(curve)
        self.assertEqual(knee["threshold"], 0.5)
        self.assertAlmostEqual(knee["distance_to_chord"], 0.4 / (2 ** 0.5), places=6)


class TestRecommendations(unittest.TestCase):
    def test_recommendations_at_golden_knee(self):
        recs = tier_recommendations(GOLDEN_KNEE["threshold"])
        self.assertEqual(recs["low"]["action"], "no_routine_review")
        self.assertIsNone(recs["low"]["recommended_threshold"])
        self.assertEqual(recs["medium"]["action"], "review_at_or_above_threshold")
        self.assertEqual(recs["medium"]["recommended_threshold"], 0.4)
        self.assertEqual(recs["high"]["action"], "review_all")
        self.assertEqual(recs["high"]["recommended_threshold"], 0.5)
        self.assertEqual(recs["critical"]["action"], "review_all")
        self.assertEqual(recs["critical"]["recommended_threshold"], 0.75)

    def test_recommendations_at_zero_review_everything(self):
        recs = tier_recommendations(0.0)
        for name, _ in TIERS:
            self.assertEqual(recs[name]["action"], "review_all")


class TestReport(unittest.TestCase):
    def test_tier_summary_sums(self):
        outputs = generate_outputs()
        summary = tier_summary(outputs, GOLDEN_KNEE["threshold"])
        self.assertEqual(sum(t["outputs"] for t in summary.values()), 300)
        self.assertEqual(sum(t["defects"] for t in summary.values()), 40)

    def test_report_deterministic(self):
        self.assertEqual(run_all(), run_all())

    def test_report_structure(self):
        r = run_all()
        self.assertEqual(r["num_outputs"], 300)
        self.assertEqual(r["num_defects"], 40)
        self.assertEqual(len(r["tradeoff_curve"]), 21)
        self.assertIn("knee", r)
        self.assertIn("tier_summary_at_knee", r)

    def test_check_report_passes(self):
        ok, problems = check_report()
        self.assertTrue(ok, problems)
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
