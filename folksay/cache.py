"""Tiny on-disk JSON cache. Nothing here ever leaves the user's machine."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Optional


def cache_dir() -> Path:
    root = os.environ.get("FOLKSAY_CACHE_DIR")
    if root:
        return Path(root)
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "folksay"


def private_dir(path: Path) -> None:
    """Create a folder only this user can read. Ideas and answers are private."""
    if path.is_dir():
        return  # an existing folder keeps the permissions its owner gave it
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass  # not every file system has permissions


def private_write(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def key(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def get(bucket: str, k: str, max_age_days: Optional[float] = None) -> Any:
    path = cache_dir() / bucket / f"{k}.json"
    try:
        if max_age_days is not None and time.time() - path.stat().st_mtime > max_age_days * 86400:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def put(bucket: str, k: str, value: Any) -> None:
    path = cache_dir() / bucket / f"{k}.json"
    try:
        private_dir(cache_dir())
        private_dir(path.parent)
        private_write(path, json.dumps(value, ensure_ascii=False))
    except OSError:
        pass  # a cache that cannot be written is not an error
