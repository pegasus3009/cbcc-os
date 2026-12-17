"""Organization mode, admin API: the mode, accounts, connector access and per-account usage.

Every route here is admin-only by default deny (org_policy lists none of them), so a staff or viewer account gets 403
before the handler runs. In personal mode the policy is off: the signed-in owner reaches /org/state and POST /org/mode
to switch to organization mode.

Every change writes a security_log event `org_<action>` with `user` = the admin who did it. The raw activation code
exists only in the response of create and reset; nothing here returns a password hash, salt, TOTP secret or code hash
(org_users._public strips them). /org/usage is metadata only: no conversation content.
"""
from dataclasses import dataclass
from typing import Callable

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse

import config as cfgmod
import org_quota
import org_users

ARCHIVE_DAYS = 30
CONNECTOR_WHO = ("admin", "staff", "users")
CONNECTOR_MAX_MODE = ("", "suggest", "auto")


@dataclass
class OrgDeps:
    log: Callable[..., None]                     # (request, event, **kw): one security_log line with the request's origin
    refresh_hub: Callable[[], None]              # tool lists change at once (mcp_hub.invalidate_cache)
    list_mcp: Callable[[], list] = lambda: []    # the MCP connections an admin can grant


_DEPS: OrgDeps = None


def _err(code: str, status: int = 400):
    return JSONResponse({"error": code}, status_code=status)


def _caller(request: Request) -> str:
    u = getattr(request.state, "org_user", None)
    if u:
        return str(u.get("username") or "")
    return str((cfgmod.read_settings().get("auth") or {}).get("username") or "")


def _log(request: Request, action: str, detail: str = "") -> None:
    _DEPS.log(request, "org_" + action, user=_caller(request), detail=detail)


def _who(user_id: str) -> str:
    u = org_users.get(user_id) or {}
    return f"{u.get('username') or '?'} ({user_id})"


def _truthy(v) -> bool:
    return str(v or "").strip().lower() in ("1", "true", "on", "yes")


def _org_cfg() -> dict:
    org = cfgmod.read_settings().get("org")
    return org if isinstance(org, dict) else {}


def _run(request: Request, action: str, user_id: str, fn, detail: str = ""):
    """Run one account operation; an OrgError becomes 400 {"error": code}."""
    try:
        out = fn()
    except org_users.OrgError as e:
        return _err(e.code)
    _log(request, action, (_who(user_id) + (" " + detail if detail else "")).strip())
    return out


def _archive_days() -> int:
    """settings["org"]["archive_days"] as a whole number of days >= 0; 30 when missing, null, text or negative."""
    raw = _org_cfg().get("archive_days")
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        return ARCHIVE_DAYS
    try:
        n = int(raw)
    except ValueError:
        return ARCHIVE_DAYS
    return n if n >= 0 and (not isinstance(raw, float) or raw == n) else ARCHIVE_DAYS


def _make_router() -> APIRouter:
    router = APIRouter()

    @router.get("/org/state")
    def org_state():
        return {"mode": org_users.mode(), "users_count": len(org_users.list_users()),
                "quota_default": org_quota.org_default()}

    @router.post("/org/mode")
    def org_mode(request: Request, mode: str = Form("")):
        try:
            if mode == "personal":
                org_users.disable()
            else:
                org_users.enable(mode)
        except org_users.OrgError as e:
            _log(request, "mode_refused", f"{mode or '?'}: {e.code}")
            return _err(e.code)
        _log(request, "mode", mode)
        return {"ok": True, "mode": org_users.mode()}

    @router.post("/org/quota")
    def org_default_quota(request: Request, turns: str = Form("")):
        try:
            n = int(str(turns).strip())
        except ValueError:
            return _err("quota_invalid")
        if n < 0:
            return _err("quota_invalid")
        with cfgmod._SETTINGS_LOCK:
            cfg = cfgmod.read_settings()
            org = cfg.get("org") if isinstance(cfg.get("org"), dict) else {}
            org["quota_turns_per_day"] = n
            cfg["org"] = org
            cfgmod.write_settings(cfg)
        _log(request, "quota_default", str(n))
        return {"ok": True, "quota_default": n}

    @router.get("/org/users")
    def org_list_users():
        return {"users": org_users.list_users()}

    @router.post("/org/users")
    def org_create_user(request: Request, username: str = Form(""), display_name: str = Form(""),
                        role: str = Form("staff")):
        try:
            user, code = org_users.create(username, display_name, role)
        except org_users.OrgError as e:
            return _err(e.code)
        _log(request, "user_create", f"{_who(user['id'])} role={user['role']}")
        return {"user": user, "code": code}

    @router.post("/org/users/{user_id}/reset")
    def org_reset(request: Request, user_id: str):
        out = _run(request, "user_reset", user_id, lambda: org_users.issue_activation(user_id))
        return out if isinstance(out, JSONResponse) else {"code": out}

    @router.post("/org/users/{user_id}/lock")
    def org_lock(request: Request, user_id: str):
        out = _run(request, "user_lock", user_id, lambda: org_users.lock(user_id))
        return out if isinstance(out, JSONResponse) else {"user": out}

    @router.post("/org/users/{user_id}/unlock")
    def org_unlock(request: Request, user_id: str):
        out = _run(request, "user_unlock", user_id, lambda: org_users.unlock(user_id))
        return out if isinstance(out, JSONResponse) else {"user": out}

    @router.post("/org/users/{user_id}/role")
    def org_role(request: Request, user_id: str, role: str = Form("")):
        out = _run(request, "user_role", user_id, lambda: org_users.set_role(user_id, role), f"role={role}")
        return out if isinstance(out, JSONResponse) else {"user": out}

    @router.post("/org/users/{user_id}/editor")
    def org_editor(request: Request, user_id: str, on: str = Form("")):
        flag = _truthy(on)
        out = _run(request, "user_editor", user_id, lambda: org_users.set_editor(user_id, flag), f"on={flag}")
        return out if isinstance(out, JSONResponse) else {"user": out}

    @router.post("/org/users/{user_id}/quota")
    def org_user_quota(request: Request, user_id: str, turns: str = Form("")):
        raw = str(turns).strip()
        if raw == "":
            n = None                    # no own limit: the organization's default applies
        else:
            try:
                n = int(raw)
            except ValueError:
                return _err("quota_invalid")
            if n < 0:
                return _err("quota_invalid")
        out = _run(request, "user_quota", user_id, lambda: org_users.set_quota(user_id, n), f"turns={raw or 'default'}")
        return out if isinstance(out, JSONResponse) else {"user": out}

    @router.post("/org/users/{user_id}/delete")
    def org_delete(request: Request, user_id: str):
        who = _who(user_id)
        try:
            org_users.delete(user_id, _archive_days())
        except org_users.OrgError as e:
            return _err(e.code)
        _log(request, "user_delete", who)
        return {"ok": True}

    @router.get("/org/connectors")
    def org_connectors():
        rules = _org_cfg().get("connectors")
        return {"connectors": rules if isinstance(rules, dict) else {},
                "available": [{"id": "mcp:" + str(c.get("id")), "name": c.get("label") or c.get("name") or ""}
                              for c in _DEPS.list_mcp() if c.get("id")]}

    @router.post("/org/connectors/{connector_id:path}")
    def org_set_connector(request: Request, connector_id: str, who: str = Form(""), users: str = Form(""),
                          max_mode: str = Form("")):
        if not connector_id.startswith(("mcp:", "plugin:")) or len(connector_id) > 120:
            return _err("connector_invalid")
        if who not in CONNECTOR_WHO or max_mode not in CONNECTOR_MAX_MODE:
            return _err("connector_invalid")
        known = {u["id"] for u in org_users.list_users()}
        ids = [x for x in dict.fromkeys(p.strip() for p in users.split(",")) if x in known]
        rule = {"who": who, "users": ids if who == "users" else [], "max_mode": max_mode}
        with cfgmod._SETTINGS_LOCK:
            cfg = cfgmod.read_settings()
            org = cfg.get("org") if isinstance(cfg.get("org"), dict) else {}
            rules = org.get("connectors") if isinstance(org.get("connectors"), dict) else {}
            rules[connector_id] = rule
            org["connectors"] = rules
            cfg["org"] = org
            cfgmod.write_settings(cfg)
        _DEPS.refresh_hub()     # the tool lists of staff turns change at once
        _log(request, "connector", f"{connector_id} who={who} users={len(rule['users'])} max_mode={max_mode or '-'}")
        return {"ok": True, "id": connector_id, "rule": rule}

    @router.get("/org/usage")
    def org_usage():
        """Per account: last sign-in, signed-in devices, AI turns today. Metadata only, never conversation content."""
        sessions: dict = {}
        for tok in list(cfgmod.SESSIONS):
            uid = cfgmod.session_user_id(tok)
            if uid:
                sessions[uid] = sessions.get(uid, 0) + 1
        return {"date": org_quota.today(), "users": [
            {"id": u["id"], "username": u.get("username", ""), "display_name": u.get("display_name", ""),
             "role": u.get("role", ""), "status": u.get("status", ""), "last_login": u.get("last_login", 0),
             "sessions": sessions.get(u["id"], 0), "turns_today": org_quota.used_today(u["id"]),
             "quota": org_quota.limit(u)} for u in org_users.list_users()]}

    return router


def register(app, deps: OrgDeps):
    global _DEPS
    _DEPS = deps
    router = _make_router()
    app.include_router(router)
    return router
