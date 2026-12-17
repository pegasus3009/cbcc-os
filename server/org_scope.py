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


def private_brain_owner(folder) -> dict | None:
    """The staff or viewer account whose own brain this absolute folder is, else None (an admin's brain, kho-chung, a
    brain of nobody, a shorthand or relative value)."""
    raw = str(folder or "").strip()
    if not raw or not os.path.isabs(raw) or not org_users.org_active():
        return None
    try:
        real = os.path.realpath(raw)
    except (OSError, ValueError):
        return None
    for u in org_users.list_users():
        if u.get("role") != "admin" and own_root(u) == real:
            return u
    return None


def admin_sees_metadata_only(user: dict | None, folder) -> bool:
    """Spec 9.4: an admin sees another person's chats as metadata only (listed, with times and counts), never their
    text. True when `user` is an admin and `folder` (a stored chat's brain, resolved) is a staff or viewer account's
    own brain. The system (no user) and a staff or viewer account (scoped elsewhere): False."""
    return _is_admin(user) and private_brain_owner(folder) is not None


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


# ---- the turn's user (task 5): MCP hub, engines and background runs ----
# The turn dict (turn_context) carries two more keys, set by the host with `stamp_turn` where it builds a turn, never
# from model output or a header:
#     user_id  the account the turn runs for ("" in personal mode and for the system)
#     role     that account's role: "admin" | "staff" | "viewer" ("" with no account)
# They ride on the turn like the host's other extra keys (`assistant`, `bot_id`) because turn_context.py itself is
# pinned by the native qualification evidence (improvement_claude.PROFILE_SOURCES). A turn key copies the turn, so the
# MCP hub reads the account back from the key (`bind_turn_user`).
# A staff or viewer turn never runs above `auto`; `suggest` (read and propose) is kept as asked.
_CAPPED_MODES = ("auto", "suggest", "read_docs")   # read_docs: a bot level narrower than auto


class TurnRefused(Exception):
    """A turn names an account that is locked or gone: nothing runs for it."""


def active() -> bool:
    """Organization (or community) mode is on: accounts, roles and scoping apply."""
    return org_users.org_active()


def turn_identity() -> dict:
    """{"user_id", "role"} of the request's user. Empty strings in personal mode or for the system (no user)."""
    u = CURRENT.get()
    return {"user_id": str((u or {}).get("id") or ""), "role": str((u or {}).get("role") or "")}


def stamp_turn(turn: dict) -> dict:
    """`turn` (a turn_context.make dict, changed in place and returned) with the request's account: `user_id` and
    `role` from CURRENT. Called by every host place that builds a turn, before turn_context.bind copies it.

    EVERY NEW PLACE THAT BUILDS A TURN MUST CALL THIS (turn_context.make / from_meta, then stamp_turn, then bind).
    turn_context.py cannot carry the keys itself (it is pinned by the native qualification evidence), so a turn built
    without it names nobody: its CLI engine's hub calls then run with no account, i.e. unscoped."""
    if active():
        turn.update(turn_identity())   # personal mode: the turn dict stays exactly as before
    return turn


def _live_user(user_id) -> dict:
    """The active account behind `user_id`, else TurnRefused (locked, deleted, unknown)."""
    u = org_users.get(user_id) if user_id else None
    if not u or u.get("status") != "active":
        raise TurnRefused(str(user_id or ""))
    return u


def bind_turn_user() -> None:
    """Set CURRENT from the current turn (turn_context), for the MCP hub: the user comes from the turn key the host
    issued, never from a request header. Personal mode, or a turn that names no user (an admin-run engine with the
    shared hub Bearer, a loop of the system): CURRENT is None, the old behaviour. A turn naming a locked or missing
    account binds nobody and raises TurnRefused."""
    CURRENT.set(None)
    if not org_users.org_active():
        return
    import turn_context
    uid = str((turn_context.current() or {}).get("user_id") or "")
    if uid:
        CURRENT.set(_live_user(uid))


def cap_mode(mode: str, user: dict | None = None) -> str:
    """The permission level a staff or viewer turn really runs at: `auto` or `suggest`, never `full` (or any other
    level, such as a team gate's). An admin and the system keep `mode` unchanged."""
    if not confined(user):
        return mode
    m = str(mode or "").strip().lower()
    return m if m in _CAPPED_MODES else "auto"


def engine_allowed(engine: str, user: dict | None = None) -> bool:
    """Whether this engine may run a turn for the user: an admin and the system any engine, a staff or viewer account
    only the API-key engines (aux_engine.API_PROVIDERS). Subscription CLIs (Claude Code, Codex, Grok Build,
    Antigravity) run on the owner's personal plan and stay the admin's."""
    if not confined(user):
        return True
    import aux_engine
    return str(engine or "") in aux_engine.API_PROVIDERS


def engine_refusal() -> str:
    """The message a staff or viewer turn gets when the chosen engine is a subscription CLI."""
    import localefmt
    return localefmt.chu(
        "Tài khoản của bạn chỉ dùng được các mô hình chạy bằng API key. Mô hình chính đang là một gói thuê bao "
        "(Claude Code, Codex, Grok Build hoặc Antigravity), chỉ quản trị viên dùng được. Hãy nhờ quản trị viên "
        "chọn một mô hình API cho tài khoản này.",
        "Your account can only use models that run on an API key. The main model is a subscription plan "
        "(Claude Code, Codex, Grok Build or Antigravity), which only an admin can use. Ask an admin to pick "
        "an API model for this account.")


# ---- connectors (task 6) ----
# settings["org"]["connectors"][<connector id>] = {"who": "admin"|"staff"|"users", "users": [ids], "max_mode":
# "suggest"|"auto"}. The connector id comes from the hub's tool source metadata (route `source_type` / `source_id`):
#     mcp:<connection id>   a connection of the MCP store (mcp_store id, stable across renames)
#     plugin:<slug>         a plugin from a pack, the user's plugin folder or a brain's plugins/
# A connector with no entry is the admin's, bundled plugins (system/plugins) included, except the ones in
# BUNDLED_STAFF_PLUGINS. Built-in brain tools (javis_read_file...) are never a connector.
_CONNECTOR_WHO = ("admin", "staff", "users")

# Bundled plugins a staff or viewer account keeps with no entry in settings.org.connectors: each acts only inside the
# turn's own brain (ctx.vault_root, already scoped to the account) and uses no owner credential and no outside
# service. Every other bundled plugin (owner's accounts and tokens: meta-ads-graph, meta-pages-graph, messenger-health,
# javis-github, image-chatgpt, javis-login; outside services: youtube-read, voice-note; the server machine or the
# whole install: desktop-apps, javis-job, javis-connect, tool-audit, cbcc-zalo-guard's config) is the admin's until
# the admin grants `plugin:<slug>`. An explicit entry overrides this list either way. Plugin hooks are not tools and
# are not filtered (cbcc-an-toan and cbcc-zalo-guard keep guarding every turn).
BUNDLED_STAFF_PLUGINS = frozenset({
    "cbcc-an-toan",     # cbcc_an_toan: read-only view of approved models and a scan of the brain for classified files
    "cbcc-ho-so",       # cbcc_ho_so: the account's own service profile, memory/facts in its brain
    "cbcc-skill",       # cbcc_skill: appraisal skills in the brain's skills/
    "cbcc-the-thuc",    # cbcc_kiem_the_thuc: measures a Word file's layout, read only
    "datetime-vn",      # javis_now, javis_date_add: local time, pure stdlib
    "javis-goal",       # javis_goal: goals of the brain, host-checked
    "javis-mine",       # javis_mytask: the "Mine" tasks and appointments of the brain
    "javis-schedule",   # javis_schedule: loops and reminders of the brain (staff runs are capped, task 5)
    "javis-task",       # javis_task: Kanban jobs of the brain (staff jobs run as the account at auto)
    "javis-ui",         # javis_ui: opens pages on the account's own dashboard (task 5)
    "javis-workflow",   # javis_workflow: read the brain's workflow runs
})
_MODE_RANK = {"suggest": 0, "auto": 1}

# Tools that run commands or code on the server: a staff or viewer turn never gets them, at any level and whatever a
# connector rule says. javis_run_command takes the turn's folder and level from the chat's coding context (which a
# confined turn no longer gets, main._coding_ctx_luot), and its allowlist holds python and node; javis_terminal and
# javis_process are a real shell; javis_code runs a script the model wrote.
COMMAND_TOOLS = frozenset({"javis_run_command", "javis_terminal", "javis_process", "javis_code"})


def connector_id(source_type, source_id) -> str:
    """The connector a hub tool comes from ("" for a built-in tool), from its route's source metadata."""
    st, sid = str(source_type or ""), str(source_id or "")
    if st == "mcp" and sid:
        return "mcp:" + sid
    if st == "plugin" and sid:
        return "plugin:" + sid.split(":", 1)[-1]     # plugins_host: "<bundled|pack|user|vault>:<slug>"
    return ""


def _connectors() -> dict:
    got = (config.read_settings().get("org") or {}).get("connectors")
    return got if isinstance(got, dict) else {}


def connector_rule(cid: str) -> dict | None:
    """The admin's entry for this connector, or None when there is none."""
    rule = _connectors().get(cid)
    return rule if isinstance(rule, dict) else None


def _may_use_connector(user: dict, rule: dict | None, allowed_by_default: bool) -> bool:
    if rule is None:
        return allowed_by_default   # no entry: only an allowlisted bundled plugin stays, the rest is the admin's
    who = rule.get("who") if rule.get("who") in _CONNECTOR_WHO else "admin"
    if who == "staff":
        return user.get("role") == "staff"
    if who == "users":
        return str(user.get("id") or "") in {str(x) for x in (rule.get("users") or [])}
    return False


def may_use_connector(user: dict | None, cid: str) -> bool:
    """Whether this user may use the connector `cid` ("mcp:<connection id>"; the rule allowed_tools applies to its
    tools). An admin and the system: always."""
    if not confined(user):
        return True
    return _may_use_connector(user, connector_rule(cid), False)


def connector_mode(user: dict | None, cid: str, mode: str) -> str:
    """The level this connector's tools run at in a turn at `mode`: a staff or viewer turn is capped at the connector's
    `max_mode` (never widened). An admin, the system and a connector with no max_mode keep `mode`."""
    if not cid or not confined(user):
        return mode
    cap = str((connector_rule(cid) or {}).get("max_mode") or "")
    m = str(mode or "").strip().lower()
    if cap in _MODE_RANK and m in _MODE_RANK and _MODE_RANK[cap] < _MODE_RANK[m]:
        return cap
    return mode


def allowed_tools(user: dict | None, tools):
    """The hub tools this user may see and call: the single place the hub filters tools by user. `tools` is a list of
    tool specs or route entries ({"fn", "source_type", "source_id", ...}) or of names; the same kind comes back, order
    kept. An admin and the system see everything. A staff or viewer account never sees the owner-only tools
    (mcp_hub.OWNER_ONLY_TOOLS), nor a tool that runs commands (COMMAND_TOOLS), nor a plugin tool that is not bundled
    (a `plugin:<slug>` grant names the bundled plugin), nor the tools of a connector it may not use
    (settings["org"]["connectors"]). A bare
    name carries no source, so only the owner-only rule applies to it."""
    items = list(tools or [])
    if not confined(user):
        return items
    import mcp_hub
    hidden = mcp_hub.OWNER_ONLY_TOOLS | COMMAND_TOOLS
    seen: dict = {}

    def _ok(t) -> bool:
        if not isinstance(t, dict):
            return t not in hidden
        if t.get("fn") in hidden:
            return False
        cid = connector_id(t.get("source_type"), t.get("source_id"))
        if not cid:
            return True
        sid = str(t.get("source_id") or "")
        if t.get("source_type") == "plugin" and not sid.startswith("bundled:"):
            return False   # a plugin grant names a bundled plugin: the same slug from a pack, user or brain is not it
        if cid not in seen:
            default_ok = (t.get("source_type") == "plugin" and sid.split(":", 1)[1] in BUNDLED_STAFF_PLUGINS)
            seen[cid] = _may_use_connector(user, connector_rule(cid), default_ok)
        return seen[cid]
    return [t for t in items if _ok(t)]


def vault_plugins_allowed(vault_root) -> bool:
    """Whether the plugin host may import the plugins/ folder of this brain. Always in personal mode. In organization
    mode never from a brain a staff or viewer account can write (its own, and kho-chung where editors write): a plugin
    is Python that runs inside the server, whoever's turn then reads that brain."""
    if not org_users.org_active():
        return True
    real = os.path.realpath(str(vault_root or ""))
    if real == kho_root():
        return False
    return not any(u.get("role") != "admin" and own_root(u) == real for u in org_users.list_users())


def hub_vault(user: dict, raw: str) -> str:
    """The brain a staff or viewer turn's hub request works in. No header: the account's own brain (never "the brain
    used last", which may be someone else's). A header: it must name the own brain or kho-chung, read as mcp_hub reads
    it (as sent, percent-decoded, or raw UTF-8 that arrived as latin-1), else BrainDenied (logged)."""
    raw = str(raw or "").strip()
    if not raw:
        return own_root(user)
    from urllib.parse import unquote
    cands = [raw, unquote(raw)]
    try:
        cands.append(raw.encode("latin-1").decode("utf-8"))
    except (UnicodeError, ValueError):
        pass
    for c in dict.fromkeys(cands):
        got = _scoped(user, c, False)
        if got is not None:
            return got
    raise _deny(user, raw, False)


def in_shared_brain(brain_root) -> bool:
    """Organization mode and `brain_root` is kho-chung (the store every editor may write)."""
    if not org_users.org_active():
        return False
    try:
        return os.path.realpath(str(brain_root or "")) == kho_root()
    except (OSError, ValueError):
        return False


def background_owner(brain_root, owner_user_id="") -> dict | None:
    """The account a background run (loop, Kanban job, reminder) runs as. None = the system, the old behaviour.

    The brain decides first: a job in a staff or viewer account's own brain is that account's, whatever its record
    says (a record in a brain is a file its owner can edit). Else `owner_user_id`, the account that created it, when
    that account is not an admin. Raises TurnRefused when the owner is locked or gone: nothing runs for them."""
    if not org_users.org_active():
        return None
    try:
        real = os.path.realpath(str(brain_root or ""))
    except (OSError, ValueError):
        real = ""
    for u in org_users.list_users():
        if u.get("role") != "admin" and real and own_root(u) == real:
            return _live_user(u.get("id"))
    if owner_user_id:
        u = org_users.get(owner_user_id)
        if u is None or u.get("role") != "admin":
            return _live_user(owner_user_id)
    return None
