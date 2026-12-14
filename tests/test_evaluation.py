from collections import Counter, defaultdict
import unittest

from pydantic import ValidationError

from evaluation.config import EvaluationConfig
from tarai_mawashi_bench.execution.campaign import plan


class BlogEvaluationTest(unittest.TestCase):
    def test_invalid_settings_fail_before_planning(self):
        for overrides in ({"seconds": 0}, {"repeats": -1}, {"desk_limit": 0}, {"depths": (0,)},
                          {"design": "invalid"}, {"efforts": ()}, {"conditions": ("typo",)},
                          {"pairs": ()}, {"adaptive_depths": ()}, {"models": {}}, {"seconds": "420"}, {"desk_limt": 32}):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                EvaluationConfig(**overrides)

    def test_full_plan(self):
        config = EvaluationConfig()
        specs = plan(config)
        self.assertEqual(len(specs), 2000)
        self.assertEqual(len({spec["id"] for spec in specs}), 2000)
        grouped = Counter((s["model"], s["effort"], s["condition"]) for s in specs)
        self.assertEqual(len(grouped), 80)
        self.assertEqual(set(grouped.values()), {25})
        selected = plan(config, models=["gpt-6.2-sol"], efforts=["medium"])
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
        self.assertEqual(specs, plan(config))

    def test_filtered_sweep_and_legacy_campaigns(self):
        self.assertEqual(len(plan(EvaluationConfig(repeats=3, desk_limit=96))), 600)
        selection = dict(models=["gpt-6.2-sol"], efforts=["medium"])
        old = plan(EvaluationConfig(design="adaptive", repeats=1), **selection)
        self.assertEqual(len(old), 12)
        self.assertEqual({s["desk_limit"] for s in old}, {18, 36, 108})

        smoke = EvaluationConfig(depths=(2,), repeats=1)
        self.assertEqual(len(plan(smoke, conditions=["normal"], **selection)), 1)
        sweep = plan(EvaluationConfig(design="sweep", depths=(32,), desk_limit=16), **selection)
        self.assertEqual(len(sweep), 20)
        self.assertEqual({s["desk_limit"] for s in sweep}, {16})
        with self.assertRaises(SystemExit):
            plan(EvaluationConfig(design="sweep", depths=(16,), desk_limit=64), **selection)

    def test_gpt_63_astra_is_opt_in_and_matches_the_existing_sweep(self):
        self.assertNotIn("gpt-6.3-astra", {spec["model"] for spec in plan(EvaluationConfig())})
        self.assertEqual(EvaluationConfig().models["gpt-6.3-astra"].minimum_version, (0, 177, 1))
        self.assertEqual(EvaluationConfig().models["gpt-6.2-astra"].minimum_version, (0, 164, 0))
        baseline = plan(EvaluationConfig(), models=["gpt-6.2-astra"])
        new = plan(EvaluationConfig(), models=["gpt-6.3-astra"])
        expected = [row | {"model": "gpt-6.3-astra",
                           "id": row["id"].replace("gpt-6.2-astra", "gpt-6.3-astra", 1)}
                    for row in baseline]
        self.assertEqual(len(new), 400)
        self.assertEqual(new, expected)
