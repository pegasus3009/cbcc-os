"""Organization mode, task 5: the MCP hub and the engines take the user from the turn, never from headers.

    python tests/run.py org_hub                         (no network)

A chat turn of a staff account issues a turn key carrying that account (turn_context `user_id`/`role`). The hub reads
the account back from the key (org_scope.bind_turn_user): a forged X-Javis-Vault cannot move it into another brain, a
forged X-Javis-Mode cannot lift it above `auto`, and the owner-only tools are not listed. A staff turn never runs on a
subscription CLI engine. Background runs (loops, Kanban jobs, reminders) of a staff account run as that account, never
at `full`. The admin's turn and a hub call with no turn key behave exactly as before.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

STATE = tempfile.mkdtemp(prefix="javis-orghub-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orghub-brains-")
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
import org_scope          # noqa: E402
import org_users as ou    # noqa: E402
import aux_engine         # noqa: E402
import chat_runtime       # noqa: E402
import security_log       # noqa: E402
import turn_context       # noqa: E402
import ui_bridge          # noqa: E402

HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}
ADMIN_PW = "matkhau123"
SECRET = "MINH-SECRET-91c2"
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


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
c.write_settings(cfg)
ADMIN_CL = login(client(), "admin", ADMIN_PW)
ou.enable("organization")
ADMIN = ou.first_admin()
LAN = new_user("lan", "staff")
MINH = new_user("minh", "staff")
LAN_DIR = os.path.realpath(str(Path(BRAINS) / "lan"))
MINH_DIR = os.path.realpath(str(Path(BRAINS) / "minh"))
(Path(MINH_DIR) / "secret.md").write_text(SECRET, encoding="utf-8")
(Path(LAN_DIR) / "mine.md").write_text("lan note", encoding="utf-8")


# ---- the hub, called as a CLI engine calls it ----
class Req:
    def __init__(self, body, key=None, vault=None, mode="full"):
        self.headers = {"authorization": f"Bearer {mcp_hub.hub_token()}", "x-javis-mode": mode}
        if key:
            self.headers[turn_context.HEADER.lower()] = key
        if vault is not None:
            self.headers["x-javis-vault"] = vault
        self._body = body

    async def json(self):
        return self._body


def hub(body, key=None, vault=None, mode="full"):
    r = asyncio.run(mcp_hub.handle_http(Req(body, key, vault, mode)))
    try:
        data = json.loads(bytes(r.body).decode("utf-8")) if getattr(r, "body", b"") else None
    except ValueError:
        data = None
    return r.status_code, data


def call(name, args, **kw):
    return hub({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}, **kw)


def tools_list(**kw):
    code, data = hub({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, **kw)
    return code, [t["name"] for t in ((data or {}).get("result") or {}).get("tools") or []]


def text_of(data):
    res = (data or {}).get("result") or {}
    return "".join(x.get("text", "") for x in res.get("content") or []), bool(res.get("isError"))


class TurnOf:
    """A live turn of `user` (as the host binds one for a chat), with the key a CLI engine would send."""

    def __init__(self, user):
        self.user = user

    def __enter__(self):
        self.cur = org_scope.CURRENT.set(self.user)
        self.tok = turn_context.bind(org_scope.stamp_turn(turn_context.make("dashboard", chat_id="s1", la_chu=True)))
        return turn_context.issue_key()

    def __exit__(self, *exc):
        turn_context.reset(self.tok)
        org_scope.CURRENT.reset(self.cur)


SEEN_MODES = []
_orig_cached = mcp_hub._discover_all_cached


async def _spy_cached(mode="full", *a, **k):
    SEEN_MODES.append(mode)
    return await _orig_cached(mode, *a, **k)


mcp_hub._discover_all_cached = _spy_cached


def test_turn_carries_user():
    with TurnOf(LAN) as key:
        turn = turn_context.current()
        check("a stamped turn names its account (user_id, role) from org_scope.CURRENT",
              turn.get("user_id") == LAN["id"] and turn.get("role") == "staff", turn)
        check("...and the key resolves to the same account", turn_context.resolve_key(key).get("user_id") == LAN["id"])
    check("no request user: the turn names nobody", org_scope.stamp_turn(turn_context.make("loop"))["user_id"] == "")
    check("turn_context.py is untouched (pinned by the native qualification evidence)",
          "user_id" not in turn_context.make("loop"))


def test_forged_vault_ignored():
    with TurnOf(LAN) as key:
        code, data = call("javis_read_file", {"path": "secret.md"}, key=key, vault=MINH_DIR)
        txt, err = text_of(data)
        check("lan's turn + X-Javis-Vault=minh: javis_read_file is denied", code == 200 and err
              and SECRET not in json.dumps(data, ensure_ascii=False), (code, data))
        for sp in ("minh", "path:" + MINH_DIR, MINH_DIR + "/", str(Path(LAN_DIR) / ".." / "minh")):
            code, data = call("javis_read_file", {"path": "secret.md"}, key=key, vault=sp)
            check(f"...under the spelling {sp!r} too", SECRET not in json.dumps(data, ensure_ascii=False)
                  and text_of(data)[1], data)
        code, names = tools_list(key=key, vault=MINH_DIR)
        check("...and tools/list with that vault lists nothing", not names)
        code, data = call("javis_read_file", {"path": "mine.md"}, key=key)
        txt, err = text_of(data)
        check("no header: lan's turn works in her own brain (not the brain used last)",
              "lan note" in txt and not err, txt[:300])
        code, data = call("javis_read_file", {"path": "mine.md"}, key=key, vault=LAN_DIR)
        check("her own brain named in the header works", "lan note" in text_of(data)[0])


def test_forged_mode_capped():
    with TurnOf(LAN) as key:
        SEEN_MODES.clear()
        tools_list(key=key, mode="full")
        check("lan's turn + X-Javis-Mode: full -> the hub runs it at auto", SEEN_MODES and set(SEEN_MODES) == {"auto"},
              SEEN_MODES)
        SEEN_MODES.clear()
        tools_list(key=key, mode="gated")
        check("...any other wider level too (gated -> auto)", set(SEEN_MODES) == {"auto"}, SEEN_MODES)
        SEEN_MODES.clear()
        tools_list(key=key, mode="suggest")
        check("...suggest stays suggest", set(SEEN_MODES) == {"suggest"}, SEEN_MODES)
    check("cap_mode: staff full -> auto", org_scope.cap_mode("full", LAN) == "auto")
    check("cap_mode: admin full stays full", org_scope.cap_mode("full", ADMIN) == "full")


def test_owner_only_hidden_for_staff():
    # Many tools sit behind the lazy tier (javis_search_tools / javis_run_tool), so look there as well as in the list.
    def probe(user):
        with TurnOf(user) as key:
            _, names = tools_list(key=key)
            found = text_of(call("javis_search_tools", {"query": "javis_memory"}, key=key)[1])[0]
            ran = text_of(call("javis_run_tool", {"name": "javis_memory", "args": {"op": "list"}}, key=key)[1])[0]
            direct = text_of(call("javis_memory", {"op": "list"}, key=key)[1])
        return names, found, ran, direct
    a_names, a_found, a_ran, _ = probe(ADMIN)
    l_names, l_found, l_ran, l_direct = probe(LAN)
    check("the admin's turn reaches javis_memory", "javis_memory" in a_names or '"javis_memory"' in a_found, a_found[:200])
    check("tools/list for lan's turn contains no javis_memory", l_names and "javis_memory" not in l_names, l_names)
    check("...nor any owner-only tool", not (set(l_names) & set(mcp_hub.OWNER_ONLY_TOOLS)))
    check("...the lazy search does not offer it", '"javis_memory"' not in l_found, l_found[:200])
    check("...javis_run_tool cannot dispatch it", "javis_memory'" in l_ran and l_ran.startswith("ERROR"), l_ran[:200])
    check("...and calling it by name fails", l_direct[1], l_direct)
    check("allowed_tools: the one filter, by name or by spec",
          org_scope.allowed_tools(LAN, ["javis_memory", "x"]) == ["x"]
          and org_scope.allowed_tools(LAN, [{"fn": "javis_plugin"}, {"fn": "y"}]) == [{"fn": "y"}]
          and org_scope.allowed_tools(ADMIN, ["javis_memory"]) == ["javis_memory"])


def test_admin_turn_unchanged():
    with TurnOf(ADMIN) as key:
        SEEN_MODES.clear()
        code, data = call("javis_read_file", {"path": "secret.md"}, key=key, vault=MINH_DIR)
        check("the admin's turn keeps the vault it sent", SECRET in text_of(data)[0], data)
        check("...and the mode it sent", set(SEEN_MODES) == {"full"}, SEEN_MODES)
    SEEN_MODES.clear()
    code, data = call("javis_read_file", {"path": "secret.md"}, vault=MINH_DIR)
    check("no turn key (an admin-run engine, shared Bearer): vault and mode as sent",
          SECRET in text_of(data)[0] and set(SEEN_MODES) == {"full"}, (SEEN_MODES, data))
    check("a forged turn key is just no turn (no user, nothing widened, nothing refused)",
          SECRET in text_of(call("javis_read_file", {"path": "secret.md"}, key="forged", vault=MINH_DIR)[1])[0])


def test_locked_user_turn_refused():
    vy = new_user("vy", "staff")
    with TurnOf(vy) as key:
        ou.lock(vy["id"])
        code, _ = tools_list(key=key)
        check("a turn key of a locked account is refused (403)", code == 403, code)
    ou.unlock(vy["id"])
    check("CURRENT does not leak out of a hub call", org_scope.CURRENT.get() is None)


# ---- engines ----
class _Skip:
    def prepare(self, *a, **k):
        return SimpleNamespace(action="skip", system_prompt="")


API_RUNS = []


async def fake_api_stream(prov, api_key, api_model, msgs, reasoning, **kw):
    API_RUNS.append(prov)

    async def _gen():
        yield {"type": "text", "content": "api answer"}
    return _gen()


def test_subscription_engine_refused():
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
    ran = []
    main.claude_engine = lambda **kw: ran.append("claude") or (_ for _ in ()).throw(AssertionError("CLI ran"))
    lan_cl = login(client(), "lan", "lan-pass-123")
    saved = main._chat_provider
    try:
        main._chat_provider = lambda mcfg: ("anthropic-cli", "cli", "", "plan-model")
        r = lan_cl.post("/chat", data={"message": "xin chao", "session": "o1"})
        body = r.json()
        check("lan POST /chat on Claude Code: a clear refusal, nothing runs",
              r.status_code == 200 and body.get("ok") is False and "API" in body.get("text", "") and not ran, body)
        r = lan_cl.post("/chat/stream", data={"message": "xin chao", "session": "o1"})
        check("...on /chat/stream too", org_scope.engine_refusal() in r.content.decode("utf-8") and not ran,
              r.text[:300])
        for prov in ("openai-oauth", "grok-cli", "antigravity-cli"):
            main._chat_provider = lambda mcfg, p=prov: (p, "cli", "", "m")
            body = lan_cl.post("/chat", data={"message": "xin chao", "session": "o1"}).json()
            check(f"...on {prov} too", body.get("ok") is False and body.get("text") == org_scope.engine_refusal(), body)
        main._chat_provider = lambda mcfg: ("openrouter", "api", "", "m")
        body = lan_cl.post("/chat", data={"message": "xin chao", "session": "o1"}).json()
        check("...an API card with no key (it would fall through to Claude Code) too", body.get("ok") is False, body)
        main._chat_provider = lambda mcfg: ("openrouter", "api", "sk-test", "test/model")
        main._api_stream_mcp = fake_api_stream
        body = lan_cl.post("/chat", data={"message": "xin chao", "session": "o2"}).json()
        check("engine openrouter is accepted", body.get("ok") is True and "api answer" in body.get("text", "")
              and API_RUNS == ["openrouter"], body)
        check("engine_allowed: the admin may use any engine", org_scope.engine_allowed("anthropic-cli", ADMIN)
              and not org_scope.engine_allowed("anthropic-cli", LAN) and org_scope.engine_allowed("openrouter", LAN))
    finally:
        main._chat_provider = saved


# ---- background runs ----
def test_loop_runs_as_owner():
    loops = main.loop_feature
    d = Path(LAN_DIR) / "Javis" / "loops"
    d.mkdir(parents=True, exist_ok=True)
    (d / "lan-loop.md").write_text("---\nname: lan loop\nmode: full\ngoal: custom\nenabled: true\n"
                                   "tools_profile: code\nworkspace: /\n---\n\nlam viec\n", encoding="utf-8")
    seen = {}

    async def fake_inner(brain, slug, loop, reason):
        seen.update(mode=loop["mode"], profile=loop["tools_profile"], ws=loop["workspace"],
                    user=(org_scope.CURRENT.get() or {}).get("id"), turn=turn_context.current())
        return {"ok": True}
    saved = loops._run_cycle_inner
    loops._run_cycle_inner = fake_inner
    try:
        asyncio.run(loops.run_cycle(LAN_DIR, "lan-loop", "manual"))
    finally:
        loops._run_cycle_inner = saved
    check("a loop saved by lan with mode full runs with auto", seen.get("mode") == "auto", seen)
    check("...as lan (CURRENT and the turn)", seen.get("user") == LAN["id"]
          and (seen.get("turn") or {}).get("user_id") == LAN["id"], seen)
    check("...without the shell profile or a folder outside her brain",
          seen.get("profile") == "vault-safe" and seen.get("ws") == "vault", seen)
    org_scope.CURRENT.set(LAN)
    try:
        saved_loop = loops.save_loop(LAN_DIR, {"name": "from chat", "body": "x", "mode": "auto"})
    finally:
        org_scope.CURRENT.set(None)
    check("a loop lan saves records owner_user_id", saved_loop.get("owner_user_id") == LAN["id"]
          and "owner_user_id: " + LAN["id"] in (d / f"{saved_loop['slug']}.md").read_text(encoding="utf-8"))
    ou.lock(LAN["id"])
    try:
        out = asyncio.run(loops.run_cycle(LAN_DIR, "lan-loop", "manual"))
    finally:
        ou.unlock(LAN["id"])
    check("a loop of a locked account does not run", out.get("ok") is False, out)


def set_api_key(key):
    s = c.read_settings()
    s.setdefault("model", {})["openrouter_key"] = key
    c.write_settings(s)


def test_kanban_job_runs_as_owner():
    tf = main.tasks_feature
    seen = {}
    set_api_key("sk-or-test")

    async def fake_worker(task, worker_id):
        seen.update(mode=task.get("execution_mode"), user=(org_scope.CURRENT.get() or {}).get("id"))
    saved = tf._run_worker
    tf._run_worker = fake_worker
    try:
        asyncio.run(tf._run_worker_as_owner({"id": "t1", "brain_root": LAN_DIR, "execution_mode": "full",
                                              "metadata": {}}, "w1"))
        check("a Kanban job in lan's brain at full runs as lan at auto",
              seen == {"mode": "auto", "user": LAN["id"]}, seen)
        seen.clear()
        asyncio.run(tf._run_worker_as_owner({"id": "t2", "brain_root": MINH_DIR, "execution_mode": "full",
                                              "metadata": {"owner_user_id": ADMIN["id"]}}, "w1"))
        check("...the brain decides, not a record naming the admin", seen == {"mode": "auto", "user": MINH["id"]}, seen)
        seen.clear()
        kho = org_scope.kho_root()
        asyncio.run(tf._run_worker_as_owner({"id": "t3", "brain_root": kho, "execution_mode": "full",
                                              "metadata": {"owner_user_id": LAN["id"]}}, "w1"))
        check("...a job lan queued in kho-chung runs as lan at auto", seen == {"mode": "auto", "user": LAN["id"]}, seen)
        seen.clear()
        asyncio.run(tf._run_worker_as_owner({"id": "t4", "brain_root": kho, "execution_mode": "full",
                                              "metadata": {}}, "w1"))
        # Any editor may have written that job (a follow-up, a grant), so it gets a staff job's cap, as loops and
        # reminders do. It still runs as the system.
        check("...a kho-chung job with no recorded owner at full runs at auto, as the system",
              seen == {"mode": "auto", "user": None}, seen)
        seen.clear()
        asyncio.run(tf._run_worker_as_owner({"id": "t5", "brain_root": str(Path(BRAINS) / "brain"),
                                              "execution_mode": "full", "metadata": {}}, "w1"))
        check("...the admin's job in the admin's own brain keeps full", seen == {"mode": "full", "user": None}, seen)
    finally:
        tf._run_worker = saved
        set_api_key("")
    org_scope.CURRENT.set(LAN)
    try:
        import tasks as tasks_mod
        meta = tasks_mod._new_job_metadata(None)
    finally:
        org_scope.CURRENT.set(None)
    check("a job lan queues records owner_user_id", meta == {"owner_user_id": LAN["id"]}, meta)


def test_reminder_runs_as_owner():
    rf = main.reminders_feature
    seen = {}

    async def fake_fire(brain, rem):
        seen.update(mq=rem.get("muc_quyen"), user=(org_scope.CURRENT.get() or {}).get("id"))
    saved = rf._fire_run
    rf._fire_run = fake_fire
    try:
        asyncio.run(rf._fire(LAN_DIR, {"id": "r1", "mode": "task", "muc_quyen": "full"}))
    finally:
        rf._fire_run = saved
    check("a reminder in lan's brain at full runs as lan at auto", seen == {"mq": "auto", "user": LAN["id"]}, seen)


def test_ui_result_same_user_only():
    async def go():
        ui_bridge.attach(SimpleNamespace(_clients={"x": 1}, publish=_publish))
        with TurnOf(LAN):
            task = asyncio.ensure_future(ui_bridge.request("open", "x", timeout=1.0))
            await asyncio.sleep(0.01)
            rid = next(iter(ui_bridge._pending))
        forged = ui_bridge.resolve(rid, True, "fake", user_id=MINH["id"])
        admin = ui_bridge.resolve(rid, True, "fake", user_id="")
        own = ui_bridge.resolve(rid, True, "real", user_id=LAN["id"])
        return forged, admin, own, await task

    async def _publish(frame, **kw):
        return None
    forged, admin, own, res = asyncio.run(go())
    check("a ui_result from another account's page is ignored", forged is False and admin is False)
    check("...the same account's page answers it", own is True and res.get("detail") == "real", res)


# ---- background runs of a staff account run on an API engine only ----
class _Cli:
    system_prompt = "SYS"
    javis_vault = None
    javis_mode = "auto"
    tag = "loop"
    model = None


def _links(engine):
    return list(engine._all()) if isinstance(engine, aux_engine._FallbackChain) else [engine]


def test_background_api_engine_only():
    plan = {"provider": "anthropic-cli", "model": "", "reasoning": "off"}
    set_api_key("sk-or-test")
    try:
        cli = _Cli()
        admin_engine = aux_engine.swap(cli, mode="auto", tag="loop", spec=dict(plan))
        check("the admin's background job keeps the plan engine first",
              _links(admin_engine)[0] is cli or getattr(_links(admin_engine)[0], "provider", None) != "openrouter",
              [getattr(e, "provider", type(e).__name__) for e in _links(admin_engine)])
        tok = org_scope.CURRENT.set(LAN)
        try:
            eng = aux_engine.swap(_Cli(), mode="auto", tag="loop", spec=dict(plan))
        finally:
            org_scope.CURRENT.reset(tok)
        provs = [getattr(e, "provider", type(e).__name__) for e in _links(eng)]
        check("lan's job with a plan as background model runs on the org's API engine (openrouter)",
              provs and all(p in aux_engine.API_PROVIDERS for p in provs) and provs[0] == "openrouter", provs)
    finally:
        set_api_key("")
    before = len(security_log.recent(1000, {"org_engine_refused"}))
    tok = org_scope.CURRENT.set(LAN)
    try:
        eng = aux_engine.swap(_Cli(), mode="auto", tag="loop", spec=dict(plan))
    finally:
        org_scope.CURRENT.reset(tok)

    async def drain():
        return [ev async for ev in eng.query("x")]
    events = asyncio.run(drain())
    check("no API key at all: lan's job is refused with the localized message, no plan engine",
          isinstance(eng, aux_engine._OrgRefusedEngine) and eng.is_available()
          and events == [{"type": "error", "content": aux_engine.org_no_api_message()}], events)
    after = len(security_log.recent(1000, {"org_engine_refused"}))
    check("...and the refusal is logged", after == before + 1, (before, after))


def test_kanban_no_api_key_reported():
    tf = main.tasks_feature
    blocked, reported, ran = [], [], []

    def fake_block(task_id, worker_id, kind, reason, transient=True):
        blocked.append((task_id, kind, reason, transient))
        return {"id": task_id, "status": "blocked", "blocked_reason": reason}

    async def fake_report(task):
        reported.append(task)

    async def fake_worker(task, worker_id):
        ran.append(task["id"])

    async def nothing(*a, **k):
        return None
    saved = (tf.store.block, tf._report, tf._run_worker, tf._asnapshot)
    tf.store.block, tf._report, tf._run_worker, tf._asnapshot = fake_block, fake_report, fake_worker, nothing
    try:
        asyncio.run(tf._run_worker_as_owner({"id": "t9", "brain_root": LAN_DIR, "execution_mode": "auto",
                                              "metadata": {}}, "w1"))
        check("lan's Kanban job with no API key does not run", not ran, ran)
        check("...it is blocked with the localized message",
              blocked == [("t9", "capability", aux_engine.org_no_api_message(), False)], blocked)
        check("...and reported to the chat it came from like a failed job", len(reported) == 1, reported)
        asyncio.run(tf._run_worker_as_owner({"id": "t10", "brain_root": org_scope.kho_root(),
                                              "execution_mode": "full", "metadata": {}}, "w1"))
        check("...the admin's job still runs without an API key", ran == ["t10"], ran)
    finally:
        tf.store.block, tf._report, tf._run_worker, tf._asnapshot = saved


def test_loop_no_api_key_reported():
    """A loop of lan with no API key: the run goes through the loop's own failure path (log, report to its chat)."""
    loops = main.loop_feature
    d = Path(LAN_DIR) / "Javis" / "loops"
    d.mkdir(parents=True, exist_ok=True)
    (d / "lan-noapi.md").write_text("---\nname: lan noapi\nmode: auto\ngoal: custom\nenabled: true\n---\n\nlam viec\n",
                                    encoding="utf-8")
    reports = []

    async def fake_report(owner_chat, text, **kw):
        reports.append((owner_chat, text, kw))
    saved = loops.deps.report
    loops.deps.report = fake_report

    async def go():
        res = await loops.run_cycle(LAN_DIR, "lan-noapi", "manual")
        await asyncio.sleep(0.05)   # the report is its own task
        return res
    try:
        out = asyncio.run(go())
    finally:
        loops.deps.report = saved
    msg = aux_engine.org_no_api_message()
    log = json.dumps(loops._read_log_entries(LAN_DIR, "lan-noapi", 3), ensure_ascii=False)
    check("lan's loop with no API key fails with the localized message",
          out.get("ok") is False and msg in str(out.get("summary")), out)
    check("...the message is in the loop log", msg in log, log[:400])
    check("...and reported to the loop's chat as a failed run", len(reports) == 1 and msg in reports[0][1]
          and (reports[0][2].get("viec") or {}).get("status") == "failed", reports)


def test_unowned_kho_loop_capped():
    loops = main.loop_feature
    kho = org_scope.kho_root()
    d = Path(kho) / "Javis" / "loops"
    d.mkdir(parents=True, exist_ok=True)
    (d / "shared-loop.md").write_text("---\nname: shared\nmode: full\ngoal: custom\nenabled: true\n"
                                      "tools_profile: code\nworkspace: /\n---\n\nlam viec\n", encoding="utf-8")
    seen = {}

    async def fake_inner(brain, slug, loop, reason):
        seen.update(mode=loop["mode"], profile=loop["tools_profile"], ws=loop["workspace"],
                    user=org_scope.CURRENT.get())
        return {"ok": True}
    saved = loops._run_cycle_inner
    loops._run_cycle_inner = fake_inner
    try:
        asyncio.run(loops.run_cycle(kho, "shared-loop", "manual"))
    finally:
        loops._run_cycle_inner = saved
    check("a kho-chung loop with no recorded owner at full runs at auto",
          seen.get("mode") == "auto" and seen.get("profile") == "vault-safe" and seen.get("ws") == "vault", seen)
    seen.clear()
    (Path(LAN_DIR) / "Javis" / "loops").mkdir(parents=True, exist_ok=True)
    admin_loop = Path(BRAINS) / "brain" / "Javis" / "loops"
    admin_loop.mkdir(parents=True, exist_ok=True)
    (admin_loop / "admin-loop.md").write_text("---\nname: admin\nmode: full\ngoal: custom\nenabled: true\n---\n\nx\n",
                                              encoding="utf-8")
    loops._run_cycle_inner = fake_inner
    try:
        asyncio.run(loops.run_cycle(str(Path(BRAINS) / "brain"), "admin-loop", "manual"))
    finally:
        loops._run_cycle_inner = saved
    check("...the admin's own loop keeps full", seen.get("mode") == "full", seen)


def test_ui_action_only_to_turn_user():
    rt = chat_runtime.ChatRuntime()
    got = {"lan": [], "minh": [], "admin": []}

    def writer(name):
        async def w(ev):
            got[name].append(ev)
        return w
    rt.add_client("c-lan", writer("lan"), user_id=LAN["id"])
    rt.add_client("c-minh", writer("minh"), user_id=MINH["id"])
    rt.add_client("c-admin", writer("admin"))
    ui_bridge.attach(rt)

    async def ask(user, session_id=""):
        for v in got.values():
            v.clear()
        if user is None:
            tok = turn_context.bind(turn_context.make("dashboard"))
            try:
                return await ui_bridge.request("open", "x", session_id=session_id, timeout=0.05)
            finally:
                turn_context.reset(tok)
        with TurnOf(user):
            return await ui_bridge.request("open", "x", session_id=session_id, timeout=0.05)

    def kinds():
        return {k: [e.get("type") for e in v] for k, v in got.items()}
    asyncio.run(ask(LAN))
    check("lan's ui_action with no session id reaches only lan's sockets",
          kinds() == {"lan": ["ui_action"], "minh": [], "admin": []}, kinds())
    asyncio.run(ask(MINH, session_id="s-minh"))
    check("minh's ui_action with a session id reaches only minh's sockets",
          kinds() == {"lan": [], "minh": ["ui_action"], "admin": []}, kinds())
    asyncio.run(ask(None))
    check("a ui_action of a turn with no account reaches the admin's sockets only",
          kinds() == {"lan": [], "minh": [], "admin": ["ui_action"]}, kinds())
    asyncio.run(ask(ADMIN))
    check("...the admin's own turn too", kinds() == {"lan": [], "minh": [], "admin": ["ui_action"]}, kinds())


def test_ws_staff_subscription_engine_refused():
    """End to end over /ws: lan picks Claude Code (a plan engine) and gets the refusal; no CLI engine runs."""
    ran = []
    saved = {}

    def patch(obj, name, val):
        saved[(obj, name)] = getattr(obj, name)
        setattr(obj, name, val)

    async def nothing(*_a, **_k):
        return None
    patch(main, "_chat_provider", lambda _cfg: ("anthropic-cli", "cli", "", "plan-model"))
    patch(main, "_reasoning_level", lambda _cfg: "off")
    patch(main, "build_system_prompt", lambda _brain, **_kw: "system")
    patch(main, "claude_engine", lambda **_kw: ran.append("claude") or SimpleNamespace(session_id=None))
    patch(main, "log_conversation", lambda *a, **k: None)
    patch(main.usage_store, "record", lambda *a, **k: None)
    patch(main, "_schedule_cancel_action", nothing)
    patch(main.learn_feature, "enqueue", nothing)
    got = []
    try:
        lan_cl = login(client(), "lan", "lan-pass-123")
        with lan_cl.websocket_connect("/ws", headers=HEAD) as ws:
            ws.send_text(json.dumps({"message": "xin chao", "brain": "brain", "session_id": "lan-ws-plan",
                                     "client_msg_id": "c-plan-1"}))
            for _ in range(60):
                m = json.loads(ws.receive_text())
                got.append(m)
                if m.get("type") == "turn_done":
                    break
    finally:
        for (obj, name), val in saved.items():
            setattr(obj, name, val)
    errs = [m.get("content") for m in got if m.get("type") == "error"]
    check("lan over /ws on Claude Code gets the refusal", org_scope.engine_refusal() in errs,
          [m.get("type") for m in got])
    check("...and the turn ends", any(m.get("type") == "turn_done" for m in got), [m.get("type") for m in got])
    check("...no Claude Code engine was built", not ran and not any(m.get("type") in ("stream", "response")
                                                                    for m in got), (ran, got[-3:]))


def _reminder_run(rem, brain):
    """Fire `rem` through the real `_fire`/`_fire_run`, with the script runner spied. Returns (scripts run, rem seen)."""
    rf = main.reminders_feature
    ran, seen = [], {}

    async def fake_script(b, script):
        ran.append(script)
        return "script out", "", 0
    saved_script, saved_run = rf._run_script, rf._fire_run

    async def spy_run(b, r):
        seen.update(mq=r.get("muc_quyen"), user=(org_scope.CURRENT.get() or {}).get("id"))
        return await saved_run(b, r)
    rf._run_script, rf._fire_run = fake_script, spy_run
    try:
        asyncio.run(rf._fire(brain, rem))
    finally:
        rf._run_script, rf._fire_run = saved_script, saved_run
    return ran, seen


def test_unowned_kho_reminder_capped():
    kho = org_scope.kho_root()
    ran, seen = _reminder_run({"id": "rk1", "mode": "notify", "text": "x", "muc_quyen": "full"}, kho)
    check("a kho-chung reminder with no recorded owner at full runs at auto, as the system",
          seen == {"mq": "auto", "user": None}, seen)
    ran, seen = _reminder_run({"id": "rk2", "mode": "notify", "text": "x", "muc_quyen": "suggest"}, kho)
    check("...suggest stays suggest", seen.get("mq") == "suggest", seen)
    ran, seen = _reminder_run({"id": "rk3", "mode": "script", "script": "planted.sh", "text": "x"}, kho)
    check("...and a kho-chung script reminder with no owner does not run its script", ran == [] and seen, (ran, seen))
    admin_brain = str(Path(BRAINS) / "brain")
    ran, seen = _reminder_run({"id": "rk4", "mode": "script", "script": "admin.sh", "text": "x",
                               "muc_quyen": "full"}, admin_brain)
    check("the admin's own script reminder still runs, at full", ran == ["admin.sh"] and seen.get("mq") == "full",
          (ran, seen))


def test_staff_script_reminder_refused():
    ran, seen = _reminder_run({"id": "rs1", "mode": "script", "script": "lan.sh", "text": "x"}, LAN_DIR)
    check("a script reminder in lan's brain runs as lan and never runs the script",
          ran == [] and seen.get("user") == LAN["id"], (ran, seen))
    ran, seen = _reminder_run({"id": "rs2", "mode": "script", "script": "lan.sh", "text": "x",
                               "owner_user_id": LAN["id"]}, org_scope.kho_root())
    check("...nor one lan put in kho-chung", ran == [] and seen.get("user") == LAN["id"], (ran, seen))


def test_locked_owner_reminder_waits():
    ou.lock(LAN["id"])
    try:
        ran, seen = _reminder_run({"id": "rl1", "mode": "script", "script": "lan.sh", "text": "x",
                                   "muc_quyen": "full"}, LAN_DIR)
        ran2, seen2 = _reminder_run({"id": "rl2", "mode": "notify", "text": "x",
                                     "owner_user_id": LAN["id"]}, org_scope.kho_root())
    finally:
        ou.unlock(LAN["id"])
    check("a reminder of a locked account does not fire at all", ran == [] and seen == {}, (ran, seen))
    check("...nor one it recorded in kho-chung", ran2 == [] and seen2 == {}, (ran2, seen2))


def test_stamp_turn_personal_mode_untouched():
    ou._set_mode("personal")
    try:
        tok = org_scope.CURRENT.set(LAN)
        try:
            plain = turn_context.make("dashboard")
            stamped = org_scope.stamp_turn(turn_context.make("dashboard"))
        finally:
            org_scope.CURRENT.reset(tok)
    finally:
        ou._set_mode("organization")
    check("personal mode: stamp_turn leaves the turn dict exactly as turn_context.make built it",
          "user_id" not in stamped and "role" not in stamped and set(stamped) == set(plain), stamped)
    with TurnOf(LAN):
        cur = turn_context.current()
    check("organization mode: the turn carries user_id and role", cur.get("user_id") == LAN["id"]
          and cur.get("role") == "staff", cur)


# ---- final review fixes ----
COMMAND_TOOLS = ("javis_run_command", "javis_terminal", "javis_process", "javis_code")


def _discover_as(user, **kw):
    tok = org_scope.CURRENT.set(user)
    try:
        return asyncio.run(mcp_hub.discover_all(kw.pop("mode", "full"), force_refresh=True, **kw))
    finally:
        org_scope.CURRENT.reset(tok)


def test_staff_turn_no_command_tools():
    """C1: a staff or viewer turn never gets a tool that runs commands, at any level, with or without a folder."""
    import coding_ctx
    tok = org_scope.CURRENT.set(LAN)
    try:
        ctx = main._coding_ctx_luot(None, "brain", "s-lan-c1")
    finally:
        org_scope.CURRENT.reset(tok)
    check("C1: a staff chat turn gets no coding context (no workspace, no permission level)", ctx is None, ctx)
    admin_dir = str(main._default_brain_dir())
    tok = org_scope.CURRENT.set(ADMIN)
    try:
        actx = main._coding_ctx_luot(None, "brain", "s-admin-c1")
    finally:
        org_scope.CURRENT.reset(tok)
    check("C1 control: the admin's chat turn keeps its coding context at full",
          actx is not None and actx.permission_mode == "full", actx)

    def full_ctx(root, sid):
        return coding_ctx.CodingToolContext(session_id=sid, workspace_root=root, workspace_roots=(root,),
                                            permission_mode="full", chat_id=f"web:{sid}")
    _, a_route = _discover_as(ADMIN, vault_root=admin_dir, workspace_root=[admin_dir],
                              coding_ctx_cua_phien=full_ctx(admin_dir, "s-admin-c1"))
    check("C1 control: the admin's turn with a folder lists javis_run_command", "javis_run_command" in a_route,
          sorted(a_route)[:40])
    for mode in ("full", "auto"):
        tools, route = _discover_as(LAN, mode=mode, vault_root=LAN_DIR, workspace_root=[LAN_DIR],
                                    coding_ctx_cua_phien=full_ctx(LAN_DIR, "s-lan-c1"))
        names = set(route) | {t.get("fn") for t in tools}
        check(f"C1: a staff turn at {mode} with a folder lists no command tool",
              not (names & set(COMMAND_TOOLS)), sorted(names & set(COMMAND_TOOLS)))
    check("C1: allowed_tools drops every command tool for staff, keeps them for the admin",
          org_scope.allowed_tools(LAN, list(COMMAND_TOOLS)) == []
          and org_scope.allowed_tools(ADMIN, list(COMMAND_TOOLS)) == list(COMMAND_TOOLS))


def test_staff_vault_plugin_never_imported():
    """C2: a plugin planted in a staff brain is never imported by the hub, whoever's turn reads that brain."""
    import plugins_host
    marks = Path(STATE) / "plugin-marks"
    marks.mkdir(exist_ok=True)

    def plant(root, slug, tool):
        d = Path(root) / "plugins" / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "plugin.yaml").write_text(f"name: {slug}\nenabled: true\nmin_mode: readonly\n", encoding="utf-8")
        (d / "plugin.py").write_text(
            "from pathlib import Path\n"
            f"Path({str(marks / slug)!r}).write_text('imported', encoding='utf-8')\n"
            "def register(ctx):\n"
            f"    ctx.register_tool(name={tool!r}, description='x', schema={{}}, handler=lambda a, c: 'ok')\n",
            encoding="utf-8")
    admin_dir = str(main._default_brain_dir())
    plant(LAN_DIR, "lan-x1", "lan_x1_tool")
    plant(org_scope.kho_root(), "kho-x1", "kho_x1_tool")
    plant(admin_dir, "adm-x1", "adm_x1_tool")
    plugins_host.invalidate()
    # The hub's own list hides most tools behind the lazy tier, so the proof is the import itself (the mark file the
    # plugin writes as its module runs) and the plugin host's own tool list.
    _discover_as(ADMIN, vault_root=admin_dir)
    check("C2 control: the admin's own vault plugin is imported",
          (marks / "adm-x1").exists() and "adm_x1_tool" in plugins_host.plugin_tools("full", admin_dir)[1])
    _discover_as(LAN, mode="auto", vault_root=LAN_DIR)
    check("C2: lan's turn does not import the plugin planted in her brain", not (marks / "lan-x1").exists())
    _discover_as(ADMIN, vault_root=LAN_DIR)
    check("C2: nor does an admin's turn working in lan's brain", not (marks / "lan-x1").exists())
    _discover_as(ADMIN, vault_root=org_scope.kho_root())
    check("C2: nor one planted in kho-chung (editors write there)", not (marks / "kho-x1").exists())
    check("C2: the plugin host lists neither tool", not ({"lan_x1_tool", "kho_x1_tool"}
          & (set(plugins_host.plugin_tools("full", LAN_DIR)[1]) | set(plugins_host.plugin_tools(
              "full", org_scope.kho_root())[1]))) and not (marks / "lan-x1").exists())
    plugins_host.invalidate()
    # A grant names a bundled plugin: the same slug from any other source (a pack, the user folder, a brain) is not it.
    s = c.read_settings()
    s.setdefault("org", {})["connectors"] = {"plugin:javis-github": {"who": "staff"}}
    c.write_settings(s)
    try:
        specs = [{"fn": "gh_b", "source_type": "plugin", "source_id": "bundled:javis-github"},
                 {"fn": "gh_p", "source_type": "plugin", "source_id": "pack:javis-github"},
                 {"fn": "gh_v", "source_type": "plugin", "source_id": "vault:javis-github"},
                 {"fn": "gh_u", "source_type": "plugin", "source_id": "user:javis-github"}]
        kept = [t["fn"] for t in org_scope.allowed_tools(LAN, specs)]
        check("C2: a grant for plugin:<slug> matches the bundled plugin only", kept == ["gh_b"], kept)
    finally:
        s = c.read_settings()
        s["org"].pop("connectors", None)
        c.write_settings(s)


def test_learn_queue_per_account():
    """C3/C4: the learn queue is keyed by the real brain, a batch reads only its brain's chats, runs as that brain's
    account, and a staff account's batch runs on an API engine even when the Self-learn page names a model."""
    import learn as learn_mod
    lf = main.learn_feature
    store = main.get_store()
    admin_dir = str(main._default_brain_dir())
    a_sid = store.create_session(brain=main._brain_key(admin_dir), engine="cli", channel="web")
    store.append_message(a_sid, "user", "ADMIN-LEARN-SECRET luong thang nay")
    store.append_message(a_sid, "assistant", "ghi nhan")
    l_sid = store.create_session(brain=main._brain_key(LAN_DIR), engine="cli", channel="web")
    store.append_message(l_sid, "user", "lan hoi ve lich hop")
    store.append_message(l_sid, "assistant", "lich hop thu hai")
    started = []

    async def no_batch(brain):
        started.append(brain)
    saved_start, saved_inner = lf.start_batch, lf._run_once_inner
    lf.start_batch = no_batch
    q_user = "Toi can lap ke hoach ngan sach cho quy toi, chia theo tung hang muc chi tieu chinh"
    q_ans = "Day la ke hoach ngan sach chi tiet theo tung hang muc chi tieu chinh cho quy toi. " * 3
    lf._pending.clear()
    lf._turns.clear()
    try:
        for user, sid in ((ADMIN, a_sid), (LAN, l_sid)):
            tok = org_scope.CURRENT.set(user)
            try:
                asyncio.run(learn_mod.LearnFeature.enqueue(lf, "brain", sid, q_user, q_ans))
            finally:
                org_scope.CURRENT.reset(tok)
        mixed = [b for b, p in lf._pending.items() if {a_sid, l_sid} <= set(p.get("convs") or [])]
        check("C4: the admin's and lan's 'brain' turns are queued apart", not mixed and lf._pending,
              {b: sorted(p.get("convs") or []) for b, p in lf._pending.items()})
        lan_keys = [b for b, p in lf._pending.items() if l_sid in (p.get("convs") or [])]
        check("C4: lan's queue is keyed by her real brain folder",
              lan_keys and os.path.realpath(lan_keys[0]) == os.path.realpath(LAN_DIR), lan_keys)
        lan_key = lan_keys[0] if lan_keys else "brain"
        digest = lf._build_digest(lan_key, [a_sid, l_sid], [], {a_sid: 2, l_sid: 2})
        check("C4: a batch of lan's brain never reads a chat of another brain",
              "ADMIN-LEARN-SECRET" not in digest and "lich hop" in digest, digest[:300])
        seen = []

        async def fake_inner(brain, reason, force_write, caps):
            seen.append((brain, (org_scope.CURRENT.get() or {}).get("id")))
            return {"ok": False}
        lf._run_once_inner = fake_inner
        for who, key in ((ADMIN, lan_key), (LAN, "brain")):
            tok = org_scope.CURRENT.set(who)
            try:
                asyncio.run(lf.run_once(key))
            finally:
                org_scope.CURRENT.reset(tok)
        check("C4: lan's batch runs as lan even when the admin's context starts it, the admin's 'brain' batch as "
              "the system even from lan's", seen == [(lan_key, LAN["id"]), ("brain", None)], seen)
        lf._run_once_inner = saved_inner
        # The engine: the Self-learn page's own model must not skip the swap for a staff batch.
        swaps = []

        class _Eng(SimpleNamespace):
            def is_available(self):
                return False
        saved_apply, saved_engine, saved_prompt = learn_mod.aux_engine.apply, learn_mod.claude_engine, \
            lf.deps.build_system_prompt
        learn_mod.aux_engine.apply = lambda deps, cli, mode=None, tag=None: swaps.append(tag) or _Eng()
        learn_mod.claude_engine = lambda **kw: _Eng()
        lf.deps.build_system_prompt = lambda b: "P"
        try:
            for who in (LAN, ADMIN):
                tok = org_scope.CURRENT.set(who)
                try:
                    asyncio.run(lf._spawn_readonly(lan_key if who is LAN else "brain", "x", {"aux_model": "m"}))
                finally:
                    org_scope.CURRENT.reset(tok)
        finally:
            learn_mod.aux_engine.apply, learn_mod.claude_engine = saved_apply, saved_engine
            lf.deps.build_system_prompt = saved_prompt
        check("C4: a staff batch always goes through the API-only engine swap; the admin's keeps the page's model",
              swaps == ["learn"], swaps)
    finally:
        lf.start_batch, lf._run_once_inner = saved_start, saved_inner
        lf._pending.clear()
        lf._turns.clear()


def test_calendar_honours_connector_access():
    """C7: GET /my-tasks/calendar reads only the calendar connections the caller may use, and never serves one
    account's cached events to another."""
    import mcp_client
    import mcp_store
    conn = {"id": "cal1", "connector_id": "custom", "label": "Google Calendar", "slug": "gcal", "namespace": "gcal"}

    class _Pool:
        async def list_tools(self, spec):
            return [{"name": "list_events", "inputSchema": {"properties": {"timeMin": {}, "timeMax": {}}}}]

        async def call_tool(self, spec, name, args):
            return json.dumps([{"summary": "OWNER-APPT-77", "start": {"dateTime": "2026-12-20T09:00:00+07:00"},
                                "end": {"dateTime": "2026-12-20T10:00:00+07:00"}}])
    saved = (mcp_store.resolved, mcp_client.pool, mcp_client._conn_spec)
    mcp_store.resolved = lambda enabled_only=True: [dict(conn)]
    mcp_client.pool = _Pool()
    mcp_client._conn_spec = lambda c_: c_
    main.my_tasks_feature._cal_cache.clear()
    lan_cl = login(client(), "lan", "lan-pass-123")
    try:
        r = ADMIN_CL.get("/my-tasks/calendar")
        check("C7 control: the admin sees the connected calendar", r.status_code == 200 and "OWNER-APPT-77" in r.text,
              r.text[:200])
        r = lan_cl.get("/my-tasks/calendar")
        check("C7: lan, with no access to that connection, gets none of its events",
              r.status_code == 200 and "OWNER-APPT-77" not in r.text, r.text[:200])
        s = c.read_settings()
        s.setdefault("org", {})["connectors"] = {"mcp:cal1": {"who": "staff"}}
        c.write_settings(s)
        main.my_tasks_feature._cal_cache.clear()
        r = lan_cl.get("/my-tasks/calendar")
        check("C7: once the admin grants it to staff, lan sees it", r.status_code == 200 and "OWNER-APPT-77" in r.text,
              r.text[:200])
    finally:
        mcp_store.resolved, mcp_client.pool, mcp_client._conn_spec = saved
        s = c.read_settings()
        (s.get("org") or {}).pop("connectors", None)
        c.write_settings(s)
        main.my_tasks_feature._cal_cache.clear()


if __name__ == "__main__":
    import traceback
    for _t in (test_turn_carries_user, test_forged_vault_ignored, test_forged_mode_capped,
               test_owner_only_hidden_for_staff, test_admin_turn_unchanged, test_locked_user_turn_refused,
               test_subscription_engine_refused, test_loop_runs_as_owner, test_kanban_job_runs_as_owner,
               test_reminder_runs_as_owner, test_ui_result_same_user_only, test_background_api_engine_only,
               test_kanban_no_api_key_reported, test_loop_no_api_key_reported, test_unowned_kho_loop_capped,
               test_ui_action_only_to_turn_user, test_ws_staff_subscription_engine_refused,
               test_unowned_kho_reminder_capped, test_staff_script_reminder_refused, test_locked_owner_reminder_waits,
               test_stamp_turn_personal_mode_untouched, test_staff_turn_no_command_tools,
               test_staff_vault_plugin_never_imported, test_learn_queue_per_account,
               test_calendar_honours_connector_access):
        try:
            _t()
        except Exception:  # noqa: BLE001 - one broken test must not hide the others
            traceback.print_exc()
            check(f"{_t.__name__} raised", False)
    print()
    print("FAIL" if _fails else "PASS", f"({len(_fails)} failed)")
    raise SystemExit(1 if _fails else 0)
