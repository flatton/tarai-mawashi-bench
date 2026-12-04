import argparse
import unittest

from tarai_mawashi_bench.campaign import plan


class CampaignTest(unittest.TestCase):
    def test_full_plan(self):
        args = argparse.Namespace(model=None, effort=None, condition=None, depth=None,
                                  repeats=3, seed=12, seconds=420, desk_limit=96)
        specs = plan(args)
        self.assertEqual(len(specs), 600)
        self.assertEqual(len({spec["id"] for spec in specs}), 600)
        self.assertEqual(len({spec["seed"] for spec in specs}), 3)
        self.assertEqual(specs, plan(args))
