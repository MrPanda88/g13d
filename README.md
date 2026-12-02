# Disclaimer

I'm a long time developer but I admit I have no credit for coding this.  
I can't play a game without my G13 and wanted a better experience with it.  
So I tried a shot in the dark with Claude and this is just beyond my expectations.  

--

It's 100% claude-coded, I only provided ideas and did the testing.  
It took a bit of time but this is a good V1 (honestly a couple of hours).  
I pushed claude.md and other confs on purpose.  
Feel free to fork it and use it as a base to adapt it to your needs.  
I may also read issues and consider requests even if I won't be the one doing it obviously.  

I have plans for a few updates, mostly QoL as almost every features logitech gaming software was providing is already there.

# g13d — Logitech G13 on Linux, natively

`g13d` is a user-session daemon, a CLI (`g13ctl`) and a GTK4 GUI (`g13-gui`) for the
Logitech G13 gameboard. It builds on the **kernel driver** (`hid_lg_g15`, G13 support since
Linux 6.19) instead of grabbing the USB device with libusb, so it coexists with the rest of the
system and works the same on Wayland and X11.

Features (see `docs/PLAN.md` for the roadmap):

- 22 G-keys, 4 LCD buttons, thumbstick (arrow keys / pointer / scroll / raw gamepad)
- M1 / M2 / M3 modes with synced LEDs, per-profile RGB backlight
- Profiles in plain TOML files
- 160×43 LCD: status, analog clock (several dials), profile picker, system (CPU/RAM/net), media (MPRIS now-playing with transport buttons), free text and blank pages; messages from scripts over D-Bus
- Macros: press/release/tap/delay steps, play once / while held / toggle / N times, recorder in the GUI (replace or insert, undo/redo, change a key and its release at once)
- `systemd --user` service, udev rule, D-Bus API `org.g13d`

## Requirements

| What | Why | Fedora | Debian / Ubuntu | Arch |
|---|---|---|---|---|
| Linux ≥ 6.19 with `hid_lg_g15` | G13 input, LEDs, backlight | kernel | kernel | kernel |
| Python ≥ 3.12 | runtime | `python3` | `python3` | `python` |
| [evdev](https://pypi.org/project/evdev/) | read keypad, write uinput | `python3-evdev` | `python3-evdev` | `python-evdev` |
| [dbus-next](https://pypi.org/project/dbus-next/) | D-Bus API | `python3-dbus-next` | `python3-dbus-next` | `python-dbus-next` |
| [Pillow](https://pypi.org/project/Pillow/) | LCD rendering | `python3-pillow` | `python3-pil` | `python-pillow` |
| [pyudev](https://pypi.org/project/pyudev/) | hotplug | `python3-pyudev` | `python3-pyudev` | `python-pyudev` |
| [psutil](https://pypi.org/project/psutil/) | system LCD page | `python3-psutil` | `python3-psutil` | `python-psutil` |
| PyGObject + GTK4 ≥ 4.12 + libadwaita ≥ 1.7 (GUI only) | `g13-gui` | `python3-gobject gtk4 libadwaita` | `python3-gi gir1.2-gtk-4.0 gir1.2-adw-1` | `python-gobject gtk4 libadwaita` |

All Python dependencies are declared in `pyproject.toml`; `pip` resolves them if the distro
packages are missing.

## Install on Fedora (COPR)

Packages for Fedora 43, 44 and rawhide are built on [COPR](https://copr.fedorainfracloud.org/coprs/mrdodo/g13d/):

```sh
sudo dnf copr enable mrdodo/g13d
sudo dnf install g13d
systemctl --user enable --now g13d
```

Then replug the G13 so the udev rule gives you access to it, and open *G13 Configuration*.
Per-application profiles need the GNOME Shell extension, installed with `g13d` by default
(`gnome-shell-extension-g13d`): `gnome-extensions enable g13d@g13d.org`, then log out and back in.

## Install from source (single user)

```sh
git clone https://github.com/MrPanda88/g13d && cd g13d
make dev              # all of the steps below
g13ctl status
```

`make dev` runs, in order: `make install-udev` (asks for sudo: `/etc/udev/rules.d/70-g13d.rules`),
`make install` (`pip install --user -e .`, systemd user unit, desktop entry), `make install-extension`
(GNOME Shell extension for per-application profiles; log out and back in once) and `make enable`
(start now and at every login). The code is installed in editable mode: after a change,
`systemctl --user restart g13d` is enough. Remove the Fedora package first if you installed it
(`sudo dnf remove g13d gnome-shell-extension-g13d`); `make dev` refuses to run next to it.

If another G13 driver is running (libusb based), stop it first and replug the device: the kernel
driver can only bind when nothing else holds the USB interface. `g13ctl diagnose` tells you what
the kernel sees.

## Configure

Profiles live in `~/.config/g13d/profiles/*.toml`. A `Default` profile is created on first run:

```toml
name = "Default"
backlight = [51, 153, 255]

[stick]
mode = "keys"          # keys | mouse | scroll | passthrough
deadzone = 0.25

[m1]
G1 = "KEY_1"                                 # single key (evdev name)
G8 = { combo = ["KEY_LEFTCTRL", "KEY_C"] }   # several keys together
G9 = { macro = "hello" }                     # macro of this profile ([macros.hello] below) or a global one
G10 = { mouse = "BTN_LEFT" }
G11 = { mode = 2 }                           # jump to M2
G12 = { profile = "Gaming" }
LCD_MENU = { lcd_page = "next" }
STICK_UP = "KEY_UP"
```

Then `g13ctl reload`. `~/.config/g13d/config.toml` holds the global settings: `default_profile` (the
profile loaded when the daemon starts; empty = restore the last one used; the star in the GUI sets
it) and the LCD pages, which are the same whatever the profile:

```toml
[lcd]
pages = ["status", "clock", "system", "media"]   # also: profiles, text, blank
options = { clock_style = "classic" }            # classic | minimal | numbers | plain | radar | orbit | bars | binary | digital
```

The round button left of the LCD keys cycles pages; on the status page the
four LCD keys select M1/M2/M3 and the next profile. Bind `LCD1`..`LCD4` in a profile to override
that, except on the profiles page (up, down, activate, lock) and the media page (previous, play/pause,
next, next player), which keep the four keys for themselves and show what they do along the bottom. Key names are Linux evdev names (`KEY_A`, `KEY_LEFTSHIFT`, …); they refer
to physical positions, your keyboard layout is applied by the compositor as usual.

## Per-application profiles

A profile can be linked to an application: when that application has the focus the G13 switches to
the profile, and goes back to the profile you had chosen when it loses it (alt-tab included). Set it
from the profile's right-click menu → *Application…*: type a rule (window class, app id or process
name, `*` allowed, e.g. `steam_app_*`), pick one of the open windows, or press *Capture*, switch to
the application and press **LCD 3** under the screen. `g13ctl apps` lists what the desktop reports,
`g13ctl capture PROFILE` starts a capture, `auto_profiles = false` in `config.toml` turns the whole
thing off.

Linking an application also fetches its **icon** for the profile tile (kept in `~/.config/g13d/icons/`;
an icon you chose yourself is never replaced). Steam games (`steam_app_<id>`, or any game started by
Steam) get their client icon from Steam's local cache (a game Steam has never shown has none yet);
other applications get the icon of their desktop entry. Right-click → *Find icon* runs the lookup again.
g13d never goes on the network.

A **locked** profile (right-click → *Lock*, `g13ctl lock NAME`, or LCD 4 on the profiles page) is
activated and kept whatever the focused application; one profile at most is locked, switching to
another profile by hand releases the lock.

Wayland does not let a program see the focused window, so this needs a tiny **GNOME Shell
extension** shipped with g13d: `make install-extension`, then log out and back in once. `g13ctl
status` says whether focus tracking is active. Other desktops can provide the same D-Bus interface
(`org.g13d.Shell` at `/org/g13d/Shell`, see `g13d/data/gnome-shell/`).

## Macros

Macros belong to a profile: they live in its file as `[macros.NAME]` tables and are bound with
`{ macro = "NAME" }`. Duplicating a profile copies them. A macro can also be made **global** (GUI:
right-click it → Make global): it then lives in `~/.config/g13d/global/macros/NAME.toml` and every
profile has it (a profile's own macro of the same name wins).

```toml
[macros.example]
description = "Select the current line and copy it"
repeat = "once"            # once | while_held | toggle | count (with count = N; a new press stops it)
repeat_delay = 0           # ms between loops
steps = [
  { tap = "KEY_HOME" },
  { press = "KEY_LEFTSHIFT" },
  { tap = "KEY_END" },
  { release = "KEY_LEFTSHIFT" },
  { delay = 30 },          # milliseconds
  { press = "KEY_LEFTCTRL" },
  { tap = "KEY_INSERT" },
  { release = "KEY_LEFTCTRL" },
]
```

**Key names are physical positions.** `KEY_A` is the key left of `S`: it types `a` on QWERTY but
`q` on AZERTY, so `Ctrl+KEY_A` is Ctrl+Q there (and quits many apps). When editing TOML by hand on
a non-QWERTY layout, think in QWERTY positions; the GUI records keys by position so you never have to.

Steps may also use mouse buttons (`BTN_LEFT`, `BTN_RIGHT`, `BTN_MIDDLE`, …). `while_held` always
finishes the pass that is playing before it stops, so a macro that types a word never stops
half-way. Keys still held when a macro ends or is stopped are released automatically.
`g13ctl macro-run NAME` plays one immediately, `g13ctl macro-stop` stops everything.

## GUI

`g13-gui` (also "G13 Configuration" in the app grid) is a GTK4/libadwaita app with two layouts,
switched live from the menu (☰ → Layout):

- **GTK**: basic gtk layout
  - Profiles in a sidebar
  - A schematic keypad in the Keys tab
<img width="1170" height="810" alt="image" src="https://github.com/user-attachments/assets/68832ebb-c68d-4e62-afca-dc0c92ba526d" />

- **LGS** (after Logitech Gaming Software) :
  - The photo of the G13 with every key clickable
  - An *Assignments* panel on the left listing every known assignment and macro
    - drag one onto a key to bind it
      - dragging keys to keys also works (moves and replaces)
    - right-click to rename / edit / remove
    - + to add one
  - Profile tiles along the bottom
  - Key legends take the backlight colour of the profile and the assignment floats above each key
  - When the stick is not in *keys* mode its four directions show the mode instead and send you to the Stick tab.
<img width="1170" height="810" alt="image" src="https://github.com/user-attachments/assets/9e0d4d41-132f-46b2-91e5-f30839e35da1" />


In both:

- **Profiles**:
  - \+ creates one, based on the default profile when there is one (or any profile you pick, or empty)
  - Duplicate copies everything: bindings, assignment names and macros
  - Drag to reorder (the LCD and `g13ctl` follow); the LGS strip scrolls with the wheel and while dragging near its ends,
    and its grid button shows every profile at once, with the same commands
  - Click one to activate it on the device
  - Right-click (or the pencil button in the GTK sidebar) for rename / duplicate / export / icon / default / delete
  - ☰ → **Import profiles…** / **Export profiles…** (see below)
  - The star marks the profile loaded at startup
  - The GUI follows profile and mode switches made on the G13
- **Keys**:
  - Pick M1/M2/M3, click a key, choose what it does (or right-click it: Edit… / Unassign
  - The editor has an Unassign button too). Keys are learned by pressing them (Esc included). A key shows the name of its assignment (as listed in the library)
  - Its tooltip shows what the key prints with your real layout
  - Keys light up when pressed on the device
  - ☰ → **Find a key…** (Ctrl+F, or `g13ctl find TEXT`): which key does it? Type an assignment name, a key or a
    macro name to list every key bound to it in the profile shown (tick *All profiles* for every one), in every
    mode; a result opens it and the key blinks
- **Stick**:
  - Keys / pointer / scroll / passthrough, dead zone, speeds
<img width="1110" height="603" alt="image" src="https://github.com/user-attachments/assets/29f9ab78-5762-4fbe-aad2-6791493bd1c1" />

- **LCD & Light**:
  - Backlight colour with a hue wheel, R G B sliders and presets (applied live)
  - LCD pages on/off and order (drag or arrows)
  - Page settings (clock dial style)
  - Preview rendered with the daemon's code and your backlight colour
<img width="1110" height="603" alt="image" src="https://github.com/user-attachments/assets/d99a3316-d617-4cb7-b893-d4e832a95c94" />
<img width="1081" height="474" alt="image" src="https://github.com/user-attachments/assets/3539e78e-af2c-4e78-be50-b0541e738ba1" />
<img width="1070" height="321" alt="image" src="https://github.com/user-attachments/assets/d452883d-7f4e-4666-bb0c-12495305dd1b" />

- **Macros**:
  - Tab for GTK layout
  - Included in "keys" tab on "LGS" layout
  - Multiple styles
  - Create
  - Record like Logitech Gaming Software
    - press Record, type, press Record again or MR on the G13
    - Recording replaces the steps (togglable)
  - Add key or mouse steps by hand
  - Edit delays
  - A press and its release show as one **Hold** row ("Hold Shift for 140 ms"), with the keys pressed meanwhile on
    rows under it; it moves, copies and goes away with them. Add step → *Hold a key…* adds one (press, wait,
    release); select steps, then right-click → *Hold a key around…* to hold a key during them
  - Drag to reorder
  - Click a step to select it (click again to unselect), Shift+click for a range, Ctrl+click to add or remove one;
    then remove (Delete), copy (Ctrl+C), cut (Ctrl+X), paste after them (Ctrl+V, also into another macro) or
    duplicate them (Ctrl+D), from the keyboard, the buttons over the list or the right-click menu
  - Add before/after with right click
  - Replace key by clicking it
  - Undo/Redo
  - Simplify
    - Remove all waits
    - Change all waits at once
    - Slower/faster waits
    - Convert press+release into tap
      - Keeps press over 400ms long
      - Keeps modifier keys (shift, alt, etc.)
  - Play on the device
<img width="1110" height="807" alt="image" src="https://github.com/user-attachments/assets/3fc9c1e3-08ac-41c6-b2c6-61b957838d11" />
  
  
Every change is saved immediately and the daemon reloads it. Profiles are plain TOML, so the GUI
and a text editor can be mixed freely. Each profile has its own assignment library (`[actions]` in its
file, label → action, the names keys show): it is seeded from the profile's bindings and grows with every
binding you make. Right-click an entry → Make global to put it in `~/.config/g13d/global/actions.toml`,
shared by every profile (marked with a globe). Configurations from before 1.5 (one shared `actions.toml` and
`macros/`) are converted once: each profile gets the names and macros it uses, the old files are kept as
`*.pre-1.5`.

## Import and export

☰ → **Export profiles…** writes the profiles you tick into one zip file (right-click a profile → Export… for a single
one). Each profile goes with its assignment names, its macros, the global names and macros its keys use, and its icon,
so the file is complete on another machine.

☰ → **Import profiles…** takes one or several files at once and lists the profiles they hold before importing:

- g13d exports (`.zip`) and single profile files (`.toml`, as in `~/.config/g13d/profiles/`)
- **Logitech Gaming Software** profiles (`.xml`: LGS exports, or the files in its profiles folder on Windows). The
  G13 assignments of each mode, the commands they use and the G13 backlight are converted; LGS command names name
  the keys. Keys are read as physical positions, so they stay where they were on Windows whatever the keyboard
  layout. Commands with no equivalent (LGS shared commands missing from the file, scripts, shortcuts to programs)
  are left out and listed (ⓘ). A profile made for a Steam game that is installed is linked to it and gets its icon;
  for a game that is not installed, link it yourself (right-click → Application…).

A profile with the name of an existing one is imported under a new name, or replaces it if you choose so.

## CLI

```
g13ctl status | profiles | profile NAME | mode 1..3 | backlight R G B | macros | macro-run NAME | macro-stop
g13ctl lcd-page NAME|next|prev | lcd-text "message" [-s 5]  (-s 0: persistent text page) | reload | watch | diagnose
g13ctl apps | capture PROFILE | lock [PROFILE]       (per-application profiles)
g13ctl find TEXT                                      (which key does it, in every profile)
g13ctl export OUT.zip [PROFILE...]                    (all profiles when none is named)
g13ctl import FILE... [--replace]                     (.zip, .toml, LGS .xml)
```

## D-Bus

Service `org.g13d`, object `/org/g13d/Daemon`, interface `org.g13d.Daemon`: properties
`Connected`, `CurrentProfile`, `CurrentMode`, `Profiles`, `Recording`, `CurrentLcdPage`, `LcdPages`,
`AvailableLcdPages`, `Macros`, `ActiveMacros`; methods `SetProfile`,
`SetMode`, `ReloadConfig`, `SetBacklight`, `LcdPage`, `LcdText`, `RunMacro`, `StopMacros`, `SetRecording`,
`GetStatus`; signals
`ProfileChanged`, `ModeChanged`, `DeviceChanged`, `KeyEvent`, `RecordingChanged`, `LcdPageChanged`.

## Privacy and security

- **No network.** g13d never connects anywhere: application icons come from local files only (icon themes, Steam's
  local cache, desktop entries).
- **Your configuration is private**: `~/.config/g13d` is readable by your account only (folders 0700, files 0600;
  an older configuration is tightened at startup), and so are exports. Recorded macros are plain text: do not
  record passwords, they would also go into exports.
- **Focused window.** The GNOME Shell extension tells the daemon which application has the focus (its window class
  and application id, never the window title). It answers only the g13d daemon and sends focus changes to it alone,
  so other programs on the session bus cannot follow which windows you use. To tell a Steam game, the daemon reads
  the focused process's `SteamAppId` / `SteamGameId` from `/proc/<pid>/environ`; the rest of that environment is
  dropped while reading and nothing is stored.
- **Imported profiles** are listed before importing, with what deserves a look (a rule applying to every
  application, macros or keys pressing Enter after typed keys, Ctrl+Alt or Super). An imported profile never keeps
  an icon path; an export only carries icons kept in g13d's own folder.
- **D-Bus API** (`org.g13d`, below): like any session service, every program running in your session can call it:
  switch profile or mode, show LCD text, run your macros, and watch `KeyEvent` (G13 key presses, which the GUI uses
  to light the keys). Programs in a Flatpak sandbox cannot, unless given access to `org.g13d`.
- **Input injection.** The udev rule gives the user at the seat access to `/dev/uinput` (the virtual keyboard and
  mouse that type your bindings and macros): any program you run could use it to type keys, as with other input
  tools that rely on it (ydotool, input remappers). The G13's LED brightness and colour files are writable by every
  local account (sysfs attributes cannot carry per-user permissions).

## Hardware notes

See `docs/HARDWARE.md` for the HID protocol as exposed by the kernel driver (LED class names,
LCD report layout, evdev codes).

## License

MIT.
