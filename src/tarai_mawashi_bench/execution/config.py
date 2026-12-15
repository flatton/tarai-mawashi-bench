"""Contracts shared by evaluation scripts and the campaign runner."""
from abc import ABC, abstractmethod
from typing import Iterable, Optional

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt, field_validator

from ..agents.local import PROVIDERS
from ..scenarios.documents import CONDITIONS


class _ConfigModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True, strict=True)


class Model(_ConfigModel):
    provider: str
    minimum_version: tuple[NonNegativeInt, NonNegativeInt, NonNegativeInt]
    enabled_by_default: bool = True

    @field_validator("provider")
    @classmethod
    def supported_cli(cls, value: str) -> str:
        if value not in PROVIDERS:
            raise ValueError(f"Unsupported CLI: {value}")
        return value


class Case(_ConfigModel):
    """One model-independent task. The label distinguishes designs in trial IDs."""

    label: str = Field(min_length=1)
    depth: Optional[PositiveInt]
    repeat: PositiveInt
    seed: str
    desk_limit: PositiveInt
    budget_depth: Optional[PositiveInt] = None


class BaseEvaluationConfig(_ConfigModel, ABC):
    models: dict[str, Model]
    efforts: tuple[str, ...]
    conditions: tuple[str, ...] = CONDITIONS
    seed: int
    seconds: PositiveInt

    @field_validator("models", "efforts", "conditions")
    @classmethod
    def nonempty_selection(cls, value):
        if not value or not all(name.strip() for name in value):
            raise ValueError("Expected at least one entry and no blank names.")
        return value

    @field_validator("conditions")
    @classmethod
    def supported_conditions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = set(value).difference(CONDITIONS)
        if unknown:
            raise ValueError(f"Unknown conditions: {sorted(unknown)}")
        return value

    @abstractmethod
    def cases(self, condition: str) -> Iterable[Case]:
        """Yield the tasks to run for every selected model and effort."""
