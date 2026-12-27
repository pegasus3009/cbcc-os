"""Repo Library routes: the "Repo Library" tab of the Civi Store page.

    GET  /repo-library            the library (cached 6 h) plus this machine's saved list
    GET  /repo-library/readme     README text of one library repo (?id=owner/repo)
    POST /repo-library/save       {id, saved, note}: bookmark a repo with a private note
    POST /repo-library/attach     {id, brain}: attach the repo as a tool (MCP or skill)

Same rule as the pack routes: a REAL session is required (`has_session`), never an API token,
because attaching runs or adds third-party code to this machine.

Attaching is always OFF until the user turns it on
--------------------------------------------------
- MCP: added as a custom connection with permission `readonly`, then switched off. The user
  reviews it on the MCP page, turns it on, and raises the permission if they trust it.
- Skill: the skill folder is copied from the repo's ZIP into `<brain>/skills/.disabled/<slug>`,
  the folder Civi already uses for a skill that is off. The user reads it on the Skills page
  and turns it on.
Nothing is ever overwritten: an existing connection name or skill folder is an error.
"""
from __future__ import annotations

import io
import shutil
import tempfile
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import localefmt
import repo_library

MAX_ZIP = 25 * 1024 * 1024
MAX_SKILL_FILES = 60
MAX_SKILL_BYTES = 2 * 1024 * 1024
SKILL_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


@dataclass
class RepoLibraryDeps:
    has_session: Callable[[Request], bool]
    brain_root: Callable[[str], str]
    add_mcp: Callable[[dict], str]          # mcp_store.add_server
    toggle_mcp: Callable[[str], object]     # mcp_store.toggle_server
    list_mcp: Callable[[], list]            # mcp_store.list_servers
    refresh_hub: Callable[[], object]       # hub cache + Codex profile
    skills_changed: Callable[[str], object]  # mirror skills for the brain root


_DEPS: RepoLibraryDeps | None = None


def _deny():
    return JSONResponse({"ok": False, "error": localefmt.chu("Cần đăng nhập vào Civi để dùng Thư viện Repo.",
                                                             "Sign in to Civi to use the Repo Library.")},
                        status_code=401)


def _bad(msg_vi: str, msg_en: str, status: int = 400):
    return JSONResponse({"ok": False, "error": localefmt.chu(msg_vi, msg_en)}, status_code=status)


def skill_slug(path: str) -> str:
    base = path.rstrip("/").split("/")[-1].lower()
    base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-")[:60]
    return base if SKILL_SLUG.match(base or "") else ""


def extract_skill(zip_bytes: bytes, skill_path: str, dest: Path) -> int:
    """Copy one skill folder out of a GitHub ZIP into `dest`. Returns the file count.

    GitHub ZIPs hold one top folder (`<repo>-<branch>/`), so the skill sits at
    `<top>/<skill_path>/`. Only regular files under that folder are copied, with every path
    re-checked: no absolute paths, no `..`, caps on count and size."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = [i for i in zf.infolist() if not i.is_dir()]
        tops = {n.filename.split("/", 1)[0] for n in names}
        if len(tops) != 1:
            raise ValueError(localefmt.chu("Tệp ZIP không đúng dạng của GitHub", "Not a GitHub ZIP"))
        prefix = f"{tops.pop()}/{skill_path.strip('/')}/"
        picked = [i for i in names if i.filename.startswith(prefix)]
        if not any(i.filename == prefix + "SKILL.md" for i in picked):
            raise ValueError(localefmt.chu("Không thấy SKILL.md ở đường dẫn thư viện khai",
                                           "No SKILL.md at the path the library gives"))
        if len(picked) > MAX_SKILL_FILES or sum(i.file_size for i in picked) > MAX_SKILL_BYTES:
            raise ValueError(localefmt.chu("Skill quá lớn để gắn tự động", "Skill too large to attach"))
        # Written next to `dest` first and moved into place at the end, so a corrupt entry or a
        # file name this disk refuses leaves nothing half-copied behind to block the next try.
        dest.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".attach-", dir=dest.parent))
        try:
            _copy_picked(zf, picked, prefix, work)
            work.rename(dest)
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise
        return len(picked)


def _copy_picked(zf: zipfile.ZipFile, picked: list, prefix: str, dest: Path) -> None:
    root = dest.resolve()
    for i in picked:
        rel = i.filename[len(prefix):]
        parts = rel.split("/")
        if not rel or rel.startswith("/") or ".." in parts or "\\" in rel or (i.external_attr >> 28) == 0xA:
            continue  # unsafe name or a symlink: skip it
        out = (dest / rel).resolve()
        if root not in out.parents:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(zf.read(i))


def _make_router() -> APIRouter:
    router = APIRouter()

    @router.post("/repo-library/bloodshot")
    async def bloodshot_scene(request: Request, scene: str):
        from fastapi.responses import Response
        import bloodshot_video
        if not _DEPS.has_session(request):
            return _deny()
        if request.headers.get("x-civi-video") != "1" or scene not in bloodshot_video.SCENES:
            return _bad("Cảnh không hợp lệ.", "Invalid scene.")
        try:
            data = await bloodshot_video.render(scene)
        except BlockingIOError:
            return _bad("Đang dựng cảnh khác.", "Renderer busy.", 409)
        except (OSError, RuntimeError, TimeoutError):
            return _bad("Kiểm tra Bloodshot, Vulkan và FFmpeg.", "Check Bloodshot, Vulkan and FFmpeg.", 503)
        return Response(data, media_type="video/mp4")

    @router.get("/repo-library")
    async def repo_library_list(request: Request, refresh: int = 0):
        if not _DEPS.has_session(request):
            return _deny()
        return await repo_library.get(refresh=bool(refresh))

    @router.get("/repo-library/readme")
    async def repo_library_readme(request: Request, id: str = ""):
        if not _DEPS.has_session(request):
            return _deny()
        try:
            text = await repo_library.readme(id)
        except LookupError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=404)
        except Exception as e:  # network: say so, the page keeps the GitHub link
            return JSONResponse({"ok": False, "error": str(e) or type(e).__name__}, status_code=502)
        return {"ok": True, "id": id, "text": text}

    @router.post("/repo-library/save")
    async def repo_library_save(request: Request):
        if not _DEPS.has_session(request):
            return _deny()
        d = await request.json()
        try:
            saved = repo_library.save(str(d.get("id") or ""), bool(d.get("saved", True)), str(d.get("note") or ""))
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
        return {"ok": True, "saved": saved}

    @router.post("/repo-library/attach")
    async def repo_library_attach(request: Request):
        if not _DEPS.has_session(request):
            return _deny()
        d = await request.json()
        repo = repo_library.find(str(d.get("id") or ""))
        if not repo:
            return _bad("Repo không có trong thư viện", "Repo is not in the library", 404)
        how = repo.get("gan") or {}
        if how.get("kieu") == "mcp":
            return _attach_mcp(repo, how)
        if how.get("kieu") == "skill":
            return await _attach_skill(repo, how, str(d.get("brain") or "brain"))
        return _bad("Repo này chưa có cách gắn thành công cụ", "This repo has no attach recipe")

    return router


def _attach_mcp(repo: dict, how: dict):
    name = "repo-" + how["ten"]
    if any((s.get("name") or s.get("label")) == name for s in _DEPS.list_mcp()):
        return _bad(f"Đã có kết nối tên {name}", f"A connection named {name} already exists", 409)
    if how.get("lenh"):
        data = {"name": name, "transport": "stdio", "command": how["lenh"], "args": list(how["doi_so"]),
                "auth": "env", "env": dict(how.get("env") or {}), "url": "", "perm": "readonly"}
    else:
        data = {"name": name, "url": how["url"], "auth": "header", "headers": {}, "perm": "readonly"}
    sid = _DEPS.add_mcp(data)
    if not sid:
        return _bad("Không thêm được kết nối", "Could not add the connection", 500)
    # add_server saves new connections switched ON. Switch it OFF: the user turns it on after
    # reading what it is.
    if _DEPS.toggle_mcp(sid) is not False:
        _DEPS.toggle_mcp(sid)
    _DEPS.refresh_hub()
    return {"ok": True, "kind": "mcp", "id": sid, "name": name, "enabled": False, "perm": "readonly"}


async def _attach_skill(repo: dict, how: dict, brain: str):
    slug = skill_slug(how["duong_dan"])
    if not slug:
        return _bad("Tên skill không hợp lệ", "Invalid skill name")
    root = Path(_DEPS.brain_root(brain) or "")
    if not str(root) or not root.is_dir():
        return _bad("Không tìm thấy bộ não", "Brain not found", 404)
    base = root / "skills"
    if (base / slug).exists() or (base / ".disabled" / slug).exists():
        return _bad(f"Đã có skill {slug}", f"Skill {slug} already exists", 409)
    import packs_fetch
    try:
        raw = await packs_fetch.tai(repo["zip"], tran=MAX_ZIP)
        n = extract_skill(raw, how["duong_dan"], base / ".disabled" / slug)
    except FileExistsError:
        return _bad(f"Đã có skill {slug}", f"Skill {slug} already exists", 409)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e) or type(e).__name__}, status_code=502)
    _DEPS.skills_changed(str(root))
    return {"ok": True, "kind": "skill", "slug": slug, "files": n, "enabled": False}


def register(app, deps: RepoLibraryDeps):
    """Mounted right after the pack routes in main.py (same family; route_table.json locks order)."""
    global _DEPS
    _DEPS = deps
    router = _make_router()
    app.include_router(router)
    return router
