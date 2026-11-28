"""Shared types for actions.

Actions are plain functions with no Qt dependency: they run on a worker thread
and describe what happened in an ActionResult. The UI layer decides how to
present that result, which keeps every action testable on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from fex.core.config import Config


@dataclass(frozen=True)
class ActionContext:
    """Everything an action is allowed to reach for."""

    config: Config


@dataclass
class ActionResult:
    """Outcome of an action, rendered by the UI."""

    ok: bool
    message: str
    files: list[Path] = field(default_factory=list)

    @classmethod
    def success(cls, message: str, files: list[Path] | None = None) -> "ActionResult":
        return cls(True, message, files or [])

    @classmethod
    def failure(cls, message: str) -> "ActionResult":
        return cls(False, message, [])


class Action(Protocol):
    """Callable signature every action module must expose as `run`."""

    def __call__(self, argument: str, ctx: ActionContext) -> ActionResult: ...


ActionFn = Callable[[str, ActionContext], ActionResult]
