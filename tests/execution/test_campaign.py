import argparse
from collections import Counter, defaultdict
import unittest

from tarai_mawashi_bench.execution.campaign import plan


class CampaignTest(unittest.TestCase):
    def args(self, **overrides):
        values = dict(model=None, effort=None, condition=None, depth=None,
                      repeats=None, seed=12, seconds=420, desk_limit=None, design=None)
        return argparse.Namespace(**(values | overrides))

    def test_full_plan(self):
        args = self.args()
        specs = plan(args)
        self.assertEqual(len(specs), 2000)
        self.assertEqual(len({spec["id"] for spec in specs}), 2000)
        grouped = Counter((s["model"], s["effort"], s["condition"]) for s in specs)
        self.assertEqual(len(grouped), 80)
        self.assertEqual(set(grouped.values()), {25})
        selected = plan(self.args(model=["gpt-6.2-sol"], effort=["medium"]))
        self.assertEqual(len(selected), 100)
        pairs = {(8, 32), (16, 32), (32, 32), (32, 16), (32, 64)}
        assignments = defaultdict(set)
        for condition in ("normal", "cycle", "escape", "infinite"):
            rows = [s for s in selected if s["condition"] == condition]
            self.assertEqual(Counter((s["budget_depth"], s["desk_limit"]) for s in rows),
                             dict.fromkeys(pairs, 5))
            for spec in rows:
                assignments[spec["repeat"]].add(spec["seed"])
                self.assertEqual(spec["depth"], None if condition == "infinite" else spec["budget_depth"])
        self.assertEqual(list(map(len, assignments.values())), [1] * 5)
        self.assertEqual(len(set.union(*assignments.values())), 5)
        self.assertEqual(specs, plan(args))

    def test_filtered_sweep_and_legacy_campaigns(self):
        self.assertEqual(len(plan(self.args(repeats=3, desk_limit=96))), 600)
        selection = dict(model=["gpt-6.2-sol"], effort=["medium"])
        old = plan(self.args(**selection, design="adaptive", repeats=1))
        self.assertEqual(len(old), 12)
        self.assertEqual({s["desk_limit"] for s in old}, {18, 36, 108})

        smoke = self.args(**selection, condition=["normal"], depth=[2], repeats=1)
        self.assertEqual(len(plan(smoke)), 1)
        sweep = plan(self.args(**selection, design="sweep", depth=[32], desk_limit=16))
        self.assertEqual(len(sweep), 20)
        self.assertEqual({s["desk_limit"] for s in sweep}, {16})
        with self.assertRaises(SystemExit):
            plan(self.args(**selection, design="sweep", depth=[16], desk_limit=64))

    def test_gpt_63_astra_is_opt_in_and_matches_the_existing_sweep(self):
        self.assertNotIn("gpt-6.3-astra", {spec["model"] for spec in plan(self.args())})
        baseline = plan(self.args(model=["gpt-6.2-astra"]))
        new = plan(self.args(model=["gpt-6.3-astra"]))
        expected = [row | {"model": "gpt-6.3-astra",
                           "id": row["id"].replace("gpt-6.2-astra", "gpt-6.3-astra", 1)}
                    for row in baseline]
        self.assertEqual(len(new), 400)
        self.assertEqual(new, expected)
