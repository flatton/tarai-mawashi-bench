import unittest

from tarai_mawashi_bench.reporting.metrics import Rate
from tarai_mawashi_bench.reporting.radar import plot_values


class RadarTest(unittest.TestCase):
    def test_radar_inverts_only_budget_axes_and_preserves_missing_points(self):
        rates = [Rate(3, 4), Rate(1, 4), Rate(1, 4), Rate(0, 0),
                 Rate(4, 4), Rate(0, 4), Rate(2, 4, 1)]
        self.assertEqual(plot_values(rates), [0.75, 0.75, 0.25, None, 0.0, 1.0, None])
