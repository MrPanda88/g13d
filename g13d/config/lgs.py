"""Import of Logitech Gaming Software profiles (the XML files LGS exports, or finds in its profiles folder).

Only what concerns the G13 is read: its assignments (G1-G22, the stick buttons and directions, per M mode), the
macros they use and the G13 backlight. LGS macro names become the assignment names of the profile; key sequences
become macros of the profile. LGS key values are physical (QWERTY) positions, like evdev's KEY_* names, so a key
lands where it was on Windows whatever the keyboard layout.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import PureWindowsPath

from g13d.hw.names import key_code

from .macro import Macro, Step
from .macro_edit import merge_taps
from .model import Action, ConfigError, Profile, StickConfig

G13_CATEGORY = "LeftHandedController"
CONTEXT = {f"G{i}": f"G{i}" for i in range(1, 23)} | {
    "G23": "STICK_BTN_LEFT", "G24": "STICK_BTN_DOWN", "G25": "STICK_PRESS",
    "G26": "STICK_UP", "G27": "STICK_RIGHT", "G28": "STICK_DOWN", "G29": "STICK_LEFT",
}
SPECIAL = {
    "LSHIFT": "KEY_LEFTSHIFT", "RSHIFT": "KEY_RIGHTSHIFT", "LCTRL": "KEY_LEFTCTRL", "RCTRL": "KEY_RIGHTCTRL",
    "LALT": "KEY_LEFTALT", "RALT": "KEY_RIGHTALT", "LWIN": "KEY_LEFTMETA", "RWIN": "KEY_RIGHTMETA",
    "SPACEBAR": "KEY_SPACE", "ESCAPE": "KEY_ESC", "TILDE": "KEY_GRAVE", "BACKSPACE": "KEY_BACKSPACE",
    "CAPSLOCK": "KEY_CAPSLOCK", "NUMPLUS": "KEY_KPPLUS", "NUMMINUS": "KEY_KPMINUS", "NUMENTER": "KEY_KPENTER",
    "NUMSLASH": "KEY_KPSLASH", "NUMSTAR": "KEY_KPASTERISK", "NUMDOT": "KEY_KPDOT", "NUMLOCK": "KEY_NUMLOCK",
    "RETURN": "KEY_ENTER", "PAGEUP": "KEY_PAGEUP", "PAGEDOWN": "KEY_PAGEDOWN", "PRINTSCREEN": "KEY_SYSRQ",
    "SCROLLLOCK": "KEY_SCROLLLOCK", "PAUSE": "KEY_PAUSE", "APPS": "KEY_COMPOSE",
}
MOUSE = {"left": "BTN_LEFT", "right": "BTN_RIGHT", "middle": "BTN_MIDDLE", "back": "BTN_SIDE", "forward": "BTN_EXTRA",
         "leftclick": "BTN_LEFT", "rightclick": "BTN_RIGHT", "middleclick": "BTN_MIDDLE",
         "backclick": "BTN_SIDE", "forwardclick": "BTN_EXTRA"}
MEDIA = {"playpause": "KEY_PLAYPAUSE", "nexttrack": "KEY_NEXTSONG", "previoustrack": "KEY_PREVIOUSSONG",
         "stop": "KEY_STOPCD", "mute": "KEY_MUTE", "volumeup": "KEY_VOLUMEUP", "volumedown": "KEY_VOLUMEDOWN"}
MAX_DELAY_MS = 600_000          # 10 minutes: longer waits are malformed files
REPEAT = {None: "once", "": "once", "none": "once", "toggle": "toggle", "pressed": "while_held"}


@dataclass
class LgsProfile:
    profile: Profile
    target: str = ""            # the Windows executable LGS linked the profile to, "" = none
    warnings: list[str] = field(default_factory=list)

    @property
    def steam_installdir(self) -> str:
        """Folder name under steamapps/common of the target, "" when it is not a Steam game."""
        parts = [p.casefold() for p in PureWindowsPath(self.target).parts]
        if "common" in parts and parts.index("common") > 0 and parts[parts.index("common") - 1] == "steamapps":
            i = parts.index("common") + 1
            return PureWindowsPath(self.target).parts[i] if i < len(parts) else ""
        return ""


class LgsError(ValueError):
    pass


def _tag(el: ET.Element) -> str:
    return el.tag.split("}")[-1]


def _int(value: str | None, what: str, low: int, high: int, default: int = 0) -> int:
    """An integer attribute of the file, within [low, high]; anything else is a malformed file (LgsError)."""
    if value is None or value == "":
        return default
    try:
        n = int(value)
    except ValueError:
        raise LgsError(f"{what} is not a number ({value[:20]!r})") from None
    if not low <= n <= high:
        raise LgsError(f"{what} out of range ({n})")
    return n


def _key(value: str) -> str:
    if value in SPECIAL:
        name = SPECIAL[value]
    elif re.fullmatch(r"NUM\d", value):
        name = "KEY_KP" + value[3:]
    else:
        name = "KEY_" + value
    try:
        key_code(name)
    except KeyError:
        raise LgsError(f"unknown key {value!r}") from None
    return name


def _steps(body: ET.Element) -> list[Step]:
    out = []
    for el in body:
        t = _tag(el)
        if t == "delay":
            out.append(Step.delay(_int(el.get("milliseconds"), "delay", 0, MAX_DELAY_MS)))
        elif t in ("key", "mousebutton"):
            k = _key(el.get("value", "")) if t == "key" else MOUSE.get(el.get("button", ""))
            if k is None:
                raise LgsError(f"unknown mouse button {el.get('button')!r}")
            out.append(Step.press(k) if el.get("direction") == "down" else Step.release(k))
        else:
            raise LgsError(f"unknown step {t!r}")
    return merge_taps(out)


def _action(m: ET.Element, macros: dict[str, Macro], warn: list[str]) -> Action | None:
    """The action of an LGS macro element; key sequences become macros of the profile (added to `macros`)."""
    if not len(m):
        return None
    body = m[0]
    kind, name = _tag(body), (m.get("name") or "").strip()
    if kind == "keystroke":
        keys = [_key(k.get("value", "")) for k in body if _tag(k) in ("key", "modifier")]
        if not keys:
            return None
        return Action.key(keys[0]) if len(keys) == 1 else Action.combo(*keys)
    if kind in ("mousefunction", "media"):
        task = body[0].get("task", "") if len(body) else ""
        if kind == "media" and task in MEDIA:
            return Action.key(MEDIA[task])
        if task in MOUSE:
            return Action.mouse(MOUSE[task])
        if task in ("copy", "cut", "paste"):
            return Action.combo("KEY_LEFTCTRL", {"copy": "KEY_C", "cut": "KEY_X", "paste": "KEY_V"}[task])
        warn.append(f"“{name}”: {kind} {task!r} has no equivalent, skipped")
        return None
    if kind != "multikey":
        warn.append(f"“{name}”: LGS {kind} commands have no equivalent, skipped")
        return None
    steps = _steps(body)
    repeat = REPEAT.get(m.get("repeatmode"), "once")
    delay = _int(m.get("repeatdelay"), "repeat delay", 0, MAX_DELAY_MS)
    # a lone press repeated (LGS auto-clicker): taps
    if repeat != "once" and len(steps) == 1 and steps[0].kind == "press":
        steps = [Step.tap(steps[0].key)]
    if repeat == "once" and len(steps) == 1 and steps[0].kind == "tap":
        k = steps[0].key
        return Action.mouse(k) if k.startswith("BTN_") else Action.key(k)
    new = Macro(name or "Macro", steps, repeat, delay if repeat != "once" else 0, "LGS")
    for other in macros.values():
        if (other.steps, other.repeat, other.repeat_delay_ms) == (new.steps, new.repeat, new.repeat_delay_ms):
            return Action.macro(other.name)
    base, i = new.name, 2
    while new.name.casefold() in {n.casefold() for n in macros}:
        new.name, i = f"{base} {i}", i + 1
    macros[new.name] = new
    return Action.macro(new.name)


def _profile(p: ET.Element) -> LgsProfile:
    name = (p.get("name") or "").strip() or "LGS profile"
    prof = Profile(name, stick=StickConfig(mode="keys"))
    out = LgsProfile(prof)
    target = next((t.get("path", "") for t in p.iter() if _tag(t) == "target"), "")
    out.target = target
    lgs_macros = {m.get("guid"): m for m in p.iter() if _tag(m) == "macro"}
    for a in p.iter():
        if _tag(a) != "assignments" or not a.get("devicecategory", "").endswith(G13_CATEGORY):
            continue
        # M1 first: when one action has several LGS names, the M1 one names it
        for x in sorted(a, key=lambda x: x.get("shiftstate", "1")):
            control = CONTEXT.get(x.get("contextid", ""))
            mode = x.get("shiftstate", "1")
            if control is None or mode not in ("1", "2", "3"):
                continue
            mode = int(mode)
            m = lgs_macros.get(x.get("macroguid"))
            if m is None:
                out.warnings.append(f"M{mode} {control}: its command is not in the file (LGS shared command), skipped")
                continue
            try:
                act = _action(m, prof.macros, out.warnings)
            except (LgsError, ConfigError) as e:
                out.warnings.append(f"M{mode} {control}: {e}, skipped")
                continue
            if act is None:
                continue
            prof.set_binding(mode, control, act)
            if act.type != "macro" and prof.library.find(act) is None:
                prof.library.add(act, (m.get("name") or "").strip())
    # the LCD menu key had no assignment in LGS (it cycled the LCD applets): same here
    for mode in (1, 2, 3):
        prof.set_binding(mode, "LCD_MENU", Action.lcd_page("next"))
    prof.library.add(Action.lcd_page("next"))
    for bl in p.iter():
        if _tag(bl) == "backlight" and bl.get("devicemodel", "").endswith("G13"):
            col = next((md.get("color", "") for md in bl if md.get("shiftstate") == "1"), "")
            if re.fullmatch(r"#[0-9a-fA-F]{6}", col):
                prof.backlight = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
            break
    return out


def is_lgs(data: bytes) -> bool:
    return b"logitech.com/Cassandra" in data[:2000]


def read_lgs(data: bytes) -> list[LgsProfile]:
    """Every profile of an LGS XML export (usually one)."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise LgsError(f"not an XML file: {e}") from None
    try:
        profiles = [_profile(p) for p in root.iter() if _tag(p) == "profile"]
    except (ConfigError, ValueError) as e:      # a malformed attribute the checks above did not foresee
        raise LgsError(f"malformed LGS profile ({e})") from None
    if not profiles:
        raise LgsError("no LGS profile in this file")
    return profiles
