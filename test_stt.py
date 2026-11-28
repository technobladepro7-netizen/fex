"""Listen with RealtimeSTT and print each finished sentence.

Run it from the project root:

    .\\.venv\\Scripts\\python.exe test_stt.py

Speak after the model finishes loading. Partial text stays on one line.
Each completed sentence is printed as FINAL: <text>. Ctrl+C stops it.
"""

from RealtimeSTT import AudioToTextRecorder


def _show_partial(text: str) -> None:
    print(f"\r{text:<80}", end="", flush=True)


if __name__ == "__main__":
    print("Loading the speech models. The first run downloads them.")
    print("Then speak. Ctrl+C to stop.\n")

    recorder = AudioToTextRecorder(
        model="small.en",
        language="en",
        device="cpu",
        compute_type="int8",
        spinner=False,
        enable_realtime_transcription=True,
        realtime_model_type="tiny.en",
        on_realtime_transcription_update=_show_partial,
    )

    try:
        while True:
            sentence = recorder.text()
            print(f"\nFINAL: {sentence}")
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        recorder.shutdown()
