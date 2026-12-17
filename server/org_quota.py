"""Organization mode: the daily AI turn limit of a staff or viewer account.

Every user turn that starts an engine for such an account (a dashboard chat on /ws, POST /chat, /chat/stream) and every
background run it owns (a loop cycle, a Kanban job, a task reminder) calls `check_and_count` once. The limit is the
account's `quota_turns_per_day` in users.json, else settings["org"]["quota_turns_per_day"] (default 100); 0 means no
limit. An admin, the system and personal mode are never limited and never counted.

Counters live in STATE_DIR/org_usage.json as {"<local date>": {"<user id>": turns}}, the date in Asia/Ho_Chi_Minh, so
the limit resets at local midnight. Only today's key is kept. Every write happens under one lock and replaces the file
atomically, so concurrent turns can neither lose a count nor pass the limit together.
"""
from __future__ import annotations

import json
import os
import contextvars
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
import localefmt
import org_users

DEFAULT_TURNS = 100
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
UNLIMITED = -1          # "turns left" for an account with no limit
_lock = threading.Lock()

# A turn that must be counted once its engine is known to be allowed (a subscription engine refused for staff never
# uses a turn). The turn's entry point sets the account (the REAL signed-in one, never the brain owner an admin chats
# in); the first place that passes the engine check takes it (take_pending) and calls check_and_count. Per task, so parallel turns never share it.
PENDING: contextvars.ContextVar = contextvars.ContextVar("org_quota_pending", default=None)


def _path() -> Path:
    return Path(config.STATE_DIR) / "org_usage.json"


def today() -> str:
    """The local date (Asia/Ho_Chi_Minh) the counters are kept under, e.g. "2026-12-17"."""
    return datetime.now(TZ).date().isoformat()


def _read() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _turns(value):
    """`value` as a whole number of turns >= 0, or None (missing, negative, fractional, text, a boolean)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    if isinstance(value, float) and value != n:
        return None
    return n if n >= 0 else None


def org_default() -> int:
    """The organization's turns per day (settings["org"]["quota_turns_per_day"]); 100 when missing or invalid."""
    got = _turns((config.read_settings().get("org") or {}).get("quota_turns_per_day"))
    return DEFAULT_TURNS if got is None else got


def limit(user: dict) -> int:
    """The account's turns per day: its own `quota_turns_per_day`, else the organization's, else 100. 0 = no limit.
    A negative or non-integer value (own or organization's) counts as unset."""
    fresh = org_users.get(str(user.get("id") or "")) or user
    own = _turns(fresh.get("quota_turns_per_day"))
    return org_default() if own is None else own


def _limited(user: dict | None) -> bool:
    return bool(user) and org_users.org_active() and user.get("role") != "admin"


def used_today(user_id: str) -> int:
    """The turns this account has used today (for usage views)."""
    with _lock:
        return int((_read().get(today()) or {}).get(str(user_id), 0) or 0)


def check_and_count(user: dict | None) -> tuple[bool, int]:
    """(allowed, turns left today) for one turn of `user`, counting it when allowed.

    Admin, the system (None), personal mode and a limit of 0: (True, UNLIMITED), nothing counted. A refused turn is not
    counted; its left is 0."""
    if not _limited(user):
        return True, UNLIMITED
    n = limit(user)
    if n == 0:
        return True, UNLIMITED
    uid = str(user.get("id") or "")
    with _lock:
        day = today()
        counts = _read().get(day)
        counts = dict(counts) if isinstance(counts, dict) else {}
        used = int(counts.get(uid, 0) or 0)
        if used >= n:
            return False, 0
        counts[uid] = used + 1
        _write({day: counts})          # other days dropped: the limit is per local day
        return True, n - used - 1


class Refusal(str):
    """The limit message as a turn's answer. A type of its own so the engine fallback never reads it as an engine out
    of quota (its words say "hết lượt"/"turns") and hands the turn to another engine."""


def refusal(n: int) -> str:
    """What the turn past the limit says in the chat (never a silent stop)."""
    return localefmt.chu(
        "Bạn đã dùng hết lượt AI hôm nay ({n} lượt). Hạn mức đặt lại lúc 0 giờ. Nhờ quản trị tăng hạn mức nếu cần.",
        "You have used today's AI turns ({n}). The limit resets at midnight. Ask your admin to raise it if needed.",
        n=n)


def refusal_for(user: dict) -> str:
    return Refusal(refusal(limit(user)))


def take_pending() -> dict | None:
    """The account announced in PENDING, cleared so the turn is counted once. Call it in the turn's own task."""
    user = PENDING.get()
    PENDING.set(None)
    return user
