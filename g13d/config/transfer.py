"""Export and import of profiles.

An export is a zip archive holding one or several profiles:

    manifest.toml            format = 1, generator = "g13d X.Y.Z", profiles = [file names]
    profiles/NAME.toml       the profile, made self-contained: the global assignment names and macros its keys use
                             are copied into it
    icons/FILE               the profile's icon when it is an image file (its `icon` then reads "icons/FILE")

Import reads such archives, single profile files (.toml, as found in ~/.config/g13d/profiles) and Logitech Gaming
Software XML exports (config/lgs.py), several files at once.
"""
from __future__ import annotations

import io
import os
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from g13d import __version__

from . import tomlout
from .library import ActionLibrary
from .lgs import LgsError, is_lgs, read_lgs
from .loader import ConfigStore, safe_stem
from .macro import Macro
from .model import MODES, ConfigError, Profile
from .private import private_dir, write_private

FORMAT = 1
# what a file may hold at most: anything bigger is not a profile (and a zip could unpack to gigabytes)
MAX_FILE = 20 * 1024 * 1024
MAX_ENTRY = 5 * 1024 * 1024
MAX_TOTAL = 50 * 1024 * 1024
MAX_PROFILES = 500
ICON_EXTS = (".png", ".svg", ".jpg", ".jpeg", ".ico", ".webp")


class TransferError(ValueError):
    pass


@dataclass
class Incoming:
    """A profile read from a file, not saved yet."""
    profile: Profile
    source: str                                 # file it came from (shown to the user)
    icon_data: bytes | None = None              # image carried by an archive
    icon_ext: str = ""
    steam_names: list[str] = field(default_factory=list)   # LGS: names to look the Steam game up with
    warnings: list[str] = field(default_factory=list)


# ---- export -------------------------------------------------------------------------------------
def self_contained(prof: Profile, global_library: ActionLibrary, global_macros: dict[str, Macro]) -> Profile:
    """A copy of `prof` that carries the global names and macros its keys use (a profile's own items win)."""
    out = prof.copy(prof.name)
    used = [a for m in MODES for a in out.modes.get(m, {}).values()]
    for a in used:
        if a.type == "macro" and a.name not in out.macros and a.name in global_macros:
            out.macros[a.name] = global_macros[a.name].copy()
        elif a.type not in ("none", "macro") and out.library.find(a) is None:
            entry = global_library.find(a)
            if entry is not None:
                out.library.add(a, entry.label)
    return out


def export_profiles(profiles: list[Profile], dest: Path, global_library: ActionLibrary,
                    global_macros: dict[str, Macro], icons_dir: Path) -> None:
    """Write the archive (private to the user, like the configuration). Only icons kept in g13d's icons folder go in
    it, never another file a profile happens to point at."""
    files: list[str] = []
    icons_root = icons_dir.resolve()
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as z:
        for prof in profiles:
            out = self_contained(prof, global_library, global_macros)
            stem = _unique(safe_stem(prof.name), files)
            icon = Path(out.icon).resolve() if out.icon and Path(out.icon).is_absolute() else None
            if icon is not None and icon.is_relative_to(icons_root) and icon.suffix.lower() in ICON_EXTS and icon.is_file():
                arc = f"icons/{stem}{icon.suffix.lower()}"
                z.write(icon, arc)
                out.icon = arc
            z.writestr(f"profiles/{stem}.toml", tomlout.dumps(out.to_toml()))
            files.append(stem)
        z.writestr("manifest.toml", tomlout.dumps({"format": FORMAT, "generator": f"g13d {__version__}",
                                                   "profiles": [f"{s}.toml" for s in files]}))
    dest.chmod(0o600)


def _unique(stem: str, taken: list[str]) -> str:
    out, i = stem, 2
    while out.casefold() in {t.casefold() for t in taken}:
        out, i = f"{stem}_{i}", i + 1
    return out


# ---- import -------------------------------------------------------------------------------------
def read_file(path: Path) -> list[Incoming]:
    """Every profile in `path` (g13d archive, g13d profile .toml or LGS .xml). A file that cannot be read for any
    reason raises TransferError, and only that."""
    try:
        if path.stat().st_size > MAX_FILE:
            raise TransferError(f"{path.name}: too big for a profile file")
        data = path.read_bytes()
    except OSError as e:
        raise TransferError(f"{path.name}: {e.strerror or e}") from None
    try:
        return _read(data, path)
    except TransferError:
        raise
    except (ValueError, KeyError, TypeError, ConfigError, zipfile.BadZipFile, RuntimeError, EOFError) as e:
        raise TransferError(f"{path.name}: unreadable file ({e})") from None


def _read(data: bytes, path: Path) -> list[Incoming]:
    if zipfile.is_zipfile(io.BytesIO(data)):
        return _read_archive(data, path.name)
    if is_lgs(data):
        try:
            found = read_lgs(data)
        except LgsError as e:
            raise TransferError(f"{path.name}: {e}") from None
        return [Incoming(lp.profile, path.name, steam_names=[n for n in (lp.steam_installdir, lp.profile.name) if n],
                         warnings=lp.warnings) for lp in found]
    prof = _profile(data, path.stem, path.name)
    _drop_icon_path(prof)
    return [Incoming(prof, path.name)]


def _drop_icon_path(prof: Profile) -> None:
    """An imported profile never keeps an icon file path (a file of another machine, or one of this machine a crafted
    profile points at, which a later export would carry away); a themed icon name is harmless and kept."""
    if "/" in prof.icon or "\\" in prof.icon:
        prof.icon = ""


def _profile(data: bytes, stem: str, source: str) -> Profile:
    try:
        prof = Profile.from_toml(tomllib.loads(data.decode("utf-8")), fallback_name=stem)
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, ConfigError) as e:
        raise TransferError(f"{source}: not a g13d profile ({e})") from None
    return prof


def _read_archive(data: bytes, source: str) -> list[Incoming]:
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = {i.filename: i for i in z.infolist()}
        budget = [MAX_TOTAL]

        def read(name: str) -> bytes:
            """An entry, refused when it is (or turns out, while inflating) bigger than an entry may be."""
            info = infos[name]
            if info.file_size > MAX_ENTRY or info.file_size > budget[0]:
                raise TransferError(f"{source}: {name} is too big")
            with z.open(info) as f:
                raw = f.read(MAX_ENTRY + 1)
            if len(raw) > MAX_ENTRY or len(raw) > budget[0]:
                raise TransferError(f"{source}: {name} is too big")
            budget[0] -= len(raw)
            return raw

        try:
            manifest = tomllib.loads(read("manifest.toml").decode("utf-8")) if "manifest.toml" in infos else {}
        except (UnicodeDecodeError, tomllib.TOMLDecodeError):
            manifest = {}
        fmt, listed = manifest.get("format", FORMAT), manifest.get("profiles", [])
        if not isinstance(fmt, int) or not isinstance(listed, list) or not all(isinstance(n, str) for n in listed):
            raise TransferError(f"{source}: damaged archive (manifest.toml)")
        if fmt > FORMAT:
            raise TransferError(f"{source}: made by a newer g13d ({manifest.get('generator', '?')}), update g13d first")
        files = [f"profiles/{n}" for n in listed] or \
            sorted(n for n in infos if n.startswith("profiles/") and n.endswith(".toml"))
        if not files:
            raise TransferError(f"{source}: no g13d profile in this archive")
        if len(files) > MAX_PROFILES:
            raise TransferError(f"{source}: too many profiles ({len(files)})")
        for f in files:
            if f not in infos:
                continue
            prof = _profile(read(f), Path(f).stem, f"{source}: {Path(f).name}")
            item = Incoming(prof, source)
            if prof.icon.startswith("icons/") and prof.icon in infos and Path(prof.icon).suffix.lower() in ICON_EXTS:
                item.icon_data, item.icon_ext = read(prof.icon), Path(prof.icon).suffix.lower()
            _drop_icon_path(prof)
            out.append(item)
    return out


ENTER = {"KEY_ENTER", "KEY_KPENTER"}
CTRL, ALT, SUPER = {"KEY_LEFTCTRL", "KEY_RIGHTCTRL"}, {"KEY_LEFTALT", "KEY_RIGHTALT"}, {"KEY_LEFTMETA", "KEY_RIGHTMETA"}


def review(prof: Profile) -> list[str]:
    """What deserves a look before importing a profile from someone else: a rule that would apply it to every
    application, and macros or key combinations that could run commands (Enter after typed keys, Ctrl+Alt, Super)."""
    notes = []
    rule = prof.app.strip()
    if rule and set(rule) <= {"*", "?"}:
        notes.append(f"Applies to every application (rule “{rule}”)")
    for name, macro in prof.macros.items():
        keys = [st.key for st in macro.steps if st.kind in ("press", "tap")]
        held: set[str] = set()
        flags = set()
        for st in macro.steps:
            if st.kind == "press":
                held.add(st.key)
            elif st.kind == "release":
                held.discard(st.key)
            if st.kind in ("press", "tap"):
                down = held | {st.key}
                if down & CTRL and down & ALT:
                    flags.add("Ctrl+Alt")
                if down & SUPER:
                    flags.add("Super")
        if ENTER & set(keys) and len(set(keys) - ENTER) > 0:
            flags.add("types keys then Enter")
        if flags:
            notes.append(f"Macro “{name}”: {', '.join(sorted(flags))}")
    for a in {a for m in MODES for a in prof.modes.get(m, {}).values() if a.type == "combo"}:
        keys = set(a.keys)
        if (keys & CTRL and keys & ALT) or keys & SUPER:
            notes.append(f"Key combination {a.describe()}")
    return notes


def unique_profile_name(name: str, taken: set[str]) -> str:
    """`name`, or "name (2)", "name (3)"… when a profile (case-insensitively, or by file name) already has it."""
    used = {t.casefold() for t in taken} | {safe_stem(t).casefold() for t in taken}
    out, i = name, 2
    while out.casefold() in used or safe_stem(out).casefold() in used:
        out, i = f"{name} ({i})", i + 1
    return out


def save_incoming(store: ConfigStore, item: Incoming, name: str) -> Profile:
    """Save an imported profile under `name` (replacing a profile of that name), with its icon."""
    prof = item.profile
    prof.name = name
    if item.icon_data:
        # a subfolder: automatic icon lookups keep it, like an icon the user chose
        icon = private_dir(store.icons_dir / "imported") / f"{safe_stem(name)}{item.icon_ext}"
        write_private(icon, item.icon_data)
        prof.icon = str(icon)
    store.save_profile(prof)
    return prof
