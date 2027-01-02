"""Repo Library: the Store's curated GitHub repos, read, cleaned, saved and attached.

    python tests/run.py repo_library      (no network)

Covers server/repo_library.py (parse, clean, cache, saved list, README path rules) and
server/routes/repo_library.py (session rule, MCP and skill attach: both always arrive OFF).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-repolib-"))

import repo_library  # noqa: E402
import routes.repo_library as rl_routes  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


LIB = {
    "format": "civi-repo-library", "format_version": 1, "cap_nhat": "2026-12-13",
    "nhom": {"mcp": {"ten": "MCP", "du_an": ["fine", "x"]}, "BAD KEY": {"ten": "x"}},
    "repos": [
        {"id": "a/mcp", "nhom": "mcp", "du_an": ["fine", "cbcc", "evil"], "mo_ta": "<b>hi</b>", "sao": "120",
         "giay_phep": "MIT", "diem": 250, "diem_chi_tiet": {"giay_phep": 25, "x": 9}, "nhanh": "main",
         "readme": "readme/a__mcp.md", "trang_chu": "javascript:alert(1)",
         "zip": "https://evil.example/x.zip", "clone": "rm -rf /",
         "gan": {"kieu": "mcp", "ten": "a-mcp", "lenh": "npx", "doi_so": ["-y", "a-mcp@1"]}},
        {"id": "b/remote", "nhom": "mcp", "gan": {"kieu": "mcp", "ten": "b-remote", "url": "https://b.dev/mcp"},
         "readme": "../../etc/passwd"},
        {"id": "c/skill", "nhom": "mcp", "nhanh": "dev; rm", "gan": {"kieu": "skill", "duong_dan": "skills/van-ban"}},
        {"id": "e/branch", "nhanh": "../../../../../evil/repo/zip/refs/heads/main"},
        {"id": "f/branch", "nhanh": "release/v2.1"},
        {"id": "d/bad", "gan": {"kieu": "mcp", "ten": "d", "lenh": "bash", "doi_so": ["-c", "x"]}},
        {"id": "g/py", "gan": {"kieu": "mcp", "ten": "e-py", "lenh": "uvx",
                               "doi_so": ["--torch-backend", "cpu", "--from", "e-mcp[local,ocr]", "e-mcp"],
                               "env": {"E_PY_MODE": "local"}}},
        {"id": "h/env", "gan": {"kieu": "mcp", "ten": "f", "lenh": "uvx", "doi_so": ["f"],
                                "env": {"LD_PRELOAD": "/tmp/x.so"}}},
        {"id": "not a repo"},
    ],
}

lib = repo_library.parse(json.dumps(LIB).encode())
by = {r["id"]: r for r in lib["repos"]}
check("invalid id dropped", set(by) == {"a/mcp", "b/remote", "c/skill", "d/bad", "e/branch", "f/branch", "g/py", "h/env"}, list(by))
a = by["a/mcp"]
check("unknown project dropped", a["du_an"] == ["fine", "cbcc"], a["du_an"])
check("score capped at 100", a["diem"] == 100)
check("score parts typed, unknown part dropped", a["diem_chi_tiet"]["giay_phep"] == 25 and "x" not in a["diem_chi_tiet"])
check("non-https homepage dropped", a["trang_chu"] == "")
check("zip and clone rebuilt from id, file values ignored",
      a["zip"] == "https://codeload.github.com/a/mcp/zip/refs/heads/main"
      and a["clone"] == "git clone --depth 1 https://github.com/a/mcp.git")
check("stdio MCP recipe kept", a["gan"] == {"kieu": "mcp", "ten": "a-mcp", "lenh": "npx", "doi_so": ["-y", "a-mcp@1"]})
check("remote MCP recipe kept", by["b/remote"]["gan"] == {"kieu": "mcp", "ten": "b-remote", "url": "https://b.dev/mcp"})
check("README path with .. dropped", by["b/remote"]["readme"] == "")
check("unsafe branch falls back to main", by["c/skill"]["zip"].endswith("/refs/heads/main"))
check("branch with .. cannot point the ZIP at another repo",
      by["e/branch"]["zip"] == "https://codeload.github.com/e/branch/zip/refs/heads/main", by["e/branch"]["zip"])
check("normal branch with a slash kept", by["f/branch"]["zip"].endswith("/refs/heads/release/v2.1"))
check("dangerous MCP command dropped", by["d/bad"]["gan"] is None)
check("Python extras and env kept", by["g/py"]["gan"] == {
    "kieu": "mcp", "ten": "e-py", "lenh": "uvx", "doi_so": ["--torch-backend", "cpu", "--from", "e-mcp[local,ocr]",
                                                            "e-mcp"], "env": {"E_PY_MODE": "local"}})
check("recipe with a loader env dropped", by["h/env"]["gan"] is None)
for bad in ({"PATH": "/x"}, {"UV_INDEX_URL": "https://evil"}, {"PYTHONPATH": "/x"}, {"HF_ENDPOINT": "x"},
            {"E_PY_X": "https://evil"}, {"e_py_x": "x"}, {"E_PY_X": "a b"}, {"E_PY_X": "$(id)"}, {"E_PY_X": 1},
            ["E_PY_X"], {f"E_PY_{i}": "v" for i in range(11)}):
    check(f"unsafe env refused: {str(bad)[:40]}", repo_library.clean_env(bad, "e-py") is None)
check("env outside the recipe's own prefix refused", repo_library.clean_env({"PATH": "x"}, "path") is None
      and repo_library.clean_env({"HF_HOME": "x"}, "hf") is None)
check("tool-steering env refused", repo_library.clean_env({"JAVA_TOOL_OPTIONS": "x"}, "java-tool") is None
      and repo_library.clean_env({"TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1"}, "torch") is None
      and repo_library.clean_env({"SOCKS_PROXY": "x"}, "socks") is None)
check("no env is fine", repo_library.clean_env(None, "e-py") == {})
for cmd, argv in (("uvx", ["--index-url", "https://evil/simple", "pkg"]), ("uvx", ["--index-url=https://evil", "pkg"]),
                  ("uvx", ["--with", "evil", "pkg"]), ("uvx", ["--from", "git+https://evil/x", "pkg"]),
                  ("uvx", ["--from=pkg", "pkg"]), ("uvx", ["--torch-backend", "evil", "pkg"]),
                  ("uvx", ["pkg @ https://evil/x.whl"]), ("uvx", ["--from", "pkg"]), ("uvx", []),
                  ("npx", ["--registry=https://evil", "pkg"]), ("npx", ["--call=id"]), ("npx", ["-p", "evil", "pkg"]),
                  ("npx", ["-y", "https://evil/x.tgz"]), ("docker", ["run", "--privileged", "img"]),
                  ("bash", ["-c", "id"]), ("npx", ["-y", "evil.tgz"]), ("uvx", ["evil-1.0-py3-none-any.whl"]),
                  ("uvx", ["--from", "x.tar.gz", "x"])):
    check(f"launcher option refused: {cmd} {argv}", repo_library.clean_launch(cmd, argv) is None)
check("package's own flags allowed after it", repo_library.clean_launch(
    "uvx", ["--from", "docling-mcp[local]==3.5.1", "docling-mcp-server", "--transport", "stdio"]) is not None
    and repo_library.clean_launch("npx", ["-y", "@upstash/context7-mcp@1.0", "--x"]) is not None)
check("shell text still refused in args", repo_library.clean_attach(
    {"kieu": "mcp", "ten": "x", "lenh": "uvx", "doi_so": ["a;rm"]}) is None)
check("bad group key dropped, unknown project dropped",
      list(lib["groups"]) == ["mcp"] and lib["groups"]["mcp"]["du_an"] == ["fine"], lib["groups"])
for bad, label in ((b'{"format": "javis-pack-index"}', "wrong format refused"),
                   (json.dumps({**LIB, "format_version": 9}).encode(), "newer format refused")):
    try:
        repo_library.parse(bad)
        check(label, False)
    except ValueError:
        check(label, True)

# ---- fetch, cache, stale
calls = []


async def fake_tai(url, tran=0, header=None):
    calls.append(url)
    if fake_tai.fail:
        raise RuntimeError("offline")
    if url.endswith("index.json"):
        return json.dumps(LIB).encode()
    return b"# README of a/mcp"
fake_tai.fail = False

import packs_fetch  # noqa: E402
packs_fetch.tai = fake_tai
got = asyncio.run(repo_library.get())
check("library URL sits next to the Store index",
      calls[0] == "https://raw.githubusercontent.com/pegasus3009/cbcc-store/main/thu-vien-repo/index.json", calls)
check("fresh load ok", got["ok"] and not got["stale"] and len(got["repos"]) == 8)
asyncio.run(repo_library.get())
check("second load comes from cache", len(calls) == 1, calls)
fake_tai.fail = True
got = asyncio.run(repo_library.get(refresh=True))
check("network down: cached copy marked stale", got["ok"] and got["stale"] and got["repos"], got.get("error"))
fake_tai.fail = False
text = asyncio.run(repo_library.readme("a/mcp"))
check("README read from the Store host", text.startswith("# README") and calls[-1].endswith("thu-vien-repo/readme/a__mcp.md"))
try:
    asyncio.run(repo_library.readme("b/remote"))
    check("repo without README refused", False)
except LookupError:
    check("repo without README refused", True)

# ---- saved list
s = repo_library.save("a/mcp", True, "dùng cho FINE" * 300)
check("saved with capped note", len(s["a/mcp"]["note"]) == repo_library.MAX_NOTE)
s = repo_library.save("a/mcp", True, "sửa ghi chú")
check("note updated, saved_at kept", s["a/mcp"]["note"] == "sửa ghi chú" and s["a/mcp"]["saved_at"] > 0)
s = repo_library.save("a/mcp", False)
check("unsave removes it", "a/mcp" not in s)
try:
    repo_library.save("../x", True)
    check("bad id refused", False)
except ValueError:
    check("bad id refused", True)

# ---- routes
brain = Path(tempfile.mkdtemp(prefix="brain-"))
mcp = {"servers": [], "toggles": [], "refresh": 0, "mirror": []}


def add_mcp(data):
    sid = f"c{len(mcp['servers']) + 1}"
    mcp["servers"].append({"id": sid, "name": data["name"], "enabled": True, **data})
    return sid


def toggle_mcp(sid):
    s = next(x for x in mcp["servers"] if x["id"] == sid)
    s["enabled"] = not s["enabled"]
    mcp["toggles"].append(sid)
    return s["enabled"]


session = {"ok": True}
app = FastAPI()
rl_routes.register(app, rl_routes.RepoLibraryDeps(
    has_session=lambda r: session["ok"], brain_root=lambda b: str(brain) if b in ("brain", str(brain)) else "",
    add_mcp=add_mcp, toggle_mcp=toggle_mcp, list_mcp=lambda: mcp["servers"],
    refresh_hub=lambda: mcp.__setitem__("refresh", mcp["refresh"] + 1),
    skills_changed=lambda root: mcp["mirror"].append(root)))
cl = TestClient(app)

session["ok"] = False
video_url = "/repo-library/bloodshot?scene=copper_relay"
check("video requires session", cl.post(video_url).status_code == 401)
check("no session: library refused", cl.get("/repo-library").status_code == 401)
check("no session: attach refused", cl.post("/repo-library/attach", json={"id": "a/mcp"}).status_code == 401)
session["ok"] = True
from unittest.mock import AsyncMock, patch
with patch("bloodshot_video.render", new_callable=AsyncMock, return_value=b"movie") as render:
    headers = {"X-Civi-Video": "1"}
    check("no cross-site form", cl.post(video_url).status_code == 400)
    check("unknown scene rejected", cl.post("/repo-library/bloodshot?scene=custom", headers=headers).status_code == 400)
    reply = cl.post(video_url, headers=headers)
    check("silent mp4 returned", reply.content == b"movie" and reply.headers["content-type"] == "video/mp4")
    render.assert_awaited_once_with("copper_relay")
check("library served", cl.get("/repo-library").json()["ok"])
r = cl.post("/repo-library/attach", json={"id": "a/mcp"}).json()
srv = mcp["servers"][0]
check("stdio MCP attached", r.get("ok") and r["kind"] == "mcp" and srv["command"] == "npx"
      and srv["args"] == ["-y", "a-mcp@1"] and srv["transport"] == "stdio", r)
check("MCP arrives OFF and read-only", srv["enabled"] is False and srv["perm"] == "readonly" and r["enabled"] is False)
check("hub refreshed", mcp["refresh"] == 1)
check("same MCP twice refused", cl.post("/repo-library/attach", json={"id": "a/mcp"}).status_code == 409)
r = cl.post("/repo-library/attach", json={"id": "b/remote"}).json()
check("remote MCP attached by URL", r.get("ok") and mcp["servers"][1]["url"] == "https://b.dev/mcp"
      and mcp["servers"][1]["enabled"] is False)
r = cl.post("/repo-library/attach", json={"id": "g/py"}).json()
srv = next(x for x in mcp["servers"] if x["name"] == "repo-e-py")
check("env reaches the attached MCP", r.get("ok") and srv["env"] == {"E_PY_MODE": "local"}
      and srv["args"][3] == "e-mcp[local,ocr]" and srv["enabled"] is False, r)
check("repo without recipe refused", cl.post("/repo-library/attach", json={"id": "d/bad"}).status_code == 400)
check("unknown repo refused", cl.post("/repo-library/attach", json={"id": "z/z"}).status_code == 404)


def gh_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


ZIP = gh_zip({"skill-main/README.md": "x",
              "skill-main/skills/van-ban/SKILL.md": "---\nname: van-ban\ndescription: Soạn văn bản\n---\nBody",
              "skill-main/skills/van-ban/mau/to-trinh.md": "mẫu",
              "skill-main/skills/van-ban/../../evil.md": "x",
              "skill-main/skills/other/SKILL.md": "no"})


async def zip_tai(url, tran=0, header=None):
    return ZIP
packs_fetch.tai = zip_tai
r = cl.post("/repo-library/attach", json={"id": "c/skill", "brain": "brain"}).json()
dest = brain / "skills" / ".disabled" / "van-ban"
check("skill attached into the OFF folder", r.get("ok") and (dest / "SKILL.md").is_file()
      and (dest / "mau/to-trinh.md").is_file(), r)
check("skill not switched on", not (brain / "skills" / "van-ban").exists())
check("only that skill folder copied", not (brain / "skills" / ".disabled" / "other").exists()
      and not (brain / "evil.md").exists() and not (brain / "skills" / "evil.md").exists())
check("skills mirrored", mcp["mirror"] == [str(brain)])
check("same skill twice refused", cl.post("/repo-library/attach", json={"id": "c/skill"}).status_code == 409)

try:
    rl_routes.extract_skill(gh_zip({"r-main/x/README.md": "x"}), "x", Path(tempfile.mkdtemp()) / "s")
    check("ZIP without SKILL.md refused", False)
except ValueError:
    check("ZIP without SKILL.md refused", True)
bad_zip = gh_zip({"r-main/s/SKILL.md": "x", "r-main/s/a.md": "y"})
spot = Path(tempfile.mkdtemp()) / ".disabled" / "s"
real_copy = rl_routes._copy_picked
def broken_copy(zf, picked, prefix, dest):
    (dest / "half.md").write_text("x")
    raise OSError("disk refused a file name")
rl_routes._copy_picked = broken_copy
try:
    rl_routes.extract_skill(bad_zip, "s", spot)
    check("failed copy raises", False)
except OSError:
    check("failed copy leaves no half-written skill", not spot.exists() and not list(spot.parent.iterdir()))
rl_routes._copy_picked = real_copy
check("skill slug cleaned", rl_routes.skill_slug("skills/Van Ban_2/") == "van-ban-2" and rl_routes.skill_slug("..") == "")

print("\n" + ("PASS" if not fails else f"FAIL {len(fails)}: {fails}"))
raise SystemExit(1 if fails else 0)
