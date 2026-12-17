"""Organization mode: who the current request belongs to.

The user rides on the session (config.SESSION_META[token]["user_id"]). Switching to organization mode binds every
session signed in before it to the first admin (org_users.enable), so nobody is signed out by the upgrade. After that a
session with no account is NOT anyone's: lost or stale session metadata must never turn a cookie into an admin. In
personal mode there is no user at all and every function here answers None.

`CURRENT` holds the request's user once the auth guard has read it (later tasks set it and add brain scoping here).
"""
from __future__ import annotations

import contextvars

import config
import org_users

CURRENT: contextvars.ContextVar = contextvars.ContextVar("org_current_user", default=None)


def session_user(token) -> dict | None:
    """The account (public view) a live session belongs to, or None: personal mode, unknown token, a session bound to
    no account, or an account that is gone or locked."""
    if not token or token not in config.SESSIONS or not org_users.org_active():
        return None
    uid = config.session_user_id(token)
    u = org_users.get(uid) if uid else None
    if not u or u.get("status") != "active":
        return None
    return u


def session_ok(token) -> bool:
    """Whether a valid session may be used: always in personal mode, only with a live account in organization mode."""
    return not org_users.org_active() or session_user(token) is not None
