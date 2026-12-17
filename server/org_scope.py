"""Organization mode: who the current request belongs to.

The user rides on the session (config.SESSION_META[token]["user_id"]). A session made before organization mode carries
no user and belongs to the first admin, so nobody is signed out by the upgrade. In personal mode there is no user at
all and every function here answers None.

`CURRENT` holds the request's user once the auth guard has read it (later tasks set it and add brain scoping here).
"""
from __future__ import annotations

import contextvars

import config
import org_users

CURRENT: contextvars.ContextVar = contextvars.ContextVar("org_current_user", default=None)


def session_user(token) -> dict | None:
    """The account (public view) a live session belongs to, or None: personal mode, unknown token, or an account that
    is gone or locked."""
    if not token or token not in config.SESSIONS or not org_users.org_active():
        return None
    uid = config.session_user_id(token)
    u = org_users.get(uid) if uid else org_users.first_admin()
    if not u or u.get("status") != "active":
        return None
    return u
