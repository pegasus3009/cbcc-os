"""Owner administration for accounts using the built-in, scoped member dashboard."""
import re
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
    if kind == "channel":
        return grant.get("shared_channels") is True and question.get("channel") in ("telegram", "zalo")
    if kind == "socket":
        return question.get("path") == "/ws"
    if kind in ("brain", "brain_write"):
        return (question.get("brain") == grant["brain"]
                and (kind == "brain" or grant["role"] == "write"))
    return False


def personal(user_id):
    info = accounts.workspace(user_id)
    if info is None:
        return None
    if info.get("state") == "active":
        return {"url": "https://" + info["host"]}
    return {"pending": bool(info)}


def deployment(host, project):
    """Docker Compose for a dedicated VM with a public DNS name and ports 80/443."""
    volumes = {"state": "/data", "brains": "/brains", "claude": "/home/javis/.claude",
               "codex": "/home/javis/.codex"}
    return {
        "name": project,
        "services": {
            "civi": {
                "image": "ghcr.io/pegasus3009/cbcc-os:latest",
                "restart": "unless-stopped",
                "environment": {"JAVIS_REQUIRE_LOGIN": "1", "JAVIS_REQUIRE_SETUP_CODE": "1"},
                "volumes": [f"{name}:{path}" for name, path in volumes.items()],
            },
            "https": {
                "image": "caddy:2-alpine", "restart": "unless-stopped",
                "ports": ["80:80", "443:443"],
                "command": ["caddy", "reverse-proxy", "--from", host, "--to", "civi:7777"],
                "volumes": ["certs:/data", "proxy:/config"],
            },
        },
        "volumes": {name: {} for name in [*volumes, "certs", "proxy"]},
    }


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
                old = accounts.civi_grant(uid) or {}
                grant = dict(role=role, brain=brain,
                             bots=payload.get("bots", "yes" if old.get("bots", True) else "no") == "yes",
                             shared_channels=payload.get("shared", "yes" if old.get("shared_channels") else "no") == "yes")
                if action == "create":
                    accounts.create_civi(uid, payload.get("name"), password, grant)
                else:
                    accounts.set_civi_grant(uid, grant)
            elif action in ("prepare", "publish", "unlink"):
                host = payload.get("host", "").strip().lower()
                if action != "unlink" and (len(host) > 253 or host == request.url.hostname or
                        not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)):
                    raise accounts.AccountError("bad_host")
                workspace = accounts.update_workspace(uid, action, host)
            elif action in ("lock", "unlock"):
                accounts.set_status(uid, accounts.LOCKED if action == "lock" else accounts.ACTIVE)
                if action == "unlock":
                    import main
                    main.member_zalo.changed(uid, main._member_channel_turn)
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
            users.append({**item, "workspace": accounts.workspace(item["id"]),
                          "bots": grant.get("bots", True), "shared": grant.get("shared_channels", False), "role": grant.get("role"), "brain": grant.get("brain")})
    result = {"users": users, "brains": brains}
    if action == "prepare":
        result["compose"] = deployment(host, workspace["project"])
    return result
