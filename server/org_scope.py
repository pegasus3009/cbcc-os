"""Organization mode: who the current request belongs to.

The user rides on the session (config.SESSION_META[token]["user_id"]). Switching to organization mode binds every
session signed in before it to the first admin (org_users.enable), so nobody is signed out by the upgrade. After that a
session with no account is NOT anyone's: lost or stale session metadata must never turn a cookie into an admin. In
personal mode there is no user at all and every function here answers None.

`CURRENT` holds the request's user once the auth guard has read it (org_policy.check, org_policy.ws_allowed).

Brain scoping (task 4). Every brain a request names goes through main._brain_root, which calls `resolve_brain` once a
user is set. A staff or viewer account may use only its own brain (BRAINS_DIR/<user.brain>) and kho-chung; kho-chung
is written only by an editor, and a viewer never writes. Anything else raises BrainDenied (main answers 403). An admin
and the system (no user: personal mode, background work started at boot) keep the old resolver.

`WRITE_INTENT` is the request's default write intent: org_policy sets it for any method other than GET/HEAD/OPTIONS
and for a WebSocket message (a chat turn writes in its brain). So a feature module that only receives `brain_root`
(kanban, reminders, my tasks, projects) cannot write in kho-chung for a non-editor either. Routes that write also pass
write=True explicitly (main._brain_root_w).
"""
from __future__ import annotations

import contextvars
import os

import brain_create
import config
import default_brain
import org_users
import security_log

CURRENT: contextvars.ContextVar = contextvars.ContextVar("org_current_user", default=None)
WRITE_INTENT: contextvars.ContextVar = contextvars.ContextVar("org_write_intent", default=False)
KHO = org_users.SHARED_BRAIN   # "kho-chung"


class BrainDenied(Exception):
    """A non-admin account named a brain it may not use (or may not write)."""

    def __init__(self, requested: str = ""):
        super().__init__("forbidden")
        self.requested = requested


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


# ---- brain scoping ----
def _legacy(requested) -> str:
    """The old resolver (main._brain_root's body): '' / 'brain' = the default brain, an existing folder as given,
    anything else the default brain. main passes its own cached copy as `fallback`."""
    b = str(requested or "")
    default = str(default_brain.path(brain_create.brains_dir()))
    if not b or b == "brain":
        return default
    return b if os.path.isdir(b) else default


def _base() -> str:
    return os.path.realpath(str(brain_create.brains_dir()))


def own_root(user: dict) -> str:
    """The real path of the account's own brain, BRAINS_DIR/<user.brain>."""
    return os.path.realpath(os.path.join(_base(), str(user.get("brain") or "")))


def kho_root() -> str:
    return os.path.realpath(os.path.join(_base(), KHO))


def _target(requested: str) -> str:
    """The real path a brain value names: 'path:<dir>', an absolute dir, or a folder name in BRAINS_DIR. Symlinks,
    '..' and trailing slashes are resolved away, so every spelling of a brain compares equal."""
    r = requested[5:] if requested.startswith("path:") else requested
    if not os.path.isabs(r):
        r = os.path.join(_base(), r)
    return os.path.realpath(r)


def _is_admin(user: dict | None) -> bool:
    return user is not None and user.get("role") == "admin"


def confined(user: dict | None = None) -> bool:
    """True when the request belongs to a staff or viewer account (the caller's user, else CURRENT)."""
    u = user if user is not None else CURRENT.get()
    return u is not None and not _is_admin(u)


def _deny(user: dict, requested: str, write: bool) -> BrainDenied:
    try:
        security_log.record("org_brain_denied", user=str(user.get("username") or ""),
                            detail=("write " if write else "read ") + requested[:200])
    except Exception:  # noqa: BLE001 - a log failure must not turn a 403 into a 500
        pass
    return BrainDenied(requested)


def resolve_brain(user: dict | None, requested, *, write: bool = False, fallback=None) -> str:
    """The absolute folder of the brain `requested` names, for this user.

    None (personal mode, the system) or an admin: the old behaviour (`fallback`, else _legacy). A staff or viewer
    account: '' / 'brain' is its own brain; any other value must resolve to its own brain or to kho-chung (writing
    kho-chung needs is_editor; a viewer never writes). Anything else raises BrainDenied and logs org_brain_denied."""
    if user is None or _is_admin(user):
        return (fallback or _legacy)(requested)
    raw = str(requested or "").strip()
    got = _scoped(user, raw, write)
    if got is None:
        raise _deny(user, raw, write)
    return got


def _scoped(user: dict, raw: str, write: bool) -> str | None:
    """resolve_brain's rule for a staff or viewer account: the real folder, or None when refused. Never logs."""
    own = own_root(user)
    target = own if raw in ("", "brain") else _target(raw)
    if write and user.get("role") == "viewer":
        return None
    if target == own:
        return own
    if target == kho_root() and (not write or user.get("is_editor")):
        return target
    return None


def may_use(user: dict | None, folder, *, write: bool = False) -> bool:
    """Whether `user` may use the brain at this absolute folder (a stored row's brain, already resolved by the caller).
    Like resolve_brain but answers instead of raising, and logs nothing: used to hide other people's rows."""
    if user is None or _is_admin(user):
        return True
    raw = str(folder or "").strip()
    if not raw or raw == "brain" or not os.path.isabs(raw):
        return False   # a stored row is always checked by its absolute folder, never by a shorthand
    return _scoped(user, raw, write) is not None


def visible_roots(roots: list) -> list:
    """The brains of `roots` the current request may see: all of them for the system or an admin, else only the
    caller's own brain and kho-chung. Order kept; nothing is logged (a listing is not a denied request)."""
    u = CURRENT.get()
    if not confined(u):
        return list(roots)
    ok = {own_root(u), kho_root()}
    out = []
    for r in roots:
        try:
            if os.path.realpath(str(r)) in ok:
                out.append(r)
        except (OSError, ValueError):
            continue
    return out
