"""Creating a brain folder, shared by main (POST /brains/new) and org_users (a personal brain per account).

It does not import main: org_users is imported by main's request path, so a back-import would be circular.
main registers its brain template (`_ensure_brain_scaffold`) once at import time; until then, or in a process
that never loads main, a new brain is just an empty folder.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Optional

_scaffold: Optional[Callable] = None


def brains_dir() -> Path:
    """Same source of truth as main.BRAINS_DIR: the BRAINS_DIR env var, else <repo>/brains."""
    return Path(os.getenv("BRAINS_DIR", str(Path(__file__).resolve().parent.parent / "brains")))


def safe_brain_name(name: str) -> str:
    name = (name or "").strip().strip(".")
    name = re.sub(r'[\\/:*?"<>|]+', "", name)
    return name[:60].strip()


def register_scaffold(fn: Callable) -> None:
    """main hands over the function that seeds the standard brain structure."""
    global _scaffold
    _scaffold = fn


def seed(root) -> None:
    """Seed the standard structure into `root` (idempotent), or just make the folder when no template is registered."""
    root = Path(root)
    if _scaffold is not None:
        _scaffold(root)
    else:
        root.mkdir(parents=True, exist_ok=True)
