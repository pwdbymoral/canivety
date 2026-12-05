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
| **Virtual camera** (`camera_virtual`, advanced) | Makes the phone camera show up as a normal webcam named "Canivety" in Meet, Zoom, Discord and browsers (v4l2loopback + ffmpeg). Experimental | `ffmpeg`, `v4l2loopback`, the Phone webcam module running |
| **Bluetooth** (`bluetooth`) | Renames paired Bluetooth devices (headphones, controllers, speakers) with your own nicknames, and connects or disconnects them | BlueZ |
| **Backup** (`backup`) | Exports your desktop settings (KDE Plasma or GNOME: themes, shortcuts, panels, the Flatpak app list) to one `.tar.gz` and restores it on another machine or after a reinstall. Never touches passwords or browser data | `flatpak` (optional), `dconf` (GNOME) |
| **DNS** (`dns`, advanced) | Switches the DNS server of each saved Wi-Fi or cable network: Cloudflare, Google, Quad9 or AdGuard (blocks ads and trackers). One click back to automatic, or one button to set every network at once | NetworkManager (`nmcli`) |
| **Power** (`energia`, advanced) | Picks what happens when you close the laptop lid and when the screen turns off or the computer suspends, on battery and on AC. Works on KDE Plasma and GNOME | `kwriteconfig6` (KDE) or `gsettings` (GNOME) |
| **Volume** (`volume`, advanced) | Lets the volume go above 100% (up to 150%) on the volume keys and in the panel, on GNOME and KDE, plus a slider for the current output | PipeWire (`wpctl`) |
| **Wolf** (`wolf`) | Opens a dashboard for the [Wolf](https://github.com/games-on-whales/wolf) game-streaming service and your NVIDIA GPU | `gjs`, Wolf, `nvidia-smi` |

More modules are welcome: a module is one Python file (see [Write your own module](#write-your-own-module)).

## At a glance

- **Type:** desktop app + command line, for Linux
- **Toolkit:** Python 3, GTK4, libadwaita (no extra Python packages)
- **License:** GPL-3.0
- **Config:** `~/.config/canivety/config.json` (enabled modules, window size, last page)
- **Default:** every module starts switched off; a **Home** page greets new users and each main module has a **Use** button
- **Languages:** Portuguese (Brazil) and English, picked from your system language
- **Tested on:** Nobara Linux 44 (Fedora 44 base) with libadwaita 1.9 and GTK 4.22. Other distributions with
  GTK 4.12+ and libadwaita 1.4+ (inferred from the APIs used) should work but are untested.

## Install

From the [Releases](https://github.com/vinimvarjao/canivety/releases/latest) page (each version ships both files):
download `canivety.tar.gz`, extract it and run `./install.sh`, or install the Flatpak (see below). From source:

```bash
git clone https://github.com/vinimvarjao/canivety.git
cd canivety
./install.sh
```

`install.sh` installs for your user only (no `sudo`, default prefix `~/.local`): it copies the app, adds a menu entry
and icon for GNOME/KDE and a `canivety` command. `PREFIX=/some/dir ./install.sh` changes the destination and
`./install.sh --desinstalar` removes everything it added. If GTK4/libadwaita for Python is missing it prints the
install command for your distribution. To run without installing: `python3 canivety.py`.

**Flatpak (experimental).** Download `canivety.flatpak` from the [latest release](https://github.com/vinimvarjao/canivety/releases/latest/download/canivety.flatpak)
and run `flatpak install --user canivety.flatpak`; it does not update itself, so download it again for each version. The
manifest lives in [`flatpak/`](flatpak/local.moralzin.Canivety.yml). Inside the sandbox
the modules run system programs (`nmcli`, `gsettings`, `wpctl`, `adb`...) on the host through `flatpak-spawn --host`,
which needs the `--talk-name=org.freedesktop.Flatpak` permission and effectively removes the sandbox. The Wolf module
is hidden in the Flatpak. It is not on Flathub, and Flathub may reject the permission: its linter only grants
`org.freedesktop.Flatpak.*` to Flatpak clients and development apps, case by case (not checked for the exact name used here).
On Nobara 44 (KDE Plasma, Wayland) the `flatpak-builder` build, the installed Flatpak's terminal commands (`--teste`, `dns`,
`energia`, `volume`, `bluetooth`, `backup`), its window (all pages rendered), stopping a host process started from the sandbox,
`dconf` read/write and the `flatpak install` error path were tested.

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
python3 canivety.py --help                         # list the modules
python3 canivety.py --versao                       # version
python3 canivety.py --teste                        # self-test of every module
python3 canivety.py webcam status --json           # state of the phone camera
python3 canivety.py bluetooth listar --json        # paired devices and their aliases
python3 canivety.py camera_virtual status          # virtual camera and phone webcam state
python3 canivety.py wolf abrir                     # open the Wolf dashboard
python3 canivety.py backup criar                   # export desktop settings to ~/Backups/canivety-<date>.tar.gz
python3 canivety.py backup ver FILE.tar.gz         # list what a backup holds, without changing anything
python3 canivety.py backup restaurar FILE.tar.gz   # restore it (--sem-desktop / --sem-flatpak to skip parts)
python3 canivety.py dns listar                     # saved networks and their DNS provider
python3 canivety.py dns aplicar "Home" adguard     # cloudflare | google | quad9 | adguard | auto (--simular: only print)
python3 canivety.py dns aplicar-todas cloudflare   # every saved network at once
python3 canivety.py energia estado                 # lid, screen and suspend settings
python3 canivety.py energia definir tampa=nada tela=10 tomada=30   # minutes; --simular only prints the commands
python3 canivety.py volume definir 120             # set the output volume (0 to 150)
python3 canivety.py volume acima100 ligar          # allow above 100% on keys and panel
```

**Backup and privacy.** The archive holds the GNOME `dconf` dump and KDE config files, which can contain app lists and
device ids (for example a paired phone). Canivety creates it readable only by you (`chmod 600`); review it before
sharing. Only a fixed list of settings files is read (no passwords, keyring, browser data or `~/.ssh`); files over
5 MB are skipped. Restoring overwrites the current settings of the same names, after saving a copy of the current ones.

**What is and is not verified.** The self-tests, the DNS apply/restore round trip on a real NetworkManager profile and
a KDE export restored into a temporary home were run on Nobara 44 (KDE Plasma, Wayland). Not tested yet: the exact
PowerDevil keys on every Plasma version (taken from the Plasma 6 binaries, so they may differ), a physical lid-close
test, `dconf load` on a GNOME session, a real new Flatpak install from a backup, the `pkexec` password dialog from inside the Flatpak,
and the lid rule through `pkexec` on GNOME.

## Accessibility and keyboard

Built for people who are not technical and for people who use the keyboard or a screen reader. Everything
below is implemented; screen-reader behaviour (Orca) was **not** tested yet, so reports are welcome.

- Icon-only buttons carry explicit accessible names, status changes are announced through the GTK accessibility API,
  and problems are shown as plain-language messages with the next step instead of raw error codes.
- Shortcuts: `F1` shortcuts window, `Ctrl+,` Modules, `Ctrl+1` to `Ctrl+9` jump to a sidebar item, `Ctrl+Q` quit.
- Window size and last page are remembered. Missing programs (`adb`, `gjs`, `ffmpeg`) come with the exact install command for
  Fedora/Nobara, Debian/Ubuntu, Arch or openSUSE.

## Translations

Interface texts use gettext (message ids are in Portuguese). English lives in `po/en.po` and its compiled
`locale/en/LC_MESSAGES/canivety.mo` is committed. After changing texts run `bash tools/i18n.sh`, which regenerates
`po/canivety.pot`, merges and compiles every `po/<lang>.po`. To add a language, copy `po/canivety.pot` to
`po/<lang>.po`, translate it and run the script.

## Write your own module

A module is a file (or folder) in `modulos/` that defines:

```python
NOME = "My tool"                  # shown in the sidebar
DESCRICAO = "One line about it."
ICONE = "applications-utilities-symbolic"   # any icon name from your icon theme
REQUISITOS = ["some-binary"]      # programs it needs; a warning is shown if they are missing
CATEGORIA = "geral"               # optional: "geral" (default, listed on Home) or "avancado"
API = 1                           # optional: modules that need a newer API than the app knows are skipped

def pagina():                     # returns an Adw widget (usually Adw.PreferencesPage)
    ...

def cli(args): ...                # optional: `python3 canivety.py <module> ...`
def teste(): ...                  # optional: runs with `--teste`
```

Import GTK inside `pagina()` so the terminal commands never need a display. A module that fails to import is
skipped and the others keep working. Shared helpers (translation `_()`, install hints, accessible labels, empty
states) live in `comum.py`. You can also drop a module into `~/.local/share/canivety/modulos/` without touching
the app. Start from `modulos/bluetooth.py`, the smallest complete example.

## FAQ

**Is Canivety the same as Microsoft PowerToys?** No. It is an independent Linux project inspired by the idea of
one app with switchable utilities. It does not include PowerToys code and is not affiliated with Microsoft.

**Does it run on Windows or macOS?** No, it is for Linux (it uses GTK4, BlueZ over D-Bus and `adb`).

**Do I have to enable everything?** No. All modules start off; only enabled modules appear in the sidebar.

**Does Canivety change my phone or system settings?** The phone module keeps the screen awake while the cable is
plugged in during start-up and restores your original setting when you turn the camera off. The Bluetooth module
only writes the device alias. DNS edits only the DNS fields of the network you pick. Power writes the KDE/GNOME power
settings, and on GNOME the lid rule is one small file in `/etc/systemd/logind.conf.d/` written through `pkexec`
(removed by "Reset everything to default"). Backup restore overwrites your desktop settings, so run `backup ver` first. Nothing runs in the background after you close the window. The virtual camera needs one `pkexec modprobe v4l2loopback`
(asked from the window, lost on reboot); outside that, Canivety writes no system files.

**Does it work on Wayland?** The window is a regular GTK4 app and does not use X11-only tools.

**Can I use a phone camera on Linux without Wi-Fi?** Yes, that is what the phone module does, through USB.

## License

[GPL-3.0](LICENSE). Wolf is a separate MIT-licensed project; IP Webcam is a third-party app
and is not part of this repository.
