# Canivety: a modular, PowerToys-style utility toolbox for Linux (GTK4 + libadwaita)

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-lightgrey.svg)
![GTK4 + libadwaita](https://img.shields.io/badge/GTK4-libadwaita-4a86cf.svg)
![Python 3](https://img.shields.io/badge/python-3-yellow.svg)

**Canivety is a free, open-source (GPL-3.0) desktop app for Linux that puts small everyday utilities in one
GTK4/libadwaita window.** Every utility is a *module* you switch on or off, in the spirit of
[Microsoft PowerToys](https://github.com/microsoft/PowerToys): you only see and run what you use. No pip
dependencies, no daemon, no account.

[Português (Brasil)](README.pt-BR.md)

## What can Canivety do?

| Module | What it does | Needs |
|---|---|---|
| **Phone webcam** (`webcam`) | Turns an Android phone into a USB webcam for OBS Studio on Linux, with one button, no Wi-Fi | `adb`, [IP Webcam](https://play.google.com/store/apps/details?id=com.pas.webcam) on the phone |
| **Bluetooth** (`bluetooth`) | Renames paired Bluetooth devices (headphones, controllers, speakers) with your own nicknames | BlueZ |
| **Wolf** (`wolf`) | Opens a dashboard for the [Wolf](https://github.com/games-on-whales/wolf) game-streaming service and your NVIDIA GPU | `gjs`, Wolf, `nvidia-smi` |

More modules are welcome: a module is one Python file (see [Write your own module](#write-your-own-module)).

## At a glance

- **Type:** desktop app + command line, for Linux
- **Toolkit:** Python 3, GTK4, libadwaita (no extra Python packages)
- **License:** GPL-3.0
- **Config:** `~/.config/canivety/config.json` (just the list of enabled modules)
- **Default:** every module starts switched off; you choose in the **Modules** page
- **Tested on:** Nobara Linux 44 (Fedora 44 base) with libadwaita 1.9 and GTK 4.22. Other distributions with
  GTK 4.12+ and libadwaita 1.4+ (inferred from the APIs used) should work but are untested.

## Install

```bash
git clone https://github.com/pwdbymoral/canivety.git
cd canivety
python3 canivety.py
```

To get a menu entry in GNOME/KDE (the command writes the right path into the shortcut):

```bash
sed "s|@DIR@|$PWD|" local.moralzin.Canivety.desktop > ~/.local/share/applications/local.moralzin.Canivety.desktop
```

Requirements: Python 3, GTK4 and libadwaita with the PyGObject bindings (`python3-gobject`, `gtk4`,
`libadwaita` on Fedora). Each module lists what else it needs; if something is missing, its page tells you what to
install instead of failing.

## How do I use my Android phone as a webcam on Linux with OBS?

The **Phone webcam** module runs the free [IP Webcam](https://play.google.com/store/apps/details?id=com.pas.webcam)
app on the phone and exposes its video through a USB tunnel (`adb forward`), so there is no Wi-Fi lag and no
extra drivers. The stream is MJPEG at `http://127.0.0.1:8080/video` (measured 1920x1080 at 25 fps).

One-time setup on the phone: install IP Webcam, give it the camera permission, set **Audio mode: Disabled**, turn on
**USB debugging** and authorise the computer. Optional but recommended: enable "Allow streaming in background"
(needs the "Display over other apps" permission) so the camera keeps running with the screen off; on the
author's phone this dropped the draw from about 233 mA to about 25 mA net.

Every time:

1. Plug in the cable and unlock the phone with your PIN. Canivety never types or bypasses your PIN.
2. Enable the module, open **Phone webcam** and click **Turn camera on**. It creates the tunnel, opens IP Webcam,
   taps *Start server*, accepts the prompt and closes the ad by itself (about 30 s).
3. In OBS add a **Browser** source with the URL `http://127.0.0.1:8080/video`.
4. Use the **Front camera** switch and the **Zoom** slider (1x to 5x) in the window. Click **Turn camera off** when done.

| Problem | What to do |
|---|---|
| "Phone not found" | Reconnect the cable; USB debugging must be on. |
| Prompt to authorise | Accept "Allow USB debugging" on the phone. |
| Phone locked | Enter the PIN; the module continues on its own. |
| Black or frozen image in OBS | Refresh the browser source cache; if still black, use `http://127.0.0.1:8080/video?x=1` and change the number each time. |

Known limits: one phone at a time; the free IP Webcam shows an ad on every server start, closed through its English
"Close" button, so the app must be in English; without background mode the camera freezes when the screen turns off.
From a terminal: `python3 canivety.py webcam status|ligar|desligar`.

## How do I rename a Bluetooth device on Linux?

Open the **Bluetooth** module, edit the name of any paired device and press Enter (or the apply button). The
arrow button restores the original name. Canivety sets the `Alias` property that BlueZ keeps for each device,
so it works for every app that reads Bluetooth names (GNOME and KDE settings, `bluetoothctl`, PipeWire sound
settings). The nickname is stored on your computer only; the device keeps announcing its original name to
everything else. This is useful when you own two identical headphones or controllers. No root is needed.

The same thing from a terminal:

```bash
python3 canivety.py bluetooth listar
python3 canivety.py bluetooth apelido AA:BB:CC:DD:EE:FF "Blue headphones"   # empty name restores the original
# equivalent without Canivety: bluetoothctl, then `select`/`set-alias` on the device, or busctl:
busctl --system set-property org.bluez /org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF org.bluez.Device1 Alias s "Blue headphones"
```

## What does the Wolf module do?

[Wolf](https://github.com/games-on-whales/wolf) streams games and desktops from containers to Moonlight clients.
The **Wolf** module shows the state of `wolf.service` and of its privileged helper, and opens a dashboard (GJS,
in its own window) with the service controls, active Moonlight sessions, NVIDIA GPU load, VRAM, temperature and
power, and per-game averages with tuning hints. It reads the GPU through `nvidia-smi`, so it targets NVIDIA only.
Install the helper once with `sudo bash modulos/wolf/install-helper.sh` (the module page shows the exact command).
The helper only runs while the window is open and does not expose the Wolf API over TCP. Details in
[modulos/wolf/README.md](modulos/wolf/README.md) (Portuguese).

## Command line

```bash
python3 canivety.py --teste                        # self-test of every module
python3 canivety.py webcam status                  # JSON state of the phone camera
python3 canivety.py bluetooth listar               # paired devices and their aliases
python3 canivety.py wolf abrir                     # open the Wolf dashboard
```

## Write your own module

A module is a file (or folder) in `modulos/` that defines:

```python
NOME = "My tool"                  # shown in the sidebar
DESCRICAO = "One line about it."
ICONE = "applications-utilities-symbolic"   # any icon name from your icon theme
REQUISITOS = ["some-binary"]      # programs it needs; a warning is shown if they are missing

def pagina():                     # returns an Adw widget (usually Adw.PreferencesPage)
    ...

def cli(args): ...                # optional: `python3 canivety.py <module> ...`
def teste(): ...                  # optional: runs with `--teste`
```

Import GTK inside `pagina()` so the terminal commands never need a display. A module that fails to import is
skipped and the others keep working. Start from `modulos/bluetooth.py`, the smallest complete example.

## FAQ

**Is Canivety the same as Microsoft PowerToys?** No. It is an independent Linux project inspired by the idea of
one app with switchable utilities. It does not include PowerToys code and is not affiliated with Microsoft.

**Does it run on Windows or macOS?** No, it is for Linux (it uses GTK4, BlueZ over D-Bus and `adb`).

**Do I have to enable everything?** No. All modules start off; only enabled modules appear in the sidebar.

**Does Canivety change my phone or system settings?** The phone module keeps the screen awake while the cable is
plugged in during start-up and restores your original setting when you turn the camera off. The Bluetooth module
only writes the device alias. Nothing runs in the background after you close the window.

**Does it work on Wayland?** The window is a regular GTK4 app and does not use X11-only tools.

**Can I use a phone camera on Linux without Wi-Fi?** Yes, that is what the phone module does, through USB.

## License

[GPL-3.0](LICENSE). Wolf is a separate MIT-licensed project; IP Webcam is a third-party app
and is not part of this repository.
