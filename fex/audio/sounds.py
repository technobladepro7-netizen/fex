"""Meow playback.

QSoundEffect only plays WAV, so the mp3 goes through QMediaPlayer. Both cues
currently share one file, but each has its own player and config path so they
can diverge later. A missing or unreadable file is logged and skipped.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

from fex.core.config import Config

log = logging.getLogger(__name__)


@dataclass
class _Clip:
    player: QMediaPlayer
    output: QAudioOutput
    path: Path
    available: bool


class SoundPlayer(QObject):
    """Plays the wake meow and the task meow."""

    wake_finished = pyqtSignal()
    playing_changed = pyqtSignal(bool)

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._muted = not config.sounds.enabled
        self._volume = _clamp(config.sounds.volume)
        self._playing = False
        self._wake_pending = False

        self._wake = self._load(config, config.sounds.wake_file, "wake")
        self._task = self._load(config, config.sounds.task_file, "task")
        self._wake.player.mediaStatusChanged.connect(self._on_wake_status)
        self._wake.player.errorOccurred.connect(self._on_wake_error)
        self._wake.player.playbackStateChanged.connect(self._refresh_playing)
        self._task.player.playbackStateChanged.connect(self._refresh_playing)
        self._task.player.errorOccurred.connect(self._on_task_error)

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def muted(self) -> bool:
        return self._muted

    def play_wake(self) -> None:
        """Meow when FEX is called. `wake_finished` always follows, even on failure."""
        self._wake_pending = True
        if not self._start(self._wake, "wake"):
            self._release_wake()

    def play_task(self) -> None:
        """Meow once the command is in hand, before the action runs."""
        self._start(self._task, "task")

    def stop(self) -> None:
        """Stop playback so the media service does not outlive the app."""
        self._wake_pending = False
        self._wake.player.stop()
        self._task.player.stop()
        self._playing = False

    def set_volume(self, volume: float) -> None:
        self._volume = _clamp(volume)
        self._wake.output.setVolume(self._volume)
        self._task.output.setVolume(self._volume)

    def set_muted(self, muted: bool) -> None:
        """Silence both cues. Stopping a wake meow still releases the gate."""
        self._muted = muted
        self._wake.output.setMuted(muted)
        self._task.output.setMuted(muted)
        if not muted:
            return
        was_waiting = self._wake_pending
        self._wake.player.stop()
        self._task.player.stop()
        self._refresh_playing()
        if was_waiting:
            self._release_wake()

    # Internals

    def _load(self, config: Config, configured: str, label: str) -> _Clip:
        path = _resolve(config.root, configured)
        output = QAudioOutput(self)
        output.setVolume(self._volume)
        output.setMuted(self._muted)
        player = QMediaPlayer(self)
        player.setAudioOutput(output)

        if not path.is_file():
            log.warning("Sound file for %s is missing: %s", label, path)
            return _Clip(player, output, path, False)

        player.setSource(QUrl.fromLocalFile(str(path)))
        log.info("Preloaded %s sound %s", label, path)
        return _Clip(player, output, path, True)

    def _start(self, clip: _Clip, label: str) -> bool:
        if self._muted:
            log.info("Skipping %s meow, sounds are off", label)
            return False
        if not clip.available:
            return False
        # Restart from the beginning if this cue is already playing.
        clip.player.setPosition(0)
        clip.player.play()
        log.info("Playing %s meow", label)
        self._refresh_playing()
        return True

    def _on_wake_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            log.info("Wake meow finished")
            self._release_wake()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            log.warning("Wake sound could not be decoded: %s", self._wake.path)
            self._release_wake()

    def _on_wake_error(self, _error: QMediaPlayer.Error, message: str) -> None:
        log.warning("Wake sound failed: %s", message)
        self._release_wake()

    def _on_task_error(self, _error: QMediaPlayer.Error, message: str) -> None:
        log.warning("Task sound failed: %s", message)

    def _release_wake(self) -> None:
        if not self._wake_pending:
            return
        self._wake_pending = False
        self.wake_finished.emit()

    def _refresh_playing(self, *_args) -> None:
        playing = any(
            clip.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
            for clip in (self._wake, self._task)
        )
        if playing == self._playing:
            return
        self._playing = playing
        self.playing_changed.emit(playing)


def _resolve(root: Path, configured: str) -> Path:
    path = Path(configured)
    if not path.is_absolute():
        path = root / path
    return path


def _clamp(volume: float) -> float:
    return max(0.0, min(1.0, float(volume)))
