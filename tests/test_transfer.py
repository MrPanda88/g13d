import zipfile

import pytest

from g13d.config import appicons
from g13d.config.library import ActionLibrary
from g13d.config.lgs import read_lgs
from g13d.config.loader import ConfigStore
from g13d.config.macro import Macro, Step
from g13d.config.model import Action, Profile
from g13d.config.transfer import (TransferError, export_profiles, read_file, save_incoming, self_contained,
                                  unique_profile_name)

NS = 'xmlns="http://www.logitech.com/Cassandra/2010.7/Profile"'
KS = 'xmlns="http://www.logitech.com/Cassandra/2010.1/Macros/Keystroke"'
MK = 'xmlns="http://www.logitech.com/Cassandra/2010.1/Macros/MultiKey"'
MEDIA = 'xmlns="http://www.logitech.com/Cassandra/2010.1/Macros/Media"'
LGS = f"""<?xml version="1.0" encoding="utf-8"?>
<profiles {NS}>
  <profile guid="{{P1}}" name=" My Game ">
    <target path="C:\\STEAM\\STEAMAPPS\\COMMON\\MY GAME\\GAME.EXE"/>
    <macros>
      <macro guid="{{A}}" name="Jump"><keystroke {KS}><key value="SPACEBAR"/></keystroke></macro>
      <macro guid="{{B}}" name="Copy"><keystroke {KS}><modifier value="LCTRL"/><key value="C"/></keystroke></macro>
      <macro guid="{{C}}" name="Combo" repeatmode="toggle" repeatdelay="300">
        <multikey {MK}><key value="K" direction="down"/><key value="K" direction="up"/><delay milliseconds="50"/>
          <key value="L" direction="down"/><key value="L" direction="up"/></multikey></macro>
      <macro guid="{{D}}" name="Play"><media {MEDIA}><do task="playpause"/></media></macro>
      <macro guid="{{E}}" name="Mouse jump"><keystroke {KS}><key value="SPACEBAR"/></keystroke></macro>
    </macros>
    <assignments devicecategory="Logitech.Gaming.LeftHandedController">
      <assignment contextid="G1" shiftstate="1" macroguid="{{A}}"/>
      <assignment contextid="G2" shiftstate="2" macroguid="{{B}}"/>
      <assignment contextid="G26" shiftstate="1" macroguid="{{C}}"/>
      <assignment contextid="G3" shiftstate="1" macroguid="{{D}}"/>
      <assignment contextid="G4" shiftstate="3" macroguid="{{E}}"/>
      <assignment contextid="G5" shiftstate="1" macroguid="{{MISSING}}"/>
    </assignments>
    <assignments devicecategory="Logitech.Gaming.Mouse.G300">
      <assignment contextid="G6" shiftstate="1" macroguid="{{A}}"/>
    </assignments>
    <backlight devicemodel="Logitech.Gaming.Mouse.G300"><mode color="#ff0000" shiftstate="1"/></backlight>
    <backlight devicemodel="Logitech.Gaming.LeftHandedController.G13"><mode color="#12ab34" shiftstate="1"/></backlight>
  </profile>
</profiles>
"""


def test_lgs_profile():
    [lp] = read_lgs(LGS.encode())
    p = lp.profile
    assert p.name == "My Game"
    assert p.binding(1, "G1") == Action.key("KEY_SPACE")
    assert p.binding(2, "G2") == Action.combo("KEY_LEFTCTRL", "KEY_C")
    assert p.binding(1, "G3") == Action.key("KEY_PLAYPAUSE")
    assert p.binding(1, "G6").type == "none"                      # the mouse's assignments are not the G13's
    assert p.binding(1, "STICK_UP") == Action.macro("Combo")
    m = p.macros["Combo"]
    assert (m.repeat, m.repeat_delay_ms) == ("toggle", 300)
    assert m.steps == [Step.tap("KEY_K"), Step.delay(50), Step.tap("KEY_L")]
    # LGS names name the assignments, M1 first
    assert p.library.find(Action.key("KEY_SPACE")).label == "Jump"
    assert p.binding(1, "LCD_MENU") == Action.lcd_page("next")
    assert p.backlight == (0x12, 0xab, 0x34)                     # the G13's colour, not the mouse's
    assert lp.steam_installdir == "MY GAME"
    assert any("G5" in w for w in lp.warnings)


def test_steam_appid_for(tmp_path, monkeypatch):
    lib = tmp_path / "steamapps"
    lib.mkdir()
    (lib / "appmanifest_42.acf").write_text('"AppState"\n{\n\t"appid"\t\t"42"\n\t"name"\t\t"My Game: Deluxe"\n'
                                            '\t"installdir"\t\t"My Game"\n}\n')
    monkeypatch.setattr(appicons, "_steam_roots", lambda: [tmp_path])
    assert appicons.steam_appid_for(["MY GAME"]) == 42             # by folder
    assert appicons.steam_appid_for(["my game deluxe"]) == 42      # by name, letters and digits only
    assert appicons.steam_appid_for(["My Game 2"]) is None         # not installed: never looked up online


def test_export_import_roundtrip(tmp_path):
    store = ConfigStore(tmp_path / "cfg")
    icon = tmp_path / "pic.png"
    icon.write_bytes(b"\x89PNG fake")
    a = Profile("Alpha", icon=str(icon), app="steam_app_1")
    a.set_binding(1, "G1", Action.key("KEY_F1"))
    a.set_binding(1, "G2", Action.macro("Shared"))
    a.set_binding(1, "G3", Action.key("KEY_F2"))
    a.library.add(Action.key("KEY_F1"), "Heal")
    b = Profile("Beta")
    glib = ActionLibrary()
    glib.add(Action.key("KEY_F2"), "Global name")
    gmacros = {"Shared": Macro("Shared", [Step.tap("KEY_F3")])}
    out = tmp_path / "export.zip"
    export_profiles([a, b], out, glib, gmacros, tmp_path)
    with zipfile.ZipFile(out) as z:
        assert {"manifest.toml", "profiles/Alpha.toml", "profiles/Beta.toml", "icons/Alpha.png"} <= set(z.namelist())

    items = read_file(out)
    assert [i.profile.name for i in items] == ["Alpha", "Beta"]
    alpha = items[0]
    # self-contained: the global macro and name travel with the profile
    assert "Shared" in alpha.profile.macros
    assert alpha.profile.library.find(Action.key("KEY_F2")).label == "Global name"
    assert alpha.profile.app == "steam_app_1"
    assert alpha.icon_data == b"\x89PNG fake"
    saved = save_incoming(store, alpha, "Alpha (2)")
    assert saved.icon.endswith("icons/imported/Alpha_2.png")
    assert (store.root / "icons/imported/Alpha_2.png").read_bytes() == b"\x89PNG fake"
    assert store.load_profiles()["Alpha (2)"].binding(1, "G1") == Action.key("KEY_F1")


def test_self_contained_keeps_own_items():
    p = Profile("P")
    p.set_binding(1, "G1", Action.macro("M"))
    p.macros["M"] = Macro("M", [Step.tap("KEY_A")])
    out = self_contained(p, ActionLibrary(), {"M": Macro("M", [Step.tap("KEY_B")])})
    assert out.macros["M"].steps == [Step.tap("KEY_A")]
    assert "M" in p.macros and out is not p


def test_read_single_profile_and_lgs(tmp_path):
    store = ConfigStore(tmp_path / "cfg")
    p = Profile("Solo")
    p.set_binding(1, "G1", Action.key("KEY_F5"))
    path = store.save_profile(p)
    [item] = read_file(path)
    assert item.profile.binding(1, "G1") == Action.key("KEY_F5")
    xml = tmp_path / "{GUID}.xml"
    xml.write_text(LGS)
    [lgs] = read_file(xml)
    assert lgs.profile.name == "My Game" and lgs.steam_names == ["MY GAME", "My Game"] and lgs.warnings
    bad = tmp_path / "bad.toml"
    bad.write_text("backlight = 3")
    with pytest.raises(TransferError):
        read_file(bad)


def test_unique_profile_name():
    assert unique_profile_name("Game", {"Other"}) == "Game"
    assert unique_profile_name("Game", {"game"}) == "Game (2)"
    assert unique_profile_name("Game", {"Game", "Game (2)"}) == "Game (3)"
    assert unique_profile_name("A/B", {"A_B"}) == "A/B (2)"            # same file name


def _zip(path, entries: dict[str, bytes]):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)


def test_malformed_files_raise_transfer_error_only(tmp_path):
    bad_delay = LGS.replace('<delay milliseconds="50"/>', '<delay milliseconds="abc"/>')
    bad_shift = LGS.replace('shiftstate="2"', 'shiftstate="x"')
    bad_repeat = LGS.replace('repeatdelay="300"', 'repeatdelay="1e9"')
    for i, text in enumerate((bad_delay, bad_shift, bad_repeat)):
        f = tmp_path / f"{i}.xml"
        f.write_text(text)
        [item] = read_file(f)                       # the faulty command is left out, the rest is imported
        assert item.profile.binding(1, "G1") == Action.key("KEY_SPACE")
    assert any("not a number" in w for w in read_file(tmp_path / "0.xml")[0].warnings)
    profile = b'name = "P"\n'
    cases = {
        "format": {"manifest.toml": b'format = "x"\n', "profiles/P.toml": profile},
        "list": {"manifest.toml": b'profiles = "abc"\n', "profiles/P.toml": profile},
        "items": {"manifest.toml": b"profiles = [1, 2]\n", "profiles/P.toml": profile},
        "newer": {"manifest.toml": b"format = 99\n", "profiles/P.toml": profile},
        "bad toml": {"profiles/P.toml": b"backlight = [1, 2, 3, 4]\n"},
    }
    for name, entries in cases.items():
        f = tmp_path / f"{name}.zip"
        _zip(f, entries)
        with pytest.raises(TransferError):
            read_file(f)
    junk = tmp_path / "junk.xml"
    junk.write_text('<profiles xmlns="http://www.logitech.com/Cassandra/2010.7/Profile"><broken')
    with pytest.raises(TransferError):
        read_file(junk)


def test_zip_entry_declaring_1_gib(tmp_path):
    f = tmp_path / "bomb.zip"
    _zip(f, {"profiles/P.toml": b'name = "P"\n'})
    data = bytearray(f.read_bytes())
    for sig, offset in ((b"PK\x01\x02", 24), (b"PK\x03\x04", 22)):   # uncompressed size, central and local headers
        at = data.index(sig) + offset
        data[at:at + 4] = (1 << 30).to_bytes(4, "little")
    f.write_bytes(bytes(data))
    with pytest.raises(TransferError, match="too big"):
        read_file(f)


def test_imported_icon_paths_are_dropped(tmp_path):
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"\x89PNG secret")
    f = tmp_path / "p.toml"
    f.write_text(f'name = "P"\nicon = "{secret}"\n')
    assert read_file(f)[0].profile.icon == ""
    f.write_text('name = "P"\nicon = "input-gaming"\n')            # a themed icon name is harmless
    assert read_file(f)[0].profile.icon == "input-gaming"
    # an export never carries a file outside g13d's icons folder
    out = tmp_path / "out.zip"
    export_profiles([Profile("P", icon=str(secret))], out, ActionLibrary(), {}, tmp_path / "icons")
    with zipfile.ZipFile(out) as z:
        assert not [n for n in z.namelist() if n.startswith("icons/")]


def test_review_flags_what_to_check():
    from g13d.config.transfer import review
    p = Profile("P", app="*")
    p.macros["cmd"] = Macro("cmd", [Step.tap("KEY_L"), Step.tap("KEY_S"), Step.tap("KEY_ENTER")])
    p.macros["term"] = Macro("term", [Step.press("KEY_LEFTCTRL"), Step.press("KEY_LEFTALT"), Step.tap("KEY_T"),
                                      Step.release("KEY_LEFTALT"), Step.release("KEY_LEFTCTRL")])
    p.macros["ok"] = Macro("ok", [Step.tap("KEY_ENTER")])
    p.set_binding(1, "G1", Action.combo("KEY_LEFTMETA", "KEY_R"))
    notes = review(p)
    assert any("every application" in n for n in notes)
    assert any("“cmd”" in n and "Enter" in n for n in notes)
    assert any("“term”" in n and "Ctrl+Alt" in n for n in notes)
    assert not any("“ok”" in n for n in notes)
    assert any("combination" in n for n in notes)
    assert review(Profile("Q", app="steam_app_1")) == []
