# Build a single .exe (Windows)

Install the build dependency and package:

```powershell
pip install pyinstaller
pyinstaller --noconfirm --clean --onefile --windowed ^
  --name FreefallWin ^
  --collect-all freefall_win ^
  --collect-submodules pynput ^
  main.py
```

`dist/FreefallWin.exe` is a standalone tray app (~30-40 MB). The build
must run on Windows: pynput, pyautogui and mss ship no cross-compiled
wheels for the Linux/macOS hosts, so building elsewhere would bundle the
wrong backend.

Notes:

- The exe is **unsigned**. Windows SmartScreen shows "Windows protected
  your PC" on first run: More info > Run anyway. Code-signing is the
  project's roadmap item, same as the MSI in `clients/windows/`.
- Keys stay in the Windows Credential Manager under the `freefall-win`
  service; nothing sensitive ships inside the exe.
- Optional extras to bundle: `--collect-all pyttsx3` when spoken replies
  are wanted, plus `--hidden-import sounddevice`.
- To give the exe an icon: `--icon packaging/icon.ico`.

Verify the packaged app before sharing it:

```powershell
.\dist\FreefallWin.exe --fake --text "scroll down"
```

must print the dry-run plan and exit 0.
