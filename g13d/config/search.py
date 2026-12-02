"""Which key does X? Every binding of every profile whose name or action matches a search."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from .library import ActionLibrary
from .model import BINDABLE, MODES, Action, Profile


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[\W_]+", text.casefold()) if w]


def _matches(words: list[str], tokens: set[str]) -> bool:
    """Each query word takes a token of its own that starts with it, the longest words first."""
    free = set(tokens)
    for w in sorted(words, key=len, reverse=True):
        t = w if w in free else next((t for t in sorted(free) if t.startswith(w)), None)
        if t is None:
            return False
        free.discard(t)
    return True


@dataclass(frozen=True)
class Hit:
    profile: str
    mode: int
    control: str
    action: Action
    label: str              # the assignment's name in that profile (its library), else the action described


def find_bindings(profiles: list[Profile], global_library: ActionLibrary, query: str,
                  extra: Callable[[Action], str] | None = None) -> list[Hit]:
    """Bindings whose assignment name, action (evdev names, macro name...) or `extra` text (the GUI passes the
    layout-aware label) has, for every word of `query`, a word of its own starting with it (case ignored; "ctrl c"
    finds Ctrl+C, not Ctrl); in profile order, then mode, then key."""
    words = _words(query)
    if not words:
        return []
    order = {c: i for i, c in enumerate(BINDABLE)}
    hits = []
    for prof in profiles:
        for mode in MODES:
            for control, action in sorted(prof.modes.get(mode, {}).items(), key=lambda kv: order.get(kv[0], 999)):
                if action.type == "none":
                    continue
                entry = prof.library.find(action) or global_library.find(action)
                label = entry.label if entry is not None else action.describe()
                text = " ".join([label, action.describe(), action.name, *action.keys, extra(action) if extra else ""])
                if _matches(words, set(_words(text))):
                    hits.append(Hit(prof.name, mode, control, action, label))
    return hits
