# game-sir-nova-profiles

Profiles for the GameSir Super Nova. The controller only holds one setup at a time; this Windows app keeps as many as you like and switches between them.

![Profiles](docs/profiles.png)

> Unofficial. Not made by, affiliated with or endorsed by GameSir. It writes settings to your controller through a reverse-engineered protocol. Use it at your own risk.

## Download

1. Get `NovaProfiles.exe` from the [latest release](https://github.com/Firestone82/game-sir-nova-profiles/releases/latest). There is nothing to install.
2. Close GameSir Connect, plug in the 2.4 GHz dongle, turn the controller on and start the app.

The app isn't code-signed, so Windows may warn you the first time. Choose **More info**, then **Run anyway**. Each release includes a SHA-256 checksum.

## Switching

- **Click** a profile.
- **Shortcut:** give a profile a key combination that also works in games. A sound confirms the switch.
- **Game:** link a profile to a game. It switches when the game starts and goes back when it closes.

Shortcuts and games work while the app is open or minimized.

## Editing

![Editor](docs/editor.png)

- **Sticks and triggers:** trajectory, deadzones, response curves and hair triggers.
- **Buttons:** map each one to another button, a key combination or a mouse action, with turbo or stay-pressed.

Changed settings are highlighted next to their original value. Vibration, lights, motion and D-pad settings are shown but never changed, and macros aren't supported.

## Safety

- Only known setting commands are ever sent, never firmware or reset commands.
- The previous settings are backed up before every write, each write is read back, and a failed one is undone.
- The app works offline and has no tracking.

Profiles, the last 50 backups and the log are in `%APPDATA%\game-sir-nova-profiles`.

## Requirements

Windows 10 or 11 with the WebView2 runtime (already part of Windows 11 and most Windows 10 computers), and a Super Nova on its 2.4 GHz dongle. Bluetooth, cable and other GameSir models don't work.

"Original settings" are the factory settings captured from one Super Nova.

## Development

Needs Python 3.10+ and pip 25.1+.

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e . --group dev
python -m nova_profiles          # add --demo for a simulated controller
python -m unittest
ruff check .
python packaging/build.py        # dist\NovaProfiles.exe
```

To release, set `__version__` in `nova_profiles/__init__.py`, then push a matching tag such as `v1.2.0`. GitHub Actions builds the app, starts it once as a check and publishes the release.

## Credits

Built on the protocol work of [Deadband](https://github.com/broroeror/deadband) and [NovaProfiles](https://github.com/VitorManuel01/NovaProfiles). See [licenses](licenses/README.md).
