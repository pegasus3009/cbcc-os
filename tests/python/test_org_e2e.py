"""Organization mode, task 9: one install end to end, from a personal install to a locked staff account.

    python tests/run.py org_e2e                         (no network)

A personal install with a live cookie and a chat switches to organization mode: the old cookie is the admin and the old
chat is still listed. The admin creates lan (staff) and huong (viewer), both activate. lan chats through a fake API
engine and writes a file; huong cannot chat. lan reaches none of the admin's files, chats, jobs, tasks or reminders
through any route open to her. Locking lan signs her out at once. users.json never holds a password, a code or a TOTP
secret in clear, and the old `auth` block still recovers the admin from the environment.
"""
from _paths import ROOT, SERVER, moi_route  # noqa: E402,F401
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

STATE = tempfile.mkdtemp(prefix="javis-orge2e-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orge2e-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)
os.environ.pop("JAVIS_FILES_ROOT", None)

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import org_policy         # noqa: E402
import org_users as ou    # noqa: E402
import totp               # noqa: E402

HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}
ADMIN_PW = "matkhau123"
LAN_PW = "lan-pass-123"
HUONG_PW = "huong-pass-123"
SECRET = "ADMIN-SECRET-5d81"
QUERY = SECRET[:-5]   # what lan searches for: a hit shows the whole SECRET, an echoed query does not
_fails = []


def check(name, cond, info=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{info}]" if (info and not cond) else ""))
    if not cond:
        _fails.append(name)


def client():
    return TestClient(main.app, headers=HEAD)


def login(cl, user, pw):
    main._LOGIN_FAILS.clear()
    r = cl.post("/auth/login", data={"username": user, "password": pw})
    assert r.status_code == 200, (user, r.status_code, r.text)
    return cl


def me(cl):
    r = cl.get("/auth/me")
    return r.json() if r.status_code == 200 else {"status": r.status_code}


def ws_refused(cl, path):
    """True when the socket is closed with 1008, at the handshake or on the first frame."""
    try:
        with cl.websocket_connect(path) as s:
            s.receive_text()
        return False
    except WebSocketDisconnect as e:
        return e.code == 1008


# ---- a fake API engine (as in test_org_hub): no network, no CLI ----
class _Skip:
    def prepare(self, *a, **k):
        return SimpleNamespace(action="skip", system_prompt="")


API_RUNS = []


async def fake_api_stream(prov, api_key, api_model, msgs, reasoning, **kw):
    API_RUNS.append(prov)

    async def _gen():
        yield {"type": "text", "content": "api answer"}
    return _gen()


async def _none(*a, **k):
    return None


def _no_cli(**kw):
    raise AssertionError("a CLI engine ran")


main._FAST_PATH = _Skip()
main._get_adaptive_context = lambda: _Skip()
main._apply_mcp = lambda *a, **k: None
main.build_system_prompt = lambda *a, **k: "PROMPT"
main.usage_store.record = lambda *a, **k: None
main.channel_context.collect_turn_files = lambda *a, **k: []
main._tg_compact_bg = lambda *a, **k: None
main._schedule_cancel_action = _none
main.learn_feature.enqueue = _none
main.claude_engine = _no_cli
main._chat_provider = lambda mcfg: ("openrouter", "api", "sk-test", "test/model")
main._api_stream_mcp = fake_api_stream

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
c.write_settings(cfg)
LEGACY = login(client(), "admin", ADMIN_PW)
ADMIN_DIR = ""
OLD = {}
LAN = None
LAN_CL = HUONG_CL = None
CODES = []


def _session_ids(cl):
    r = cl.get("/sessions")
    return r, {s.get("id") for s in (r.json().get("sessions") or [])} if r.status_code == 200 else set()


# ---- 1. a personal install with a live cookie and a chat ----
def test_personal_install():
    global ADMIN_DIR
    ADMIN_DIR = str(main._default_brain_dir())
    r = LEGACY.post("/chat", data={"message": f"ghi nho {SECRET}", "session": "old-chat"})
    check("personal: the owner chats through the API engine", r.status_code == 200 and r.json().get("ok") is True
          and API_RUNS == ["openrouter"], r.text[:200])
    sid = main._TG_SID_MAP.get("cli:old-chat", "")   # the /chat `session` value is a CLI key mapped to the stored chat
    check("personal: the chat is stored", bool(sid) and main.get_store().get_session(sid) is not None, sid)
    OLD["session"] = sid
    r = LEGACY.post("/files/write", data={"brain": "brain", "path": "admin-note.md", "content": f"note {SECRET}"})
    check("personal: the owner writes a file", r.status_code == 200 and r.json().get("ok") is True, r.text[:200])
    OLD["kanban"] = main.tasks_feature.enqueue(ADMIN_DIR, f"job {SECRET}", f"job {SECRET}")
    r = LEGACY.post("/my-tasks", json={"brain": "brain", "title": f"todo {SECRET}"})
    check("personal: the owner adds a task", r.status_code == 200 and r.json().get("ok") is True, r.text[:200])
    OLD["my_task"] = r.json()["task"]["id"]
    OLD["reminder"] = "rem-admin-1"
    main.reminders_feature._save(ADMIN_DIR, {"reminders": [{"id": "rem-admin-1", "status": "pending",
                                                           "text": f"rem {SECRET}", "due_at": time.time() + 3600,
                                                           "mode": "notify"}]})
    check("personal: /auth/me has no user", me(LEGACY) == {"mode": "personal", "user": None})


# ---- 2. the switch: the old cookie is the admin, the old chat is still there ----
def test_switch_keeps_the_owner():
    r = LEGACY.post("/org/mode", data={"mode": "organization"})
    check("the owner switches to organization mode", r.status_code == 200 and r.json().get("mode") == "organization",
          r.text)
    m = me(LEGACY)
    check("the old cookie is still signed in, as the first admin",
          m.get("mode") == "organization" and (m.get("user") or {}).get("role") == "admin"
          and m["user"]["id"] == ou.first_admin()["id"], m)
    r, ids = _session_ids(LEGACY)
    check("the old chat is listed for the admin", OLD["session"] in ids, (r.status_code, list(ids)[:5]))
    r = LEGACY.get(f"/sessions/{OLD['session']}")
    check("...and opens with its messages", r.status_code == 200 and SECRET in r.text, r.status_code)
    r = LEGACY.get("/files/read", params={"brain": "brain", "path": "admin-note.md"})
    check("the admin's 'brain' is still the old default brain", r.status_code == 200 and SECRET in r.text, r.text[:200])


# ---- 3. the admin creates lan (staff) and huong (viewer); both activate ----
def test_accounts_activate():
    global LAN, LAN_CL, HUONG_CL
    for name, role, pw in (("lan", "staff", LAN_PW), ("huong", "viewer", HUONG_PW)):
        r = LEGACY.post("/org/users", data={"username": name, "display_name": name.title(), "role": role})
        check(f"the admin creates {name} ({role})", r.status_code == 200 and r.json().get("code"), r.text[:200])
        code = r.json()["code"]
        CODES.append(code)
        main._LOGIN_FAILS.clear()
        r = client().post("/auth/activate", data={"code": code, "password": pw})
        check(f"{name} activates with the code", r.status_code == 200 and r.json() == {"ok": True}, r.text[:200])
    LAN = ou.by_username("lan")
    LAN_CL = login(client(), "lan", LAN_PW)
    HUONG_CL = login(client(), "huong", HUONG_PW)
    check("lan is signed in as staff", (me(LAN_CL).get("user") or {}).get("role") == "staff")
    check("huong is signed in as viewer", (me(HUONG_CL).get("user") or {}).get("role") == "viewer")


# ---- 4. lan chats and writes; huong cannot chat ----
def test_staff_chats_viewer_cannot():
    n = len(API_RUNS)
    r = LAN_CL.post("/chat", data={"message": "xin chao", "session": "lan-chat"})
    check("lan chats through the API engine", r.status_code == 200 and r.json().get("ok") is True
          and "api answer" in r.json().get("text", "") and API_RUNS[n:] == ["openrouter"], r.text[:200])
    r = LAN_CL.post("/files/write", data={"brain": "brain", "path": "lan-note.md", "content": "lan note"})
    check("lan writes a file in her brain", r.status_code == 200 and r.json().get("ok") is True, r.text[:200])
    lan_dir = Path(BRAINS) / "lan"
    check("...it lands in BRAINS_DIR/lan", (lan_dir / "lan-note.md").read_text(encoding="utf-8") == "lan note")
    check("...not in the admin's brain", not (Path(ADMIN_DIR) / "lan-note.md").exists())
    n = len(API_RUNS)
    r = HUONG_CL.post("/chat", data={"message": "xin chao", "session": "huong-chat"})
    check("huong: POST /chat is 403", r.status_code == 403 and len(API_RUNS) == n, r.status_code)
    r = HUONG_CL.post("/chat/stream", data={"message": "xin chao", "session": "huong-chat"})
    check("huong: POST /chat/stream is 403", r.status_code == 403 and len(API_RUNS) == n, r.status_code)
    check("huong: /ws is refused", ws_refused(HUONG_CL, "/ws"))
    r = HUONG_CL.post("/files/write", data={"brain": "brain", "path": "h.md", "content": "x"})
    check("huong: POST /files/write is 403", r.status_code == 403, r.status_code)


# ---- 4b. chats saved before the brain key was normalised carry the shorthand "brain": they are the admin's ----
LEGACY_SECRET = "LEGACY-SECRET-3c7e"


def test_legacy_shorthand_rows():
    store = main.get_store()
    sid = store.create_session(brain="brain", engine="cli", channel="web", title=f"luong {LEGACY_SECRET}")
    store.append_message(sid, "user", f"bang luong {LEGACY_SECRET}")
    OLD["legacy_session"] = sid
    q = LEGACY_SECRET[:-5]
    r = LEGACY.get("/sessions/search", params={"q": q, "brain": "brain"})
    check("control: the admin's search finds the legacy 'brain' chat", r.status_code == 200
          and LEGACY_SECRET in r.text, r.text[:200])
    r = LEGACY.get("/sessions", params={"brain": "brain"})
    check("control: the admin's list shows it", sid in r.text, r.status_code)
    for params in ({"q": q, "brain": "brain"}, {"q": q}):
        r = LAN_CL.get("/sessions/search", params=params)
        check(f"lan's search {sorted(params)} finds nothing of the legacy chat",
              r.status_code == 200 and LEGACY_SECRET not in r.text, r.text[:200])
    for params in ({"brain": "brain"}, {}):
        r = LAN_CL.get("/sessions", params=params)
        check(f"lan's list {sorted(params)} does not show the legacy chat", r.status_code == 200
              and sid not in r.text and LEGACY_SECRET not in r.text, r.text[:200])
    r = LAN_CL.get("/sessions/unread-summary", params={"brain": "brain"})
    check("lan's unread summary answers", r.status_code == 200, r.status_code)


# ---- 5. lan reaches nothing of the admin's ----
def test_staff_sees_nothing_of_admin():
    admin_name = Path(ADMIN_DIR).name
    # A second reminder of the admin's, for the admin's own /reminders/stop control: stopping rem-admin-1 itself would
    # leave nothing for lan's call to be refused on. /reminders/stop acts only on a reminder that is running now, so
    # both are marked running for these calls; otherwise its {"ok": false} answer would prove nothing.
    rems = main.reminders_feature._load(ADMIN_DIR)
    rems["reminders"].append({"id": "rem-admin-ctl", "status": "pending", "text": "control", "mode": "notify",
                              "due_at": time.time() + 3600})
    main.reminders_feature._save(ADMIN_DIR, rems)
    running = main.reminders_feature._dang_chay
    running.update({"rem-admin-ctl", OLD["reminder"]})
    # (row, method, path, request kwargs, what the admin's answer must hold, lan's exact status). The admin makes the
    # very same call first: it must answer 200 with the item, so lan's 403 or 404 cannot come from a wrong URL or
    # parameter shape. A brain named outright is 403; a row of the admin's named by id is 404, like an unknown id.
    rows = [
        ("files/read", "GET", "/files/read", {"params": {"brain": ADMIN_DIR, "path": "admin-note.md"}}, SECRET, 403),
        ("files/list", "GET", "/files/list", {"params": {"brain": ADMIN_DIR}}, "admin-note.md", 403),
        ("files/search", "GET", "/files/search", {"params": {"brain": ADMIN_DIR, "q": QUERY}}, SECRET, 403),
        ("brains/<admin>/file", "GET", f"/brains/{admin_name}/admin-note.md", {}, SECRET, 403),
        ("sessions/<id>", "GET", f"/sessions/{OLD['session']}", {}, SECRET, 404),
        ("sessions?brain", "GET", "/sessions", {"params": {"brain": ADMIN_DIR}}, OLD["session"], 403),
        ("sessions/search?brain", "GET", "/sessions/search", {"params": {"q": QUERY, "brain": ADMIN_DIR}}, SECRET,
         403),
        ("kanban?brain", "GET", "/kanban", {"params": {"brain": ADMIN_DIR}}, OLD["kanban"], 403),
        ("kanban/task/show", "GET", "/kanban/task/show", {"params": {"id": OLD["kanban"], "brain": "brain"}}, SECRET,
         404),
        ("my-tasks?brain", "GET", "/my-tasks", {"params": {"brain": ADMIN_DIR}}, SECRET, 403),
        # The admin's control rewrites the title it already has: the row stays as it was.
        ("my-tasks/update", "POST", "/my-tasks/update",
         {"json": {"brain": "brain", "id": OLD["my_task"], "title": f"todo {SECRET}"}}, ('"ok":true', SECRET), 404),
        ("reminders?brain", "GET", "/reminders", {"params": {"brain": ADMIN_DIR}}, SECRET, 403),
        ("reminders/stop", "POST", "/reminders/stop", {"data": {"id": "rem-admin-ctl"}}, ('"ok":true',), 404),
    ]
    try:
        for name, method, path, kw, marker, want in rows:
            markers = marker if isinstance(marker, tuple) else (marker,)
            ctl = LEGACY.request(method, path, **kw)
            shown = ctl.status_code == 200 and all(m in ctl.text for m in markers)
            check(f"control {name}: the admin's same call answers 200 with the item", shown,
                  (ctl.status_code, ctl.text[:160]))
            if name == "reminders/stop":   # lan names the admin's other running reminder, with the same shape
                kw = {"data": {"id": OLD["reminder"]}}
            r = LAN_CL.request(method, path, **kw)
            check(f"{name}: lan gets {want} and nothing of the admin's", shown and r.status_code == want
                  and SECRET not in r.text, (r.status_code, r.text[:160]))
        stopped = main.reminders_feature._stopped
        check("reminders/stop: the admin's control stopped its run, lan's call stopped nothing",
              "rem-admin-ctl" in stopped and OLD["reminder"] not in stopped, sorted(stopped))
    finally:
        running.difference_update({"rem-admin-ctl", OLD["reminder"]})
        main.reminders_feature._stopped.difference_update({"rem-admin-ctl", OLD["reminder"]})
    # A `..` path out of lan's own brain: refused as a bad path before any brain is read (the files/read control above
    # shows the file is there for the admin).
    r = LAN_CL.get("/files/read", params={"brain": "brain", "path": f"../{admin_name}/admin-note.md"})
    check("files/read ../: lan's path out of her brain is refused", r.status_code in (400, 403, 404)
          and SECRET not in r.text, r.status_code)

    for path in ("/files/search", "/sessions/search"):
        r = LEGACY.get(path, params={"q": QUERY})
        check(f"control: the admin's own {path} finds the secret, so the sweep below can see a leak",
              r.status_code == 200 and SECRET in r.text, r.status_code)
    # Every GET route open to staff with no path parameter, called as lan searching for the secret's prefix and with no
    # brain (her own scope): none returns the admin's secret.
    leaks, n = [], 0
    for r in moi_route(main.app):
        path = getattr(r, "path", "") or ""
        if "GET" not in (getattr(r, "methods", None) or ()) or "{" in path or not path:
            continue
        if not org_policy.allowed("staff", org_policy.level_for("GET", path)):
            continue
        dep = getattr(r, "dependant", None)
        qp = {p.name for p in (getattr(dep, "query_params", None) or [])}
        params = {k: QUERY for k in ("q", "query", "search", "text") if k in qp}
        n += 1
        try:
            resp = LAN_CL.get(path, params=params)
        except Exception as e:  # noqa: BLE001 - a crash is a finding, not a pass
            leaks.append((path, f"{type(e).__name__}: {e}"))
            continue
        if SECRET in resp.text:
            leaks.append((path, resp.status_code))
    check(f"no GET route open to staff shows lan the admin's secret ({n} routes)", n > 20 and not leaks, leaks[:20])
    t = main.tasks_feature.store.get_task(OLD["kanban"])
    check("the admin's job, task and reminder are untouched", t is not None
          and any(x["id"] == OLD["my_task"] and SECRET in x.get("title", "")
                  for x in main.my_tasks_feature.load(ADMIN_DIR)["tasks"])
          and any(x["id"] == OLD["reminder"] and x["status"] == "pending"
                  for x in main.reminders_feature._load(ADMIN_DIR)["reminders"]))


# ---- 6. users.json holds nothing in clear ----
def test_users_json_clean():
    s = HUONG_CL.post("/auth/2fa/start").json()
    r = HUONG_CL.post("/auth/2fa/enable", data={"code": totp.ma_cua_buoc(s["secret"], totp.buoc_hien_tai())})
    check("huong turns on 2FA", r.status_code == 200, r.text[:200])
    raw = (Path(STATE) / "users.json").read_text(encoding="utf-8")
    recovery = r.json().get("recovery") or []
    found = [x for x in (ADMIN_PW, LAN_PW, HUONG_PW, s["secret"], *CODES, *recovery) if x and x in raw]
    check("users.json has no plaintext password, activation code, TOTP secret or recovery code",
          not found and len(CODES) == 2 and recovery, len(found))


# ---- 7. locking lan signs her out at once ----
def test_lock_signs_out():
    check("lan is signed in before the lock", (me(LAN_CL).get("user") or {}).get("username") == "lan")
    r = LEGACY.post(f"/org/users/{LAN['id']}/lock")
    check("the admin locks lan", r.status_code == 200, r.text[:200])
    check("lan's next request is 401", LAN_CL.get("/files/list").status_code == 401)
    check("...and /auth/me too", me(LAN_CL) == {"status": 401})
    main._LOGIN_FAILS.clear()
    r = client().post("/auth/login", data={"username": "lan", "password": LAN_PW})
    check("a locked lan cannot sign in again", r.status_code == 401)
    main._LOGIN_FAILS.clear()
    check("huong is not affected", (me(HUONG_CL).get("user") or {}).get("username") == "huong")


# ---- 8. the old auth block still recovers the admin from the environment ----
def test_env_recovery():
    os.environ["JAVIS_ADMIN_PASSWORD"] = "env-pass-999"
    try:
        check("the env password resets the first admin", c.provision_admin_from_env() == "reset")
        cl = client()
        main._LOGIN_FAILS.clear()
        r = cl.post("/auth/login", data={"username": "admin", "password": "env-pass-999"})
        check("the admin signs in with it", r.status_code == 200 and (me(cl).get("user") or {}).get("role") == "admin")
        check("settings auth carries it too", c.verify_password("env-pass-999", c.read_settings()))
    finally:
        os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
        main._LOGIN_FAILS.clear()


for fn in (test_personal_install, test_switch_keeps_the_owner, test_accounts_activate, test_staff_chats_viewer_cannot,
           test_legacy_shorthand_rows, test_staff_sees_nothing_of_admin, test_users_json_clean, test_lock_signs_out, test_env_recovery):
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - report and go on: one crash must not hide the other checks
        import traceback
        traceback.print_exc()
        check(f"{fn.__name__} ran without raising ({type(e).__name__}: {e})", False)

if _fails:
    print(f"\n{len(_fails)} FAIL")
    raise SystemExit(1)
print("\nALL OK")
