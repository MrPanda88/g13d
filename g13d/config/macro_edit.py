"""Pure helpers of the macro editor: matching press/release pairs, changing a key, undo/redo history, the rows of
the step list (a press and its release as one Hold row) and the operations on blocks of rows."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass

from g13d.hw.names import MODIFIERS

from . import tomlout
from .macro import Step
from .model import ConfigError


def partner(steps: list[Step], i: int) -> int | None:
    """Index of the release that ends the press at `i` (or of the press that the release at `i` ends)."""
    s = steps[i]
    if s.kind not in ("press", "release"):
        return None
    forward = s.kind == "press"
    depth = 0
    rng = range(i + 1, len(steps)) if forward else range(i - 1, -1, -1)
    for j in rng:
        t = steps[j]
        if t.key != s.key or t.kind == "tap" or t.kind == "delay":
            continue
        if t.kind == s.kind:
            depth += 1                 # nested press of the same key (rare): skip its own release
        elif depth:
            depth -= 1
        else:
            return j
    return None


def replace_key(steps: list[Step], i: int, key: str) -> list[Step]:
    """Steps with the key of step `i` changed, and the one of its press/release partner with it."""
    out = list(steps)
    for k in (i, partner(steps, i)):
        if k is not None and out[k].kind != "delay":
            out[k] = Step(out[k].kind, key)
    return out


class History:
    """Undo/redo of a step list. push() the steps *before* a change; changes with the same non-None `tag` in a
    row (e.g. one delay being spun) make a single undo entry."""

    def __init__(self, limit: int = 200):
        self._limit = limit
        self.reset()

    def reset(self) -> None:
        self._undo: list[tuple[Step, ...]] = []
        self._redo: list[tuple[Step, ...]] = []
        self._tag: object = None

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def push(self, steps: list[Step], tag: object = None) -> None:
        if tag is not None and tag == self._tag and self._undo:
            return
        self._undo.append(tuple(steps))
        del self._undo[:-self._limit]
        self._redo.clear()
        self._tag = tag

    def undo(self, current: list[Step]) -> list[Step] | None:
        if not self._undo:
            return None
        self._redo.append(tuple(current))
        self._tag = None
        return list(self._undo.pop())

    def redo(self, current: list[Step]) -> list[Step] | None:
        if not self._redo:
            return None
        self._undo.append(tuple(current))
        self._tag = None
        return list(self._redo.pop())


HOLD_MS = 400          # held this long, a key starts auto-repeating (or is held on purpose, e.g. walking in a game)


def merge_taps(steps: list[Step]) -> list[Step]:
    """Typing simplified: each key press becomes a tap where it was pressed, its release goes. Fast typing overlaps
    keys (T down, E down, T up…); tapping at the press keeps the order and the modifiers each key saw.

    Kept as press / release: modifiers (their hold is what makes the keys pressed meanwhile upper case, Ctrl+…),
    mouse buttons (holding one drags), keys held HOLD_MS or longer, and presses without a release. Waits left side
    by side once a release is gone are merged, so the presses keep their timing."""
    drop: set[int] = set()
    taps: set[int] = set()
    for i, s in enumerate(steps):
        if s.kind != "press" or s.key in MODIFIERS or s.key.startswith("BTN_"):
            continue
        j = partner(steps, i)
        if j is None or sum(steps[k].ms for k in range(i + 1, j) if steps[k].kind == "delay") >= HOLD_MS:
            continue
        taps.add(i)
        drop.add(j)
    out: list[Step] = []
    for i, s in enumerate(steps):
        if i in drop:
            continue
        s = Step.tap(s.key) if i in taps else s
        if s.kind == "delay" and out and out[-1].kind == "delay":
            out[-1] = Step.delay(out[-1].ms + s.ms)
        else:
            out.append(s)
    return out


# ---- rows of the editor: a press and its release shown as one "Hold" row -----------------------------
@dataclass(frozen=True)
class Row:
    """One row of the step list. A hold row stands for a press, everything up to its release, and the release;
    the key steps pressed meanwhile get rows of their own under it (depth + 1). A hold with only waits inside
    folds them into its duration."""
    kind: str               # "step" | "hold"
    start: int              # first step index (the press, for a hold)
    end: int                # last step index (the release, for a hold)
    depth: int = 0
    ms: int = 0             # hold: total wait while held
    keys_inside: bool = False

    @property
    def indices(self) -> range:
        return range(self.start, self.end + 1)


def _nested(steps: list[Step], i: int, r: int) -> bool:
    """Every press / release between i and r has its partner between them too (a hold can then hold them)."""
    for j in range(i + 1, r):
        if steps[j].kind in ("press", "release"):
            p = partner(steps, j)
            if p is None or not i < p < r:
                return False
    return True


def rows(steps: list[Step]) -> list[Row]:
    out: list[Row] = []

    def walk(a: int, b: int, depth: int) -> None:
        i = a
        while i < b:
            s = steps[i]
            r = partner(steps, i) if s.kind == "press" else None
            if r is not None and r < b and _nested(steps, i, r):
                inner = steps[i + 1:r]
                keys = any(t.kind != "delay" for t in inner)
                out.append(Row("hold", i, r, depth, sum(t.ms for t in inner if t.kind == "delay"), keys))
                if keys:
                    walk(i + 1, r, depth + 1)
                i = r + 1
                continue
            out.append(Row("step", i, i, depth))
            i += 1
    walk(0, len(steps), 0)
    return out


def selected_indices(table: list[Row], selected: list[int]) -> list[int]:
    """Step indices of the selected rows (a hold row brings its whole block), in order."""
    return sorted({i for k in selected for i in table[k].indices})


def remove_rows(steps: list[Step], table: list[Row], selected: list[int]) -> list[Step]:
    gone = set(selected_indices(table, selected))
    return [s for i, s in enumerate(steps) if i not in gone]


def move_row(steps: list[Step], table: list[Row], src: int, dest: int) -> list[Step]:
    """Row `src` (and its block) moved to where row `dest` is: after it when moving down, before it when moving up.
    A row moved into its own block does not move."""
    a, b = table[src].start, table[src].end
    d0, d1 = table[dest].start, table[dest].end
    if src == dest or a <= d0 <= b:
        return list(steps)
    block = steps[a:b + 1]
    rest = steps[:a] + steps[b + 1:]
    at = d1 + 1 - len(block) if dest > src else d0
    return rest[:at] + block + rest[at:]


def set_hold_ms(steps: list[Step], row: Row, ms: int) -> list[Step]:
    """A hold with only waits inside: one wait of `ms` (none for 0)."""
    return steps[:row.start + 1] + ([Step.delay(ms)] if ms else []) + steps[row.end:]


# ---- clipboard: steps as text, so they can be pasted into another macro (or shared) ---------------
CLIPBOARD_HEADER = "# g13d macro steps\n"


def steps_to_text(steps: list[Step]) -> str:
    return CLIPBOARD_HEADER + tomlout.dumps({"steps": [s.to_toml() for s in steps]})


def steps_from_text(text: str) -> list[Step] | None:
    """Steps copied by steps_to_text (or written by hand the same way), None when the text is not that."""
    try:
        raw = tomllib.loads(text).get("steps")
        if not isinstance(raw, list) or not raw:
            return None
        return [Step.from_toml(d) for d in raw]
    except (tomllib.TOMLDecodeError, ConfigError, AttributeError):
        return None
