"""Organization mode, phase 1: the account store (STATE_DIR/users.json) and the personal/organization switch.

One install serves many people: an admin creates accounts with a role (admin, staff, viewer), each person works in a
personal brain. The admin never sets or sees a password: `create` returns a one-use activation code (72 hours, stored
hashed) and the person picks their own password with it. No national id, phone number or birth date is ever stored.

The mode lives in settings.json `org.mode` ("personal" when missing). `enable` copies the owner from `settings["auth"]`
into users.json and leaves `auth` untouched, so the old login (and the env recovery path) keeps working.

This module never imports main (main reaches it from the request path): brain creation goes through brain_create.
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from pathlib import Path

import brain_create
import config
import default_brain
import secrets_store
import totp as _totp

MODES = ("personal", "organization", "community")
ROLES = ("admin", "staff", "viewer")
SHARED_BRAIN = "kho-chung"
CODE_TTL_S = 72 * 3600
MIN_PASSWORD_LEN = 8
_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")

# LOCK ORDER: config._SETTINGS_LOCK first, then _lock. The env recovery path (config.provision_admin_from_env, under
# the settings lock) calls set_first_admin_hash, which takes _lock; so code here that writes settings.json either takes
# the settings lock before _lock (enable, disable) or writes only after _lock is released (the _mirror_* helpers).
_lock = threading.RLock()


class OrgError(Exception):
    """A refused account operation. `.code` is a stable machine-readable reason."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


# ---- storage ----
def _path() -> Path:
    return Path(config.STATE_DIR) / "users.json"


# The last users.json read, keyed by the file's identity: org mode asks for the caller's account on every request,
# so the file is parsed again only when it changed (_save replaces it, so its inode and mtime change).
_CACHE: dict = {"key": None, "data": None}


def _load() -> dict:
    """users.json as a fresh dict the caller may change (a deep copy of the cached parse)."""
    p = _path()
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        key = None
    if key is not None and key == _CACHE["key"]:
        return copy.deepcopy(_CACHE["data"])
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("users"), list):
        data["users"] = []
    if not isinstance(data.get("codes"), list):
        data["codes"] = []
    if key is not None:
        _CACHE["key"], _CACHE["data"] = key, copy.deepcopy(data)
    return data


def _save(data: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def _public(u: dict) -> dict:
    """A user without the password hash, salt or TOTP secret."""
    t = u.get("totp") if isinstance(u.get("totp"), dict) else {}
    out = {k: v for k, v in u.items() if k not in ("password_hash", "salt", "totp")}
    out["has_password"] = bool(u.get("password_hash"))
    out["totp"] = {"enabled": bool(t.get("enabled")) and bool(t.get("secret")),
                   "recovery_left": len(t.get("recovery") or [])}
    return out


def _find(data: dict, user_id) -> dict | None:
    for u in data["users"]:
        if u.get("id") == user_id:
            return u
    return None


def _need(data: dict, user_id) -> dict:
    u = _find(data, user_id)
    if u is None:
        raise OrgError("not_found")
    return u


def _is_active_admin(u: dict) -> bool:
    return u.get("role") == "admin" and u.get("status") == "active"


def _guard_last_admin(data: dict, target: dict) -> None:
    """Refuse an action that would leave no active admin."""
    if _is_active_admin(target) and sum(1 for u in data["users"] if _is_active_admin(u)) <= 1:
        raise OrgError("last_admin")


# ---- mode ----
def mode(cfg=None) -> str:
    cfg = cfg if cfg is not None else config.read_settings()
    org = cfg.get("org") if isinstance(cfg, dict) else None
    m = org.get("mode") if isinstance(org, dict) else None
    return m if m in MODES else "personal"


def org_active(cfg=None) -> bool:
    return mode(cfg) != "personal"


def _set_mode(m: str) -> None:
    cfg = config.read_settings()
    org = cfg.get("org") if isinstance(cfg.get("org"), dict) else {}
    org["mode"] = m
    cfg["org"] = org
    config.write_settings(cfg)


def enable(new_mode: str) -> dict:
    """Switch to organization/community mode. The first time, the owner of `settings["auth"]` becomes the first admin
    (same hash, salt and 2FA), pinned as users.json "owner_id", and the shared brain `kho-chung` is created. Later
    calls only change the mode."""
    if new_mode not in MODES or new_mode == "personal":
        raise OrgError("bad_mode")
    with config._SETTINGS_LOCK, _lock:   # LOCK ORDER (top of module): settings, then _lock
        from_personal = not org_active()
        data = _load()
        if not data["users"]:
            cfg = config.read_settings()
            auth = cfg.get("auth") or {}
            if not auth.get("password_hash"):
                raise OrgError("no_owner")
            t = auth.get("totp") if isinstance(auth.get("totp"), dict) else {}
            default_dir = default_brain.path(brain_create.brains_dir())
            user = {
                "id": _new_id(),
                "username": str(auth.get("username") or "admin"),
                "display_name": str(auth.get("username") or "admin"),
                "role": "admin",
                "password_hash": auth["password_hash"],
                "salt": auth.get("salt") or "",
                "totp": {"enabled": bool(t.get("enabled")),
                         "secret": secrets_store.encrypt(str(t.get("secret") or "")),
                         "recovery": list(t.get("recovery") or []),
                         "last_step": int(t.get("last_step") or 0)},
                "status": "active",
                "brain": default_dir.name,
                "created": int(time.time()),
                "last_login": 0,
                "is_editor": True,
            }
            brain_create.seed(default_dir)
            data["users"].append(user)
            data["owner_id"] = user["id"]
            _save(data)
        elif not _owner_raw(data):
            # users.json written before the owner was pinned: the earliest admin is the one settings["auth"] holds.
            data["owner_id"] = (_first_admin_raw(data) or {}).get("id", "")
            _save(data)
        brain_create.seed(brain_create.brains_dir() / SHARED_BRAIN)
        first = _owner_raw(_load()) or _first_admin_raw(_load())
        # Every session signed in so far is the owner's: bind it to the owner BEFORE the mode flips, so nobody is
        # signed out by the switch. Only when leaving personal mode: between organization and community, a session
        # with no account is a stray one and stays refused (org_scope.session_user).
        if from_personal:
            config.bind_unbound_sessions(first["id"])
        _set_mode(new_mode)
        return _public(first)


def disable() -> None:
    """Back to personal mode. Only while at most one account exists.

    The account records and codes are cleared: in personal mode settings["auth"] is the only login and may change
    (password, 2FA), so a later enable() must migrate the owner fresh from it, never revive a stale copy here.
    Sessions lose their user id for the same reason: the next switch binds them all to the new owner record."""
    with config._SETTINGS_LOCK, _lock:   # LOCK ORDER (top of module): settings, then _lock
        data = _load()
        if len(data["users"]) > 1:
            raise OrgError("multiple_users")
        data["users"], data["codes"] = [], []
        data.pop("owner_id", None)
        _save(data)
        config.unbind_sessions()
        _set_mode("personal")


def _new_id() -> str:
    return "u_" + uuid.uuid4().hex[:12]


# ---- reads ----
def list_users() -> list[dict]:
    with _lock:
        return [_public(u) for u in _load()["users"]]


def get(user_id) -> dict | None:
    with _lock:
        u = _find(_load(), user_id)
        return _public(u) if u else None


def by_username(name) -> dict | None:
    with _lock:
        u = _by_username_raw(_load(), name)
        return _public(u) if u else None


def _by_username_raw(data: dict, name) -> dict | None:
    n = str(name or "").strip().lower()
    if not n:
        return None
    for u in data["users"]:
        if str(u.get("username") or "").lower() == n:
            return u
    return None


def _first_admin_raw(data: dict) -> dict | None:
    admins = [u for u in data["users"] if u.get("role") == "admin"]
    admins.sort(key=lambda u: (u.get("status") != "active", u.get("created") or 0))
    return admins[0] if admins else None


def _owner_raw(data: dict) -> dict | None:
    """The owner pinned at enable() (users.json "owner_id"): the account settings["auth"] mirrors and the env recovery
    path resets. Never another admin, even when the owner is locked or a later admin exists."""
    oid = data.get("owner_id")
    return _find(data, oid) if oid else None


def _is_owner(data: dict, u: dict | None) -> bool:
    return u is not None and _owner_raw(data) is u


def first_admin() -> dict | None:
    """The owner while active, else the earliest active admin: who an API token acts as in organization mode."""
    with _lock:
        data = _load()
        u = _owner_raw(data)
        if not u or not _is_active_admin(u):
            u = _first_admin_raw(data)
        return _public(u) if u else None


# ---- create / activate ----
def _taken_brain_names(brains: Path) -> set:
    try:
        return {p.name.lower() for p in brains.iterdir()}
    except OSError:
        return set()


def create(username: str, display_name: str, role: str) -> tuple[dict, str]:
    """A new account with an empty password and its own brain. Returns (user, raw activation code)."""
    uname = str(username or "").strip().lower()
    if not _USERNAME_RE.match(uname):
        raise OrgError("username_invalid")
    if role not in ROLES:
        raise OrgError("role_invalid")
    folder = brain_create.safe_brain_name(uname)
    if folder != uname:
        raise OrgError("username_invalid")
    with _lock:
        data = _load()
        if _by_username_raw(data, uname):
            raise OrgError("username_taken")
        brains = brain_create.brains_dir()
        if folder.lower() in _taken_brain_names(brains) or folder.lower() == SHARED_BRAIN:
            raise OrgError("brain_exists")
        user = {
            "id": _new_id(), "username": uname,
            "display_name": str(display_name or "").strip()[:80] or uname,
            "role": role, "password_hash": "", "salt": "",
            "totp": {"enabled": False, "secret": "", "recovery": [], "last_step": 0},
            "status": "active", "brain": folder, "created": int(time.time()),
            "last_login": 0, "is_editor": False,
        }
        brain_create.seed(brains / folder)
        data["users"].append(user)
        code = _issue(data, user["id"])
        _save(data)
        return _public(user), code


def _issue(data: dict, user_id: str) -> str:
    code = secrets.token_urlsafe(16)
    h, salt = config.hash_password(code)
    data["codes"] = [c for c in data["codes"] if c.get("user_id") != user_id]
    data["codes"].append({"hash": h, "salt": salt, "expires": time.time() + CODE_TTL_S, "user_id": user_id})
    return code


def issue_activation(user_id: str) -> str:
    """A fresh activation code for the account (also the password reset). Replaces any earlier unused code."""
    with _lock:
        data = _load()
        _need(data, user_id)
        code = _issue(data, user_id)
        _save(data)
        return code


def _check_password(password: str) -> None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LEN:
        raise OrgError("password_weak")


def activate(code: str, password: str) -> dict:
    """Spend an activation code and set the account's password. A code works once, within 72 hours."""
    code = str(code or "").strip()
    with _lock:
        data = _load()
        now = time.time()
        live = [c for c in data["codes"] if float(c.get("expires") or 0) > now]
        hit = None
        if code:
            for c in live:
                h, _ = config.hash_password(code, c.get("salt"))
                if secrets.compare_digest(h, str(c.get("hash") or "")):
                    hit = c
                    break
        if hit is None:
            if len(live) != len(data["codes"]):
                data["codes"] = live
                _save(data)
            raise OrgError("code_invalid")
        u = _find(data, hit.get("user_id"))
        if u is None:
            raise OrgError("code_invalid")
        _check_password(password)
        u["password_hash"], u["salt"] = config.hash_password(password)
        data["codes"] = [c for c in live if c is not hit]
        _save(data)
        first = _is_owner(data, u)
        out = _public(u)
    if first:
        _mirror_password(u["password_hash"], u["salt"])
    return out


# ---- roles, locking, deleting ----
def set_role(user_id: str, role: str) -> dict:
    if role not in ROLES:
        raise OrgError("role_invalid")
    with _lock:
        data = _load()
        u = _need(data, user_id)
        if role != "admin":
            _guard_last_admin(data, u)
        u["role"] = role
        _save(data)
        return _public(u)


def set_editor(user_id: str, is_editor: bool) -> dict:
    """May write to the shared brain."""
    with _lock:
        data = _load()
        u = _need(data, user_id)
        u["is_editor"] = bool(is_editor)
        _save(data)
        return _public(u)


def set_quota(user_id: str, turns) -> dict:
    """The account's own AI turns per day (0 = no limit); None clears it so the organization's default applies."""
    if turns is not None and (isinstance(turns, bool) or not isinstance(turns, int) or turns < 0):
        raise OrgError("quota_invalid")
    with _lock:
        data = _load()
        u = _need(data, user_id)
        if turns is None:
            u.pop("quota_turns_per_day", None)
        else:
            u["quota_turns_per_day"] = turns
        _save(data)
        return _public(u)


def lock(user_id: str) -> dict:
    """Lock the account and end all its sessions at once."""
    with _lock:
        data = _load()
        u = _need(data, user_id)
        _guard_last_admin(data, u)
        u["status"] = "locked"
        _save(data)
        out = _public(u)
    drop_sessions(user_id)
    return out


def unlock(user_id: str) -> dict:
    with _lock:
        data = _load()
        u = _need(data, user_id)
        u["status"] = "active"
        _save(data)
        return _public(u)


def delete(user_id: str, archive_days: int) -> None:
    """Remove the account and move its brain to STATE_DIR/org-archive/<id>-<ts>/ (kept `archive_days` days)."""
    with _lock:
        data = _load()
        u = _need(data, user_id)
        _guard_last_admin(data, u)
        brains = brain_create.brains_dir()
        src = brains / str(u.get("brain") or "")
        shared = {x.get("brain") for x in data["users"] if x is not u}
        movable = (u.get("brain") and u.get("brain") not in shared and u.get("brain") != SHARED_BRAIN
                   and src.is_dir() and not src.is_symlink() and src.resolve().parent == brains.resolve())
        if movable:
            dest = Path(config.STATE_DIR) / "org-archive" / f"{u['id']}-{int(time.time())}"
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest / src.name))
            (dest / "archive.json").write_text(json.dumps(
                {"user_id": u["id"], "username": u.get("username"), "brain": src.name,
                 "purge_after": int(time.time()) + max(0, int(archive_days)) * 86400}), encoding="utf-8")
        data["users"] = [x for x in data["users"] if x is not u]
        data["codes"] = [c for c in data["codes"] if c.get("user_id") != user_id]
        _save(data)
    drop_sessions(user_id)


# ---- login ----
_DUMMY_SALT = secrets.token_hex(16)


def _password_matches(u: dict | None, password) -> bool:
    """Like config.verify_password: the password as typed, then without surrounding whitespace. An account that
    cannot log in (unknown, locked, not activated) still costs the same hashes, so timing does not tell them apart."""
    cands = list(dict.fromkeys((str(password or ""), config.clean_password(password))))
    usable = (u is not None and bool(u.get("password_hash")) and u.get("status") == "active"
              and bool(config.clean_password(password)))
    hit = False
    for cand in cands:
        h, _ = config.hash_password(cand, u.get("salt") if usable else _DUMMY_SALT)
        if usable and secrets.compare_digest(h, str(u["password_hash"])):
            hit = True
    return usable and hit


def verify_login(username: str, password: str) -> dict | None:
    """The account for a username and password, or None (unknown, locked, not activated or wrong password)."""
    with _lock:
        u = _by_username_raw(_load(), username)
    return _public(u) if _password_matches(u, password) else None


def password_ok(user_id: str, password: str) -> bool:
    """The account's own current password (an active account only)."""
    with _lock:
        u = _find(_load(), user_id)
    return _password_matches(u, password)


def set_password(user_id: str, password: str) -> None:
    _check_password(password)
    with _lock:
        data = _load()
        u = _need(data, user_id)
        u["password_hash"], u["salt"] = config.hash_password(password)
        _save(data)
        first = _is_owner(data, u)
    if first:
        _mirror_password(u["password_hash"], u["salt"])


def set_first_admin_hash(password_hash: str, salt: str) -> bool:
    """The env recovery path (config.provision_admin_from_env): settings["auth"] already holds this hash. Resets the
    pinned owner only, whoever else is admin."""
    with _lock:
        data = _load()
        u = _owner_raw(data)
        if u is None:
            return False
        u["password_hash"], u["salt"] = password_hash, salt
        _save(data)
        return True


def drop_sessions(user_id: str, keep: str = "") -> int:
    """End an account's sessions but `keep`."""
    return config.drop_user_sessions(user_id, keep=keep)


# ---- the owner mirrors settings["auth"] ----
# settings["auth"] stays the owner's account: the env recovery path compares against it and an older version (or a
# switch back to personal mode) logs in from it. So whenever the owner's (users.json "owner_id", pinned at enable;
# never another admin) password or 2FA changes here, it changes
# there too. Called after _lock is released: config takes its settings lock, and the env path holds that lock while
# it calls set_first_admin_hash, so holding both here could deadlock.
def _mirror_password(password_hash: str, salt: str) -> None:
    with config._SETTINGS_LOCK:
        cfg = config.read_settings()
        a = dict(cfg.get("auth") or {})
        if not a.get("password_hash"):
            return
        a["password_hash"], a["salt"] = password_hash, salt
        cfg["auth"] = a
        config.write_settings(cfg)


def mark_login(user_id: str) -> None:
    with _lock:
        data = _load()
        u = _find(data, user_id)
        if u is not None:
            u["last_login"] = int(time.time())
            _save(data)


# ---- per-user TOTP (mirrors config.totp_*; the secret is encrypted at rest like auth.totp.secret) ----
def _uid(user) -> str:
    return user.get("id") if isinstance(user, dict) else str(user)


def _totp_of(u: dict) -> dict:
    t = u.get("totp")
    if not isinstance(t, dict):
        t = {"enabled": False, "secret": "", "recovery": [], "last_step": 0}
        u["totp"] = t
    return t


def totp_secret(user) -> str:
    """The plain TOTP secret of an account (a user dict or an id), or ''."""
    with _lock:
        u = _find(_load(), _uid(user))
        return secrets_store.decrypt(_totp_of(u).get("secret") or "") if u else ""


def totp_enabled(user) -> bool:
    with _lock:
        u = _find(_load(), _uid(user))
        return bool(u) and bool(_totp_of(u).get("enabled")) and bool(totp_secret(user))


def totp_last_step(user) -> int:
    with _lock:
        u = _find(_load(), _uid(user))
        try:
            return int(_totp_of(u).get("last_step") or 0) if u else 0
        except (TypeError, ValueError):
            return 0


def totp_broken(user) -> bool:
    """2FA is on with a stored secret that no longer decrypts (lost .secret_key): like config.totp_hong, the login
    gate must then still ask, and only a recovery code (hashed, not encrypted) gets through."""
    with _lock:
        u = _find(_load(), _uid(user))
        t = _totp_of(u) if u else {}
        return bool(t.get("enabled")) and bool(str(t.get("secret") or "").strip()) and not totp_secret(user)


def totp_recovery_left(user) -> int:
    with _lock:
        u = _find(_load(), _uid(user))
        return len(_totp_of(u).get("recovery") or []) if u else 0


def totp_set(user_id: str, secret=None, enabled=None, recovery=None, last_step=None) -> dict:
    """Write the 2FA state. A parameter left as None keeps its old value; `recovery` is a list of plain codes, stored hashed."""
    with _lock:
        data = _load()
        t = _totp_of(_need(data, user_id))
        if secret is not None:
            t["secret"] = secrets_store.encrypt(str(secret))
        if enabled is not None:
            t["enabled"] = bool(enabled)
        if recovery is not None:
            t["recovery"] = [dict(zip(("hash", "salt"), config.hash_password(m))) for m in recovery]
        if last_step is not None:
            t["last_step"] = int(last_step)
        _save(data)
        first = _is_owner(data, _find(data, user_id))
        out = {"enabled": bool(t.get("enabled")), "recovery_left": len(t.get("recovery") or [])}
    if first:
        config.totp_set(secret=secret, enabled=enabled, recovery=recovery, last_step=last_step)
    return out


def reset_owner_totp() -> bool:
    """JAVIS_RESET_2FA (config.reset_2fa_from_env) in organization mode: turn the pinned owner's 2FA off in users.json,
    the login source, as the env reset already did in settings["auth"]. True when it was on."""
    with _lock:
        u = _owner_raw(_load())
        if u is None:
            return False
        uid = u.get("id")
        was_on = bool(_totp_of(u).get("enabled")) or bool(totp_secret(uid))
    if was_on:
        totp_set(uid, secret="", enabled=False, recovery=[], last_step=0)
    return was_on


def totp_use_recovery(user_id: str, code: str) -> bool:
    """Spend one recovery code. True when it matched (and it is removed, so it works once)."""
    can = _totp.chuan_hoa_ma_khoi_phuc(code)
    if not can:
        return False
    with _lock:
        data = _load()
        u = _find(data, user_id)
        if u is None:
            return False
        t = _totp_of(u)
        left = t.get("recovery")
        if not isinstance(left, list):
            return False
        for i, m in enumerate(left):
            if not isinstance(m, dict):
                continue
            h, _ = config.hash_password(can, m.get("salt"))
            if secrets.compare_digest(h, str(m.get("hash") or "")):
                left.pop(i)
                _save(data)
                first = _is_owner(data, u)
                break
        else:
            return False
    if first:
        config.totp_dung_ma_khoi_phuc(code)
    return True
