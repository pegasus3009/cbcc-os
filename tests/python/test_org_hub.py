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
        main._chat_provider = lambda mcfg: ("anthropic-cli", "cli", "", "opus")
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


def test_kanban_job_runs_as_owner():
    tf = main.tasks_feature
    seen = {}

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
        check("...the admin's job keeps full", seen == {"mode": "full", "user": None}, seen)
    finally:
        tf._run_worker = saved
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

    async def _publish(frame):
        return None
    forged, admin, own, res = asyncio.run(go())
    check("a ui_result from another account's page is ignored", forged is False and admin is False)
    check("...the same account's page answers it", own is True and res.get("detail") == "real", res)


if __name__ == "__main__":
    import traceback
    for _t in (test_turn_carries_user, test_forged_vault_ignored, test_forged_mode_capped,
               test_owner_only_hidden_for_staff, test_admin_turn_unchanged, test_locked_user_turn_refused,
               test_subscription_engine_refused, test_loop_runs_as_owner, test_kanban_job_runs_as_owner,
               test_reminder_runs_as_owner, test_ui_result_same_user_only):
        try:
            _t()
        except Exception:  # noqa: BLE001 - one broken test must not hide the others
            traceback.print_exc()
            check(f"{_t.__name__} raised", False)
    print()
    print("FAIL" if _fails else "PASS", f"({len(_fails)} failed)")
    raise SystemExit(1 if _fails else 0)
