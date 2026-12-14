from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pydantic import PositiveInt, ValidationError

from tarai_mawashi_bench.execution.campaign import plan, run
from tarai_mawashi_bench.execution.config import BaseEvaluationConfig, Case, Model


class ExampleConfig(BaseEvaluationConfig):
    models: dict[str, Model] = {
        "first": Model(provider="codex", minimum_version=(1, 0, 0)),
        "second": Model(provider="codex", minimum_version=(1, 2, 0)),
    }
    efforts: tuple[str, ...] = ("custom",)
    conditions: tuple[str, ...] = ("normal",)
    seconds: PositiveInt = 9
    seed: int = 123

    def cases(self, condition):
        yield Case(label="short", depth=3, repeat=1, seed=str(self.seed), desk_limit=7)


class CampaignTest(unittest.TestCase):
    def test_model_and_case_validation(self):
        with self.assertRaises(ValidationError):
            Model(provider="unsupported", minimum_version=(1, 0, 0))
        with self.assertRaises(ValidationError):
            Model(provider="codex", minimum_version=(1, -1, 0))
        with self.assertRaises(ValidationError):
            Case(label="short", depth=0, repeat=1, seed="test", desk_limit=7)

    def test_external_config(self):
        trial, = plan(ExampleConfig(), models=["first"])
        self.assertEqual(trial, {
            "id": "first-custom-normal-short-01", "model": "first", "provider": "codex",
            "effort": "custom", "condition": "normal", "depth": 3, "repeat": 1,
            "seed": "123", "seconds": 9, "desk_limit": 7,
        })

    @patch("tarai_mawashi_bench.execution.campaign.local.auth_check", return_value="1.2.0")
    @patch("tarai_mawashi_bench.execution.campaign.run_local_trial", return_value={"stop": "agent_finished"})
    def test_strictest_selected_version_and_resume(self, trial, auth):
        with TemporaryDirectory() as root:
            out = Path(root)
            run(ExampleConfig(), out=out, auth_root=out)
            auth.assert_called_once_with(out, "codex", minimum=(1, 2, 0))
            run(ExampleConfig(), out=out, auth_root=out)
            self.assertEqual(trial.call_count, 2)
            run(ExampleConfig(), out=out / "subset", auth_root=out, models=["first"])
            auth.assert_called_with(out, "codex", minimum=(1, 0, 0))
