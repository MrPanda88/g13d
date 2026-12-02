"""Which key does X? A search over the bindings of the selected profile, or of every profile (config/search.py); a
result opens its profile and mode, and the key lights up."""
from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from g13d.config.library import ActionLibrary  # noqa: E402
from g13d.config.model import Profile  # noqa: E402
from g13d.config.search import Hit, find_bindings  # noqa: E402

from .keymap import action_label  # noqa: E402
from .profiles_ui import profile_icon  # noqa: E402

CONTROL_NAMES = {"LCD_MENU": "LCD menu", "LCD1": "LCD 1", "LCD2": "LCD 2", "LCD3": "LCD 3", "LCD4": "LCD 4",
                 "STICK_PRESS": "Stick click", "STICK_BTN_LEFT": "Stick side button",
                 "STICK_BTN_DOWN": "Stick bottom button", "STICK_UP": "Stick up", "STICK_DOWN": "Stick down",
                 "STICK_LEFT": "Stick left", "STICK_RIGHT": "Stick right", "LIGHT": "Light key"}
MAX_SHOWN = 200
_all_profiles = False           # the last choice of the "All profiles" box, for the session


def control_name(control: str) -> str:
    return CONTROL_NAMES.get(control, control)


class FindDialog(Adw.Dialog):
    def __init__(self, profiles: list[Profile], current: str, global_library: ActionLibrary,
                 on_go: Callable[[Hit], None]):
        super().__init__(title="Find a key", content_width=560, content_height=600)
        self._profiles, self._current, self._library, self._on_go = profiles, current, global_library, on_go
        self._icons = {p.name: p for p in profiles}
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        view.add_top_bar(header)
        bar = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=6, margin_bottom=6)
        self._entry = Gtk.SearchEntry(placeholder_text="Name, key or macro", hexpand=True)
        self._entry.connect("search-changed", lambda *_: self._search())
        self._entry.connect("activate", lambda *_: self._go_first())
        bar.append(self._entry)
        self._all = Gtk.CheckButton(label="All profiles", active=_all_profiles or not current)
        self._all.connect("toggled", self._scope_changed)
        bar.append(self._all)
        view.add_top_bar(bar)
        self._list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
        self._list.connect("row-activated", lambda _l, row: self._go(row))
        self._status = Adw.StatusPage(icon_name="system-search-symbolic")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=12,
                       margin_start=12, margin_end=12)
        body.append(self._status)
        body.append(self._list)
        view.set_content(Gtk.ScrolledWindow(child=body, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.set_child(view)
        self.set_focus(self._entry)
        self._hits: list[Hit] = []
        self._search()

    def _scope_changed(self, *_: object) -> None:
        global _all_profiles
        _all_profiles = self._all.get_active()
        self._search()

    def _search(self) -> None:
        query = self._entry.get_text()
        everywhere = self._all.get_active()
        profiles = self._profiles if everywhere else [p for p in self._profiles if p.name == self._current]
        self._hits = find_bindings(profiles, self._library, query, extra=action_label)
        while (row := self._list.get_first_child()) is not None:
            self._list.remove(row)
        for hit in self._hits[:MAX_SHOWN]:
            shown = action_label(hit.action)
            row = Adw.ActionRow(title=hit.label, activatable=True, use_markup=False,
                                subtitle=f"{hit.profile} · M{hit.mode} · {control_name(hit.control)}"
                                + (f" · {shown}" if shown != hit.label else ""))
            row.add_prefix(profile_icon(self._icons.get(hit.profile), 28))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.hit = hit  # type: ignore[attr-defined]
            self._list.append(row)
        self._list.set_visible(bool(self._hits))
        self._status.set_visible(not self._hits)
        if query.strip() and not self._hits:
            self._status.set_title("No key does that")
            self._status.set_description(f"Nothing matches “{query.strip()}” in "
                                         + ("any profile." if everywhere else f"“{self._current}”. Tick All profiles "
                                            "to search the others."))
        elif not query.strip():
            self._status.set_title("Which key does it?")
            self._status.set_description("Type an assignment name (Jump, Inventaire), a key (F5, Ctrl+C) or a macro "
                                         "name: every key bound to it, in "
                                         + ("every profile" if everywhere else f"“{self._current}”") + " and mode.")

    def _go(self, row: Gtk.ListBoxRow) -> None:
        hit = getattr(row, "hit", None)
        if hit is not None:
            self.close()
            self._on_go(hit)

    def _go_first(self) -> None:
        row = self._list.get_row_at_index(0)
        if row is not None:
            self._go(row)
