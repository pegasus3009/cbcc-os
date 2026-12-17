"""Organization mode, task 4: per-user brain scoping (server/org_scope.py) at the brain resolver.

    python tests/run.py org_scope                       (no network)

A staff or viewer account uses only its own brain (read and write) and kho-chung (read; write only when is_editor).
Any other brain, under any spelling, is a 403 and an `org_brain_denied` entry in the security log. Listings that walk
every brain show only the caller's. An admin is unrestricted, and personal mode keeps the old resolver.
"""
from _paths import ROOT, SERVER, moi_route  # noqa: E402,F401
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
    check("admin search still finds minh's chat", r.status_code == 200 and r.json()["results"])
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


def _with(user, fn):
    tok = org_scope.CURRENT.set(user)
    try:
        return fn()
    finally:
        org_scope.CURRENT.reset(tok)


test_personal_unchanged()
setup_org()
for fn in (test_own_brain_ok, test_brain_spellings_denied, test_brain_file_route_open, test_kho_chung_read_only_for_staff,
           test_listings_filtered, test_admin_unrestricted, test_generated_brain_routes, test_resolve_brain_unit):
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
