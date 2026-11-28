"""Parse eight example commands and print what came back.

Run it from the project root with the venv interpreter:

    .\\.venv\\Scripts\\python.exe tests\\test_llm_parser.py

With GEMINI_API_KEY set you should see source=gemini. Without it, FEX falls
back to the keyword parser and you should see source=keyword-fallback, which is
exactly what happens if the API is down or rate limited.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fex.core.config import load_config
from fex.core.llm_parser import API_KEY_ENV, LlmParser

EXAMPLES = [
    "yo fex launch valo for me",
    "play shape of you by ed sheeran",
    "fex, open chrome please",
    "search for the best mechanical keyboard 2026",
    "find file tax return pdf",
    "hey fex can you put on bohemian rhapsody by queen",
    "google how to center a div",
    "banana telephone wednesday",
]


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    config = load_config()
    parser = LlmParser(config)

    has_key = bool(os.environ.get(API_KEY_ENV, "").strip())
    print(f"model: {config.llm.model}   timeout: {config.llm.timeout_s}s")
    print(f"{API_KEY_ENV}: {'set' if has_key else 'NOT SET (expect the keyword fallback)'}\n")

    print(f"{'command':<52} {'action':<12} {'target':<32} source")
    print("-" * 115)
    for text in EXAMPLES:
        started = time.perf_counter()
        command = parser.parse(text)
        elapsed_ms = (time.perf_counter() - started) * 1000
        print(
            f"{text:<52} {command.action:<12} {command.argument[:30]:<32} "
            f"{command.source} ({elapsed_ms:.0f}ms)"
        )

    # The cache should answer the second time without another API call.
    repeat = EXAMPLES[0]
    started = time.perf_counter()
    parser.parse(repeat)
    cached_ms = (time.perf_counter() - started) * 1000
    print(f"\ncached repeat of {repeat!r}: {cached_ms:.1f}ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
