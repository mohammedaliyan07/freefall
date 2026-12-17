# Freefall for Windows

**Talk, it clicks - on Windows.** The desktop app this repository was missing
next to the macOS app (`app/`) and the headless Rust Windows client
(`clients/windows/`): a tray app with push-to-talk, the on-screen companion,
Dry-run / Drive / Guide modes, onboarding and settings - in Python + Qt,
fully self-contained (no brain server to run, no vendor SDKs).

Bring **your own APIs**: any OpenAI-compatible endpoint (OpenRouter, OpenAI,
Ollama, LM Studio, vLLM, DeepSeek, Groq or your own gateway) and any
Anthropic-compatible endpoint. There is **no default model** - you set the
endpoint, the model name and the key. A scripted offline **Demo** model
needs no key and no network.

## What it does

- **Tray app + popover.** Ask by typing, or hold the talk shortcut
  (**Ctrl+Space**) from any app and speak. The popover shows the task's
  steps and replies; the tray icon opens it.
- **Voice in.** Push-to-talk audio goes to your own OpenAI-compatible
  `/audio/transcriptions` endpoint (whisper-1, gpt-4o-mini-transcribe, a
  local whisper.cpp server, Groq, ...), with a language code option.
- **The planner.** One screenshot + your request go to your endpoint; the
  model replies with **one command per line**, and each line runs the
  moment it is written. Fresh frames flow back each turn until `done`.
- **Modes.** *Dry-run* (default) plans and shows where it would act, posts
  nothing. *Drive* uses the real mouse and keyboard - its own opt-in -
  and your input always takes over. *Guide* explains and points, never
  acts. The *Demo* model runs offline.
- **Instant commands, no model.** "scroll down", "next tab", "zoom in",
  "press ctrl+t", "click", "type hello", "open example.com" and
  "again" run in about a millisecond with no key and no network, through
  the same safety gate.
- **Safety.** Esc **twice** within one second stops everything in every
  mode; Drive also stops on any real user input (takeover), and pyautogui's
  corner-slam failsafe stays on. Send/delete/pay/credential-class actions
  ask first, with a 30-second countdown pill. Keys live in the Windows
  Credential Manager (keyring), never in files or logs.

## Install and run

Python 3.10+ on Windows 10/11:

```powershell
git clone -b windows-desktop-app https://github.com/mohammedaliyan07/freefall
cd freefall\app-windows
pip install -r requirements.txt
python main.py
```

First run opens **onboarding**: what leaves your computer, your model
endpoint (kind, base URL, model, key), your speech endpoint, then a
suggested dry run. Left-click the tray icon for the popover; right-click
for Settings.

Try it with zero setup - the offline scripted model, fake screen:

```powershell
python main.py --fake --text "scroll down"
python main.py --fake --text "find the field and type hello"
```

Headless one-shot on your real screen (Dry-run default, prints the plan;
exit 0 on done, 1 on stop/failure, 2 on bad arguments):

```powershell
python main.py --text "open notepad and type hello"
```

## The command grammar

The model is told to write exactly this, one per line (Windows keys:
`ctrl`, `shift`, `alt`, `win`):

```
move X Y                     click X Y [left|right|middle] [xN]
double X Y                   drag X1 Y1 X2 Y2
scroll X Y DX DY             type "text"
press KEY[+KEY ...]          hold KEY | release KEY
hold mouse [button] | release mouse [button]
wait MS                      open "app, folder or https URL"
say "short reply"            done "summary"
point X Y "label"            (Guide mode: show, never act)
```

Coordinates are pixels in the screenshot the model sees; the executor maps
them to physical screen points (the app is per-monitor DPI aware v2).
Invalid lines are skipped and shown as such - never run.

## Architecture

```
app-windows/
  main.py                 entry: GUI, --text headless, --fake, --version
  freefall_win/
    commands.py           grammar: parse and validate one line
    safety.py             modes, Esc-twice stop watch, risk rules, takeover
    instant.py            phrase -> command lines, no model
    planner.py            system prompt + provider streaming
    providers.py          thin HTTP: OpenAI-compatible, Anthropic, Demo
    stt.py               speech-to-text over your endpoint
    session.py            one task: instant -> planner loop -> done
    executor.py           per-mode execution behind the safety gate
    capture.py            mss -> downscaled JPEG (primary monitor)
    input_backends.py     RealInput (pyautogui) + FakeInput
    audio.py              push-to-talk microphone -> WAV
    hotkeys.py            pynput: talk shortcut, Esc twice, takeover watch
    overlay.py            the companion: translucent, click-through
    fakes.py              fake camera/mic for --fake and the tests
    ui/                   tray controller, popover, onboarding, settings
  tests/                  offline: grammar, safety, instant, config,
                          end-to-end session on fakes; gui_smoke.py
  packaging/build_exe.md  PyInstaller recipe for a single .exe
```

Every OS seam has a fake, so the whole loop runs offline on any OS - the
same approach as `clients/core/src/fakes.rs` in this repository.

## Differences from the macOS app (honest list)

- The brain is embedded in the app process instead of a `freefall serve`
  WebSocket brain; the planner loop is turn-based (a fresh frame per
  planning turn) rather than a continuous screen stream.
- Capture is GDI-based (mss) on the primary monitor - no per-window
  Private mode, no capture border, no UIA element numbers (`#N`) yet.
- Background mode (acting through UI Automation while your pointer stays
  put) is not implemented; the Rust client in `clients/windows/` has it.
- No decision model, Live mode, MCP server, per-app notes or pointer lane.

## Safety notes for Windows

- Esc twice may not reach the app while an **elevated** (administrator)
  window has focus; click a normal window first (same caveat as the Rust
  client).
- Drive mode refuses to start while you hold Shift/Ctrl/Alt/Win; typed
  text goes character by character and stops the moment you touch
  anything.
- Run the app from a normal (non-admin) terminal so the hooks see your
  input.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -q                     # offline: no network, no input
QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py   # GUI smoke (any OS)
```

The mock-server tests spin a local HTTP endpoint that streams SSE the way
OpenAI-compatible and Anthropic-compatible servers do, so the custom-API
plumbing is verified without any real key.

## Packaging into an .exe

See `packaging/build_exe.md` - one PyInstaller command produces
`dist/FreefallWin.exe` (unsigned; SmartScreen will show the usual warning).

## License

MIT, like the repository this app lives in.
