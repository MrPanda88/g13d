import os
import stat

from g13d.config.loader import ConfigStore
from g13d.config.model import Profile
from g13d.config.transfer import export_profiles, read_file, save_incoming
from g13d.config.library import ActionLibrary


def mode(p) -> int:
    return stat.S_IMODE(os.stat(p).st_mode)


def test_config_is_private(tmp_path):
    root = tmp_path / "cfg"
    store = ConfigStore(root)
    store.ensure_defaults()
    store.save_state({"profile": "Default"})
    store.save_settings(store.load_settings())
    assert mode(root) == 0o700
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            assert mode(os.path.join(dirpath, d)) == 0o700, d
        for f in filenames:
            assert mode(os.path.join(dirpath, f)) == 0o600, f


def test_existing_config_is_tightened(tmp_path):
    root = tmp_path / "cfg"
    (root / "profiles").mkdir(parents=True)
    old = root / "profiles" / "Old.toml"
    old.write_text('name = "Old"\n')
    os.chmod(old, 0o644)
    os.chmod(root, 0o755)
    ConfigStore(root).ensure_defaults()
    assert mode(root) == 0o700 and mode(root / "profiles") == 0o700 and mode(old) == 0o600


def test_export_import_and_chosen_icons_are_private(tmp_path):
    store = ConfigStore(tmp_path / "cfg")
    store.ensure_defaults()
    pic = tmp_path / "pic.png"
    pic.write_bytes(b"\x89PNG")
    os.chmod(pic, 0o644)
    icon = store.keep_chosen_icon(pic, "Mine")
    assert icon.startswith(str(store.icons_dir / "chosen")) and mode(icon) == 0o600
    assert store.keep_chosen_icon(__import__("pathlib").Path(icon), "Mine") == icon     # already kept: as is
    out = tmp_path / "x.zip"
    export_profiles([Profile("Mine", icon=icon)], out, ActionLibrary(), {}, store.icons_dir)
    assert mode(out) == 0o600
    [item] = read_file(out)
    saved = save_incoming(store, item, "Mine (2)")
    assert mode(saved.icon) == 0o600 and mode(store.icons_dir / "imported") == 0o700
