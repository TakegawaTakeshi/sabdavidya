#!/usr/bin/env python3
"""
Cross-platform utilities for Śabdavidyā (Windows, macOS, Linux).
- `sqlite_ro_uri` / `connect_ro`: Builds RFC 8089 `file:///...` URIs via `Path.resolve().as_uri()`
  so SQLite read-only connections work on Windows (`C:\\...`) and paths containing spaces or `#`/`?`.
- `ensure_utf8_stdio`: Prevents `UnicodeEncodeError` on Windows consoles (`cp932`/`cp1252`) when
  printing Tibetan, Devanagari, Burmese, Thai, or Traditional Chinese text.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def sqlite_ro_uri(path: Path | str) -> str:
    """Return a cross-platform SQLite read-only URI (`file:///...?mode=ro`)."""
    return f"{Path(path).resolve().as_uri()}?mode=ro"


def connect_ro(path: Path | str, *, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open an existing SQLite database in read-only mode across Windows, macOS, and Linux."""
    return sqlite3.connect(sqlite_ro_uri(path), uri=True, check_same_thread=check_same_thread)


def ensure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 on Windows consoles where legacy codepages are default."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass
