"""Parses and runs commands on a worker thread.

The UI thread never parses or executes anything: it submits text here and waits
for the `completed` signal. That matters because the Gemini call can take up to
its timeout, and a file search can take seconds.
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from fex.actions import ActionContext, ActionResult, run_action
from fex.core.config import Config
from fex.core.llm_parser import LlmParser
from fex.core.parser import UNKNOWN

log = logging.getLogger(__name__)

DID_NOT_GET_THAT = "I didn't get that"


class _CommandTask(QRunnable):
    def __init__(self, runner: "CommandRunner", text: str) -> None:
        super().__init__()
        self._runner = runner
        self._text = text

    def run(self) -> None:  # executed on a worker thread
        result = self._runner.execute(self._text)
        self._runner.task_finished.emit(result)


class CommandRunner(QObject):
    """Turns command text into an ActionResult, off the UI thread."""

    completed = pyqtSignal(object)  # ActionResult, always emitted on the UI thread
    task_finished = pyqtSignal(object)  # internal, emitted on the worker thread

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.context = ActionContext(config=config)
        self.parser = LlmParser(config)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        # Bouncing through a slot on self (which lives on the UI thread) turns the
        # worker's emission into a queued call, so `completed` is always safe for UI.
        self.task_finished.connect(self._on_task_finished)

    def _on_task_finished(self, result: ActionResult) -> None:
        self.completed.emit(result)

    def submit(self, text: str) -> None:
        self._pool.start(_CommandTask(self, text))

    def execute(self, text: str) -> ActionResult:
        """Parse and run one command. Called on a worker thread; never raises."""
        if self.context.config.stt.log_transcripts:
            log.info("pipeline raw: %r", text)
        else:
            log.info("pipeline raw hidden (%d words)", len((text or "").split()))
        try:
            command = self.parser.parse(text)
        except Exception as exc:
            log.error("pipeline gemini error: %s: %s", type(exc).__name__, exc)
            result = ActionResult.failure(DID_NOT_GET_THAT)
            log.info("pipeline result: ok=%s message=%r", result.ok, result.message)
            return result

        if command.action == UNKNOWN or not command.argument:
            result = ActionResult.failure(DID_NOT_GET_THAT)
            log.info("pipeline result: ok=%s message=%r", result.ok, result.message)
            return result

        log.info("Running %s(%r) from %s", command.action, command.argument, command.source)
        result = run_action(command.action, command.argument, self.context)
        log.info("pipeline result: ok=%s message=%r", result.ok, result.message)
        return result

    def wait_for_done(self, timeout_ms: int = 15000) -> bool:
        """Block until queued commands finish. Used by tests and by shutdown."""
        return self._pool.waitForDone(timeout_ms)

    def shutdown(self, timeout_ms: int = 3000) -> None:
        self._pool.waitForDone(timeout_ms)
