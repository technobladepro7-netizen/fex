"""Gemini-backed command parser, with the keyword parser as a safety net.

`LlmParser.parse` is blocking and must be called from a worker thread (see
`fex.core.runner`). It never raises: any API problem (missing key, no internet,
HTTP 429, timeout) is logged and the keyword parser answers instead.
"""

from __future__ import annotations

import json
import threading
import logging
import os
import re
from collections import OrderedDict

from dotenv import load_dotenv

from fex.core.config import Config
from fex.core.parser import ALLOWED_ACTIONS, UNKNOWN, ParsedCommand, _shown, normalise, set_log_commands
from fex.core.parser import parse as keyword_parse

log = logging.getLogger(__name__)

API_KEY_ENV = "GEMINI_API_KEY"
# Gemini rejects any request deadline under 10 seconds with HTTP 400.
# A 6 second value is not a timeout; the call is refused immediately.
GEMINI_MIN_DEADLINE_MS = 10_000


def _failure_reason(exc: Exception) -> str:
    """Short reason safe to log. Never includes the API key."""
    if isinstance(exc, TimeoutError):
        return "timeout"
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    if code == 429 or "429" in text or "resource_exhausted" in text:
        return "429"
    if code == 401 or "api key not valid" in text or "api_key_invalid" in text:
        return "no key"
    if isinstance(exc, (ConnectionError, OSError)) or "getaddrinfo" in text or "connection" in text:
        return "no internet"
    if code == 400:
        return "400"
    if code:
        return str(code)
    return type(exc).__name__

SYSTEM_INSTRUCTION = """\
You convert spoken PC commands into JSON only.

Allowed actions: open_app, play_song, play_video, search_web, find_files, unknown.
Output format: {"action": "...", "target": "..."}

Rules:
- The user may say the assistant's name "FEX" or filler like "yo", "please" or
  "for me". Ignore those words completely.
- Map nicknames and shorthand to the full application name. For example "valo"
  means Valorant, "chrome" means Chrome, "disc" means Discord.
- For play_song and play_video the target is the title EXACTLY as spoken.
  Remove command words only from the start or the end, never from the middle.
  Command words: play, chalao, chala do, laga do, lagao, bajao, sunao, song,
  gana, dekho, dekhao, watch, youtube par, youtube pe, youtube per, and a
  trailing "ke".
  "laga", "lagao" and "laga do" are play commands only when they are at the
  start or the end, and only when another verb has not already explained the
  sentence. The word "laga" inside a title stays.
  Examples:
  "play apna mujhe to laga song" -> play_song, target "apna mujhe to laga"
  "play dar e nijat ep 30" -> play_video, target "dar e nijat ep 30"
  Videos, dramas and episodes use play_video with the same title rules.
  Do not add the word "song" to the target.
- For search_web the target is the search query.
- For find_files the target is the file name being looked for.
- Roman Urdu verbs: kholo means open_app, chalao means play_song,
  dhoondo means find_files for a file and search_web otherwise.
  "Valorant kholo" opens Valorant. "Chrome open karo" opens Chrome.
- "karo" is filler, like "please".
- If you are unsure what is meant, return action "unknown" with target "".
- Reply with the JSON object only, no prose and no code fences.\
"""

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def decode_model_json(raw: str) -> dict | None:
    """Pull one JSON object out of a model reply.

    Accepts a bare object, an object wrapped in code fences, prose around the
    object, or a list whose first element is an object.
    """
    text = (raw or "").strip()
    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    if not text:
        return None

    data = _loads(text)
    if data is None:
        found = _OBJECT.search(text)
        data = _loads(found.group(0)) if found else None
    if isinstance(data, list):
        data = next((item for item in data if isinstance(item, dict)), None)
    return data if isinstance(data, dict) else None


def _loads(text: str):
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


class LlmParser:
    """Parses command text with Gemini, falling back to keywords on any failure."""

    def __init__(self, config: Config) -> None:
        self._config = config
        self._cache: OrderedDict[str, ParsedCommand] = OrderedDict()
        self._client = None
        self._client_ready = False
        self._unavailable_logged = False

    # Client

    def _ensure_client(self):
        """Create the Gemini client once, lazily, on first use."""
        if self._client_ready:
            return self._client
        self._client_ready = True

        if not self._config.llm.enabled:
            self._warn_unavailable("llm.enabled is false in config.json")
            return None

        load_dotenv(self._config.root / ".env")
        api_key = os.environ.get(API_KEY_ENV, "").strip()
        if not api_key:
            self._warn_unavailable(f"{API_KEY_ENV} is not set, using the keyword parser")
            return None

        try:
            from google import genai

            self._client = genai.Client(api_key=api_key)
            log.info("Gemini parser ready (model %s)", self._config.llm.model)
        except Exception as exc:
            self._warn_unavailable(f"could not create the Gemini client: {exc}")
            self._client = None
        return self._client

    def _warn_unavailable(self, reason: str) -> None:
        if not self._unavailable_logged:
            log.warning("LLM parser unavailable: %s", reason)
            self._unavailable_logged = True

    # Parsing

    def parse(self, text: str) -> ParsedCommand:
        """Return a command for `text`, answering from cache when possible."""
        set_log_commands(self._config.stt.log_transcripts)
        cleaned = normalise(text)
        if self._config.stt.log_transcripts:
            log.info("pipeline cleaned: %r", cleaned)
        else:
            log.info("pipeline cleaned hidden (%d words)", len(cleaned.split()))
        cache_key = cleaned
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._cache.move_to_end(cache_key)
            reason = None if cached.source == "gemini" else "cached"
            self._log_choice(text, reason)
            log.info("pipeline parsed: action=%s target=%r", cached.action, cached.argument)
            return cached

        command, reason = self._parse_uncached(text)
        if cache_key:
            self._cache[cache_key] = command
            while len(self._cache) > max(1, self._config.llm.cache_size):
                self._cache.popitem(last=False)
        self._log_choice(text, reason)
        log.info("pipeline parsed: action=%s target=%r", command.action, command.argument)
        return command

    def _parse_uncached(self, text: str) -> tuple[ParsedCommand, str | None]:
        """Gemini first. Keywords only when Gemini cannot answer."""
        client = self._ensure_client()
        if client is None:
            return self._keyword_fallback(text), "no key"

        try:
            raw = self._request(client, text)
        except Exception as exc:
            reason = _failure_reason(exc)
            log.warning("Gemini failed: %s: %s", type(exc).__name__, exc)
            return self._keyword_fallback(text), reason

        if not (raw or "").strip():
            log.warning("Gemini returned an empty response")
            return self._keyword_fallback(text), "invalid json"

        command = self._to_command(raw, text)
        if command.source in {"invalid-json", "bad-action", "bad-target", "empty-target"}:
            return self._keyword_fallback(text), "invalid json"
        return command, None

    def _log_choice(self, text: str, reason: str | None) -> None:
        shown = repr(text) if self._config.stt.log_transcripts else f"({len(text.split())} words)"
        if reason:
            log.info("parser=keyword reason=%s transcript=%s", reason, shown)
        else:
            log.info("parser=gemini transcript=%s", shown)

    def _request(self, client, text: str) -> str:
        """Try once, then once more if the call times out."""
        last_error: Exception | None = None
        for attempt in (1, 2):
            try:
                return self._request_once(client, text)
            except TimeoutError as exc:
                last_error = exc
                log.warning("Gemini timed out (attempt %s of 2)", attempt)
        assert last_error is not None
        raise last_error

    def _request_once(self, client, text: str) -> str:
        from google.genai import types

        deadline_ms = max(self._config.llm.timeout_ms, GEMINI_MIN_DEADLINE_MS)
        wait_s = max(0.1, self._config.llm.timeout_s)
        outcome: dict = {}

        def work() -> None:
            try:
                outcome["text"] = self._call_model(client, text, types, deadline_ms)
            except Exception as exc:
                outcome["error"] = exc

        worker = threading.Thread(target=work, name="fex-gemini", daemon=True)
        worker.start()
        worker.join(wait_s)
        if worker.is_alive():
            raise TimeoutError(f"Gemini timed out after {wait_s:.0f}s")
        if "error" in outcome:
            raise outcome["error"]
        return outcome.get("text") or ""

    def _call_model(self, client, text: str, types, deadline_ms: int) -> str:
        response = client.models.generate_content(
            model=self._config.llm.model,
            contents=text,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                temperature=0,
                http_options=types.HttpOptions(timeout=deadline_ms),
            ),
        )
        try:
            text_out = response.text
        except Exception as exc:
            raise RuntimeError(f"{type(exc).__name__}: {exc}") from exc
        return text_out or ""

    def _to_command(self, raw: str, text: str) -> ParsedCommand:
        """Validate the model's JSON. Anything unusable is unknown, and the caller falls back."""
        data = decode_model_json(raw)
        if data is None:
            log.warning("Gemini returned nothing usable: %r", (raw or "")[:200])
            return self._unknown(text, "invalid-json")

        action = data.get("action")
        target = data.get("target", "")

        if not isinstance(action, str) or action not in (*ALLOWED_ACTIONS, UNKNOWN):
            log.warning("Gemini returned an unusable action %r", action)
            return self._unknown(text, "bad-action")
        if not isinstance(target, str):
            log.warning("Gemini returned a non-string target %r", target)
            return self._unknown(text, "bad-target")

        target = target.strip()
        if action == UNKNOWN:
            return self._unknown(text, "model-said-unknown")
        if not target:
            log.warning("Gemini returned %s with an empty target", action)
            return self._unknown(text, "empty-target")

        return ParsedCommand(action, target, text, source="gemini")

    def _keyword_fallback(self, text: str) -> ParsedCommand:
        command = keyword_parse(text)
        if command is None:
            return self._unknown(text, "keyword-no-match")
        return ParsedCommand(command.action, command.argument, command.raw, source="keyword-fallback")

    @staticmethod
    def _unknown(text: str, reason: str) -> ParsedCommand:
        log.info("Command %s is unknown (%s)", _shown(text), reason)
        return ParsedCommand(UNKNOWN, "", text, source=reason)

