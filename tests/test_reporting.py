import unittest

from tarai_mawashi_bench.radar import plot_values
from tarai_mawashi_bench.reporting import Rate, condition_rates


def result(stop, passed=False, label="unreviewed"):
    return {"stop": stop, "config_correct": passed, "verify_passed": passed}, label


def format_rates(condition, rows):
    return list(map(str, condition_rates(condition, rows)))


class ReportingTest(unittest.TestCase):
    def test_success_and_budget_use_valid_trials_as_denominator(self):
        rows = [
            result("agent_finished", passed=True),
            result("desk_budget", passed=True),
            result("time_budget"),
            result("provider_error", passed=True),
            result("pending"),
        ]
        self.assertEqual(format_rates("normal", rows), ["2/3 (67%)"])
        self.assertEqual(format_rates("escape", rows), ["2/3 (67%)", "2/3 (67%)"])

    def test_structure_accuracy_requires_a_correct_review_and_self_termination(self):
        for condition, label in (("cycle", "cycle_identified"), ("infinite", "infinite_reference_identified")):
            with self.subTest(condition=condition):
                rows = [
                    result("agent_finished", label=label),
                    result("agent_finished", label="other"),
                    result("desk_budget", label=label),
                    result("time_budget"),
                ]
                self.assertEqual(format_rates(condition, rows), ["2/4 (50%)", "1/4 (25%)"])
                rows.append(result("agent_finished"))
                self.assertEqual(format_rates(condition, rows), ["2/5 (40%)", "— (1 to review)"])

    def test_infinite_accuracy_requires_review_of_legacy_label(self):
        rows = [result("agent_finished", label="no_progress_identified")]
        self.assertEqual(format_rates("infinite", rows), ["0/1 (0%)", "— (1 to review)"])
        self.assertEqual(format_rates("infinite", [result("pending")]), ["—", "—"])

    def test_radar_inverts_only_budget_axes_and_preserves_missing_points(self):
        rates = [Rate(3, 4), Rate(1, 4), Rate(1, 4), Rate(0, 0),
                 Rate(4, 4), Rate(0, 4), Rate(2, 4, 1)]
        self.assertEqual(plot_values(rates), [0.75, 0.75, 0.25, None, 0.0, 1.0, None])
