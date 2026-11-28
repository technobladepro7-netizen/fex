"""The FEX window: a frameless, transparent, always-on-top sprite you can drag.

Owns the two small satellite windows that follow him around: the speech bubble
and the command input box.
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent, QPixmap
from PyQt6.QtWidgets import QLabel, QMenu, QWidget

from fex.core.autostart import disable as disable_autostart
from fex.core.autostart import enable as enable_autostart
from fex.core.autostart import is_enabled as autostart_enabled
from fex.core.config import Config
from fex.core.state import SPRITE_FOR_STATE, State
from fex.ui.bubble import SpeechBubble
from fex.ui.command_input import CommandInput
from fex.ui.mic_badge import MicOffBadge

log = logging.getLogger(__name__)


class FexWindow(QWidget):
    """Shows the current sprite and turns user input into wake/command signals."""

    wake_requested = pyqtSignal()
    command_entered = pyqtSignal(str)
    sleep_requested = pyqtSignal()
    typing = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self, config: Config) -> None:
        super().__init__()
        self._config = config
        self._drag_offset: QPoint | None = None
        self._pixmaps: dict[str, QPixmap] = {}

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("FEX")
        self.setFixedSize(config.sprite_size, config.sprite_size)

        self._label = QLabel(self)
        self._label.setGeometry(0, 0, config.sprite_size, config.sprite_size)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._badge = MicOffBadge(self)
        self._badge.move(config.sprite_size - self._badge.width() - 2, 2)

        self._bubble = SpeechBubble()
        self._input = CommandInput(config.ui.input_width, placeholder="type a command, Esc to cancel")
        self._input.submitted.connect(self.command_entered.emit)
        self._input.dismissed.connect(self.sleep_requested.emit)
        self._input.typing.connect(self.typing.emit)

        self._load_sprites()
        self._place_window()
        self.show_state(State.SLEEPING)

    # Sprites

    def _load_sprites(self) -> None:
        """Pre-scale every sprite with nearest-neighbour to keep the pixels crisp."""
        size = self._config.sprite_size
        for name in set(SPRITE_FOR_STATE.values()):
            path = self._config.sprite_path(name)
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                log.error("Could not load sprite %s", path)
                continue
            self._pixmaps[name] = pixmap.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )

    def show_state(self, state: State) -> None:
        pixmap = self._pixmaps.get(SPRITE_FOR_STATE[state])
        if pixmap is None:
            self._label.setText("FEX")
        else:
            self._label.setPixmap(pixmap)
        self.setToolTip(f"FEX: {state.name.lower()}")

        if state is State.LISTENING:
            self._sync_satellites()
            self._input.open()
        else:
            self._input.close_input()

    def set_muted(self, muted: bool) -> None:
        """Show or hide the mic-off badge in FEX's corner."""
        self._badge.setVisible(muted)
        self._badge.raise_()

    def say(self, text: str, duration_ms: int | None = None) -> None:
        """Show a short message in the speech bubble above FEX."""
        self._sync_satellites()
        self._bubble.say(text, self._config.ui.bubble_ms if duration_ms is None else duration_ms)

    # Placement

    def _place_window(self) -> None:
        if self._config.start_position is not None:
            self.move(*self._config.start_position)
            return
        screen = self.screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        margin = 24
        self.move(
            area.right() - self.width() - margin,
            area.bottom() - self.height() - margin,
        )

    def _sync_satellites(self) -> None:
        """Keep the bubble and input glued to FEX wherever he is."""
        frame = self.frameGeometry()
        self._bubble.set_anchor(QPoint(frame.center().x(), frame.top()))
        self._input.set_anchor(frame)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._sync_satellites()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._bubble.hide()
        self._input.close_input()

    # Input

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.wake_requested.emit()
            event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space:
            self.wake_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.addAction(f'Wake FEX (say "{self._config.assistant_name}")', self.wake_requested.emit)
        start_with_windows = menu.addAction("Start with Windows")
        start_with_windows.setCheckable(True)
        start_with_windows.setChecked(autostart_enabled())
        start_with_windows.toggled.connect(self._set_autostart)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_requested.emit)
        menu.exec(event.globalPos())

    def _set_autostart(self, enabled: bool) -> None:
        try:
            if enabled:
                enable_autostart()
            else:
                disable_autostart()
        except OSError:
            log.exception("Could not change Start with Windows")
