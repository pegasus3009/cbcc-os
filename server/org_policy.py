"""Organization mode: which role may reach which route. Default deny.

Only routes open to someone other than an admin are listed in POLICY; a route missing from it is admin-only. Personal
mode has no policy at all: check() and ws_allowed() answer "go on" there and touch nothing.

Levels, from most open to most closed:
- "public": never reaches check() (main._AUTH_PUBLIC_* paths are let through before authentication).
- "viewer": a viewer, staff and admin. Reading files and managing one's own account.
- "self":   staff and admin. Their own chat, files, memory and tasks (Task 4 scopes the brain).
- "admin":  admin only. Everything not listed.

When several entries match a request, the most open level wins. So never add an entry hoping to close part of a
wider one: narrow the wider pattern instead. tests/python/test_org_policy.py pins the open set in
org_open_routes.json; changing it is a reviewed decision.
"""
from __future__ import annotations

from fastapi.responses import JSONResponse

import config
import org_scope
import org_users
import security_log

LEVELS = ("public", "viewer", "self", "admin")
_RANK = {lvl: i for i, lvl in enumerate(LEVELS)}
_ROLE_MAX = {"admin": "admin", "staff": "self", "viewer": "viewer"}

# (method or "*", path pattern, level). A pattern is an exact path, or a prefix ending in "/" or "*".
# "WS" is the method of a WebSocket route; "*" matches it too.
POLICY: list[tuple[str, str, str]] = [
    # ---- staff and admin: their own work ----
    # Listed route by route where a prefix would also open something install-wide or machine-level, which must stay
    # admin-only by default deny: /chat/external and /chat/jobs*, /files/open-local, the kanban orchestration controls
    # (POST /kanban/orchestration|purge|clear|run|stop), /reminders/run-now and /reminders/scripts.
    ("*", "/chat", "self"),
    ("*", "/chat/plan", "self"),
    ("*", "/chat/route", "self"),
    ("*", "/chat/stream", "self"),
    ("*", "/chat/suggest", "self"),
    ("*", "/ws", "self"),
    ("*", "/sessions*", "self"),
    ("*", "/projects*", "self"),
    ("*", "/files/delete", "self"),
    ("*", "/files/download", "self"),
    ("*", "/files/list", "self"),
    ("*", "/files/md-hong", "self"),
    ("*", "/files/md-hong/sua", "self"),
    ("*", "/files/mdindex", "self"),
    ("*", "/files/mkdir", "self"),
    ("*", "/files/raw", "self"),
    ("*", "/files/read", "self"),
    ("*", "/files/rename", "self"),
    ("*", "/files/resolve", "self"),
    ("*", "/files/search", "self"),
    ("*", "/files/taskadd", "self"),
    ("*", "/files/taskcheck", "self"),
    ("*", "/files/tree-prefs", "self"),
    ("*", "/files/upload", "self"),
    ("*", "/files/write", "self"),
    ("*", "/files/zip", "self"),
    ("*", "/memory/*", "self"),
    ("*", "/reflect", "self"),
    ("*", "/my-tasks*", "self"),
    ("*", "/reminders", "self"),
    ("*", "/reminders/cancel", "self"),
    ("*", "/reminders/clear", "self"),
    ("*", "/reminders/delete", "self"),
    ("*", "/reminders/move", "self"),
    ("*", "/reminders/pause", "self"),
    ("*", "/reminders/skip", "self"),
    ("*", "/reminders/stop", "self"),
    ("*", "/reminders/update", "self"),
    ("*", "/kanban", "self"),          # own brain only, Task 4 (also every kanban entry below)
    ("*", "/kanban/health", "self"),
    ("*", "/kanban/hint/dismiss", "self"),
    ("*", "/kanban/nudge", "self"),
    ("*", "/kanban/panel/clear", "self"),
    ("*", "/kanban/task*", "self"),
    ("*", "/auth/sessions/revoke", "self"),   # the route itself keeps a non-admin to their own sessions
    ("*", "/brains", "self"),          # the list, filtered to the caller's brains in Task 4
    ("GET", "/packs*", "self"),        # the store, read-only: installing is POST and stays admin-only
    # ---- viewers too (and so staff and admin) ----
    ("GET", "/files/list", "viewer"),
    ("GET", "/files/read", "viewer"),
    ("GET", "/files/search", "viewer"),
    ("GET", "/brains", "viewer"),
    ("GET", "/brains/{brain}/*", "viewer"),   # old file links /brains/<brain>/<file>; the brain is scoped (task 4)
    ("*", "/auth/me", "viewer"),
    ("*", "/auth/logout", "viewer"),
    ("*", "/auth/password", "viewer"),
    ("*", "/auth/2fa/*", "viewer"),
]


# GET routes that share the shape /brains/<x>/<y> with the old file links but are install-wide: the "{brain}"
# segment never matches these names (a brain folder of that name is shadowed by those routes anyway).
_BRAIN_SEGMENT_RESERVED = ("export", "import")


def _match(pattern: str, path: str) -> bool:
    if "/{brain}/" in pattern:
        # "<prefix>/{brain}/*": one brain segment, then at least one more segment.
        head, _, _rest = pattern.partition("{brain}/")
        if not path.startswith(head):
            return False
        seg, slash, tail = path[len(head):].partition("/")
        return bool(seg) and bool(slash) and bool(tail) and seg not in _BRAIN_SEGMENT_RESERVED
    if pattern.endswith("*"):
        return path.startswith(pattern[:-1])
    if pattern.endswith("/"):
        return path.startswith(pattern)
    return path == pattern


def level_for(method: str, path: str) -> str:
    """The level a request needs. HEAD is GET. Anything not in POLICY is "admin"."""
    m = str(method or "").upper()
    if m == "HEAD":
        m = "GET"
    best = "admin"
    for pm, pat, lvl in POLICY:
        if (pm == "*" or pm == m) and _match(pat, path) and _RANK[lvl] < _RANK[best]:
            best = lvl
    return best


def allowed(role: str, level: str) -> bool:
    """admin: anything. staff: self and below. viewer: viewer and below. Any other role: public only."""
    top = _ROLE_MAX.get(str(role or ""), "public")
    return _RANK.get(level, _RANK["admin"]) <= _RANK[top]


def _deny_log(who: str, ip: str, ua: str, detail: str) -> None:
    try:
        security_log.record("org_denied", ip=ip, ua=ua, user=who, detail=detail)
    except Exception:  # noqa: BLE001 - a log failure must not turn a 403 into a 500
        pass


def _request_user(request) -> dict | None:
    """The account behind an authenticated request: the session's, or, for an API token, the first admin (only an
    admin can mint tokens, /auth/tokens* being admin-only)."""
    u = org_scope.session_user(request.cookies.get("javis_session", ""))
    if u is None and getattr(request.state, "api_token_id", None) is not None:
        u = org_users.first_admin()
    return u


def check(request) -> JSONResponse | None:
    """Called by main._auth_guard once a request is authenticated and not public. None = go on; else the 403."""
    if not org_users.org_active():
        return None
    # The router's own path, as main.duong_dan_router reads it: never request.url.path (Host header injection).
    path = request.scope.get("path") or ""
    u = _request_user(request)
    request.state.org_user = u
    org_scope.CURRENT.set(u)
    org_scope.WRITE_INTENT.set(str(request.method or "").upper() not in ("GET", "HEAD", "OPTIONS"))
    if u is not None and allowed(u.get("role"), level_for(request.method, path)):
        return None
    ip, ua = security_log.request_meta(request)
    _deny_log((u or {}).get("username", ""), ip, ua, f"{request.method} {path}")
    return JSONResponse({"error": "forbidden"}, status_code=403)


def ws_allowed(ws, path: str) -> bool:
    """The same rule for a WebSocket: checked at the handshake and, on /ws, again on every message it receives, so a
    lock or a revoked session ends an open socket at once. Always True in personal mode."""
    if not org_users.org_active():
        return True
    tok = ws.cookies.get("javis_session", "")
    u = org_scope.session_user(tok) if config.valid_session(tok) else None
    if u is None:
        return False
    org_scope.CURRENT.set(u)
    org_scope.WRITE_INTENT.set(True)   # a socket message runs a turn, which writes in its brain
    if allowed(u.get("role"), level_for("WS", path)):
        return True
    ip = ""
    try:
        ip = security_log.client_ip(ws)
    except Exception:  # noqa: BLE001
        pass
    _deny_log(u.get("username", ""), ip, "", f"WS {path}")
    return False
