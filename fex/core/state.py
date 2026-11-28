"""FEX state machine.

SLEEPING -> WAKING -> LISTENING -> WORKING -> DONE -> SLEEPING

The machine owns the timers for every timed transition so the UI only has to
react to `state_changed`. Illegal transitions are logged and ignored rather
than raised, so a confused caller can never crash the app.
"""

from __future__ import annotations

import logging
import time
from enum import Enum, auto

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from fex.core.config import Timeouts

log = logging.getLogger(__name__)


class State(Enum):
    SLEEPING = auto()
    WAKING = auto()
    LISTENING = auto()
    WORKING = auto()
    DONE = auto()


SPRITE_FOR_STATE: dict[State, str] = {
    State.SLEEPING: "sleeping",
    State.WAKING: "stretching",
    State.LISTENING: "listening",
    State.WORKING: "listening",
    State.DONE: "happy",
}

ALLOWED_TRANSITIONS: dict[State, frozenset[State]] = {
    State.SLEEPING: frozenset({State.WAKING}),
    State.WAKING: frozenset({State.LISTENING, State.SLEEPING}),
    State.LISTENING: frozenset({State.WORKING, State.SLEEPING}),
    State.WORKING: frozenset({State.DONE, State.SLEEPING}),
    State.DONE: frozenset({State.SLEEPING}),
}


class StateMachine(QObject):
    """Drives FEX through the wake/listen/work cycle."""

    state_changed = pyqtSignal(object)  # State
    command_requested = pyqtSignal(str)  # heard command text

    def __init__(self, timeouts: Timeouts, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timeouts = timeouts
        self._state = State.SLEEPING
        self._waking_started = 0.0
        self._waking_held = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)

    @property
    def state(self) -> State:
        return self._state

    @property
    def sprite_name(self) -> str:
        return SPRITE_FOR_STATE[self._state]

    # Inputs

    def wake(self) -> None:
        """Called when the wake word is heard (or simulated)."""
        self._transition(State.WAKING)

    def heard_command(self, text: str) -> None:
        """Called with the single command captured while LISTENING."""
        if self._state is not State.LISTENING:
            log.debug("Ignoring command %r received in state %s", text, self._state.name)
            return
        if self._transition(State.WORKING):
            self.command_requested.emit(text)

    def command_finished(self) -> None:
        """Called once an action has finished executing."""
        self._transition(State.DONE)

    def keep_listening(self) -> None:
        """Restart the listening countdown, so typing a command never times out."""
        if self._state is State.LISTENING:
            self._timer.start(max(0, self._timeouts.listening_ms))

    def hold_listening(self, active: bool) -> None:
        """Pause the listening countdown while voice capture is in progress."""
        if self._state is not State.LISTENING:
            return
        if active:
            self._timer.stop()
        else:
            self.keep_listening()

    def hold_waking(self, held: bool) -> None:
        """Keep FEX stretching until the wake meow has finished.

        The stretch still lasts at least waking_ms. Recording, and the
        listening timeout, begin only once the hold is released.
        """
        if self._state is not State.WAKING:
            return
        if held:
            self._waking_held = True
            self._timer.stop()
            return

        self._waking_held = False
        elapsed_ms = int((time.monotonic() - self._waking_started) * 1000)
        remaining = self._timeouts.waking_ms - elapsed_ms
        if remaining <= 0:
            self._leave_waking()
        else:
            self._start_timer(remaining, self._leave_waking)

    def sleep(self) -> None:
        """Force FEX back to sleep, e.g. after an error."""
        if self._state is not State.SLEEPING:
            self._transition(State.SLEEPING)

    # Transitions

    def _transition(self, target: State) -> bool:
        if target not in ALLOWED_TRANSITIONS[self._state]:
            log.warning("Rejected transition %s -> %s", self._state.name, target.name)
            return False

        log.info("State %s -> %s", self._state.name, target.name)
        self._state = target
        self._timer.stop()
        if target is State.WAKING:
            self._waking_started = time.monotonic()
            self._waking_held = False
        self._arm_timer_for(target)
        self.state_changed.emit(target)
        return True

    def _arm_timer_for(self, state: State) -> None:
        """Schedule the automatic exit from timed states."""
        if state is State.WAKING:
            self._start_timer(self._timeouts.waking_ms, self._leave_waking)
        elif state is State.LISTENING:
            self._start_timer(self._timeouts.listening_ms, self._listening_timed_out)
        elif state is State.DONE:
            self._start_timer(self._timeouts.done_ms, self.sleep)

    def _start_timer(self, interval_ms: int, slot) -> None:
        try:
            self._timer.timeout.disconnect()
        except TypeError:
            pass  # nothing connected yet
        self._timer.timeout.connect(slot)
        self._timer.start(max(0, interval_ms))

    def _leave_waking(self) -> None:
        if self._state is State.WAKING and not self._waking_held:
            self._transition(State.LISTENING)

    def _listening_timed_out(self) -> None:
        if self._state is State.LISTENING:
            log.info("No command heard in %d ms, going back to sleep", self._timeouts.listening_ms)
            self._transition(State.SLEEPING)
