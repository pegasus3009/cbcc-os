"""Organization mode, task 6: who may use each connector, and the daily AI turn limit.

    python tests/run.py org_quota                       (no network)

Connector access lives in settings["org"]["connectors"][<connector id>] = {"who", "users", "max_mode"}; with no entry a
connector is the admin's. The hub filters a staff account's tools in org_scope.allowed_tools (the one filter) and caps
that connector's tools at `max_mode`. A staff account has a daily turn limit (org_quota.check_and_count): the turn past
it gets a visible message and no engine runs. The admin and personal mode are never limited.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import threading
from datetime import date, timedelta
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-orgquota-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orgquota-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)
os.environ.pop("JAVIS_FILES_ROOT", None)

from fastapi.testclient import TestClient  # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import mcp_client         # noqa: E402
import mcp_hub            # noqa: E402
import mcp_store          # noqa: E402
import org_quota          # noqa: E402
import org_scope          # noqa: E402
import org_users as ou    # noqa: E402

HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}
ADMIN_PW = "matkhau123"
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


def new_user(name, role):
    u, code = ou.create(name, name.title(), role)
    ou.activate(code, f"{name}-pass-123")
    return ou.get(u["id"])


def set_org(**kw):
    s = c.read_settings()
    s.setdefault("org", {}).update(kw)
    c.write_settings(s)
    mcp_hub.invalidate_cache()


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
c.write_settings(cfg)
ADMIN_CL = login(client(), "admin", ADMIN_PW)
ou.enable("organization")
ADMIN = ou.first_admin()
LAN = new_user("lan", "staff")
MINH = new_user("minh", "staff")
LAN_DIR = os.path.realpath(str(Path(BRAINS) / "lan"))


# ---- connectors: a fake MCP connection "crm" with one read and one write tool ----
CONN = {"id": "crm0001", "connector_id": "custom", "label": "CRM", "namespace": "crm", "perm": "full",
        "enabled": True, "url": "http://127.0.0.1:9/mcp"}
CRM_ID = "mcp:crm0001"
FAKE_TOOLS = [{"fn": f"crm__{t}", "server": "crm", "name": f"crm__{t}", "description": t,
               "schema": {"type": "object", "properties": {}}} for t in ("lookup_customer", "create_record")]
FAKE_ROUTE = {f"crm__{t}": {"conn": CONN, "tool": t, "spec": {"url": CONN["url"]}}
              for t in ("lookup_customer", "create_record")}
WANT = ["crm__lookup_customer", "crm__create_record", "javis_read_file"]


async def _fake_discover(conns, bo_qua=None):
    return list(FAKE_TOOLS), {k: dict(v) for k, v in FAKE_ROUTE.items()}


mcp_store.resolved = lambda enabled_only=True: [dict(CONN)]
mcp_client.discover_resolved = _fake_discover


def hub_names(user, mode="auto"):
    tok = org_scope.CURRENT.set(user)
    try:
        _, route = asyncio.run(mcp_hub.discover_all(mode=mode, vault_root=LAN_DIR, force_refresh=True,
                                                    tool_allowlist=WANT))
    finally:
        org_scope.CURRENT.reset(tok)
    return set(route)


def test_connector_default_admin_only():
    set_org(connectors={})
    lan, admin = hub_names(LAN), hub_names(ADMIN, mode="full")
    check("no entry: the connector's tools are absent for lan", not (lan & set(FAKE_ROUTE)), lan)
    check("...the built-in brain tools stay for lan", "javis_read_file" in lan, lan)
    check("...and present for the admin", set(FAKE_ROUTE) <= admin, admin)
    check("connector_id: an MCP connection is mcp:<connection id>",
          org_scope.connector_id("mcp", "crm0001") == CRM_ID)
    pack = {"fn": "pk_tool", "source_type": "plugin", "source_id": "pack:sales-pack"}
    bundled = {"fn": "javis_task", "source_type": "plugin", "source_id": "bundled:javis-task"}
    core = {"fn": "javis_read_file", "source_type": "builtin", "source_id": "javis-core"}
    kept = [t["fn"] for t in org_scope.allowed_tools(LAN, [pack, bundled, core])]
    check("a pack plugin's tool is a connector (admin by default); an allowlisted bundled plugin and built-ins stay",
          kept == ["javis_task", "javis_read_file"], kept)
    set_org(connectors={"plugin:javis-task": {"who": "admin"}})
    kept = [t["fn"] for t in org_scope.allowed_tools(LAN, [bundled, core])]
    check("...an allowlisted bundled plugin the admin restricts by name is dropped", kept == ["javis_read_file"], kept)
    set_org(connectors={})


def test_bundled_owner_credential_plugin():
    plugins = ROOT / "system" / "plugins"
    check("every allowlisted bundled plugin exists", all((plugins / s).is_dir() for s in org_scope.BUNDLED_STAFF_PLUGINS),
          sorted(s for s in org_scope.BUNDLED_STAFF_PLUGINS if not (plugins / s).is_dir()))
    for slug in ("meta-ads-graph", "meta-pages-graph", "messenger-health", "javis-github", "image-chatgpt",
                 "javis-login", "youtube-read", "voice-note", "desktop-apps", "javis-job", "javis-connect"):
        check(f"{slug} (owner credentials, outside service or the server) is not allowlisted",
              slug not in org_scope.BUNDLED_STAFF_PLUGINS)
    ads = {"fn": "meta_ads_insights", "source_type": "plugin", "source_id": "bundled:meta-ads-graph"}
    set_org(connectors={})
    check("staff do not get meta-ads-graph (the owner's Meta token) by default",
          org_scope.allowed_tools(LAN, [ads]) == [] and org_scope.allowed_tools(ADMIN, [ads]) == [ads])
    set_org(connectors={"plugin:meta-ads-graph": {"who": "staff"}})
    check("...and do once the admin grants plugin:meta-ads-graph", org_scope.allowed_tools(LAN, [ads]) == [ads])
    # Through the real hub and the real bundled plugins: youtube-read reaches an outside service, datetime-vn does not.
    want = ["javis_youtube_read", "javis_now", "javis_read_file"]

    def names(user):
        tok = org_scope.CURRENT.set(user)
        try:
            _, route = asyncio.run(mcp_hub.discover_all(mode="auto", vault_root=LAN_DIR, force_refresh=True,
                                                        tool_allowlist=want))
        finally:
            org_scope.CURRENT.reset(tok)
        return set(route)
    set_org(connectors={})
    lan, admin = names(LAN), names(ADMIN)
    check("hub: the admin sees javis_youtube_read", "javis_youtube_read" in admin, admin)
    check("hub: lan does not see javis_youtube_read by default, but keeps javis_now",
          "javis_youtube_read" not in lan and "javis_now" in lan, lan)
    set_org(connectors={"plugin:youtube-read": {"who": "users", "users": [LAN["id"]]}})
    check("hub: once granted to lan, she sees it", "javis_youtube_read" in names(LAN))
    set_org(connectors={})


def test_connector_users_list():
    set_org(connectors={CRM_ID: {"who": "users", "users": [LAN["id"]], "max_mode": "auto"}})
    lan, minh = hub_names(LAN), hub_names(MINH)
    check("who=users, users=[lan]: lan sees the connector's tools", set(FAKE_ROUTE) <= lan, lan)
    check("...minh does not", not (minh & set(FAKE_ROUTE)), minh)
    set_org(connectors={CRM_ID: {"who": "staff"}})
    check("who=staff: every staff account sees it", set(FAKE_ROUTE) <= hub_names(MINH))
    set_org(connectors={CRM_ID: {"who": "staff", "max_mode": "suggest"}})
    lan = hub_names(LAN)
    check("max_mode=suggest: lan's turn at auto gets only the read tool of that connector",
          "crm__lookup_customer" in lan and "crm__create_record" not in lan, lan)
    check("...the admin is never capped", set(FAKE_ROUTE) <= hub_names(ADMIN, mode="full"))
    check("connector_mode: suggest caps auto, never widens", org_scope.connector_mode(LAN, CRM_ID, "auto") == "suggest"
          and org_scope.connector_mode(ADMIN, CRM_ID, "full") == "full")
    set_org(connectors={})


# ---- quota ----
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


def _stub_main():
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
    main._chat_provider = lambda mcfg: ("openrouter", "api", "sk-test", "test/model")
    main._api_stream_mcp = fake_api_stream


def _reset_usage():
    try:
        (Path(STATE) / "org_usage.json").unlink()
    except FileNotFoundError:
        pass


def test_quota_blocks_with_message():
    _stub_main()
    _reset_usage()
    set_org(quota_turns_per_day=2)
    lan_cl = login(client(), "lan", "lan-pass-123")
    API_RUNS.clear()
    a = lan_cl.post("/chat", data={"message": "mot", "session": "q1"}).json()
    b = lan_cl.post("/chat", data={"message": "hai", "session": "q1"}).json()
    check("limit 2: the first two chats run", a.get("ok") and b.get("ok") and API_RUNS == ["openrouter"] * 2,
          (a, b, API_RUNS))
    third = lan_cl.post("/chat", data={"message": "ba", "session": "q1"}).json()
    msg = org_quota.refusal(2)
    check("...the third returns the quota message", third.get("ok") is False and third.get("text") == msg, third)
    check("...the message names the limit", "(2 " in msg or "(2)" in msg, msg)
    check("...and no engine is called", len(API_RUNS) == 2, API_RUNS)
    r = lan_cl.post("/chat/stream", data={"message": "bon", "session": "q1"})
    check("/chat/stream says it too, and runs nothing", msg in r.content.decode("utf-8") and len(API_RUNS) == 2,
          r.text[:300])
    check("check_and_count after the limit: (False, 0)", org_quota.check_and_count(LAN) == (False, 0))
    check("the counters are in STATE_DIR/org_usage.json under the local date",
          json.loads((Path(STATE) / "org_usage.json").read_text(encoding="utf-8"))
          .get(org_quota.today(), {}).get(LAN["id"]) == 2)


def test_quota_over_ws():
    _stub_main()
    _reset_usage()
    set_org(quota_turns_per_day=1)
    API_RUNS.clear()
    lan_cl = login(client(), "lan", "lan-pass-123")

    def turn(ws, sid, cmid):
        got = []
        ws.send_text(json.dumps({"message": "xin chao", "brain": "brain", "session_id": sid, "client_msg_id": cmid}))
        for _ in range(200):
            m = json.loads(ws.receive_text())
            if m.get("session_id") == sid:
                got.append(m)
            if m.get("type") == "turn_done" and m.get("session_id") == sid:
                break
        return got
    with lan_cl.websocket_connect("/ws", headers=HEAD) as ws:
        first = turn(ws, "lan-q-ws1", "c1")
        second = turn(ws, "lan-q-ws2", "c2")
    errs = [m.get("content") for m in second if m.get("type") == "error"]
    check("/ws: the first turn runs", API_RUNS == ["openrouter"], (API_RUNS, [m.get("type") for m in first]))
    check("...the turn past the limit shows the quota message in the chat", org_quota.refusal(1) in errs,
          [m.get("type") for m in second])
    check("...and ends without running an engine", len(API_RUNS) == 1
          and any(m.get("type") == "turn_done" for m in second))


def test_quota_resets_next_day():
    _reset_usage()
    set_org(quota_turns_per_day=1)
    real = org_quota.today
    try:
        org_quota.today = lambda: "2026-12-17"
        check("day one: one turn", org_quota.check_and_count(LAN) == (True, 0))
        check("...then none", org_quota.check_and_count(LAN)[0] is False)
        org_quota.today = lambda: "2026-12-18"
        check("the next day the turn is allowed again", org_quota.check_and_count(LAN) == (True, 0))
        data = json.loads((Path(STATE) / "org_usage.json").read_text(encoding="utf-8"))
        check("...and old days are dropped from the file", set(data) == {"2026-12-18"}, data)
    finally:
        org_quota.today = real
    today = org_quota.today()
    check("today() is the Asia/Ho_Chi_Minh date", today in {(date.today() + timedelta(days=d)).isoformat()
                                                            for d in (-1, 0, 1)}, today)


def test_admin_unlimited():
    _reset_usage()
    set_org(quota_turns_per_day=1)
    check("the admin is never limited", all(org_quota.check_and_count(ADMIN) == (True, -1) for _ in range(5)))
    check("...and never counted", ADMIN["id"] not in json.dumps(
        json.loads((Path(STATE) / "org_usage.json").read_text(encoding="utf-8"))
        if (Path(STATE) / "org_usage.json").exists() else {}))
    set_org(quota_turns_per_day=0)
    check("0 means unlimited", all(org_quota.check_and_count(LAN)[0] for _ in range(5)))
    set_org(quota_turns_per_day=1)
    _reset_usage()
    with ou._lock:
        data = ou._load()
        ou._find(data, MINH["id"])["quota_turns_per_day"] = 3
        ou._save(data)
    got = [org_quota.check_and_count(MINH) for _ in range(4)]
    check("users.json quota_turns_per_day overrides the org default", got == [(True, 2), (True, 1), (True, 0),
                                                                             (False, 0)], got)
    ou._set_mode("personal")
    try:
        check("personal mode never checks", org_quota.check_and_count(LAN) == (True, -1))
    finally:
        ou._set_mode("organization")


def test_concurrent_counting():
    _reset_usage()
    set_org(quota_turns_per_day=50)
    results = []

    def worker():
        for _ in range(10):
            results.append(org_quota.check_and_count(LAN)[0])
    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("80 concurrent turns against 50: exactly 50 allowed", results.count(True) == 50, results.count(True))
    check("...and the file says 50", org_quota.used_today(LAN["id"]) == 50, org_quota.used_today(LAN["id"]))


def test_background_runs_count():
    _reset_usage()
    set_org(quota_turns_per_day=1)
    loops = main.loop_feature
    d = Path(LAN_DIR) / "Javis" / "loops"
    d.mkdir(parents=True, exist_ok=True)
    (d / "lan-q.md").write_text("---\nname: lan q\nmode: auto\ngoal: custom\nenabled: true\n---\n\nx\n",
                                encoding="utf-8")
    ran = []

    async def fake_inner(brain, slug, loop, reason):
        ran.append(slug)
        return {"ok": True}
    saved = loops._run_cycle_inner
    loops._run_cycle_inner = fake_inner
    try:
        first = asyncio.run(loops.run_cycle(LAN_DIR, "lan-q", "manual"))
        second = asyncio.run(loops.run_cycle(LAN_DIR, "lan-q", "manual"))
    finally:
        loops._run_cycle_inner = saved
    check("lan's loop counts one turn per run", first.get("ok") and ran == ["lan-q"], (first, ran))
    check("...past the limit it does not run and says why", second.get("ok") is False
          and org_quota.refusal(1) in str(second.get("error")) and ran == ["lan-q"], second)

    tf = main.tasks_feature
    blocked, worked = [], []

    def fake_block(task_id, worker_id, kind, reason, transient=True, **kw):
        blocked.append((task_id, reason))
        return {"id": task_id, "status": "blocked", "blocked_reason": reason}

    async def fake_worker(task, worker_id):
        worked.append(task["id"])

    async def nothing(*a, **k):
        return None
    saved_t = (tf.store.block, tf._report, tf._run_worker, tf._asnapshot)
    tf.store.block, tf._report, tf._run_worker, tf._asnapshot = fake_block, nothing, fake_worker, nothing
    c.write_settings({**c.read_settings(), "model": {**c.read_settings().get("model", {}), "openrouter_key": "sk"}})
    try:
        asyncio.run(tf._run_worker_as_owner({"id": "kq1", "brain_root": LAN_DIR, "execution_mode": "auto",
                                              "metadata": {}}, "w1"))
    finally:
        tf.store.block, tf._report, tf._run_worker, tf._asnapshot = saved_t
    check("lan's Kanban job past the limit is blocked with the quota message, not run",
          not worked and blocked and blocked[0][1] == org_quota.refusal(1), (worked, blocked))

    rf = main.reminders_feature
    seen = []
    saved_r = rf._fire_run

    async def spy(b, r):
        seen.append((r.get("mode"), r.get("text")))
    rf._fire_run = spy
    try:
        asyncio.run(rf._fire(LAN_DIR, {"id": "rq1", "mode": "task", "text": "lam bao cao"}))
        asyncio.run(rf._fire(LAN_DIR, {"id": "rq2", "mode": "notify", "text": "uong nuoc"}))
    finally:
        rf._fire_run = saved_r
    check("lan's task reminder past the limit becomes a visible notice instead of an AI run",
          seen[0] == ("notify", org_quota.refusal(1)), seen)
    check("...a plain notify reminder runs no AI and is not touched", seen[1] == ("notify", "uong nuoc"), seen)


if __name__ == "__main__":
    import traceback
    for _t in (test_connector_default_admin_only, test_bundled_owner_credential_plugin, test_connector_users_list, test_quota_blocks_with_message,
               test_quota_over_ws, test_quota_resets_next_day, test_admin_unlimited, test_concurrent_counting,
               test_background_runs_count):
        try:
            _t()
        except Exception:  # noqa: BLE001 - one broken test must not hide the others
            traceback.print_exc()
            check(f"{_t.__name__} raised", False)
    print()
    print("FAIL" if _fails else "PASS", f"({len(_fails)} failed)")
    raise SystemExit(1 if _fails else 0)
