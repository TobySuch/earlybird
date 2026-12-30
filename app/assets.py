"""Cache-busted URLs for static assets."""

import hashlib
from functools import lru_cache
from pathlib import Path

STATIC_DIR = Path("static")


@lru_cache(maxsize=32)
def _digest(path: Path, mtime_ns: int) -> str:
    # mtime_ns is only part of the cache key, so a rebuilt file is re-hashed
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def asset_url(name: str) -> str:
    """Return the URL for a file under static/, versioned by its content.

    Static files keep the same name across releases, so without this a browser
    can go on using a cached copy that no longer matches the templates.
    """
    path = STATIC_DIR / name
    try:
        version = _digest(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return f"/static/{name}"
    return f"/static/{name}?v={version}"
