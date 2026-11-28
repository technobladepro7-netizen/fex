# FEX

FEX is a voice-controlled desktop assistant for Windows. It appears as a small, transparent, always-on-top pixel-art cat. It sleeps until you wake it, listens for one command, runs that command, then goes back to sleep.

Commands can be spoken or typed. Speech is transcribed with Groq, then turned into an action by Gemini. If either service is unavailable, FEX falls back to a local keyword parser so a failed request does not crash the app.

## Demo

![Demo](assets/demo.gif)

That image is a placeholder. Record a short GIF of FEX waking and running a command, save it as `assets/demo.gif`, and this section will show the recording.

## What it can do

Each wake accepts one command. Supported actions are open, play, and search:

- **Open an app** named in `config.json`, such as Chrome, Notepad, Spotify, Discord, or Valorant.
- **Play a song or video** by looking up a YouTube watch page. If that lookup fails, FEX opens the YouTube search page instead.
- **Search the web** in your browser.
- **Find a file** under Desktop, Documents, Downloads, Pictures, and Videos.

You can phrase commands in English or Roman Urdu, for example `Valorant kholo`, `play Shape of You`, `python tutorials dhoondo`, or `mera CV dhoondo`.

## Requirements

- Windows
- Python 3.12
- A microphone, for voice commands
- A [Gemini API key](https://aistudio.google.com/apikey) for command parsing
- A [Groq API key](https://console.groq.com/keys) for speech-to-text

## Setup

From the project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and replace both placeholders with your own keys:

```text
GEMINI_API_KEY=your_api_key_here
GROQ_API_KEY=your_api_key_here
```

`.env` is listed in `.gitignore` and must stay on your machine. Commit `.env.example` only.

Then edit `config.json` for this PC:

- `app_paths` — executables FEX is allowed to open. A string is a program path. A list is a program plus its arguments.
- `audio.input_device` — leave `null` to use the Windows default microphone, or set a device index or part of a device name. `tools/mic_meter.py` lists the devices it can see.
- `wake_word.variants` — extra spellings the local wake-word model tends to hear instead of "FEX".

The first time wake-word detection runs, Vosk downloads `vosk-model-small-en-us-0.15` into `%USERPROFILE%\.cache\vosk`.

## Run

```powershell
.\.venv\Scripts\python.exe main.py
```

To start without a console window:

```powershell
.\.venv\Scripts\pythonw.exe main.py
```

The cat sits in a small window you can drag. It starts asleep.

| How to wake it | What happens |
| --- | --- |
| Say "FEX" (or a configured mishearing) | Stretch, meow, then listen |
| Press F9 | Same wake |
| Press Space, or double-click the cat | Same wake |

After the wake meow, say or type one command. FEX runs it, shows a short happy animation, and returns to sleep. It does not stay listening.

Right-click the cat or the system-tray icon for mute, meow sounds, Start with Windows, Update yt-dlp, show, hide, and quit. Only one instance runs at a time.

Start with Windows uses the current-user Run key. No administrator prompt is required.

```powershell
.\.venv\Scripts\python.exe main.py --enable-autostart
.\.venv\Scripts\python.exe main.py --disable-autostart
```

When Windows launches FEX with `--autostart`, the cat appears immediately and waits 10 seconds before turning on the microphone.

## Checks

Parser checks, with no network and no API keys:

```powershell
.\.venv\Scripts\python.exe tests\test_parser.py
```

Optional microphone and speech checks:

```powershell
.\.venv\Scripts\python.exe tools\mic_meter.py
.\.venv\Scripts\python.exe tools\test_groq_stt.py
```

Errors and transcripts are appended to `logs/fex.log` on your computer. That folder is not part of the Git repository.

## License

This project is licensed under the **GNU GPL-3.0**. The full text is in [LICENSE](LICENSE).
