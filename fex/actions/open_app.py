"""Open an application by name, using the app_paths mapping in config.json."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from rapidfuzz import process

from fex.actions.base import ActionContext, ActionResult
from fex.core.config import expand

log = logging.getLogger(__name__)

NAME_MATCH_THRESHOLD = 75


def _as_command(entry: str | list[str]) -> list[str]:
    """Config entries are either an executable or an executable plus arguments."""
    parts = [entry] if isinstance(entry, str) else list(entry)
    return [expand(str(part)) for part in parts]


def _resolve_name(name: str, ctx: ActionContext) -> str | None:
    """Match the spoken name against the configured keys, loosely."""
    if not ctx.config.app_paths:
        return None
    if name in ctx.config.app_paths:
        return name

    match = process.extractOne(name, list(ctx.config.app_paths))
    if match and match[1] >= NAME_MATCH_THRESHOLD:
        log.info("Matched app %r to configured %r (score %.0f)", name, match[0], match[1])
        return match[0]
    return None


def run(argument: str, ctx: ActionContext) -> ActionResult:
    name = (argument or "").strip().lower()
    if not name:
        return ActionResult.failure("Open what?")

    key = _resolve_name(name, ctx)
    if key is None:
        return ActionResult.failure(f'No "{name}" in app_paths in config.json')

    command = _as_command(ctx.config.app_paths[key])
    executable = Path(command[0])

    # A bare command name (notepad.exe) is fine if it is on PATH; a full path
    # has to exist, otherwise point the user at the setting to fix.
    if executable.is_absolute() and not executable.exists():
        log.warning("Configured path for %s is missing: %s", key, executable)
        return ActionResult.failure(
            f'{key.title()} path not found:\n{executable}\nFix app_paths."{key}" in config.json'
        )
    if not executable.is_absolute() and shutil.which(command[0]) is None:
        log.warning("Configured command for %s is not on PATH: %s", key, command[0])
        return ActionResult.failure(
            f'Could not find "{command[0]}" on PATH\nFix app_paths."{key}" in config.json'
        )

    log.info("Launching %s: %s", key, command)
    subprocess.Popen(command, cwd=str(executable.parent) if executable.is_absolute() else None)
    return ActionResult.success(f"Opening {key.title()}")
