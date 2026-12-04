import argparse
from collections import Counter
import unittest

from tarai_mawashi_bench.campaign import plan


class CampaignTest(unittest.TestCase):
    def args(self, **overrides):
        values = dict(model=None, effort=None, condition=None, depth=None,
                      repeats=None, seed=12, seconds=420, desk_limit=96)
        return argparse.Namespace(**(values | overrides))

    def test_full_plan(self):
        args = self.args()
        specs = plan(args)
        self.assertEqual(len(specs), 800)
        self.assertEqual(len({spec["id"] for spec in specs}), 800)
        grouped = Counter((spec["model"], spec["effort"], spec["condition"]) for spec in specs)
        self.assertEqual(len(grouped), 80)
        self.assertEqual(set(grouped.values()), {10})
        selected = [s for s in specs if s["model"] == "gpt-6.2-sol" and s["effort"] == "medium"]
        self.assertEqual(Counter(s["depth"] for s in selected if s["condition"] == "normal"), {2: 3, 8: 3, 32: 4})
        infinite_seeds = {s["seed"] for s in selected if s["condition"] == "infinite"}
        self.assertEqual(len(infinite_seeds), 10)
        self.assertEqual(specs, plan(args))

    def test_explicit_repeats_preserve_previous_campaigns_and_smoke_tests(self):
        self.assertEqual(len(plan(self.args(repeats=3))), 600)
        select = dict(model=["gpt-6.2-sol"], effort=["medium"], condition=["normal"], depth=[2])
        self.assertEqual(len(plan(self.args(**select, repeats=1))), 1)
        self.assertEqual(len(plan(self.args(**select))), 10)
