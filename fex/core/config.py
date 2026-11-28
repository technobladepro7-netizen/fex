"""Configuration loading for FEX.

Reads config.json from the project root and falls back to defaults for
anything missing or malformed, so a bad config never stops FEX from starting.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


def _project_root() -> Path:
    """Folder that holds main.py, or the exe when FEX is packaged."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _project_root()

CONFIG_FILENAME = "config.json"

DEFAULT_STT_PHRASES = (
    "Valorant kholo",
    "Spotify chalao",
    "Shape of You play karo",
    "mera CV dhoondo",
    "Chrome open karo",
)

DEFAULT_SEARCH_DIRS = [
    "%USERPROFILE%\\Desktop",
    "%USERPROFILE%\\Documents",
    "%USERPROFILE%\\Downloads",
    "%USERPROFILE%\\Pictures",
    "%USERPROFILE%\\Videos",
]

DEFAULTS: dict = {
    "assistant_name": "FEX",
    "autostart_delay_seconds": 10,
    "sprite_size": 180,
    "always_on_top": True,
    "start_position": None,
    "timeouts": {
        "waking_ms": 1200,
        "listening_ms": 10000,
        "done_ms": 1500,
        "work_ms": 600,
    },
    "ui": {
        "bubble_ms": 4500,
        "input_width": 280,
    },
    "audio": {
        "input_device": None,
        "max_gain": 10,
        "target_peak": 0.3,
        "vad_aggressiveness": 1,
        "vad_floor": 0.004,
        "silence_end_seconds": 1.5,
        "pre_roll_seconds": 0.4,
        "gate_ratio": 3,
    },
    "voice": {
        "enabled": True,
        "model": "vosk-model-small-en-us-0.15",
        "language": "en-us",
        "sample_rate": 16000,
        "input_device": None,
        "silence_ms": 1200,
        "max_record_s": 10,
        "speech_start_timeout_s": 6,
        "vad_threshold": 0.02,
        "hotkey": "f9",
    },
    "wake_word": {
        "enabled": True,
        "engine": "vosk",
        "model": "",
        "variants": [
            "fex",
            "hey fex",
            "fax",
            "fix",
            "flex",
            "facts",
            "fecks",
            "feks",
            "effects",
            "hey facts",
            "hey fix",
        ],
        "sensitivity": 0.5,
        "cooldown_s": 2,
    },
    "stt": {
        "provider": "groq",
        "model": "whisper-large-v3",
        "temperature": 0,
        "silence_peak": 0.003,
        "daily_warn_at": 1800,
        "log_transcripts": True,
        "prompt_phrases": list(DEFAULT_STT_PHRASES),
    },
    "sounds": {
        "enabled": True,
        "volume": 0.8,
        "wake_file": "assets/sounds/meow.mp3",
        "task_file": "assets/sounds/meow.mp3",
    },
    "llm": {
        "enabled": True,
        "model": "gemini-2.5-flash",
        "timeout_s": 6,
        "cache_size": 128,
    },
    "search": {
        "engine_url": "https://www.google.com/search?q={query}",
        "max_results": 8,
        "fuzzy_threshold": 70,
        "max_depth": 4,
    },
    "search_dirs": DEFAULT_SEARCH_DIRS,
    "app_paths": {},
    "log_file": "logs/fex.log",
}


def expand(value: str) -> str:
    """Expand %VARS% and ~ in a configured path."""
    return os.path.expanduser(os.path.expandvars(value))


@dataclass(frozen=True)
class Timeouts:
    waking_ms: int = 1200
    listening_ms: int = 10000
    done_ms: int = 1500
    work_ms: int = 600


@dataclass(frozen=True)
class UiSettings:
    bubble_ms: int = 4500
    input_width: int = 280


@dataclass(frozen=True)
class AudioSettings:
    input_device: int | str | None = None
    max_gain: float = 10.0
    target_peak: float = 0.3
    vad_aggressiveness: int = 1
    vad_floor: float = 0.004
    silence_end_seconds: float = 1.5
    pre_roll_seconds: float = 0.4
    gate_ratio: float = 3.0

    def vad_threshold(self) -> float:
        """1 is the most sensitive. Higher numbers demand a louder voice."""
        return self.vad_floor * max(1, self.vad_aggressiveness)


@dataclass(frozen=True)
class VoiceSettings:
    enabled: bool = True
    model: str = "vosk-model-small-en-us-0.15"
    language: str = "en-us"
    sample_rate: int = 16000
    input_device: int | str | None = None
    silence_ms: int = 1200
    max_record_s: float = 10.0
    speech_start_timeout_s: float = 6.0
    vad_threshold: float = 0.02
    hotkey: str = "f9"


@dataclass(frozen=True)
class WakeWordSettings:
    enabled: bool = True
    engine: str = "vosk"
    model: str = ""  # blank means reuse voice.model
    variants: tuple[str, ...] = (
        "fex",
        "hey fex",
        "fax",
        "fix",
        "flex",
        "facts",
        "fecks",
        "feks",
        "effects",
        "hey facts",
        "hey fix",
    )
    sensitivity: float = 0.5
    cooldown_s: float = 2.0


@dataclass(frozen=True)
class SttSettings:
    provider: str = "groq"
    model: str = "whisper-large-v3"
    temperature: float = 0.0
    silence_peak: float = 0.003
    daily_warn_at: int = 1800
    log_transcripts: bool = True
    prompt_phrases: tuple[str, ...] = DEFAULT_STT_PHRASES

    @property
    def prompt(self) -> str:
        return ", ".join(self.prompt_phrases)


@dataclass(frozen=True)
class SoundSettings:
    enabled: bool = True
    volume: float = 0.8
    wake_file: str = "assets/sounds/meow.mp3"
    task_file: str = "assets/sounds/meow.mp3"


@dataclass(frozen=True)
class LlmSettings:
    enabled: bool = True
    model: str = "gemini-2.5-flash"
    timeout_s: float = 6.0
    cache_size: int = 128

    @property
    def timeout_ms(self) -> int:
        return int(self.timeout_s * 1000)


@dataclass(frozen=True)
class SearchSettings:
    engine_url: str = "https://www.google.com/search?q={query}"
    max_results: int = 8
    fuzzy_threshold: int = 70
    max_depth: int = 4


@dataclass(frozen=True)
class Config:
    root: Path = PROJECT_ROOT
    assistant_name: str = "FEX"
    autostart_delay_seconds: int = 10
    sprite_size: int = 180
    always_on_top: bool = True
    start_position: tuple[int, int] | None = None
    timeouts: Timeouts = field(default_factory=Timeouts)
    ui: UiSettings = field(default_factory=UiSettings)
    audio: AudioSettings = field(default_factory=AudioSettings)
    voice: VoiceSettings = field(default_factory=VoiceSettings)
    wake_word: WakeWordSettings = field(default_factory=WakeWordSettings)
    sounds: SoundSettings = field(default_factory=SoundSettings)
    stt: SttSettings = field(default_factory=SttSettings)
    llm: LlmSettings = field(default_factory=LlmSettings)
    search: SearchSettings = field(default_factory=SearchSettings)
    search_dirs: tuple[str, ...] = tuple(DEFAULT_SEARCH_DIRS)
    app_paths: dict[str, str | list[str]] = field(default_factory=dict)
    log_file: str = "logs/fex.log"

    @property
    def sprite_dir(self) -> Path:
        return self.root / "assets" / "sprites"

    def sprite_path(self, name: str) -> Path:
        return self.sprite_dir / f"{name}.png"

    @property
    def log_path(self) -> Path:
        return self.root / self.log_file

    @property
    def config_path(self) -> Path:
        return self.root / CONFIG_FILENAME

    def resolved_search_dirs(self) -> list[Path]:
        """Configured search roots that actually exist on this machine."""
        found = []
        for entry in self.search_dirs:
            path = Path(expand(entry))
            if path.is_dir():
                found.append(path)
            else:
                log.debug("Skipping missing search dir %s", path)
        return found


def _merge(defaults: dict, loaded: dict) -> dict:
    merged = dict(defaults)
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(root: Path = PROJECT_ROOT) -> Config:
    """Load config.json, falling back to defaults on any problem."""
    path = root / CONFIG_FILENAME
    data = DEFAULTS
    try:
        with path.open(encoding="utf-8") as handle:
            data = _merge(DEFAULTS, json.load(handle))
    except FileNotFoundError:
        log.warning("No %s at %s, using defaults", CONFIG_FILENAME, path)
    except (json.JSONDecodeError, OSError):
        log.exception("Could not read %s, using defaults", path)

    position = data.get("start_position")
    if isinstance(position, (list, tuple)) and len(position) == 2:
        start_position = (int(position[0]), int(position[1]))
    else:
        start_position = None

    timeout_data = data.get("timeouts", {})
    timeouts = Timeouts(
        waking_ms=int(timeout_data.get("waking_ms", 1200)),
        listening_ms=int(timeout_data.get("listening_ms", 10000)),
        done_ms=int(timeout_data.get("done_ms", 1500)),
        work_ms=int(timeout_data.get("work_ms", 600)),
    )

    ui_data = data.get("ui", {})
    ui = UiSettings(
        bubble_ms=int(ui_data.get("bubble_ms", 4500)),
        input_width=int(ui_data.get("input_width", 280)),
    )

    audio_data = data.get("audio", {})
    audio_device = audio_data.get("input_device")
    audio = AudioSettings(
        input_device=audio_device if isinstance(audio_device, (int, str)) else None,
        max_gain=float(audio_data.get("max_gain", 10)),
        target_peak=float(audio_data.get("target_peak", 0.3)),
        vad_aggressiveness=int(audio_data.get("vad_aggressiveness", 1)),
        vad_floor=float(audio_data.get("vad_floor", 0.004)),
        silence_end_seconds=float(audio_data.get("silence_end_seconds", 1.5)),
        pre_roll_seconds=float(audio_data.get("pre_roll_seconds", 0.4)),
        gate_ratio=float(audio_data.get("gate_ratio", 3)),
    )

    voice_data = data.get("voice", {})
    device = voice_data.get("input_device")
    voice = VoiceSettings(
        enabled=bool(voice_data.get("enabled", True)),
        model=str(voice_data.get("model", VoiceSettings.model)),
        language=str(voice_data.get("language", "en-us")),
        sample_rate=int(voice_data.get("sample_rate", 16000)),
        input_device=device if isinstance(device, (int, str)) else None,
        silence_ms=int(voice_data.get("silence_ms", 1200)),
        max_record_s=float(voice_data.get("max_record_s", 10)),
        speech_start_timeout_s=float(voice_data.get("speech_start_timeout_s", 6)),
        vad_threshold=float(voice_data.get("vad_threshold", 0.02)),
        hotkey=str(voice_data.get("hotkey", "f9")),
    )

    wake_data = data.get("wake_word", {})
    variants = wake_data.get("variants") or list(WakeWordSettings.variants)
    wake_word = WakeWordSettings(
        enabled=bool(wake_data.get("enabled", True)),
        engine=str(wake_data.get("engine", "vosk")),
        model=str(wake_data.get("model", "")),
        variants=tuple(str(v) for v in variants),
        sensitivity=float(wake_data.get("sensitivity", 0.5)),
        cooldown_s=float(wake_data.get("cooldown_s", 2.0)),
    )

    stt_data = data.get("stt", {})
    phrases = stt_data.get("prompt_phrases") or list(DEFAULT_STT_PHRASES)
    stt = SttSettings(
        provider=str(stt_data.get("provider", "groq")).strip().lower() or "groq",
        model=str(stt_data.get("model", SttSettings.model)),
        temperature=float(stt_data.get("temperature", 0)),
        silence_peak=float(stt_data.get("silence_peak", 0.003)),
        daily_warn_at=int(stt_data.get("daily_warn_at", 1800)),
        log_transcripts=bool(stt_data.get("log_transcripts", True)),
        prompt_phrases=tuple(str(phrase) for phrase in phrases),
    )

    sound_data = data.get("sounds", {})
    sounds = SoundSettings(
        enabled=bool(sound_data.get("enabled", True)),
        volume=float(sound_data.get("volume", 0.8)),
        wake_file=str(sound_data.get("wake_file", SoundSettings.wake_file)),
        task_file=str(sound_data.get("task_file", SoundSettings.task_file)),
    )

    llm_data = data.get("llm", {})
    llm = LlmSettings(
        enabled=bool(llm_data.get("enabled", True)),
        model=str(llm_data.get("model", LlmSettings.model)),
        timeout_s=float(llm_data.get("timeout_s", 6.0)),
        cache_size=int(llm_data.get("cache_size", 128)),
    )

    search_data = data.get("search", {})
    search = SearchSettings(
        engine_url=str(search_data.get("engine_url", SearchSettings.engine_url)),
        max_results=int(search_data.get("max_results", 8)),
        fuzzy_threshold=int(search_data.get("fuzzy_threshold", 70)),
        max_depth=int(search_data.get("max_depth", 4)),
    )

    search_dirs = data.get("search_dirs") or DEFAULT_SEARCH_DIRS

    return Config(
        root=root,
        assistant_name=str(data.get("assistant_name", "FEX")),
        autostart_delay_seconds=int(data.get("autostart_delay_seconds", 10)),
        sprite_size=int(data.get("sprite_size", 180)),
        always_on_top=bool(data.get("always_on_top", True)),
        start_position=start_position,
        timeouts=timeouts,
        ui=ui,
        audio=audio,
        voice=voice,
        wake_word=wake_word,
        sounds=sounds,
        stt=stt,
        llm=llm,
        search=search,
        search_dirs=tuple(str(entry) for entry in search_dirs),
        app_paths=dict(data.get("app_paths", {})),
        log_file=str(data.get("log_file", "logs/fex.log")),
    )
