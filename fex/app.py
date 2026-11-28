"""QApplication setup: wires the config, state machine, window, voice and tray."""

from __future__ import annotations

import logging
import threading

from dotenv import load_dotenv
from PyQt6.QtCore import QLockFile, QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from fex.actions.base import ActionResult
from fex.actions.play_song import update_yt_dlp
from fex.audio.sounds import SoundPlayer
from fex.core.autostart import disable as disable_autostart
from fex.core.autostart import enable as enable_autostart
from fex.core.autostart import is_enabled as autostart_enabled
from fex.core.config import Config, load_config
from fex.core.log import setup_logging
from fex.core.runner import CommandRunner
from fex.core.state import State, StateMachine
from fex.ui.results import FileResultsWindow
from fex.ui.window import FexWindow
from fex.voice.hotkey import HotkeyListener
from fex.voice.listener import LOADING_MESSAGE, VoiceListener
from fex.voice.wake_listener import WakeWordListener

log = logging.getLogger(__name__)

# Quiet gap after a meow before the microphone is allowed to hear again.
MEOW_TAIL_MS = 150


def _build_tray(
    config: Config,
    window: FexWindow,
    machine: StateMachine,
    on_mute_toggled,
    on_meow_toggled,
    on_update_ytdlp,
) -> QSystemTrayIcon:
    tray = QSystemTrayIcon(QIcon(str(config.sprite_path("happy"))))
    tray.setToolTip("FEX")

    menu = QMenu()
    menu.addAction(f'Wake FEX ({config.voice.hotkey.upper()})', machine.wake)
    mute = menu.addAction("Mute microphone")
    mute.setCheckable(True)
    mute.toggled.connect(on_mute_toggled)
    meow = menu.addAction("Meow sounds")
    meow.setCheckable(True)
    meow.setChecked(config.sounds.enabled)
    meow.toggled.connect(on_meow_toggled)
    start_with_windows = menu.addAction("Start with Windows")
    start_with_windows.setCheckable(True)

    def refresh_autostart() -> None:
        start_with_windows.blockSignals(True)
        start_with_windows.setChecked(autostart_enabled())
        start_with_windows.blockSignals(False)

    def on_autostart(checked: bool) -> None:
        try:
            if checked:
                enable_autostart()
            else:
                disable_autostart()
            log.info("Start with Windows %s", "on" if checked else "off")
        except OSError:
            log.exception("Could not change Start with Windows")
            refresh_autostart()

    menu.aboutToShow.connect(refresh_autostart)
    start_with_windows.toggled.connect(on_autostart)
    menu.addSeparator()
    menu.addAction("Update yt-dlp", on_update_ytdlp)
    menu.addAction("Show FEX", window.show)
    menu.addAction("Hide FEX", window.hide)
    menu.addSeparator()
    menu.addAction("Quit", QApplication.quit)
    tray.setContextMenu(menu)
    tray.mute_action = mute  # keep a handle for the caller

    tray.activated.connect(
        lambda reason: window.show()
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick
        else None
    )
    tray.show()
    return tray


def run(autostart: bool = False) -> int:
    config = load_config()
    load_dotenv(config.root / ".env")
    setup_logging(config.log_path)
    log.info("Starting FEX")

    app = QApplication([])
    app.setApplicationName("FEX")
    app.setQuitOnLastWindowClosed(False)

    instance_lock = QLockFile(str(config.log_path.parent / "fex.instance.lock"))
    if not instance_lock.tryLock(0):
        log.info("FEX is already running; this launch is exiting")
        return 0
    app.instance_lock = instance_lock  # released when the process exits

    # Parenting these to `app` means Qt owns them for the whole process life, so
    # a worker thread can never emit into an object Python has already collected.
    machine = StateMachine(config.timeouts, parent=app)
    window = FexWindow(config)
    runner = CommandRunner(config, parent=app)
    results = FileResultsWindow()
    services: dict = {}

    def on_state(state: State) -> None:
        """Only one thing may hold the microphone, so hand it over by state.

        SLEEPING: the wake word detector listens, unless a meow is still playing.
        LISTENING: the command recorder takes over. That state is reached only
        after the wake meow has finished, so the recording never contains it.
        """
        voice = services.get("voice")
        wake_word = services.get("wake_word")
        sounds = services.get("sounds")
        if voice is None or wake_word is None or sounds is None:
            return
        if state is State.LISTENING:
            wake_word.pause()
            machine.hold_listening(True)  # the typing countdown waits for the mic
            voice.start_capture()
            return

        voice.cancel()
        if state is State.SLEEPING and not sounds.is_playing and not wake_word.muted:
            wake_word.resume()
        else:
            wake_word.pause()

    def on_meow(state: State) -> None:
        """Meows come only from state changes, nowhere else."""
        sounds = services.get("sounds")
        if sounds is None:
            return
        if state is State.WAKING:
            machine.hold_waking(True)
            sounds.play_wake()
        elif state is State.WORKING:
            sounds.play_task()

    def resume_wake_word() -> None:
        """Open the microphone again once a meow, and its tail, have ended."""
        sounds = services.get("sounds")
        wake_word = services.get("wake_word")
        if sounds is None or wake_word is None:
            return
        if sounds.is_playing or wake_word.muted or machine.state is not State.SLEEPING:
            return
        wake_word.resume()

    def on_playing(playing: bool) -> None:
        wake_word = services.get("wake_word")
        if wake_word is None:
            return
        if playing:
            wake_word.pause()
        else:
            QTimer.singleShot(MEOW_TAIL_MS, resume_wake_word)

    def on_mute_toggled(muted: bool) -> None:
        wake_word = services.get("wake_word")
        sounds = services.get("sounds")
        voice = services.get("voice")
        if wake_word is None or sounds is None or voice is None:
            return
        wake_word.set_muted(muted)
        window.set_muted(muted)
        if muted:
            voice.cancel()
            window.say("microphone muted")
        else:
            window.say("microphone on")
            if machine.state is State.SLEEPING and not sounds.is_playing:
                wake_word.resume()

    def on_recognized(text: str) -> None:
        if config.stt.log_transcripts:
            log.info("Heard %r", text)
        else:
            log.info("Heard a command (%d words)", len(text.split()))
        window.say(f'"{text}"')
        machine.hold_listening(False)
        machine.heard_command(text)

    def on_voice_failed(message: str) -> None:
        """Voice could not help; leave the typed box open for the usual timeout."""
        log.info("Voice unavailable: %s", message)
        window.say(message)
        machine.hold_listening(False)

    def on_typed(text: str) -> None:
        voice = services.get("voice")
        if voice is not None:
            voice.cancel()
        machine.heard_command(text)

    def on_result(result: ActionResult) -> None:
        """Present whatever the action produced, then finish the command."""
        log.info("Action result: ok=%s message=%s", result.ok, result.message)
        window.say(result.message)
        if result.files:
            results.show_results(result.message, result.files, window.frameGeometry())
        machine.command_finished()

    machine.state_changed.connect(window.show_state)
    machine.state_changed.connect(on_state)
    machine.state_changed.connect(on_meow)
    machine.command_requested.connect(runner.submit)
    runner.completed.connect(on_result)

    window.command_entered.connect(on_typed)
    window.typing.connect(machine.keep_listening)
    window.sleep_requested.connect(machine.sleep)
    window.quit_requested.connect(app.quit)

    def start_speech_and_audio() -> None:
        """Load the microphone, wake word and meow sounds. Once only."""
        if services.get("ready"):
            return
        voice = VoiceListener(config, parent=app)
        hotkey = HotkeyListener(config, parent=app)
        wake_word = WakeWordListener(config, parent=app)
        sounds = SoundPlayer(config, parent=app)
        services.update(voice=voice, hotkey=hotkey, wake_word=wake_word, sounds=sounds, ready=True)

        def on_meow_toggled(on: bool) -> None:
            sounds.set_muted(not on)
            log.info("Meow sounds %s", "on" if on else "off")

        class _UpdateNotice(QObject):
            finished = pyqtSignal(str)

        notice = _UpdateNotice(app)
        notice.finished.connect(window.say)
        app.ytdlp_notice = notice

        def on_update_ytdlp() -> None:
            window.say("Updating yt-dlp...")

            def work() -> None:
                notice.finished.emit(update_yt_dlp())

            threading.Thread(target=work, name="fex-ytdlp-update", daemon=True).start()

        sounds.wake_finished.connect(
            lambda: QTimer.singleShot(MEOW_TAIL_MS, lambda: machine.hold_waking(False))
        )
        sounds.playing_changed.connect(on_playing)
        voice.model_loading.connect(lambda: window.say(LOADING_MESSAGE))
        voice.recognized.connect(on_recognized)
        voice.failed.connect(on_voice_failed)
        wake_word.detected.connect(machine.wake)
        wake_word.failed.connect(on_voice_failed)
        hotkey.pressed.connect(machine.wake)
        window.wake_requested.connect(machine.wake)
        app.aboutToQuit.connect(voice.cancel)
        app.aboutToQuit.connect(wake_word.pause)

        tray = _build_tray(
            config, window, machine, on_mute_toggled, on_meow_toggled, on_update_ytdlp
        )
        app.tray = tray  # keep a reference so the icon is not garbage collected

        hotkey.start()
        voice.preload()  # downloads the model on first run, in the background
        wake_word.resume()  # FEX starts asleep, so start listening for his name
        log.info("Speech and audio are ready")

    window.show()
    window.raise_()
    window.activateWindow()
    window.setFocus()
    window.show_state(State.SLEEPING)

    delay = config.autostart_delay_seconds if autostart else 0
    if delay > 0:
        log.info("Waiting %s seconds before speech and audio", delay)
        window.say("starting up...", duration_ms=delay * 1000)
        QTimer.singleShot(delay * 1000, start_speech_and_audio)
    else:
        start_speech_and_audio()

    exit_code = app.exec()

    # Stop every background worker before run()'s locals go out of scope,
    # otherwise a late worker touches a Qt object that no longer exists.
    log.info("Shutting down")
    hotkey = services.get("hotkey")
    wake_word = services.get("wake_word")
    voice = services.get("voice")
    if hotkey is not None:
        hotkey.stop()
    if wake_word is not None:
        wake_word.stop()
    if voice is not None:
        voice.shutdown()
    sounds = services.get("sounds")
    if sounds is not None:
        sounds.stop()
    runner.shutdown()
    log.info("FEX stopped")
    logging.shutdown()
    return exit_code
