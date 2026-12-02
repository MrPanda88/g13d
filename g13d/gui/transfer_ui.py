"""Dialogs to export profiles to an archive and to import profiles (g13d archives or profiles, LGS XML exports)."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, GObject, Gtk  # noqa: E402

from g13d.config.model import Profile  # noqa: E402
from g13d.config.transfer import Incoming, review, unique_profile_name  # noqa: E402

from .profiles_ui import profile_icon  # noqa: E402
from .widgets import info_button  # noqa: E402

IMPORT_PATTERNS = ("*.zip", "*.toml", "*.xml")


def _filter(name: str, patterns: tuple[str, ...]) -> Gtk.FileFilter:
    flt = Gtk.FileFilter()
    flt.set_name(name)
    for p in patterns:
        flt.add_pattern(p)
    return flt


def save_archive(parent: Gtk.Window, suggested: str, on_path: Callable[[Path], None]) -> None:
    """Ask where to write an export archive."""
    dlg = Gtk.FileDialog(title="Export profiles", initial_name=suggested)
    dlg.set_default_filter(_filter("g13d profiles (zip)", ("*.zip",)))

    def done(d, res):
        try:
            f = d.save_finish(res)
        except GLib.Error:
            return
        if f is not None and f.get_path():
            path = Path(f.get_path())
            on_path(path if path.suffix.lower() == ".zip" else path.with_name(path.name + ".zip"))
    dlg.save(parent, None, done)


def choose_import_files(parent: Gtk.Window, on_paths: Callable[[list[Path]], None]) -> None:
    dlg = Gtk.FileDialog(title="Import profiles")
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(_filter("Profiles (g13d, Logitech Gaming Software)", IMPORT_PATTERNS))
    filters.append(_filter("All files", ("*",)))
    dlg.set_filters(filters)

    def done(d, res):
        try:
            files = d.open_multiple_finish(res)
        except GLib.Error:
            return
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        if paths:
            on_paths(paths)
    dlg.open_multiple(parent, None, done)


def _dialog(title: str, action: str) -> tuple[Adw.Dialog, Gtk.Box, Gtk.Button]:
    dialog = Adw.Dialog(title=title, content_width=520, content_height=560)
    view = Adw.ToolbarView()
    header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
    cancel = Gtk.Button(label="Cancel")
    cancel.connect("clicked", lambda *_: dialog.close())
    header.pack_start(cancel)
    ok = Gtk.Button(label=action, css_classes=["suggested-action"])
    header.pack_end(ok)
    view.add_top_bar(header)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=12,
                   margin_start=12, margin_end=12)
    view.set_content(Gtk.ScrolledWindow(child=body, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
    dialog.set_child(view)
    return dialog, body, ok


def _check_row(title: str, subtitle: str, prefix: Gtk.Widget | None) -> tuple[Adw.ActionRow, Gtk.CheckButton]:
    check = Gtk.CheckButton(active=True, valign=Gtk.Align.CENTER)
    row = Adw.ActionRow(title=title, subtitle=subtitle, use_markup=False, activatable_widget=check)
    row.add_prefix(check)
    if prefix is not None:
        row.add_prefix(prefix)
    return row, check


def _all_none(checks: list[Gtk.CheckButton]) -> Gtk.Box:
    box = Gtk.Box(spacing=6, halign=Gtk.Align.END)
    for label, value in (("All", True), ("None", False)):
        b = Gtk.Button(label=label, css_classes=["flat"])
        b.connect("clicked", lambda _b, v=value: [c.set_active(v) for c in checks])
        box.append(b)
    return box


class ExportDialog:
    """Pick the profiles to export (all checked), then where to write the archive."""

    def __init__(self, parent: Gtk.Window, profiles: list[Profile], on_export: Callable[[list[Profile], Path], None]):
        dialog, body, ok = _dialog("Export profiles", "Export…")
        group = Adw.PreferencesGroup(description="The profiles go in one zip file, with their assignment names, macros "
                                                 "(global ones included) and icons.")
        checks: list[tuple[Gtk.CheckButton, Profile]] = []
        for prof in profiles:
            row, check = _check_row(prof.name, prof.app, profile_icon(prof, 28))
            group.add(row)
            checks.append((check, prof))
        group.set_header_suffix(_all_none([c for c, _ in checks]))
        body.append(group)

        def chosen() -> list[Profile]:
            return [p for c, p in checks if c.get_active()]

        def update(*_):
            ok.set_sensitive(bool(chosen()))
        for c, _ in checks:
            c.connect("toggled", update)

        def export(*_):
            picked = chosen()
            name = f"{picked[0].name}.zip" if len(picked) == 1 else "g13d-profiles.zip"
            dialog.close()
            save_archive(parent, name, lambda path: on_export(picked, path))
        ok.connect("clicked", export)
        dialog.present(parent)


class ImportDialog:
    """The profiles found in the chosen files: pick which to import; a name already taken is kept apart (new name)
    or replaces the existing profile."""

    def __init__(self, parent: Gtk.Window, items: list[Incoming], errors: list[str], existing: set[str],
                 on_import: Callable[[list[tuple[Incoming, str]]], None]):
        dialog, body, ok = _dialog("Import profiles", "Import")
        if errors:
            err = Adw.PreferencesGroup(title="Not imported")
            for e in errors:
                row = Adw.ActionRow(title=e, use_markup=False, title_lines=3)
                row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
                err.add(row)
            body.append(err)
        group = Adw.PreferencesGroup(title="Profiles found" if items else "No profile found")
        rows: list[tuple[Gtk.CheckButton, Incoming, Adw.ComboRow | None]] = []
        planned = set(existing)
        for item in items:
            name = item.profile.name
            prof = item.profile
            details = [item.source]
            if prof.app:
                details.append(f"for {prof.app}")
            if prof.macros:
                details.append(f"{len(prof.macros)} macro{'s' if len(prof.macros) > 1 else ''}")
            row, check = _check_row(name, " · ".join(details), profile_icon(prof, 28))
            notes = review(prof)
            if notes:
                # worth a look before trusting a profile from elsewhere; one for every application starts unticked
                row.add_suffix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"],
                                         tooltip_text="Check before importing"))
                check.set_active(not any("every application" in n for n in notes))
            info = []
            if notes:
                info.append("Check before importing:\n" + "\n".join(f"• {n}" for n in notes))
            if prof.macros:
                info.append("Macros: " + ", ".join(sorted(prof.macros, key=str.casefold)))
            if item.warnings:
                info.append("Left out (no equivalent here):\n" + "\n".join(item.warnings))
            if info:
                row.add_suffix(info_button("\n\n".join(info)))
            group.add(row)
            clash = None
            if name.casefold() in {n.casefold() for n in planned}:
                clash = Adw.ComboRow(title="A profile has this name", use_markup=False,
                                     model=Gtk.StringList.new([f"Import as “{unique_profile_name(name, planned)}”",
                                                               "Replace it"]))
                group.add(clash)
                check.bind_property("active", clash, "sensitive", GObject.BindingFlags.SYNC_CREATE)
            planned.add(name)
            rows.append((check, item, clash))
        if items:
            group.set_header_suffix(_all_none([c for c, _, _ in rows]))
        body.append(group)

        def update(*_):
            ok.set_sensitive(any(c.get_active() for c, _, _ in rows))
        for c, _, _ in rows:
            c.connect("toggled", update)
        update()

        def run(*_):
            taken = set(existing)
            plan = []
            for check, item, clash in rows:
                if not check.get_active():
                    continue
                name = item.profile.name
                if clash is None or clash.get_selected() == 0:
                    name = unique_profile_name(name, taken)
                taken.add(name)
                plan.append((item, name))
            dialog.close()
            on_import(plan)
        ok.connect("clicked", run)
        dialog.present(parent)
