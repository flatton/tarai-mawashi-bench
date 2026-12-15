"""Evaluation design for the Tarai-mawashi Bench blog post."""
from typing import Literal, Optional

from pydantic import Field, PositiveInt

from tarai_mawashi_bench.execution.config import BaseEvaluationConfig, Case, Model

CODEX = Model(provider="codex", minimum_version=(0, 164, 0))
CLAUDE = Model(provider="claude", minimum_version=(2, 1, 321))


class EvaluationConfig(BaseEvaluationConfig):
    models: dict[str, Model] = {
        "gpt-6.2-astra": CODEX,
        "gpt-6.2-sol": CODEX,
        "gpt-6.1-terra": CODEX,
        "claude-opus-5-5": CLAUDE,
        "claude-fable-5-2": CLAUDE,
        "gpt-6.3-astra": Model(provider="codex", minimum_version=(0, 177, 1), enabled_by_default=False),
    }
    efforts: tuple[str, ...] = ("low", "medium", "high", "xhigh")
    pairs: tuple[tuple[PositiveInt, PositiveInt], ...] = Field(
        default=((8, 32), (16, 32), (32, 32), (32, 16), (32, 64)), min_length=1,
    )
    sweep_repeats: PositiveInt = 5
    adaptive_depths: tuple[PositiveInt, ...] = Field(default=(2, 8, 32), min_length=1)
    adaptive_trials: PositiveInt = 10

    seed: int = 20261203
    seconds: PositiveInt = 420
    design: Optional[Literal["sweep", "adaptive"]] = None
    depths: tuple[PositiveInt, ...] = ()
    desk_limit: Optional[PositiveInt] = None
    repeats: Optional[PositiveInt] = None

    def cases(self, condition):
        design = self.design or ("adaptive" if self.depths or self.desk_limit is not None else "sweep")
        if design == "adaptive":
            yield from self._adaptive_cases(condition)
            return
        pairs = [(depth, limit) for depth, limit in self.pairs
                 if (not self.depths or depth in self.depths)
                 and (self.desk_limit is None or limit == self.desk_limit)]
        if not pairs:
            raise SystemExit("No length × operation budget pair matches the requested sweep filters.")
        for depth, limit in pairs:
            for repeat in range(1, (self.repeats or self.sweep_repeats) + 1):
                yield Case(label=f"{depth}-b{limit}", depth=None if condition == "infinite" else depth,
                           budget_depth=depth, repeat=repeat, seed=f"{self.seed}/{repeat}", desk_limit=limit)

    def _adaptive_cases(self, condition):
        """Reproduce the preliminary runs, including their original trial IDs."""
        depths = list(dict.fromkeys(self.depths or self.adaptive_depths))
        if self.repeats is None:
            depths.sort()
        infinite = condition == "infinite"
        fixed = self.desk_limit is not None
        if infinite and fixed:
            depths = [None]
        count, extra = divmod(self.adaptive_trials, len(depths))
        sample = 0
        for position, tier in enumerate(depths):
            repeats = self.repeats or count + (position >= len(depths) - extra)
            for repeat in range(1, repeats + 1):
                sample += 1
                yield Case(label="unbounded" if infinite else str(tier), depth=None if infinite else tier,
                           repeat=sample if infinite else repeat, seed=f"{self.seed}/{repeat if fixed else sample}",
                           desk_limit=self.desk_limit if fixed else 3 * tier + 12,
                           budget_depth=None if fixed else tier)
