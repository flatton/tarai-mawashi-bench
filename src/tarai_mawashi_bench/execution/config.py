"""Contracts shared by evaluation scripts and the campaign runner."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional

from ..scenarios.documents import CONDITIONS


@dataclass(frozen=True)
class Model:
    provider: str
    minimum_version: tuple[int, int, int]
    enabled_by_default: bool = True


@dataclass(frozen=True)
class Case:
    """One model-independent task. The label distinguishes designs in trial IDs."""

    label: str
    depth: Optional[int]
    repeat: int
    seed: str
    desk_limit: int
    budget_depth: Optional[int] = None


class BaseEvaluationConfig(ABC):
    models: Mapping[str, Model]
    efforts: tuple[str, ...]
    conditions: tuple[str, ...] = CONDITIONS
    seed: int
    seconds: int

    @abstractmethod
    def cases(self, condition: str) -> Iterable[Case]:
        """Yield the tasks to run for every selected model and effort."""
