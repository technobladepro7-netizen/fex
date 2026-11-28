"""Action registry.

To add an action: create a module in this package exposing
`run(argument, ctx) -> ActionResult`, then register it below. Nothing else in
the app needs to change, since the parser refers to actions by name.
"""

from __future__ import annotations

import logging

from fex.actions.base import ActionContext, ActionFn, ActionResult
from fex.actions import find_files, open_app, play_song, search_web

log = logging.getLogger(__name__)

# TODO: register voice actions for fex.core.autostart.enable and disable
# so "Start with Windows" can be turned on or off by voice. Not built yet.

REGISTRY: dict[str, ActionFn] = {
    "open_app": open_app.run,
    "play_song": play_song.run,
    "play_video": play_song.run,
    "search_web": search_web.run,
    "find_files": find_files.run,
}

__all__ = ["ActionContext", "ActionResult", "REGISTRY", "available", "run_action"]


def available() -> list[str]:
    return sorted(REGISTRY)


def run_action(name: str, argument: str, ctx: ActionContext) -> ActionResult:
    """Run a registered action, turning any failure into a reportable result."""
    action = REGISTRY.get(name)
    if action is None:
        log.error("Unknown action %r", name)
        return ActionResult.failure(f"I don't know how to {name.replace('_', ' ')}")

    try:
        return action(argument, ctx)
    except Exception:
        log.exception("Action %s failed for argument %r", name, argument)
        return ActionResult.failure("That didn't work, check logs/fex.log")
