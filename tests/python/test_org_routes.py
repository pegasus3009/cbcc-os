"""Organization mode, task 7: the admin API (server/routes/org.py) and the quota fixes carried from task 6.

    python tests/run.py org_routes                      (no network)

Every route is admin-only by default deny; each mutation writes a security_log event org_<action> with user = the
admin. No route returns a password hash, salt, TOTP secret or code hash; the raw activation code appears only in the
create and reset responses; /org/usage holds no conversation content.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
import time
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-orgroutes-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orgroutes-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)
os.environ.pop("JAVIS_FILES_ROOT", None)

from fastapi.testclient import TestClient  # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import mcp_hub            # noqa: E402
import org_policy         # noqa: E402
import org_quota          # noqa: E402
import org_users as ou    # noqa: E402
import security_log       # noqa: E402

HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}
ADMIN_PW = "matkhau123"
_fails = []
SECRET_KEYS = ("password_hash", "salt", "secret", "recovery")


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


def has_secret_key(obj) -> bool:
    if isinstance(obj, dict):
        return any(k in SECRET_KEYS or (k == "hash") or has_secret_key(v) for k, v in obj.items())
    if isinstance(obj, list):
        return any(has_secret_key(v) for v in obj)
    return False


def events(name):
    return [e for e in security_log.recent(500) if e.get("event") == name]


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
c.write_settings(cfg)
ADMIN_CL = login(client(), "admin", ADMIN_PW)


def _javis_ui_plugin():
    """The javis_ui plugin module, loaded from its file, and the description it registers."""
    import importlib.util
    path = Path(ROOT) / "system" / "plugins" / "javis-ui" / "plugin.py"
    spec = importlib.util.spec_from_file_location("javis_ui_plugin_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    got = {}

    class _Ctx:
        def register_tool(self, name, description, *a, **k):
            got[name] = description

        def __getattr__(self, _n):
            return lambda *a, **k: None
    mod.register(_Ctx())
    return mod, got.get("javis_ui", "")


def test_personal_mode_untouched():
    """I3: in personal mode javis_ui knows no `org` page and GET /memory/stats answers 0 facts when the brain's memory
    folder cannot be read, as before organization mode existed."""
    import ui_targets
    check("I3 personal: javis_ui does not resolve 'org'", ui_targets.resolve_page("org") == ""
          and ui_targets.resolve_page("to chuc") == "", ui_targets.resolve_page("org"))
    mod, desc = _javis_ui_plugin()
    check("I3 personal: the javis_ui description lists no org page", desc and ", org" not in desc
          and "share" in desc, desc[:300])
    err = mod.check_target("open_page", "org")
    check("I3 personal: javis_ui refuses open_page org and its page list has no org", err and ", org" not in err, err)
    saved = main._brain_memory_dir

    def broken(_brain):
        raise RuntimeError("disk")
    main._brain_memory_dir = broken
    cl = TestClient(main.app, headers=HEAD, raise_server_exceptions=False)
    cl.cookies.update(ADMIN_CL.cookies)
    try:
        r = cl.get("/memory/stats")
    finally:
        main._brain_memory_dir = saved
    check("I3 personal: /memory/stats answers 0 facts when the memory folder fails (not 500)",
          r.status_code == 200 and r.json() == {"facts": 0}, (r.status_code, r.text[:200]))


def test_org_mode_page_known():
    import ui_targets
    check("I3 org: javis_ui resolves 'org' once organization mode is on", ui_targets.resolve_page("org") == "org"
          and ui_targets.resolve_page("to chuc") == "org")
    _, desc = _javis_ui_plugin()
    check("I3 org: the javis_ui description lists the org page", ", org" in desc, desc[:300])


def test_mode_and_state():
    global ADMIN_CL
    r = ADMIN_CL.get("/org/state")
    check("personal mode: /org/state answers the owner", r.status_code == 200 and r.json()["mode"] == "personal", r.text)
    r = ADMIN_CL.post("/org/mode", data={"mode": "bogus"})
    check("a bad mode is 400 bad_mode", r.status_code == 400 and r.json() == {"error": "bad_mode"}, r.text)
    r = ADMIN_CL.post("/org/mode", data={"mode": "organization"})
    check("switching to organization works", r.status_code == 200 and r.json()["mode"] == "organization", r.text)
    ev = events("org_mode")
    check("...and is logged with the admin as user", ev and ev[0].get("user") == "admin", ev)
    st = ADMIN_CL.get("/org/state").json()
    check("state: mode, users_count, quota_default", st == {"mode": "organization", "users_count": 1,
                                                            "quota_default": 100}, st)
    ou.create("tam", "Tam", "staff")
    r = ADMIN_CL.post("/org/mode", data={"mode": "personal"})
    check("back to personal with more than one user: 400 multiple_users",
          r.status_code == 400 and r.json() == {"error": "multiple_users"}, r.text)
    check("...refused and logged", events("org_mode_refused") and ou.mode() == "organization")
    tam = ou.by_username("tam")
    ADMIN_CL.post(f"/org/users/{tam['id']}/delete")
    r = ADMIN_CL.post("/org/mode", data={"mode": "personal"})
    check("with one user the switch back works", r.status_code == 200 and r.json()["mode"] == "personal", r.text)
    ADMIN_CL.post("/org/mode", data={"mode": "organization"})
    # the earlier switch cleared sessions; sign in again as the owner account
    ADMIN_CL = login(client(), "admin", ADMIN_PW)


def test_users_lifecycle():
    r = ADMIN_CL.post("/org/users", data={"username": "lan", "display_name": "Lan", "role": "staff"})
    j = r.json()
    check("create returns {user, code}", r.status_code == 200 and j["user"]["username"] == "lan" and j["code"], r.text)
    check("...the user view has no secrets and the code is not in the user",
          not has_secret_key(j["user"]) and j["code"] not in json.dumps(j["user"]), j)
    check("...logged org_user_create", events("org_user_create") and events("org_user_create")[0]["user"] == "admin")
    check("...the log never holds the code", all(j["code"] not in json.dumps(e) for e in security_log.recent(500)))
    uid = j["user"]["id"]
    r = ADMIN_CL.post("/org/users", data={"username": "lan", "display_name": "x", "role": "staff"})
    check("a duplicate username is 400 username_taken", r.status_code == 400 and r.json() == {"error": "username_taken"})
    r = ADMIN_CL.post("/org/users", data={"username": "ok1", "display_name": "x", "role": "boss"})
    check("a bad role is 400 role_invalid", r.status_code == 400 and r.json() == {"error": "role_invalid"})
    lst = ADMIN_CL.get("/org/users")
    check("GET /org/users lists accounts without secrets", lst.status_code == 200 and len(lst.json()["users"]) == 2
          and not has_secret_key(lst.json()), lst.text)
    check("...and no code hash", "codes" not in lst.text and j["code"] not in lst.text)

    r = ADMIN_CL.post(f"/org/users/{uid}/reset")
    check("reset returns a new code", r.status_code == 200 and r.json()["code"] and r.json()["code"] != j["code"], r.text)
    check("...logged org_user_reset", bool(events("org_user_reset")))
    ou.activate(r.json()["code"], "lan-pass-123")

    r = ADMIN_CL.post(f"/org/users/{uid}/role", data={"role": "viewer"})
    check("role change", r.status_code == 200 and r.json()["user"]["role"] == "viewer", r.text)
    r = ADMIN_CL.post(f"/org/users/{uid}/role", data={"role": "nope"})
    check("...a bad role is 400", r.status_code == 400 and r.json() == {"error": "role_invalid"})
    ADMIN_CL.post(f"/org/users/{uid}/role", data={"role": "staff"})
    r = ADMIN_CL.post(f"/org/users/{uid}/editor", data={"on": "1"})
    check("editor on", r.json()["user"]["is_editor"] is True, r.text)
    r = ADMIN_CL.post(f"/org/users/{uid}/editor", data={"on": "0"})
    check("editor off", r.json()["user"]["is_editor"] is False, r.text)
    r = ADMIN_CL.post(f"/org/users/{uid}/lock")
    check("lock", r.status_code == 200 and r.json()["user"]["status"] == "locked", r.text)
    r = ADMIN_CL.post(f"/org/users/{uid}/unlock")
    check("unlock", r.status_code == 200 and r.json()["user"]["status"] == "active", r.text)
    admin_id = ou.first_admin()["id"]
    r = ADMIN_CL.post(f"/org/users/{admin_id}/lock")
    check("the last admin cannot be locked: 400 last_admin", r.status_code == 400 and r.json() == {"error": "last_admin"})
    r = ADMIN_CL.post("/org/users/u_missing/lock")
    check("an unknown id is 400 not_found", r.status_code == 400 and r.json() == {"error": "not_found"})
    for ev in ("org_user_role", "org_user_editor", "org_user_lock", "org_user_unlock"):
        e = events(ev)
        check(f"logged {ev} with the admin as user", e and e[0].get("user") == "admin", e)

    # quota
    r = ADMIN_CL.post(f"/org/users/{uid}/quota", data={"turns": "7"})
    check("user quota set", r.status_code == 200 and r.json()["user"]["quota_turns_per_day"] == 7, r.text)
    check("...limit() reads it", org_quota.limit(ou.get(uid)) == 7)
    for bad in ("-1", "abc", "1.5"):
        r = ADMIN_CL.post(f"/org/users/{uid}/quota", data={"turns": bad})
        check(f"user quota {bad!r} is 400", r.status_code == 400 and r.json() == {"error": "quota_invalid"}, r.text)
    check("...and nothing changed", ou.get(uid)["quota_turns_per_day"] == 7)
    r = ADMIN_CL.post(f"/org/users/{uid}/quota", data={"turns": ""})
    check("an empty value clears the own limit", "quota_turns_per_day" not in r.json()["user"], r.text)
    check("the default setter rejects turns < 0", ADMIN_CL.post("/org/quota", data={"turns": "-3"}).status_code == 400)
    check("...and text", ADMIN_CL.post("/org/quota", data={"turns": "x"}).status_code == 400)
    r = ADMIN_CL.post("/org/quota", data={"turns": "40"})
    check("the default setter works", r.status_code == 200 and ADMIN_CL.get("/org/state").json()["quota_default"] == 40)
    ADMIN_CL.post("/org/quota", data={"turns": "100"})
    check("quota events logged", events("org_user_quota") and events("org_quota_default"))

    r = ADMIN_CL.post(f"/org/users/{uid}/delete")
    check("delete", r.status_code == 200 and ou.get(uid) is None, r.text)
    check("...logged org_user_delete", bool(events("org_user_delete")))
    r = ADMIN_CL.post(f"/org/users/{admin_id}/delete")
    check("the last admin cannot be deleted", r.status_code == 400 and r.json() == {"error": "last_admin"})


def new_user(name, role="staff"):
    u, code = ou.create(name, name.title(), role)
    ou.activate(code, f"{name}-pass-123")
    return ou.get(u["id"])


LAN = None


def LAN_BRAIN():
    """The staff account's brain folder as an admin names it (an admin's plain name "lan" would pick another brain)."""
    import org_scope
    return org_scope.own_root(LAN)


def test_staff_403_and_usage():
    global LAN
    LAN = new_user("lan")
    lan_cl = login(client(), "lan", "lan-pass-123")
    probes = [("GET", "/org/state"), ("POST", "/org/mode"), ("POST", "/org/quota"), ("GET", "/org/users"),
              ("POST", "/org/users"), ("POST", f"/org/users/{LAN['id']}/reset"),
              ("POST", f"/org/users/{LAN['id']}/lock"), ("POST", f"/org/users/{LAN['id']}/unlock"),
              ("POST", f"/org/users/{LAN['id']}/role"), ("POST", f"/org/users/{LAN['id']}/editor"),
              ("POST", f"/org/users/{LAN['id']}/quota"), ("POST", f"/org/users/{LAN['id']}/delete"),
              ("GET", "/org/connectors"), ("POST", "/org/connectors/mcp:x"), ("GET", "/org/usage"),
              ("GET", "/auth/security")]
    codes = {f"{m} {p}": lan_cl.request(m, p, data={"mode": "personal", "role": "admin", "on": "1", "turns": "1",
                                                    "who": "staff"}).status_code for m, p in probes}
    check("staff gets 403 on every admin route", all(v == 403 for v in codes.values()), codes)
    check("...and nothing changed", ou.get(LAN["id"])["role"] == "staff" and ou.mode() == "organization")

    # usage: metadata only
    store = main.get_store()
    sid = store.create_session(brain="lan")
    store.append_message(sid, "user", "BI-MAT-NOI-DUNG-CHAT")
    seeded = [m for m in store.get_messages(sid) if "BI-MAT-NOI-DUNG-CHAT" in str(m.get("content"))]
    check("a real message is stored for the usage check", len(seeded) == 1, seeded)
    r = ADMIN_CL.get("/org/usage")
    j = r.json()
    row = next(u for u in j["users"] if u["id"] == LAN["id"])
    check("usage rows: last login, sessions, turns today", set(("last_login", "sessions", "turns_today")) <= set(row), row)
    check("...lan has a live session", row["sessions"] >= 1, row)
    check("...no secrets and no message text", not has_secret_key(j) and "BI-MAT" not in r.text)
    check("...no conversation fields", not any(k in json.dumps(j) for k in ("content", "messages", "text", "message")))


def test_archive_days_invalid():
    import glob
    for bad in ("abc", None, -4, True, 2.5, [3]):
        s = c.read_settings()
        s.setdefault("org", {})["archive_days"] = bad
        c.write_settings(s)
        u = new_user("arch" + str(abs(hash(str(bad))) % 1000))
        before = time.time()
        r = ADMIN_CL.post(f"/org/users/{u['id']}/delete")
        files = sorted(glob.glob(os.path.join(STATE, "org-archive", f"{u['id']}-*", "archive.json")))
        purge = json.loads(Path(files[-1]).read_text(encoding="utf-8"))["purge_after"] if files else 0
        check(f"archive_days {bad!r}: delete answers 200 and keeps the brain 30 days",
              r.status_code == 200 and abs(purge - (before + 30 * 86400)) < 60, (r.status_code, r.text, purge))
    s = c.read_settings()
    s["org"]["archive_days"] = 7
    c.write_settings(s)
    u = new_user("arch7")
    before = time.time()
    ADMIN_CL.post(f"/org/users/{u['id']}/delete")
    f = glob.glob(os.path.join(STATE, "org-archive", f"{u['id']}-*", "archive.json"))[0]
    check("a valid archive_days is honoured", abs(json.loads(Path(f).read_text())["purge_after"] - (before + 7 * 86400)) < 60)
    s = c.read_settings()
    s["org"].pop("archive_days", None)
    c.write_settings(s)


def test_connectors():
    calls = []
    real = mcp_hub.invalidate_cache
    mcp_hub.invalidate_cache = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
    try:
        r = ADMIN_CL.post("/org/connectors/mcp:abc123", data={"who": "users", "users": f"{LAN['id']},u_ghost",
                                                                "max_mode": "suggest"})
        check("set a connector", r.status_code == 200 and r.json()["rule"] ==
              {"who": "users", "users": [LAN["id"]], "max_mode": "suggest"}, r.text)
        check("...saved in settings org.connectors", c.read_settings()["org"]["connectors"]["mcp:abc123"]["who"] == "users")
        check("...the hub cache is invalidated at once", len(calls) == 1, calls)
        r = ADMIN_CL.post("/org/connectors/plugin:youtube-read", data={"who": "staff", "users": "", "max_mode": "auto"})
        check("a plugin connector", r.status_code == 200 and calls.__len__() == 2, r.text)
    finally:
        mcp_hub.invalidate_cache = real
    for bad in ({"who": "everyone"}, {"who": "staff", "max_mode": "full"}):
        r = ADMIN_CL.post("/org/connectors/mcp:abc123", data=bad)
        check(f"bad rule {bad} is 400", r.status_code == 400 and r.json() == {"error": "connector_invalid"}, r.text)
    check("a bad connector id is 400", ADMIN_CL.post("/org/connectors/evil", data={"who": "staff"}).status_code == 400)
    got = ADMIN_CL.get("/org/connectors").json()
    check("GET lists the rules", got["connectors"]["mcp:abc123"]["max_mode"] == "suggest" and "available" in got, got)
    check("...logged org_connector", events("org_connector") and events("org_connector")[0]["user"] == "admin")


def test_security_filter():
    security_log.record("login_ok", user="lan")
    security_log.record("login_ok", user="admin")
    r = ADMIN_CL.get("/auth/security", params={"user": "lan"})
    evs = r.json()["events"]
    check("/auth/security?user= keeps one account's events", evs and all(e.get("user") == "lan" for e in evs), evs[:3])
    r = ADMIN_CL.get("/auth/security")
    check("...no filter: everyone's", {"lan", "admin"} <= {e.get("user") for e in r.json()["events"]})


def test_route_table():
    open_routes = json.loads((Path(ROOT) / "tests/python/org_open_routes.json").read_text(encoding="utf-8"))
    check("/org/* is not in the open routes", not any(p.startswith("/org") for _m, p in open_routes))


# ---- quota fixes (task 6 review) ----
API_RUNS = []


async def fake_api_stream(prov, api_key, api_model, msgs, reasoning, **kw):
    API_RUNS.append(prov)

    async def _gen():
        yield {"type": "text", "content": "api answer"}
    return _gen()


class _Skip:
    def prepare(self, *a, **k):
        from types import SimpleNamespace
        return SimpleNamespace(action="skip", system_prompt="")


def stub_main(engine=("openrouter", "api", "sk-test", "test/model")):
    main._FAST_PATH = _Skip()
    main._get_adaptive_context = lambda: _Skip()
    main._apply_mcp = lambda *a, **k: None
    main.build_system_prompt = lambda *a, **k: "PROMPT"
    main.usage_store.record = lambda *a, **k: None
    main.channel_context.collect_turn_files = lambda *a, **k: []
    main._tg_compact_bg = lambda *a, **k: None

    async def _none(*a, **k):
        return None
    main._schedule_cancel_action = _none
    main.learn_feature.enqueue = _none
    main._chat_provider = lambda mcfg: engine
    main._api_stream_mcp = fake_api_stream


def set_default_quota(n):
    s = c.read_settings()
    s.setdefault("org", {})["quota_turns_per_day"] = n
    c.write_settings(s)


def reset_usage():
    try:
        (Path(STATE) / "org_usage.json").unlink()
    except FileNotFoundError:
        pass


def test_quota_fallbacks():
    for bad in (-5, "abc", 2.5, True, None):
        with ou._lock:
            data = ou._load()
            ou._find(data, LAN["id"])["quota_turns_per_day"] = bad
            ou._save(data)
        set_default_quota(100)
        check(f"own quota {bad!r} falls back to 100", org_quota.limit(ou.get(LAN["id"])) == 100, org_quota.limit(ou.get(LAN["id"])))
    ou.set_quota(LAN["id"], None)
    for bad in (-1, "x", 1.5):
        set_default_quota(bad)
        check(f"org default {bad!r} falls back to 100", org_quota.limit(ou.get(LAN["id"])) == 100)
    set_default_quota(0)
    check("0 stays 'no limit'", org_quota.limit(ou.get(LAN["id"])) == 0)
    set_default_quota(100)


def test_admin_in_staff_brain_not_limited():
    import asyncio  # noqa: F401
    stub_main()
    reset_usage()
    set_default_quota(1)
    API_RUNS.clear()

    def turn(ws, sid, cmid, brain):
        got = []
        ws.send_text(json.dumps({"message": "xin chao", "brain": brain, "session_id": sid, "client_msg_id": cmid}))
        for _ in range(300):
            m = json.loads(ws.receive_text())
            if m.get("session_id") == sid:
                got.append(m)
            if m.get("type") == "turn_done" and m.get("session_id") == sid:
                break
        return got
    with ADMIN_CL.websocket_connect("/ws", headers=HEAD) as ws:
        outs = [turn(ws, f"adm-in-lan-{i}", f"a{i}", LAN_BRAIN()) for i in range(3)]
    errs = [m for o in outs for m in o if m.get("type") == "error"]
    check("an admin chatting in a staff brain is never quota-limited (3 turns, limit 1)",
          len(API_RUNS) == 3 and not errs, (API_RUNS, errs))
    used = json.loads((Path(STATE) / "org_usage.json").read_text(encoding="utf-8")) if (Path(STATE) / "org_usage.json").exists() else {}
    check("...and nothing is counted for the staff owner of that brain", LAN["id"] not in json.dumps(used), used)


def test_admin_chat_in_staff_brain_not_limited():
    stub_main()
    reset_usage()
    set_default_quota(1)
    API_RUNS.clear()
    outs = [ADMIN_CL.post("/chat", data={"message": f"m{i}", "brain": LAN_BRAIN(), "session": f"adm-lan-{i}"}).json()
            for i in range(3)]
    check("/chat: an admin in a staff brain is never limited (3 turns, limit 1)",
          all(o.get("ok") for o in outs) and len(API_RUNS) == 3, (outs, API_RUNS))
    check("...nothing is counted for the staff owner", org_quota.used_today(LAN["id"]) == 0, org_quota.used_today(LAN["id"]))
    r = ADMIN_CL.post("/chat/stream", data={"message": "s", "brain": LAN_BRAIN(), "session": "adm-lan-s"})
    check("/chat/stream: same", "api answer" in r.content.decode("utf-8") and org_quota.used_today(LAN["id"]) == 0, r.text[:200])
    set_default_quota(100)


def test_admin_steer_followup_in_staff_brain():
    import asyncio
    stub_main()
    reset_usage()
    set_default_quota(1)
    API_RUNS.clear()
    started = {"n": 0}

    async def slow_stream(prov, api_key, api_model, msgs, reasoning, **kw):
        API_RUNS.append(prov)
        started["n"] += 1
        main.steer_inbox.INBOX.set_live("adm-steer-lan", False)   # a one-shot engine: the follow-up waits for the end

        async def _gen():
            yield {"type": "text", "content": "api answer"}
            if started["n"] == 1:
                await asyncio.sleep(1.5)       # the follow-up is typed while this turn is still running
        return _gen()
    main._api_stream_mcp = slow_stream
    sid = "adm-steer-lan"
    done = 0
    with ADMIN_CL.websocket_connect("/ws", headers=HEAD) as ws:
        ws.send_text(json.dumps({"message": "mot", "brain": LAN_BRAIN(), "session_id": sid, "client_msg_id": "s1"}))
        time.sleep(0.6)
        ws.send_text(json.dumps({"action": "steer", "session_id": sid, "message": "hai", "client_id": "s2"}))
        import threading
        watchdog = threading.Timer(25, ws.close)     # never hang the suite if the follow-up does not run
        watchdog.start()
        for _ in range(400):
            try:
                m = json.loads(ws.receive_text())
            except Exception:  # noqa: BLE001 - closed by the watchdog
                break
            if m.get("session_id") == sid and m.get("type") == "turn_done":
                done += 1
                if done >= 2:
                    break
        watchdog.cancel()
        time.sleep(0.5)
    main._api_stream_mcp = fake_api_stream
    used = org_quota.used_today(LAN["id"])
    check("an admin's follow-up in a staff brain counts nothing against the staff account", used == 0, used)
    check("...and the follow-up really ran as a second turn", len(API_RUNS) >= 2, API_RUNS)
    set_default_quota(100)


def test_refused_engine_uses_no_turn():
    reset_usage()
    set_default_quota(2)
    lan_cl = login(client(), "lan", "lan-pass-123")
    stub_main(engine=("claude", "cli", None, ""))
    API_RUNS.clear()
    r = lan_cl.post("/chat", data={"message": "mot", "session": "eng1"}).json()
    check("a subscription engine is refused for staff", r.get("ok") is False and not API_RUNS, r)
    check("...and the refused turn used none", org_quota.used_today(LAN["id"]) == 0, org_quota.used_today(LAN["id"]))
    stub_main()
    a = lan_cl.post("/chat", data={"message": "hai", "session": "eng2"}).json()
    check("an allowed engine turn counts once", a.get("ok") and org_quota.used_today(LAN["id"]) == 1, (a, org_quota.used_today(LAN["id"])))

    # the same over /ws
    reset_usage()
    stub_main(engine=("claude", "cli", None, ""))
    with lan_cl.websocket_connect("/ws", headers=HEAD) as ws:
        ws.send_text(json.dumps({"message": "xin chao", "brain": "brain", "session_id": "lan-eng-ws", "client_msg_id": "e1"}))
        for _ in range(300):
            m = json.loads(ws.receive_text())
            if m.get("type") == "turn_done" and m.get("session_id") == "lan-eng-ws":
                break
    check("/ws: a refused engine uses no turn either", org_quota.used_today(LAN["id"]) == 0, org_quota.used_today(LAN["id"]))
    stub_main()


def test_chat_jobs_count_quota():
    reset_usage()
    set_default_quota(1)
    stub_main()
    API_RUNS.clear()
    saved = list(org_policy.POLICY)
    org_policy.POLICY.append(("*", "/chat/jobs*", "self"))     # open it for this test: staff reach the job runner
    try:
        with TestClient(main.app, headers=HEAD) as cl:
            login(cl, "lan", "lan-pass-123")
            outs = []
            for i in range(2):
                jid = cl.post("/chat/jobs", data={"message": "m", "session": f"job{i}"}).json()["job_id"]
                st = {}
                for _ in range(100):
                    st = cl.get(f"/chat/jobs/{jid}").json()
                    if st.get("status") != "running":
                        break
                    time.sleep(0.1)
                outs.append(st)
    finally:
        org_policy.POLICY[:] = saved
    check("/chat/jobs: the first job runs and counts against the signed-in account",
          outs[0].get("text") == "api answer" and API_RUNS == ["openrouter"], (outs, API_RUNS))
    check("...the second is refused with the limit message, no engine",
          (outs[1].get("text") or outs[1].get("error")) == org_quota.refusal(1) and len(API_RUNS) == 1, (outs[1], API_RUNS))
    check("...counted against lan", org_quota.used_today(LAN["id"]) == 1)
    set_default_quota(100)


if __name__ == "__main__":
    import traceback
    for _t in (test_personal_mode_untouched, test_mode_and_state, test_org_mode_page_known, test_users_lifecycle, test_staff_403_and_usage, test_archive_days_invalid, test_connectors,
               test_security_filter, test_route_table, test_quota_fallbacks, test_admin_in_staff_brain_not_limited, test_admin_chat_in_staff_brain_not_limited,
               test_admin_steer_followup_in_staff_brain,
               test_refused_engine_uses_no_turn, test_chat_jobs_count_quota):
        try:
            _t()
        except Exception:  # noqa: BLE001 - one broken test must not hide the others
            traceback.print_exc()
            check(f"{_t.__name__} raised", False)
    print()
    print("FAIL" if _fails else "PASS", f"({len(_fails)} failed)")
    raise SystemExit(1 if _fails else 0)
