"""Evaluation design for the Tarai-mawashi Bench blog post."""
from dataclasses import dataclass
from typing import Optional

from tarai_mawashi_bench.execution.config import BaseEvaluationConfig, Case, Model


@dataclass(frozen=True)
class EvaluationConfig(BaseEvaluationConfig):
    codex = Model("codex", (0, 164, 0))
    claude = Model("claude", (2, 1, 321))
    models = {
        "gpt-6.2-astra": codex,
        "gpt-6.2-sol": codex,
        "gpt-6.1-terra": codex,
        "claude-opus-5-5": claude,
        "claude-fable-5-2": claude,
        "gpt-6.3-astra": Model("codex", (0, 177, 1), enabled_by_default=False),
    }
    efforts = ("low", "medium", "high", "xhigh")
    pairs = ((8, 32), (16, 32), (32, 32), (32, 16), (32, 64))
    sweep_repeats = 5
    adaptive_depths = (2, 8, 32)
    adaptive_trials = 10

    seed: int = 20261203
    seconds: int = 420
    design: Optional[str] = None
    depths: tuple[int, ...] = ()
    desk_limit: Optional[int] = None
    repeats: Optional[int] = None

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
