"""Organization mode, task 3: the default-deny route policy (server/org_policy.py) and the auth gate.

    python tests/run.py org_policy                      (no network)
    python tests/python/test_org_policy.py --update     re-record org_open_routes.json after a reviewed policy change

Every route is admin-only unless org_policy.POLICY opens it. Staff reach their own work (chat, files, tasks), a viewer
only reads files and manages their own account. Personal mode has no policy at all. Also pins the task 2 review fixes:
the gate stays on in organization mode, the owner is pinned at the switch, and only a switch FROM personal binds
the existing sessions.
"""
from _paths import ROOT, SERVER, moi_route  # noqa: E402,F401
import json
import os
import sys
import tempfile
import time
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-orgpol-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orgpol-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)

from fastapi.testclient import TestClient            # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import org_policy         # noqa: E402
import org_scope          # noqa: E402
import org_users as ou    # noqa: E402
import security_log       # noqa: E402

SNAPSHOT = Path(__file__).with_name("org_open_routes.json")
HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}
ADMIN_PW = "matkhau123"
_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def client():
    return TestClient(main.app, headers=HEAD)


def login(cl, user, pw):
    main._LOGIN_FAILS.clear()
    r = cl.post("/auth/login", data={"username": user, "password": pw})
    assert r.status_code == 200, (user, r.status_code, r.text)
    return cl


def new_user(name, role):
    u, code = ou.create(name, name.title(), role)
    ou.activate(code, f"{name}-pass-123")
    return u


def open_routes():
    """Sorted [method, path] of every route the policy opens to someone other than an admin."""
    out = set()
    for r in moi_route(main.app):
        path = getattr(r, "path", None)
        if not path:
            continue
        methods = sorted(getattr(r, "methods", None) or []) or (["WS"] if "WebSocket" in type(r).__name__ else [])
        for m in methods:
            if m != "HEAD" and org_policy.level_for(m, path) != "admin":
                out.add((m, path))
    return [list(x) for x in sorted(out)]


def ws_refused(cl, path):
    """True when the socket is closed with 1008, at the handshake or on the first frame."""
    try:
        with cl.websocket_connect(path) as s:
            s.receive_text()
        return False
    except WebSocketDisconnect as e:
        return e.code == 1008


# ---- personal mode ----
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
c.write_settings(cfg)
ADMIN = login(client(), "admin", ADMIN_PW)


def test_personal_mode_no_policy():
    check("personal: the owner reaches /settings", ADMIN.get("/settings").status_code == 200)
    check("personal: check() is a no-op", org_policy.check(type("R", (), {})()) is None)


def test_level_table():
    check("level_for: unlisted route is admin", org_policy.level_for("GET", "/settings") == "admin")
    check("level_for: /chatbots is not /chat", org_policy.level_for("GET", "/chatbots") == "admin")
    check("level_for: POST /chat is self", org_policy.level_for("POST", "/chat") == "self")
    check("level_for: GET /files/read is viewer", org_policy.level_for("GET", "/files/read") == "viewer")
    check("level_for: POST /files/write is self", org_policy.level_for("POST", "/files/write") == "self")
    check("level_for: GET /packs is self, POST /packs/install admin",
          org_policy.level_for("GET", "/packs") == "self" and org_policy.level_for("POST", "/packs/install") == "admin")
    check("level_for: HEAD follows GET", org_policy.level_for("HEAD", "/files/read") == "viewer")
    check("level_for: /brains/new admin", org_policy.level_for("POST", "/brains/new") == "admin")
    check("level_for: GET /brains/<brain>/<file> is viewer (the brain is scoped in org_scope)",
          org_policy.level_for("GET", "/brains/lan/notes/a.md") == "viewer"
          and org_policy.level_for("GET", "/brains/{brain_name}/{path:path}") == "viewer")
    check("level_for: the install-wide GET /brains/* routes stay admin",
          all(org_policy.level_for("GET", p) == "admin" for p in
              ("/brains/ties", "/brains/export/status", "/brains/export/file", "/brains/import/status", "/brains/lan",
               "/brains/lan/")))
    check("C5: POST /projects/{id}/repos (clones with the install's GitHub token) is admin-only",
          org_policy.level_for("POST", "/projects/p1/repos") == "admin"
          and org_policy.level_for("POST", "/projects/{project_id}/repos") == "admin")
    check("C5: the other project routes stay open to staff",
          all(org_policy.level_for(m, p) == "self" for m, p in (
              ("GET", "/projects"), ("POST", "/projects"), ("GET", "/projects/p1"), ("POST", "/projects/p1/update"),
              ("POST", "/projects/p1/links/l1/pin"), ("POST", "/projects/order"), ("GET", "/sessions/s1/messages"),
              ("POST", "/sessions/s1/assets/files/f1/pin"), ("GET", "/my-tasks/calendar"),
              ("POST", "/kanban/task/grant"))))
    new_siblings = [(m, p) for m, p in (
        ("POST", "/projects/p1/new-thing"), ("GET", "/projects/p1/x/y"), ("POST", "/projectsx"),
        ("POST", "/sessions/s1/new-thing"), ("GET", "/sessions/s1/new-list"), ("POST", "/sessionsx"),
        ("POST", "/my-tasks/new-thing"), ("GET", "/my-tasksx"), ("POST", "/kanban/task/new-thing"),
        ("POST", "/kanban/taskx")) if org_policy.level_for(m, p) != "admin"]
    check(f"C5: a route added later next to them is admin-only by default deny {new_siblings}", not new_siblings)
    check("allowed: admin anything, staff self, viewer viewer",
          org_policy.allowed("admin", "admin") and org_policy.allowed("staff", "self")
          and not org_policy.allowed("staff", "admin") and org_policy.allowed("viewer", "viewer")
          and not org_policy.allowed("viewer", "self") and not org_policy.allowed("nobody", "viewer"))


# ---- organization mode ----
LAN = VY = STAFF = VIEWER = None


def setup_org():
    global LAN, VY, STAFF, VIEWER
    ou.enable("organization")
    LAN = new_user("lan", "staff")
    VY = new_user("vy", "viewer")
    STAFF = login(client(), "lan", "lan-pass-123")
    VIEWER = login(client(), "vy", "vy-pass-123")


def _public(path):
    return (path in main._AUTH_PUBLIC_EXACT or any(path.startswith(p) for p in main._AUTH_PUBLIC_PREFIX)
            or path in main._AUTH_LOCAL_EXACT or path.startswith("/ext/") or path.startswith("/.well-known/")
            or path.startswith("/zalo_verifier"))


def test_default_deny():
    bad, n = [], 0
    for r in moi_route(main.app):
        path = getattr(r, "path", "") or ""
        if "GET" not in (getattr(r, "methods", None) or ()) or "{" in path or not path or _public(path):
            continue
        if org_policy.level_for("GET", path) != "admin":
            continue
        n += 1
        st = STAFF.get(path).status_code
        if st != 403:
            bad.append((path, st))
    check(f"staff gets 403 on every admin-only GET route ({n} routes)", n > 50 and not bad)
    if bad:
        print("   ", bad[:20])
    check("the admin still reaches /settings", ADMIN.get("/settings").status_code == 200)


def test_viewer_no_chat_no_write():
    check("viewer: POST /chat 403", VIEWER.post("/chat", json={"message": "x"}).status_code == 403)
    check("viewer: POST /files/write 403",
          VIEWER.post("/files/write", json={"path": "a.md", "content": "x"}).status_code == 403)
    check("viewer: /ws refused", ws_refused(VIEWER, "/ws"))
    check("viewer: /auth/me allowed", VIEWER.get("/auth/me").json()["user"]["role"] == "viewer")
    check("viewer: GET /files/list passes the gate", VIEWER.get("/files/list").status_code != 403)


def test_staff_no_admin_pages():
    check("staff: /settings 403", STAFF.get("/settings").status_code == 403)
    check("staff: /plugins 403", STAFF.get("/plugins").status_code == 403)
    check("staff: POST /packs/install 403", STAFF.post("/packs/install", json={}).status_code == 403)
    check("staff: /ws/terminal refused", ws_refused(STAFF, "/ws/terminal"))
    check("staff: /ws/voice-live refused", ws_refused(STAFF, "/ws/voice-live"))
    check("staff: /ws/browser refused", ws_refused(STAFF, "/ws/browser"))
    check("staff: /ws/graph refused", ws_refused(STAFF, "/ws/graph"))
    check("staff: /auth/me allowed", STAFF.get("/auth/me").json()["user"]["username"] == "lan")
    check("staff: /auth/security 403 (whole install)", STAFF.get("/auth/security").status_code == 403)
    check("staff: /auth/disable 403", STAFF.post("/auth/disable", data={"password": "x"}).status_code == 403)
    check("staff: /auth/tokens 403", STAFF.get("/auth/tokens").status_code == 403)
    check("admin: /auth/security 200", ADMIN.get("/auth/security").status_code == 200)
    for m, path in (("GET", "/files/open-local"), ("POST", "/files/open-local"),
                    ("POST", "/kanban/orchestration"), ("POST", "/kanban/purge"), ("POST", "/kanban/clear"),
                    ("POST", "/kanban/run"), ("POST", "/kanban/stop"), ("POST", "/reminders/run-now"),
                    ("GET", "/reminders/scripts"), ("POST", "/chat/external"), ("POST", "/chat/jobs"),
                    ("GET", "/chat/jobs/x1"), ("GET", "/brains/brain/a.png")):
        check(f"staff: {m} {path} 403", STAFF.request(m, path).status_code == 403)
    check("staff: open routes next to them still pass the gate",
          STAFF.get("/kanban/health").status_code != 403 and STAFF.get("/reminders").status_code != 403)


def test_revoke_scoped():
    lan2 = login(client(), "lan", "lan-pass-123")
    vy_tok = VIEWER.cookies.get("javis_session")
    adm_tok = ADMIN.cookies.get("javis_session")
    # A staff user may not end someone else's device by id.
    r = STAFF.post("/auth/sessions/revoke", data={"id": c.session_id(adm_tok)})
    check("staff cannot revoke the admin's session by id", r.json().get("ok") is False and adm_tok in c.SESSIONS)
    r = STAFF.post("/auth/sessions/revoke", data={"others": "1"})
    check("staff 'sign out others' ends only lan's other session",
          r.status_code == 200 and r.json().get("ended") == 1
          and lan2.cookies.get("javis_session") not in c.SESSIONS
          and STAFF.cookies.get("javis_session") in c.SESSIONS
          and vy_tok in c.SESSIONS and adm_tok in c.SESSIONS)
    lan3 = login(client(), "lan", "lan-pass-123")
    r = STAFF.post("/auth/sessions/revoke", data={"id": c.session_id(lan3.cookies.get("javis_session"))})
    check("staff can revoke their own other device by id",
          r.json().get("ok") is True and lan3.cookies.get("javis_session") not in c.SESSIONS)
    adm2 = login(client(), "admin", ADMIN_PW)
    r = ADMIN.post("/auth/sessions/revoke", data={"id": c.session_id(adm2.cookies.get("javis_session"))})
    check("admin revokes by id as before", r.json().get("ok") is True)


def test_denied_is_logged():
    before = time.time()
    STAFF.get("/settings")
    ev = [e for e in security_log.recent(50, {"org_denied"}) if float(e.get("ts") or 0) >= before - 1]
    check("a 403 logs org_denied with the user", bool(ev) and ev[0].get("user") == "lan"
          and "/settings" in ev[0].get("detail", ""))


def test_current_user_set():
    seen = {}

    @main.app.get("/__org_probe_current")
    async def _probe():   # registered only in this test process
        u = org_scope.CURRENT.get()
        seen["u"] = (u or {}).get("username")
        return {"ok": True}

    org_policy.POLICY.append(("GET", "/__org_probe_current", "self"))
    try:
        STAFF.get("/__org_probe_current")
    finally:
        org_policy.POLICY.pop()
    check("check() sets org_scope.CURRENT for the endpoint", seen.get("u") == "lan")


def test_api_token_is_first_admin():
    raw = c.create_api_token("ci", "full")["token"]
    r = TestClient(main.app, headers={**HEAD, "authorization": f"Bearer {raw}"}).get("/settings")
    check("an API token acts as the first admin", r.status_code == 200)


def test_lock_closes_ws():
    sess = login(client(), "lan", "lan-pass-123")
    with sess.websocket_connect("/ws") as s:
        hello = json.loads(s.receive_text())
        check("staff /ws connects", hello.get("type") == "hello")
        s.send_text(json.dumps({"action": "ping"}))
        got = None
        for _ in range(20):
            m = json.loads(s.receive_text())
            if m.get("type") == "pong":
                got = m
                break
        check("ping answered while active", got is not None)
        ou.lock(LAN["id"])
        s.send_text(json.dumps({"action": "ping"}))
        code = None
        try:
            for _ in range(20):
                m = json.loads(s.receive_text())
                if m.get("type") == "pong":
                    break
        except WebSocketDisconnect as e:
            code = e.code
        check("after the lock the next message closes the socket with 1008", code == 1008)
    ou.unlock(LAN["id"])


def test_gate_on_in_org_mode():
    """Review fix (a): with the owner's password cleared and a localhost bind, org mode still needs a sign-in."""
    os.environ["JAVIS_REQUIRE_LOGIN"] = "0"
    saved = c.read_settings()
    try:
        cfg = c.read_settings()
        a = dict(cfg.get("auth") or {})
        a.update(username="", password_hash="", salt="")
        cfg["auth"] = a
        c.write_settings(cfg, clear_account=True)
        check("gate_active stays on in organization mode", c.gate_active() is True)
        check("no cookie: 401", client().get("/auth/me").status_code == 401)
        main._LOGIN_FAILS.clear()
        r = client().post("/auth/login", data={"username": "vy", "password": "vy-pass-123"})
        check("org login reached before 'auth not enabled'", r.status_code == 200 and "javis_session" in r.cookies)
    finally:
        os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
        c.write_settings(saved)


def test_owner_pinned():
    """Review fix (b): mirroring and env recovery target the owner pinned at enable(), never another admin."""
    owner_id = ou.first_admin()["id"]
    raw = json.loads((Path(STATE) / "users.json").read_text(encoding="utf-8"))
    check("users.json pins owner_id", raw.get("owner_id") == owner_id)
    boss, code = ou.create("boss", "Boss", "admin")
    ou.lock(owner_id)            # the owner locked: another admin is now the earliest ACTIVE admin
    before = dict(c.read_settings().get("auth") or {})
    ou.activate(code, "boss-pass-123")
    after = dict(c.read_settings().get("auth") or {})
    check("another admin's password never lands in settings auth", after.get("password_hash") == before.get("password_hash"))
    h, s = c.hash_password("env-owner-777")
    ou.set_first_admin_hash(h, s)
    check("env recovery resets the owner", ou.password_ok(owner_id, "env-owner-777") is False   # locked: no login
          and json.loads((Path(STATE) / "users.json").read_text(encoding="utf-8"))["users"][0]["password_hash"] == h)
    check("...and not the other admin", ou.password_ok(boss["id"], "boss-pass-123"))
    ou.unlock(owner_id)
    check("owner logs in with the env password", ou.password_ok(owner_id, "env-owner-777"))


def test_switch_binds_only_from_personal():
    """Review fix (c): organization <-> community does not bind stray sessions to the owner."""
    stray = c.new_session("1.2.3.4", "ua")
    ou.enable("community")
    check("org -> community leaves an unbound session unbound", c.session_user_id(stray) == "")
    ou.enable("organization")
    check("community -> organization too", c.session_user_id(stray) == "")
    c.drop_session(stray)


def test_users_json_cached():
    """Review fix (d): users.json is read from disk only when it changed."""
    ou.get(ou.first_admin()["id"])
    n = [0]
    p = str(Path(STATE) / "users.json")
    orig = Path.read_text

    def counting(self, *a, **k):
        if str(self) == p:
            n[0] += 1
        return orig(self, *a, **k)

    Path.read_text = counting
    try:
        for _ in range(20):
            ou.get(ou.first_admin()["id"])
        check("20 reads, no disk read", n[0] == 0)
        ou.set_editor(VY["id"], True)
        check("a write is seen by the next read", ou.get(VY["id"])["is_editor"] is True)
    finally:
        Path.read_text = orig


def test_open_routes_snapshot():
    cur = open_routes()
    if "--update" in sys.argv:
        SNAPSHOT.write_text(json.dumps(cur, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"recorded {len(cur)} open routes into {SNAPSHOT.name}")
        return
    old = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else None
    check("open routes match org_open_routes.json (re-record with --update after review)", old == cur)
    if old is not None and old != cur:
        o, n = {tuple(x) for x in old}, {tuple(x) for x in cur}
        print("    newly open:", sorted(n - o))
        print("    no longer open:", sorted(o - n))


for fn in (test_personal_mode_no_policy, test_level_table):
    fn()
setup_org()
for fn in (test_default_deny, test_viewer_no_chat_no_write, test_staff_no_admin_pages, test_revoke_scoped,
           test_denied_is_logged, test_current_user_set, test_api_token_is_first_admin, test_lock_closes_ws,
           test_gate_on_in_org_mode, test_owner_pinned, test_switch_binds_only_from_personal,
           test_users_json_cached, test_open_routes_snapshot):
    fn()

if _fails:
    print(f"\n{len(_fails)} FAILED: {_fails}")
    sys.exit(1)
print("\nall ok")
