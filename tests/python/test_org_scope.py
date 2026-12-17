"""Organization mode, task 4: per-user brain scoping (server/org_scope.py) at the brain resolver.

    python tests/run.py org_scope                       (no network)

A staff or viewer account uses only its own brain (read and write) and kho-chung (read; write only when is_editor).
Any other brain, under any spelling, is a 403 and an `org_brain_denied` entry in the security log. Listings that walk
every brain show only the caller's. An admin is unrestricted, and personal mode keeps the old resolver.
"""
from _paths import ROOT, SERVER, moi_route  # noqa: E402,F401
import json
import os
import tempfile
import time
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-orgscope-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orgscope-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)
os.environ.pop("JAVIS_FILES_ROOT", None)

from fastapi.testclient import TestClient  # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import org_scope          # noqa: E402
import org_users as ou    # noqa: E402
import security_log       # noqa: E402

HEAD = {"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}
ADMIN_PW = "matkhau123"
SECRET = "MINH-SECRET-7f3a"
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


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
c.write_settings(cfg)
ADMIN = login(client(), "admin", ADMIN_PW)
LAN = MINH = VY = STAFF = VIEWER = None
LAN_DIR = MINH_DIR = KHO_DIR = ""


# ---- personal mode (first: nothing is set up for organization mode yet) ----
def test_personal_unchanged():
    check("personal: CURRENT is None", org_scope.CURRENT.get() is None)
    default = str(main._default_brain_dir())
    other = Path(BRAINS) / "personal-other"
    other.mkdir()
    check("personal: '' and 'brain' give the default brain", main._brain_root("") == default
          and main._brain_root("brain") == default)
    check("personal: an existing folder is used as given", main._brain_root(str(other)) == str(other))
    check("personal: a missing folder falls back to the default brain",
          main._brain_root(str(Path(BRAINS) / "nope")) == default)
    check("personal: resolve_brain(None, ...) is the old fallback",
          org_scope.resolve_brain(None, str(Path(BRAINS) / "nope")) == default
          and org_scope.resolve_brain(None, str(other)) == str(other))
    check("personal: visible_roots keeps everything", org_scope.visible_roots(["/a", "/b"]) == ["/a", "/b"])
    (other / "n.md").write_text("hello", encoding="utf-8")
    r = ADMIN.get("/files/read", params={"brain": str(other), "path": "n.md"})
    check("personal: the owner reads any brain", r.status_code == 200 and r.json().get("content") == "hello")
    names = {b["name"] for b in ADMIN.get("/brains").json()["brains"]}
    check("personal: GET /brains lists every brain", "personal-other" in names)


def setup_org():
    global LAN, MINH, VY, STAFF, VIEWER, LAN_DIR, MINH_DIR, KHO_DIR
    ou.enable("organization")
    LAN = new_user("lan", "staff")
    MINH = new_user("minh", "staff")
    VY = new_user("vy", "viewer")
    STAFF = login(client(), "lan", "lan-pass-123")
    VIEWER = login(client(), "vy", "vy-pass-123")
    LAN_DIR = str(Path(BRAINS) / "lan")
    MINH_DIR = str(Path(BRAINS) / "minh")
    KHO_DIR = str(Path(BRAINS) / org_scope.KHO)
    (Path(MINH_DIR) / "secret.md").write_text(SECRET, encoding="utf-8")
    (Path(KHO_DIR) / "shared.md").write_text("shared note", encoding="utf-8")


def test_own_brain_ok():
    r = STAFF.post("/files/write", data={"brain": "brain", "path": "mine.md", "content": "lan note"})
    check("lan writes in her own brain ('brain')", r.status_code == 200 and r.json().get("ok") is True)
    check("...the file lands in BRAINS_DIR/lan", (Path(LAN_DIR) / "mine.md").read_text(encoding="utf-8") == "lan note")
    r = STAFF.get("/files/read", params={"brain": "brain", "path": "mine.md"})
    check("lan reads it back", r.status_code == 200 and r.json().get("content") == "lan note")
    r = STAFF.get("/files/read", params={"brain": LAN_DIR, "path": "mine.md"})
    check("lan reads her own brain by absolute path", r.status_code == 200)
    r = STAFF.get("/files/read", params={"brain": "lan", "path": "mine.md"})
    check("lan reads her own brain by name", r.status_code == 200)


def test_brain_spellings_denied():
    link = Path(LAN_DIR) / "link"
    try:
        link.symlink_to(Path("..") / "minh", target_is_directory=True)
    except (OSError, NotImplementedError):
        link = None
    spellings = ["minh", MINH_DIR, "path:" + MINH_DIR, MINH_DIR + "/", str(Path(BRAINS) / "lan" / ".." / "minh"),
                 "path:" + MINH_DIR + "/", "../minh", str(Path(BRAINS) / "nope")]
    if link is not None:
        spellings.append(str(link))
    before = time.time()
    for sp in spellings:
        r = STAFF.get("/files/read", params={"brain": sp, "path": "secret.md"})
        check(f"read as {sp!r}: 403, no content", r.status_code == 403 and SECRET not in r.text
              and r.json() == {"error": "forbidden"})
        r = STAFF.get("/files/list", params={"brain": sp})
        check(f"list as {sp!r}: 403", r.status_code == 403 and "secret.md" not in r.text)
    r = STAFF.post("/files/write", data={"brain": MINH_DIR, "path": "x.md", "content": "x"})
    check("write into minh's brain: 403", r.status_code == 403 and not (Path(MINH_DIR) / "x.md").exists())
    r = STAFF.get("/files/read", params={"brain": "brain", "path": "../minh/secret.md"})
    check("own brain with a ../ path: never minh's file", r.status_code != 200 and SECRET not in r.text)
    if link is not None:
        r = STAFF.get("/files/read", params={"brain": "brain", "path": "link/secret.md"})
        check("own brain through a symlinked folder: never minh's file", r.status_code != 200 and SECRET not in r.text)
    ev = [e for e in security_log.recent(200, {"org_brain_denied"}) if float(e.get("ts") or 0) >= before - 1]
    check("each denial logs org_brain_denied with the user and the value", bool(ev)
          and all(e.get("user") == "lan" for e in ev) and any(MINH_DIR in e.get("detail", "") for e in ev))
    r = STAFF.get(f"/brains/minh/secret.md")
    check("GET /brains/minh/secret.md as lan: 403", r.status_code == 403 and SECRET not in r.text)
    r = VIEWER.get(f"/brains/minh/secret.md")
    check("GET /brains/minh/secret.md as a viewer: 403", r.status_code == 403 and SECRET not in r.text)


def test_brain_file_route_open():
    (Path(LAN_DIR) / "pic.md").write_text("lan pic", encoding="utf-8")
    r = STAFF.get("/brains/lan/pic.md")
    check("GET /brains/lan/<file> as lan: 200", r.status_code == 200 and "lan pic" in r.text)
    r = STAFF.get(f"/brains/{org_scope.KHO}/shared.md")
    check("GET /brains/kho-chung/<file> as staff: 200", r.status_code == 200 and "shared note" in r.text)
    r = VIEWER.get(f"/brains/{org_scope.KHO}/shared.md")
    check("GET /brains/kho-chung/<file> as a viewer: 200", r.status_code == 200)
    for path in ("/brains/export/status", "/brains/import/status", "/brains/export/file", "/brains/ties"):
        check(f"staff: GET {path} stays admin-only", STAFF.get(path).status_code == 403)


def test_kho_chung_read_only_for_staff():
    r = STAFF.get("/files/read", params={"brain": KHO_DIR, "path": "shared.md"})
    check("staff reads kho-chung", r.status_code == 200 and r.json().get("content") == "shared note")
    r = STAFF.get("/files/read", params={"brain": org_scope.KHO, "path": "shared.md"})
    check("staff reads kho-chung by name", r.status_code == 200)
    r = STAFF.post("/files/write", data={"brain": KHO_DIR, "path": "w.md", "content": "x"})
    check("staff without is_editor: write to kho-chung 403", r.status_code == 403 and not (Path(KHO_DIR) / "w.md").exists())
    for route, data in (("/files/mkdir", {"name": "d"}), ("/files/delete", {"path": "shared.md"}),
                        ("/files/rename", {"path": "shared.md", "newname": "z.md"})):
        r = STAFF.post(route, data={"brain": KHO_DIR, **data})
        check(f"staff without is_editor: {route} in kho-chung 403", r.status_code == 403)
    check("kho-chung untouched", (Path(KHO_DIR) / "shared.md").is_file() and not (Path(KHO_DIR) / "d").exists())
    r = STAFF.post("/files/upload", data={"brain": KHO_DIR, "path": ""}, files={"file": ("u.txt", b"u")})
    check("staff without is_editor: upload to kho-chung 403", r.status_code == 403)
    r = STAFF.post("/memory/edit", json={"brain": KHO_DIR, "slug": "x", "body": "y"})
    check("staff without is_editor: memory edit in kho-chung 403", r.status_code == 403)
    r = STAFF.post("/kanban/task", data={"brain": KHO_DIR, "title": "t"})
    check("staff without is_editor: a kanban task in kho-chung 403 (POST = write)", r.status_code == 403)
    ou.set_editor(LAN["id"], True)
    try:
        r = STAFF.post("/files/write", data={"brain": KHO_DIR, "path": "w.md", "content": "x"})
        check("staff with is_editor: write to kho-chung 200", r.status_code == 200
              and (Path(KHO_DIR) / "w.md").read_text(encoding="utf-8") == "x")
    finally:
        ou.set_editor(LAN["id"], False)
    r = VIEWER.get("/files/read", params={"brain": KHO_DIR, "path": "shared.md"})
    check("viewer reads kho-chung", r.status_code == 200)
    ou.set_editor(VY["id"], True)
    try:
        check("a viewer never writes, even marked editor",
              _denied(lambda: org_scope.resolve_brain(ou.get(VY["id"]), KHO_DIR, write=True))
              and _denied(lambda: org_scope.resolve_brain(ou.get(VY["id"]), "brain", write=True)))
    finally:
        ou.set_editor(VY["id"], False)


def _denied(fn):
    try:
        fn()
    except org_scope.BrainDenied:
        return True
    return False


def test_listings_filtered():
    names = sorted(b["name"] for b in STAFF.get("/brains").json()["brains"])
    check(f"GET /brains as lan lists lan and kho-chung only ({names})", names == sorted(["lan", org_scope.KHO]))
    names = sorted(b["name"] for b in VIEWER.get("/brains").json()["brains"])
    check(f"GET /brains as vy lists vy and kho-chung only ({names})", names == sorted(["vy", org_scope.KHO]))
    check("GET /brains as admin lists every brain", {"lan", "minh", "vy", org_scope.KHO}
          <= {b["name"] for b in ADMIN.get("/brains").json()["brains"]})
    # minh's kanban task and chat
    tid = main.tasks_feature.enqueue(MINH_DIR, "minh-kanban-row", "minh-kanban-row")
    store = main.get_store()
    sid = store.create_session(brain=main._brain_key(MINH_DIR), engine="cli", channel="web")
    store.append_message(sid, "user", f"tin nhan {SECRET}")
    r = STAFF.get("/kanban")
    check("GET /kanban as lan: no row of minh", r.status_code == 200 and "minh-kanban-row" not in r.text)
    r = STAFF.get("/kanban", params={"brain": MINH_DIR})
    check("GET /kanban?brain=minh as lan: 403", r.status_code == 403 and "minh-kanban-row" not in r.text)
    r = STAFF.get("/kanban/task/show", params={"id": tid, "brain": "brain"})
    check("kanban task of minh by id in lan's board: not found", "minh-kanban-row" not in r.text)
    r = STAFF.get("/sessions/search", params={"q": SECRET})
    check("GET /sessions/search as lan: none of minh's chats", r.status_code == 200 and not r.json()["results"])
    r = STAFF.get("/sessions/search", params={"q": SECRET, "brain": MINH_DIR})
    check("GET /sessions/search?brain=minh as lan: 403", r.status_code == 403)
    r = STAFF.get("/sessions")
    check("GET /sessions as lan: none of minh's chats",
          r.status_code == 200 and sid not in {s["id"] for s in r.json()["sessions"]})
    r = STAFF.get("/sessions/unread-summary")
    check("GET /sessions/unread-summary as lan passes", r.status_code == 200)
    r = ADMIN.get("/sessions/search", params={"q": SECRET})
    # Spec 9.4: the admin sees only the metadata of another person's chats, never their text (search snippets).
    check("admin search shows nothing of minh's chat", r.status_code == 200 and SECRET not in r.text
          and sid not in {x.get("session_id") for x in r.json()["results"]})
    # tasks.py _brain_roots, under lan
    tok = org_scope.CURRENT.set(ou.get(LAN["id"]))
    try:
        roots = main.tasks_feature._brain_roots()
    finally:
        org_scope.CURRENT.reset(tok)
    real_minh = os.path.realpath(MINH_DIR)
    check("kanban _brain_roots under lan leaves out minh's board", real_minh not in roots)
    check("kanban _brain_roots for the system keeps minh's board", real_minh in main.tasks_feature._brain_roots())


def test_admin_unrestricted():
    r = ADMIN.get("/files/read", params={"brain": MINH_DIR, "path": "secret.md"})
    check("admin reads minh's brain", r.status_code == 200 and r.json().get("content") == SECRET)
    r = ADMIN.get("/brains/minh/secret.md")
    check("admin GET /brains/minh/secret.md", r.status_code == 200 and SECRET in r.text)
    r = ADMIN.post("/files/write", data={"brain": KHO_DIR, "path": "adm.md", "content": "a"})
    check("admin writes kho-chung", r.status_code == 200)


def test_generated_brain_routes():
    """Every GET route whose handler takes a `brain` query parameter, called as lan with minh's absolute path."""
    bad, n = [], 0
    for r in moi_route(main.app):
        path = getattr(r, "path", "") or ""
        if "GET" not in (getattr(r, "methods", None) or ()) or "{" in path or not path:
            continue
        dep = getattr(r, "dependant", None)
        qp = {p.name for p in (getattr(dep, "query_params", None) or [])}
        if "brain" not in qp:
            continue
        n += 1
        params = {"brain": MINH_DIR}
        for extra in ("path", "q", "id", "slug", "name"):
            if extra in qp:
                params[extra] = "secret.md" if extra == "path" else "x"
        try:
            resp = STAFF.get(path, params=params)
        except Exception as e:  # noqa: BLE001 - a crash is a finding, not a pass
            bad.append((path, f"{type(e).__name__}: {e}"))
            continue
        if resp.status_code not in (403, 404) or SECRET in resp.text:
            bad.append((path, resp.status_code))
    check(f"GET routes with a brain parameter refuse minh's brain to lan ({n} routes)", n > 20 and not bad)
    if bad:
        print("   ", bad[:30])


def test_resolve_brain_unit():
    lan = ou.get(LAN["id"])
    own = os.path.realpath(LAN_DIR)
    check("'' and 'brain' give the own brain", org_scope.resolve_brain(lan, "") == own
          and org_scope.resolve_brain(lan, "brain") == own)
    check("kho-chung read", org_scope.resolve_brain(lan, KHO_DIR) == os.path.realpath(KHO_DIR))
    check("kho-chung write refused", _denied(lambda: org_scope.resolve_brain(lan, KHO_DIR, write=True)))
    check("own write ok", org_scope.resolve_brain(lan, LAN_DIR, write=True) == own)
    adm = ou.first_admin()
    check("admin: anything (old behaviour)", org_scope.resolve_brain(adm, MINH_DIR) == MINH_DIR)
    check("visible_roots under lan", _with(lan, lambda: org_scope.visible_roots([LAN_DIR, MINH_DIR, KHO_DIR]))
          == [LAN_DIR, KHO_DIR])
    check("visible_roots under the admin", _with(adm, lambda: org_scope.visible_roots([LAN_DIR, MINH_DIR]))
          == [LAN_DIR, MINH_DIR])


# ---- rows looked up by id (review fix) ----
MINH_CL = None
ROWS = {}


def _ok(r):
    return r.status_code in (403, 404) and SECRET not in r.text


def setup_rows():
    """Rows of minh: a chat, a project, a Kanban job, a task of his own and a reminder; one chat in kho-chung."""
    global MINH_CL
    MINH_CL = login(client(), "minh", "minh-pass-123")
    store = main.get_store()
    sid = store.create_session(brain=main._brain_key(MINH_DIR), engine="cli", channel="web")
    store.append_message(sid, "user", f"chat {SECRET}")
    r = MINH_CL.post("/projects", data={"name": f"proj {SECRET}", "brain": "brain"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    store.set_project(sid, pid)
    tid = main.tasks_feature.enqueue(MINH_DIR, f"job {SECRET}", f"job {SECRET}")
    r = MINH_CL.post("/my-tasks", json={"brain": "brain", "title": f"todo {SECRET}"})
    assert r.status_code == 200 and r.json().get("ok"), r.text
    mt = r.json()["task"]["id"]
    tag = "tag-minh-1"
    d = main.my_tasks_feature.load(MINH_DIR)
    d["projects"].append({"id": tag, "name": f"tag {SECRET}"})
    main.my_tasks_feature.save(MINH_DIR, d)
    rid = "rem-minh-1"
    main.reminders_feature._save(MINH_DIR, {"reminders": [{"id": rid, "status": "pending", "text": f"rem {SECRET}",
                                                          "due_at": time.time() + 3600, "mode": "notify"}]})
    kho_sid = store.create_session(brain=main._brain_key(KHO_DIR), engine="cli", channel="web")
    store.append_message(kho_sid, "user", "kho chat")
    ROWS.update(session=sid, project=pid, kanban=tid, my_task=mt, my_tag=tag, reminder=rid, kho_session=kho_sid)


def _fill(path):
    out = path
    for name, val in (("{session_id}", ROWS["session"]), ("{project_id}", ROWS["project"]), ("{message_id}", "1"),
                      ("{file_id}", "x"), ("{link_id}", "x"), ("{note_id}", "x")):
        out = out.replace(name, val)
    return out


def test_by_id_path_routes():
    """Every /sessions/{id}... and /projects/{id}... route, every method, as lan with minh's ids."""
    bad, n = [], 0
    for r in moi_route(main.app):
        path = getattr(r, "path", "") or ""
        if not (path.startswith("/sessions/{session_id}") or path.startswith("/projects/{project_id}")):
            continue
        for m in sorted(getattr(r, "methods", None) or []):
            if m == "HEAD":
                continue
            n += 1
            resp = STAFF.request(m, _fill(path), data={"name": "x", "brain": "brain"})
            if not _ok(resp):
                bad.append((m, path, resp.status_code))
    check(f"by-id chat and project routes refuse minh's rows to lan ({n} calls)", n > 30 and not bad)
    if bad:
        print("   ", bad[:30])
    check("minh's chat still there after lan's attempts", main.get_store().get_session(ROWS["session"]) is not None
          and main.get_store().get_project(ROWS["project"]) is not None)
    r = STAFF.get("/sessions/does-not-exist")
    check("an unknown chat id answers like minh's: 404", r.status_code == 404)
    r = STAFF.get(f"/sessions/{ROWS['kho_session']}")
    check("a kho-chung chat is readable by staff", r.status_code == 200)
    r = STAFF.post(f"/sessions/{ROWS['kho_session']}/rename", data={"title": "x"})
    check("...but not writable without is_editor", r.status_code == 404)
    r = ADMIN.get(f"/sessions/{ROWS['session']}")
    check("admin cannot open minh's chat (spec 9.4: metadata only)", r.status_code == 404 and SECRET not in r.text)
    r = ADMIN.get(f"/projects/{ROWS['project']}")
    check("admin reads minh's project", r.status_code == 200)
    r = MINH_CL.get(f"/sessions/{ROWS['session']}")
    check("minh reads his own chat", r.status_code == 200 and SECRET in r.text)


def test_repos_admin_only():
    """C5: attaching GitHub repositories clones them with the install's token: admin-only, at the route and below."""
    import github_repos
    import asyncio
    calls = []
    saved = (github_repos.prepare, github_repos.seed_session, github_repos.seeded)
    github_repos.prepare = lambda *a, **k: calls.append(("prepare", a)) or list(a[2])
    github_repos.seed_session = lambda *a, **k: calls.append(("seed", a)) or {"attached": list(a[3])}
    github_repos.seeded = lambda sid: []
    try:
        lp = STAFF.post("/projects", data={"name": "lan repo proj", "brain": "brain"}).json()["id"]
        r = STAFF.post(f"/projects/{lp}/repos", data={"repos": "owner/private-repo"})
        check("C5: lan's POST /projects/{own}/repos is 403 and clones nothing", r.status_code == 403 and not calls)
        ap = ADMIN.post("/projects", data={"name": "admin repo proj", "brain": "brain"}).json()["id"]
        r = ADMIN.post(f"/projects/{ap}/repos", data={"repos": "owner/private-repo"})
        check("C5 control: the admin attaches a repo to a project", r.status_code == 200 and calls
              and calls[0][0] == "prepare")
        calls.clear()
        out = _with(ou.get(LAN["id"]), lambda: asyncio.run(main._repos_prepare("brain", [], ["owner/private-repo"])))
        check("C5: _repos_prepare refuses a staff caller", out[0] is None and out[1] is not None and not calls)
        # A chat of lan's in a project that carries a repo (a kho-chung project the admin set up, say): no clone.
        store = main.get_store()
        kp = ADMIN.post("/projects", data={"name": "kho repo proj", "brain": KHO_DIR}).json()["id"]
        store.set_project_repos(kp, ["owner/private-repo"])
        ksid = store.create_session(brain=main._brain_key(KHO_DIR), engine="cli", channel="web")
        store.set_project(ksid, kp)

        class _WS:
            async def send_text(self, _t):
                pass
        _with(ou.get(LAN["id"]), lambda: asyncio.run(main._seed_chat_repos(_WS(), store.get_session(ksid), KHO_DIR,
                                                                            None)))
        check("C5: a staff chat in a project with a repo clones nothing", not calls)
    finally:
        github_repos.prepare, github_repos.seed_session, github_repos.seeded = saved


def test_admin_metadata_only():
    """I2 (spec 9.4): the admin sees another person's chats as metadata (listed, with times), never their text: not
    by id, not in search, not in the list's title or preview, not over /ws, not as live events."""
    import asyncio
    sid = ROWS["session"]
    store = main.get_store()
    store.rename(sid, f"tieu de {SECRET}")
    for path in (f"/sessions/{sid}", f"/sessions/{sid}/messages", f"/sessions/{sid}/pins", f"/sessions/{sid}/assets"):
        r = ADMIN.get(path)
        check(f"I2: admin GET {path.replace(sid, '<minh>')} is 404, no text", r.status_code == 404
              and SECRET not in r.text)
    r = ADMIN.post(f"/sessions/{sid}/compact")
    check("I2: admin cannot act on minh's chat content (compact)", r.status_code == 404)
    r = ADMIN.get(f"/sessions/{sid}/meta")
    check("I2: admin GET /sessions/<minh>/meta answers (metadata) without the text",
          r.status_code == 200 and SECRET not in r.text)
    for params in ({"brain": MINH_DIR}, {}):
        r = ADMIN.get("/sessions", params=params)
        ids = {x["id"] for x in r.json().get("sessions") or []} if r.status_code == 200 else set()
        check(f"I2: admin's /sessions {sorted(params)} lists minh's chat, without its title or first message",
              sid in ids and SECRET not in r.text)
    r = ADMIN.get("/sessions/search", params={"q": SECRET, "brain": MINH_DIR})
    check("I2: admin's search in minh's brain finds nothing", r.status_code == 200 and SECRET not in r.text)
    r = MINH_CL.get(f"/sessions/{sid}")
    check("I2: minh still reads his own chat", r.status_code == 200 and SECRET in r.text)
    # Over /ws: a message naming minh's chat is refused, and live events of his chat never reach the admin's page.
    ws = _ScriptedWS([{"action": "stop", "session_id": sid}], ADMIN.cookies.get("javis_session"), tail=0.6)

    async def go():
        async def pub():
            await asyncio.sleep(0.3)
            await main._CHAT_RUNTIME.publish({"type": "stream", "session_id": sid, "content": f"live {SECRET}"})
            await main._CHAT_RUNTIME.publish({"type": "stream", "session_id": "admin-own-chat", "content": "own"})
        await asyncio.gather(main.websocket_endpoint(ws), pub())
    asyncio.run(go())
    check("I2: an admin /ws message naming minh's chat is refused",
          any(f.get("type") == "error" and f.get("session_id") == sid for f in ws.sent))
    sent = json.dumps(ws.sent)
    check("I2: the admin's page gets no live event of minh's chat, still its own",
          SECRET not in sent and "admin-own-chat" in sent)


def test_by_id_body_routes():
    """Every query/body route that names a row by id, as lan with minh's id (and the brain lan may name)."""
    ids = {"kanban": ROWS["kanban"], "my_task": ROWS["my_task"], "my_tag": ROWS["my_tag"],
           "reminder": ROWS["reminder"], "session": ROWS["session"]}
    bad = []
    for path, (kind, field, _req) in sorted(main._ORG_BODY_ROWS.items()):
        for brain in ("brain", ""):
            data = {field: ids[kind], "brain": brain, "from_brain": brain or "brain", "to_brain": "brain",
                    "status": "ready", "message": "x", "text": "x", "answer": "x", "decision": "accept"}
            if path == "/kanban/task/show":
                resp = STAFF.get(path, params={"id": ids[kind], "brain": brain})
            elif path.startswith("/my-tasks"):
                resp = STAFF.post(path, json=data)
            else:
                resp = STAFF.post(path, data=data)
            if not _ok(resp):
                bad.append((path, brain, resp.status_code, resp.text[:80]))
    check(f"by-id body routes refuse minh's rows to lan ({len(main._ORG_BODY_ROWS)} routes)", not bad)
    if bad:
        print("   ", bad[:30])
    t = main.tasks_feature.store.get_task(ROWS["kanban"])
    check("minh's job untouched", t and t.get("status") != "archived" and t.get("status") != "cancelled")
    check("minh's task and reminder untouched",
          any(x["id"] == ROWS["my_task"] for x in main.my_tasks_feature.load(MINH_DIR)["tasks"])
          and any(x["id"] == ROWS["reminder"] for x in main.reminders_feature._load(MINH_DIR)["reminders"]))
    r = STAFF.get("/kanban/task/show", params={"id": "nope", "brain": "brain"})
    check("an unknown job id answers like minh's: 404", r.status_code == 404)
    # lan's own rows keep working
    r = STAFF.post("/my-tasks", json={"brain": "brain", "title": "lan todo"})
    own = r.json()["task"]["id"]
    r = STAFF.post("/my-tasks/update", json={"brain": "brain", "id": own, "title": "lan todo 2"})
    check("lan updates her own task", r.status_code == 200 and r.json().get("ok") is True)
    lt = main.tasks_feature.enqueue(LAN_DIR, "lan job", "lan job")
    r = STAFF.get("/kanban/task/show", params={"id": lt, "brain": "brain"})
    check("lan opens her own job", r.status_code == 200 and r.json().get("ok") is True)
    r = STAFF.post("/kanban/task/delete", data={"id": lt, "brain": "brain"})
    check("lan archives her own job", r.status_code == 200 and r.json().get("ok") is True)
    r = ADMIN.get("/kanban/task/show", params={"id": ROWS["kanban"], "brain": MINH_DIR})
    check("admin opens minh's job", r.status_code == 200 and r.json().get("ok") is True)


def test_projects_listing_and_order():
    r = STAFF.post("/projects", data={"name": "lan proj", "brain": "brain"})
    lp = r.json()["id"]
    names = {p["id"] for p in STAFF.get("/projects").json()["projects"]}
    check("GET /projects as lan: hers, not minh's", lp in names and ROWS["project"] not in names)
    r = STAFF.get("/projects", params={"brain": MINH_DIR})
    check("GET /projects?brain=minh as lan: 403", r.status_code == 403)
    check("admin sees minh's project", ROWS["project"] in {p["id"] for p in ADMIN.get("/projects").json()["projects"]})
    r = STAFF.post("/projects/order", data={"brain": MINH_DIR, "order": json.dumps([ROWS["project"]])})
    check("POST /projects/order on minh's brain: 403", r.status_code == 403)
    r = STAFF.post(f"/sessions/{ROWS['session']}/project", data={"project_id": lp})
    check("lan cannot move minh's chat into her project", r.status_code == 404)
    r = STAFF.post("/sessions/fresh-lan-chat/project", data={"project_id": ROWS["project"], "brain": "brain"})
    check("lan cannot put a new chat into minh's project", r.status_code == 404)
    r = STAFF.post("/sessions/fresh-lan-chat/project", data={"project_id": lp, "brain": "brain"})
    check("a new chat of lan goes into her own project", r.status_code == 200)


def test_ws_by_id():
    with STAFF.websocket_connect("/ws") as s:
        hello = json.loads(s.receive_text())
        check("hello lists no chat of minh", all(x.get("session_id") != ROWS["session"] for x in hello.get("running") or []))
        s.send_text(json.dumps({"action": "stop", "session_id": ROWS["session"]}))
        got = None
        for _ in range(20):
            m = json.loads(s.receive_text())
            if m.get("type") == "error":
                got = m
                break
        check("/ws message naming minh's chat is refused", got is not None and got.get("session_id") == ROWS["session"])


def test_live_events_filtered():
    import asyncio
    import chat_runtime
    rt = chat_runtime.ChatRuntime()
    got = {"lan": [], "admin": []}

    async def go():
        async def w_lan(e):
            got["lan"].append(e)

        async def w_admin(e):
            got["admin"].append(e)
        rt.add_client("a", w_lan, can_see=lambda sid: sid == "lan-chat")
        rt.add_client("b", w_admin)
        await rt.publish({"type": "stream", "session_id": "minh-chat", "content": SECRET})
        await rt.publish({"type": "stream", "session_id": "lan-chat", "content": "hi"})
        await asyncio.sleep(0.05)
    asyncio.run(go())
    check("a page never gets another person's live chat", [e["session_id"] for e in got["lan"]] == ["lan-chat"])
    check("an admin page gets every chat", len(got["admin"]) == 2)


def test_query_body_conflict():
    """A route reads its id from the body; the guard must check every copy, not just the query string's."""
    lt = main.tasks_feature.enqueue(LAN_DIR, "lan job 2", "lan job 2")
    before = main.tasks_feature.store.get_task(ROWS["kanban"])
    for route in ("/kanban/task/followup", "/kanban/task/answer"):
        r = STAFF.post(route, params={"id": lt, "brain": ""}, data={"id": ROWS["kanban"], "brain": "", "text": "x",
                                                                    "answer": "x"})
        check(f"{route}: own id in the query, minh's in the body -> 404", r.status_code == 404)
    after = main.tasks_feature.store.get_task(ROWS["kanban"])
    check("minh's job unchanged", (after or {}).get("status") == (before or {}).get("status")
          and (after or {}).get("updated_at") == (before or {}).get("updated_at"))
    main.reminders_feature._save(LAN_DIR, {"reminders": [{"id": "rem-lan-1", "status": "pending", "text": "lan",
                                                         "due_at": time.time() + 3600, "mode": "notify"}]})
    r = STAFF.post("/reminders/stop", params={"id": "rem-lan-1"}, data={"id": ROWS["reminder"]})
    check("/reminders/stop: own id in the query, minh's in the body -> 404", r.status_code == 404)
    r = STAFF.post("/reminders/stop", data=[("id", "rem-lan-1"), ("id", ROWS["reminder"])])
    check("/reminders/stop: a repeated id field with minh's -> 404", r.status_code == 404)
    lp = STAFF.post("/projects", data={"name": "lan proj 2", "brain": "brain"}).json()["id"]
    store = main.get_store()
    own_sid = store.create_session(brain=main._brain_key(LAN_DIR), engine="cli", channel="web")
    r = STAFF.post(f"/sessions/{own_sid}/project", params={"project_id": lp}, data={"project_id": ROWS["project"]})
    check("/sessions/{own}/project: own project in the query, minh's in the body -> 404", r.status_code == 404
          and (store.get_session(own_sid) or {}).get("project_id") != ROWS["project"])
    r = STAFF.post("/my-tasks/update", params={"id": "x"}, json={"brain": "brain", "id": ROWS["my_task"], "title": "y"})
    check("/my-tasks/update: minh's id in the JSON body -> 404", r.status_code == 404)
    r = STAFF.post("/kanban/task/move", params={"brain": "brain"}, data={"id": ROWS["kanban"], "brain": MINH_DIR,
                                                                         "status": "ready"})
    check("/kanban/task/move: own brain in the query, minh's in the body -> 403", r.status_code == 403)


def test_cli_key_per_account():
    """/chat `session` is a CLI key in install-wide maps: in organization mode each account has its own."""
    seen = []
    orig = main._tg_answer

    async def stub(message, meta=None, **kw):
        key = (meta or {}).get("chat_id")
        seen.append((key, os.path.realpath(main._brain_root(main._tg_brain(key)))))
        return {"text": "ok", "files": []}
    main._tg_answer = stub
    try:
        r1 = STAFF.post("/chat", data={"message": "hi", "session": "shared", "brain": ""})
        r2 = MINH_CL.post("/chat", data={"message": "hi", "session": "shared", "brain": ""})
        check("lan and minh each get a turn", r1.status_code == 200 and r2.status_code == 200 and len(seen) == 2)
        if len(seen) == 2:
            check("the same session value is two keys", seen[0][0] != seen[1][0])
            check("lan's turn runs in lan's brain, minh's in minh's",
                  seen[0][1] == os.path.realpath(LAN_DIR) and seen[1][1] == os.path.realpath(MINH_DIR))
        with_user = _with(ou.get(LAN["id"]), lambda: main._cli_sess_key("shared"))
        main._TG_SID_MAP[with_user] = ROWS["session"]
        try:
            n = len(seen)
            r = STAFF.post("/chat", data={"message": "hi", "session": "shared", "brain": ""})
            check("a CLI key mapped to minh's chat -> 404, no turn", r.status_code == 404 and len(seen) == n)
        finally:
            main._TG_SID_MAP.pop(with_user, None)
        check("an admin's key is unchanged", _with(ou.first_admin(), lambda: main._cli_sess_key("shared")) == "cli:shared")
    finally:
        main._tg_answer = orig


class _ScriptedWS:
    def __init__(self, payloads, cookie, tail=1.5):
        self._payloads = [json.dumps(p) for p in payloads]
        self.cookies = {"javis_session": cookie}
        self.sent = []
        self._tail = tail
        self.client = None
        self.headers = {}

    async def accept(self):
        pass

    async def close(self, code=None):
        pass

    async def send_text(self, value):
        self.sent.append(json.loads(value))

    async def receive_text(self):
        import asyncio
        from fastapi import WebSocketDisconnect
        if self._payloads:
            return self._payloads.pop(0)
        await asyncio.sleep(self._tail)
        raise WebSocketDisconnect()


def test_ws_own_new_chat_live():
    """lan's own NEW chat over /ws in organization mode: the ack, the answer and turn_done reach her page."""
    import asyncio
    from types import SimpleNamespace
    import chat_runtime
    saved = {}

    def patch(obj, name, val):
        saved[(obj, name)] = getattr(obj, name)
        setattr(obj, name, val)

    async def nothing(*_a, **_k):
        return None

    async def no_compact(*_a, **_k):
        return False

    async def fake_stream(*_a, **_k):
        async def events():
            await asyncio.sleep(0.02)
            yield {"type": "text", "content": "answer for lan"}
        return events()
    async def fake_or(*_a, **_k):
        await asyncio.sleep(0.02)
        yield {"type": "text", "content": "answer for lan"}
    patch(main.engine, "openrouter_stream", fake_or)
    patch(main, "_CHAT_RUNTIME", chat_runtime.ChatRuntime())
    patch(main, "_chat_provider", lambda _cfg: ("openrouter", "api", "test-key", "test-model"))
    patch(main, "_reasoning_level", lambda _cfg: "off")
    patch(main, "build_system_prompt", lambda _brain, **_kw: "system")
    patch(main.channel_context, "build_channel_block", lambda *a, **k: "")
    patch(main, "claude_engine", lambda **_kw: SimpleNamespace(session_id=None))
    patch(main, "log_conversation", lambda *a, **k: None)
    patch(main.usage_store, "record", lambda *a, **k: None)
    patch(main, "_schedule_cancel_action", nothing)
    patch(main, "_api_stream_mcp", fake_stream)
    patch(main.compaction, "maybe_compact", no_compact)
    patch(main.learn_feature, "enqueue", nothing)
    try:
        ws = _ScriptedWS([{"message": "xin chao", "brain": "brain", "session_id": "lan-new-chat-1",
                           "client_msg_id": "c-lan-1"}], STAFF.cookies.get("javis_session"))
        asyncio.run(main.websocket_endpoint(ws))
    finally:
        for (obj, name), val in saved.items():
            setattr(obj, name, val)
    mine = [f for f in ws.sent if f.get("session_id") == "lan-new-chat-1"]
    kinds = [f.get("type") for f in mine]
    check(f"lan's new chat: chat_ack, the answer and turn_done reach her page ({kinds})",
          "chat_ack" in kinds and "turn_done" in kinds
          and any(f.get("type") in ("stream", "response") and "answer for lan" in str(f.get("content") or "")
                  for f in mine))
    row = main.get_store().get_session("lan-new-chat-1")
    check("...and the chat is stored in lan's brain", row is not None
          and os.path.realpath(main._brain_root_legacy(row.get("brain"))) == os.path.realpath(LAN_DIR))


def _with(user, fn):
    tok = org_scope.CURRENT.set(user)
    try:
        return fn()
    finally:
        org_scope.CURRENT.reset(tok)


test_personal_unchanged()
setup_org()
for fn in (test_own_brain_ok, test_brain_spellings_denied, test_brain_file_route_open, test_kho_chung_read_only_for_staff,
           test_listings_filtered, test_admin_unrestricted, test_generated_brain_routes, test_resolve_brain_unit,
           setup_rows, test_by_id_path_routes, test_by_id_body_routes, test_projects_listing_and_order, test_ws_by_id,
           test_live_events_filtered, test_query_body_conflict, test_cli_key_per_account, test_ws_own_new_chat_live,
           test_repos_admin_only, test_admin_metadata_only):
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
