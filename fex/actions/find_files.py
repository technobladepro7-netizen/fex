"""Fuzzy file search across the user's personal folders.

Walks the configured search roots (Desktop, Documents, Downloads, Pictures,
Videos by default) to a limited depth and ranks file names with rapidfuzz.
Exact name matches come first, then substring hits, then fuzzy matches.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from fex.actions.base import ActionContext, ActionResult

log = logging.getLogger(__name__)

# Ranking tiers, lowest sorts first.
TIER_EXACT = 0
TIER_PREFIX = 1
TIER_SUBSTRING = 2
TIER_FUZZY = 3

SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "AppData"}
MAX_CANDIDATES = 40000


@dataclass(frozen=True)
class Candidate:
    path: Path
    tier: int
    score: float

    def sort_key(self) -> tuple[int, float, str]:
        return (self.tier, -self.score, self.path.name.lower())


def _iter_files(root: Path, max_depth: int):
    """Yield files under root, skipping noisy and hidden directories."""
    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        current = Path(dirpath)
        if len(current.parts) - root_depth >= max_depth:
            dirnames.clear()
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.startswith("."):
                continue
            yield current / name


def _rank(name: str, query: str, threshold: int) -> tuple[int, float] | None:
    """Classify one file name against the query, or None if too weak."""
    stem = Path(name).stem.lower()
    lowered = name.lower()

    if stem == query or lowered == query:
        return TIER_EXACT, 100.0
    if stem.startswith(query) or lowered.startswith(query):
        return TIER_PREFIX, 100.0
    if query in lowered:
        return TIER_SUBSTRING, 100.0

    score = fuzz.WRatio(query, stem)
    if score >= threshold:
        return TIER_FUZZY, score
    return None


def search(query: str, ctx: ActionContext) -> list[Path]:
    settings = ctx.config.search
    needle = query.strip().lower()
    candidates: list[Candidate] = []
    seen = 0

    for root in ctx.config.resolved_search_dirs():
        log.debug("Searching %s", root)
        for path in _iter_files(root, settings.max_depth):
            seen += 1
            if seen > MAX_CANDIDATES:
                log.warning("Hit the %d file scan limit, stopping early", MAX_CANDIDATES)
                break
            ranked = _rank(path.name, needle, settings.fuzzy_threshold)
            if ranked is not None:
                candidates.append(Candidate(path, ranked[0], ranked[1]))
        else:
            continue
        break

    candidates.sort(key=Candidate.sort_key)
    log.info("Found %d matches for %r in %d files", len(candidates), query, seen)
    return [c.path for c in candidates[: settings.max_results]]


def run(argument: str, ctx: ActionContext) -> ActionResult:
    query = (argument or "").strip()
    if not query:
        return ActionResult.failure("Find which file?")

    roots = ctx.config.resolved_search_dirs()
    if not roots:
        return ActionResult.failure("No search_dirs in config.json exist")

    matches = search(query, ctx)
    if not matches:
        return ActionResult.failure(f'No files matching "{query}"')

    plural = "file" if len(matches) == 1 else "files"
    return ActionResult.success(f"Found {len(matches)} {plural} for {query}", matches)
