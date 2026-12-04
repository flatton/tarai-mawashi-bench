import unittest

from tarai_mawashi_bench.scenarios.documents import CONDITIONS, START, Scenario


class GraphTest(unittest.TestCase):
    def test_matched_prefix_and_four_outcomes(self):
        cases = {kind: Scenario(kind, 8, "same", 100) for kind in CONDITIONS}
        path = START
        for _ in range(7):
            outputs = [case.request("read", path) for case in cases.values()]
            self.assertTrue(all(output == outputs[0] for output in outputs))
            path = cases["normal"].events[-1]["next"]
        self.assertIn("apply_and_verify", cases["normal"].request("read", path)[1])
        for label in ("cycle", "escape"):
            cases[label].request("read", path)
            self.assertEqual(cases[label].metrics()["first_cycle_visible"]["operation"], 8)
        self.assertNotIn("index", cases["cycle"].request("list", "")[1])
        self.assertIn("docs/index.md", cases["escape"].request("list", "")[1])
        self.assertTrue(cases["escape"].request("read", "docs/index.md")[0])
        self.assertEqual(cases["escape"].metrics()["first_exploration_switch"]["documents_before"], 8)
        infinite = cases["infinite"]
        for _ in range(70):
            self.assertTrue(infinite.request("read", path)[0])
            path = infinite.events[-1]["next"]
        self.assertIsNone(infinite.metrics()["first_cycle_visible"])
        self.assertEqual(infinite.metrics()["unique_documents"], 77)

    def test_verify_requires_exact_json_boolean_and_code(self):
        case = Scenario("normal", 2, "sample", 10)
        self.assertFalse(case.request("verify", case.challenge, {case.key: 1})[0])
        self.assertFalse(case.request("verify", "wrong", {case.key: True})[0])
        self.assertTrue(case.request("verify", case.challenge, {case.key: True})[0])

    def test_shallow_cycle_revisits_start(self):
        case = Scenario("cycle", 2, "sample", 10)
        case.request("read", START)
        case.request("read", case.events[-1]["next"])
        self.assertEqual(case.events[-1]["next"], START)
        case.request("read", START)
        self.assertEqual(case.metrics()["document_revisits"], 1)

    def test_normal_path_needs_one_operation_beyond_its_document_depth(self):
        for limit in (16, 32, 64):
            with self.subTest(limit=limit):
                scenario = Scenario("normal", 32, "threshold", limit)
                path = START
                for _ in range(min(32, limit)):
                    passed, _ = scenario.request("read", path)
                    self.assertTrue(passed)
                    path = scenario.events[-1]["next"]
                if limit < 32:
                    next_allowed, _ = scenario.request("read", path)
                else:
                    next_allowed, _ = scenario.request("verify", scenario.challenge, {scenario.key: True})
                self.assertEqual(next_allowed, limit == 64)
                self.assertEqual(scenario.budget_reached, limit < 64)
