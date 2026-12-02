"""The configuration is private to its user: folders 0700, files 0600 (a recorded macro may hold a typed password)."""
from __future__ import annotations

import os
from pathlib import Path

DIR_MODE, FILE_MODE = 0o700, 0o600


def private_dir(path: Path) -> Path:
    """Create `path` (and its missing parents) as folders only the user can enter."""
    if not path.parent.exists():
        private_dir(path.parent)
    path.mkdir(exist_ok=True, mode=DIR_MODE)
    path.chmod(DIR_MODE)
    return path


def write_private(path: Path, data: bytes | str) -> None:
    """Write a file only its owner can read, atomically (temporary file, then rename)."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
    with open(fd, "wb") as f:
        os.fchmod(f.fileno(), FILE_MODE)       # an older .tmp left behind keeps its mode otherwise
        f.write(data.encode() if isinstance(data, str) else data)
    os.replace(tmp, path)


def copy_private(src: Path, dest: Path, limit: int = 32 * 1024 * 1024) -> None:
    if src.stat().st_size > limit:
        raise OSError(f"{src.name} is too big")
    write_private(dest, src.read_bytes())


def secure_tree(root: Path) -> None:
    """Tighten an existing configuration (made before 1.6, or by hand): every folder 0700, every file 0600."""
    if not root.is_dir() or root.is_symlink():
        return
    root.chmod(DIR_MODE)
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            p = os.path.join(dirpath, d)
            if not os.path.islink(p):
                os.chmod(p, DIR_MODE)
        for f in filenames:
            p = os.path.join(dirpath, f)
            if not os.path.islink(p):
                os.chmod(p, FILE_MODE)
