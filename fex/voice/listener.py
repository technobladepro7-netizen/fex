"""Qt bridge for the speech engine.

Recording, model loading and transcription all happen on a worker thread. The
UI only ever sees signals, and those signals are always delivered on the UI
thread (every emission is bounced through a slot on this object).
"""

from __future__ import annotations

import logging
import threading

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot

from fex.core.config import Config
from fex.voice.cloud_stt import GroqTranscriber, is_hint_echo
from fex.voice.speech import NoMicrophoneError, SpeechEngine, list_input_devices

log = logging.getLogger(__name__)

LOADING_MESSAGE = "loading voice model..."
NO_MIC_MESSAGE = "no microphone found, type instead"
NOT_HEARD_MESSAGE = "I couldn't hear you"


class _Job(QRunnable):
    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        self._fn()


class VoiceListener(QObject):
    """Captures one spoken command per request."""

    model_loading = pyqtSignal()
    model_ready = pyqtSignal()
    recognized = pyqtSignal(str)
    failed = pyqtSignal(str)

    # Emitted on the worker thread, forwarded by the slots below.
    _worker_model_loading = pyqtSignal()
    _worker_model_ready = pyqtSignal()
    _worker_recognized = pyqtSignal(str)
    _worker_failed = pyqtSignal(str)

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._engine = SpeechEngine(config.voice, config.audio)
        self._groq = GroqTranscriber(config)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)  # one microphone, one job at a time
        self._cancel = threading.Event()
        self._busy = threading.Lock()
        self._available: bool | None = None

        # Workers emit the private signals. Because these slots are methods of
        # self (which lives on the UI thread), Qt queues them, so the public
        # signals are always emitted on the UI thread. Forwarding to
        # `signal.emit` instead of a real slot does not survive the thread hop.
        self._worker_model_loading.connect(self._forward_model_loading)
        self._worker_model_ready.connect(self._forward_model_ready)
        self._worker_recognized.connect(self._forward_recognized)
        self._worker_failed.connect(self._forward_failed)

    @pyqtSlot()
    def _forward_model_loading(self) -> None:
        self.model_loading.emit()

    @pyqtSlot()
    def _forward_model_ready(self) -> None:
        self.model_ready.emit()

    @pyqtSlot(str)
    def _forward_recognized(self, text: str) -> None:
        self.recognized.emit(text)

    @pyqtSlot(str)
    def _forward_failed(self, message: str) -> None:
        self.failed.emit(message)

    # State

    @property
    def enabled(self) -> bool:
        return self._config.voice.enabled

    def microphone_available(self) -> bool:
        """Cached check, so we do not re-query PortAudio on every wake."""
        if self._available is None:
            try:
                self._available = bool(list_input_devices())
            except Exception:
                log.exception("Could not query audio devices")
                self._available = False
            if not self._available:
                log.warning("No microphone detected, voice input is off")
        return self._available

    # Jobs

    def preload(self) -> None:
        """Load the model in the background so the first wake is not slow."""
        if not self.enabled or not self.microphone_available():
            return
        self._pool.start(_Job(self._do_preload))

    def _do_preload(self) -> None:
        if self._engine.model_ready:
            return
        with self._busy:
            try:
                self._worker_model_loading.emit()
                self._engine.prepare()
                self._worker_model_ready.emit()
            except Exception as exc:
                log.exception("Could not load the voice model")
                self._worker_failed.emit(f"voice model failed: {exc}")

    def start_capture(self) -> None:
        """Record and transcribe one command."""
        if not self.enabled:
            return
        if not self.microphone_available():
            self._worker_failed.emit(NO_MIC_MESSAGE)
            return
        self._cancel.clear()
        self._pool.start(_Job(self._do_capture))

    def _do_capture(self) -> None:
        with self._busy:
            try:
                if not self._engine.model_ready:
                    self._worker_model_loading.emit()
                    self._engine.prepare()
                    self._worker_model_ready.emit()

                if self._cancel.is_set():
                    return

                audio = self._engine.recorder.record(cancelled=self._cancel.is_set)
                if self._cancel.is_set():
                    log.info("Discarding speech result, capture was cancelled")
                    return
                if audio is None:
                    self._worker_failed.emit(NOT_HEARD_MESSAGE)
                    return

                text = self._transcribe(audio)
                if self._cancel.is_set():
                    log.info("Discarding speech result, capture was cancelled")
                    return
                if not text:
                    self._worker_failed.emit(NOT_HEARD_MESSAGE)
                    return
                self._worker_recognized.emit(text)
            except NoMicrophoneError:
                self._available = False
                self._worker_failed.emit(NO_MIC_MESSAGE)
            except Exception as exc:
                log.exception("Voice capture failed")
                self._worker_failed.emit(f"voice error: {exc}")

    def _transcribe(self, audio) -> str:
        """Groq first when selected. Empty string means there was no command."""
        show = self._config.stt.log_transcripts
        if self._config.stt.provider == "groq":
            result = self._groq.transcribe(audio, self._config.voice.sample_rate)
            if result.text is not None:
                return result.text
            log.info("Falling back to local speech (%s)", result.reason)
        elif self._config.stt.provider != "local":
            log.warning("Unknown stt.provider %r, using local speech", self._config.stt.provider)

        text = self._engine.transcriber.transcribe(audio, log_text=show)
        if is_hint_echo(text, self._config.stt.prompt_phrases):
            log.info("Local transcript looked like the hint prompt, ignoring it")
            return ""
        return text

    def cancel(self) -> None:
        """Stop any capture in progress, e.g. because a command was typed."""
        self._cancel.set()

    def shutdown(self, timeout_ms: int = 3000) -> None:
        """Cancel and wait, so no worker outlives the objects it talks to."""
        self.cancel()
        self._pool.waitForDone(timeout_ms)
