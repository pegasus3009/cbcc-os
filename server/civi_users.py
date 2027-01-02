"""Owner administration for accounts using the built-in, scoped member dashboard."""
from pathlib import Path

from fastapi import HTTPException

import accounts
import brain_scope
import config
import identity


def brain_choices():
    import main
    base = Path(main.BRAINS_DIR)
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if not p.is_symlink() and p.is_dir()
                  and not p.name.startswith(".") and brain_scope.name(p, base) == p.name)


def allowed(question):
    uid = question["user_id"]
    grant = accounts.civi_grant(uid)
    if not grant or question["need"] != "member" or not accounts.usable(uid):
        return False
    kind = question["kind"]
    if kind == "route":
        return True  # Only routes explicitly classified member by route_access.json.
    if grant.get("role") not in ("read", "write") or not grant.get("brain"):
        return False
    if kind == "socket":
        return question.get("path") == "/ws"
    if kind in ("brain", "brain_write"):
        return (question.get("brain") == grant["brain"]
                and (kind == "brain" or grant["role"] == "write"))
    return False


def manage(request, response, payload):
    if (request.headers.get("x-civi-users") != "1" or not config.auth_enabled()
            or config.session_user(request.cookies.get("javis_session", "")) != identity.OWNER_ID):
        raise HTTPException(403)
    response.headers["Cache-Control"] = "no-store"
    if not all(isinstance(value, str) for value in payload.values()):
        raise HTTPException(400, "bad_input")
    action = payload.get("action")
    uid = identity.clean_user_id(payload.get("id"))
    brains = brain_choices()
    try:
        if action != "list":
            if not uid or uid == identity.OWNER_ID:
                raise accounts.AccountError("bad_id")
            if action != "create" and accounts.civi_grant(uid) is None:
                raise accounts.AccountError("unknown")
            password = payload.get("password", "")
            if action in ("create", "password") and not 12 <= len(config.clean_password(password)) <= 128:
                raise accounts.AccountError("weak_password")
            if action in ("create", "grant"):
                role, brain = payload.get("role", "none"), payload.get("brain", "")
                if not ((role == "none" and not brain) or (role in ("read", "write") and brain in brains)):
                    raise accounts.AccountError("bad_grant")
                grant = dict(role=role, brain=brain)
                if action == "create":
                    accounts.create(uid, payload.get("name"), password, civi=grant)
                else:
                    accounts.set_civi_grant(uid, grant)
            elif action in ("lock", "unlock"):
                accounts.set_status(uid, accounts.LOCKED if action == "lock" else accounts.ACTIVE)
            elif action == "password":
                accounts.set_password(uid, password)
            else:
                raise accounts.AccountError("bad_action")
    except accounts.AccountError as exc:
        raise HTTPException(400, exc.code) from exc
    users = []
    for item in accounts.listed():
        grant = accounts.civi_grant(item["id"])
        if grant is not None:
            users.append({**item, "role": grant.get("role"), "brain": grant.get("brain")})
    return {"users": users, "brains": brains}
