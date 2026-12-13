"""Repo Library: the Civi Store's curated list of GitHub repos worth building on.

What it is
----------
The Store publishes `thu-vien-repo/index.json` next to its pack catalog (format
`civi-repo-library`): repos the Store Admin approved, with the GitHub facts (description,
stars, licence, last push), a fit score, the Admin's note and, for some, how to attach the
repo as a tool (an MCP server or a skill). A daily job in the Store repo refreshes it.

This module reads that file the same way `packs_store` reads the pack catalog: fetched on
the SERVER through `packs_fetch.tai` (HTTPS only, no private addresses), cached for six
hours, and when the network fails the cached copy is served with `stale=True`.

The library is UNTRUSTED DATA. Every field is typed and length-capped in `_clean`, and the
dashboard renders it as text. README files are returned as plain text for the same reason.

Per-machine state
-----------------
The owner can save a repo to "My list" with a private note. That lives in
`STATE_DIR/repo-library-saved.json` on this machine only: it is a bookmark, not a copy of
the code. Downloading the code is the ZIP link or the `git clone` line, both straight from
GitHub.
"""
from __future__ import annotations

import json
import re
import time
from urllib.parse import urljoin, urlparse

from config import STATE_DIR
import localefmt

CACHE = STATE_DIR / "repo-library-cache.json"
SAVED = STATE_DIR / "repo-library-saved.json"
TTL = 6 * 3600
FORMAT = "civi-repo-library"
FORMAT_VERSION = 1
LIBRARY_PATH = "thu-vien-repo/index.json"
MAX_REPOS = 1000
MAX_INDEX = 4 * 1024 * 1024
MAX_README = 64 * 1024
MAX_NOTE = 2000
SAFE_BRANCH = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}(/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}){0,5}$")
# No part may start with a dot, so "..", "./x" never reach a path or a URL built from the id.
REPO_ID = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}$")
# Arguments handed to the MCP server itself, after the package (`--transport stdio`). The command runs from an argv
# list, never through a shell; `[`, `]` and `,` appear in Python extras.
SAFE_ARG = re.compile(r"^[A-Za-z0-9@/._:=+,\[\]-]{1,200}$")
# What runs is decided by the launcher's own options and the package name, so those are checked by shape, not by
# characters: a flag such as `--index-url`, `--with`, `--from git+...` or `--registry` would fetch other code than the
# package the card names. Only the options below may come before the package.
# A name ending like a file (`x.whl`, `x.tgz`) makes uvx / npx read a local file instead of the registry.
_NOT_FILE = r"(?!.*\.(whl|tgz|tar|tar\.gz|tar\.bz2|zip|egg)$)"
PY_PKG = re.compile(r"^" + _NOT_FILE + r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}(\[[a-z0-9_-]{1,30}(,[a-z0-9_-]{1,30}){0,5}\])?"
                    r"((==|@)[A-Za-z0-9._+-]{1,40})?$")
NPM_PKG = re.compile(r"^" + _NOT_FILE + r"(@[a-z0-9][a-z0-9._-]{0,99}/)?[a-z0-9][a-z0-9._-]{0,99}(@[A-Za-z0-9._+-]{1,40})?$")
EXE_NAME = re.compile(r"^" + _NOT_FILE + r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
UVX_OPTIONS = {"--torch-backend": re.compile(r"^(cpu|auto|cu[0-9]{2,3}|rocm[0-9.]{1,5})$"),
               "--python": re.compile(r"^3\.[0-9]{1,2}$"),
               "--from": PY_PKG}
# Environment for an attached MCP: only the package's own settings, named after the recipe (`DOCLING_...` for
# `docling`), with a plain value. The list below is a second fence for a recipe named like a system variable.
ENV_VALUE = re.compile(r"^[A-Za-z0-9._-]{0,64}$")
ENV_BLOCKED = ("PATH", "HOME", "SHELL", "ENV", "BASH_ENV", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
               "REQUESTS_CA_BUNDLE")
ENV_BLOCKED_PREFIX = ("LD_", "DYLD_", "PYTHON", "NODE_", "NPM_", "UV_", "PIP_", "SSL_", "CURL_", "GIT_", "JAVIS_",
                      "DOCKER_", "HF_", "OPENSSL_", "XDG_", "JAVA_", "TORCH_", "GCONV", "MALLOC_", "GLIBC_")
ENV_BLOCKED_PART = ("PRELOAD", "OPTIONS", "_PROXY")
MCP_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
PROJECTS = ("fine", "cbcc")
SCORE_PARTS = ("giay_phep", "do_moi", "pho_bien", "hop_bo_may", "tieng_viet")


def _text(v, cap: int = 120) -> str:
    return v[:cap] if isinstance(v, str) else ""


def _int(v) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _https(v, host: str = "") -> str:
    """An https URL, optionally pinned to one host; anything else becomes empty."""
    s = _text(v, 400)
    p = urlparse(s)
    if p.scheme != "https" or not p.hostname or p.username or p.password:
        return ""
    if host and p.hostname != host:
        return ""
    return s


def clean_env(e, name: str) -> dict | None:
    """The recipe's environment, or None when any entry is unsafe (the whole recipe is then dropped: running it
    without a setting it needs would only fail later, in a less readable way)."""
    if e is None:
        return {}
    if not isinstance(e, dict) or len(e) > 10:
        return None
    prefix = re.sub(r"[^A-Z0-9]", "_", name.upper()) + "_"
    out = {}
    for k, v in e.items():
        if not (isinstance(k, str) and re.match(r"^[A-Z0-9_]{1,64}$", k) and k.startswith(prefix)
                and isinstance(v, str) and ENV_VALUE.match(v)):
            return None
        if k in ENV_BLOCKED or k.startswith(ENV_BLOCKED_PREFIX) or any(x in k for x in ENV_BLOCKED_PART):
            return None
        out[k] = v
    return out


def clean_launch(cmd, args) -> list | None:
    """The argv after `npx` / `uvx`, or None when it could run anything but the package it names."""
    if not isinstance(args, list) or not 1 <= len(args) <= 20 or not all(isinstance(x, str) for x in args):
        return None
    i = 0
    if cmd == "npx":
        while i < len(args) and args[i] in ("-y", "--yes"):
            i += 1
        if i >= len(args) or not NPM_PKG.match(args[i]):
            return None
    elif cmd == "uvx":
        has_from = False
        while i < len(args) and args[i].startswith("-"):
            check = UVX_OPTIONS.get(args[i])
            if not check or i + 1 >= len(args) or not check.match(args[i + 1]):
                return None
            has_from = has_from or args[i] == "--from"
            i += 2
        if i >= len(args) or not (EXE_NAME if has_from else PY_PKG).match(args[i]):
            return None
    else:
        return None
    if not all(SAFE_ARG.match(x) for x in args[i + 1:]):
        return None
    return list(args)


def clean_attach(a) -> dict | None:
    """The Admin's attach recipe, re-checked here: a library file is not trusted to be valid."""
    if not isinstance(a, dict):
        return None
    if a.get("kieu") == "mcp":
        name = _text(a.get("ten"), 40)
        if not MCP_NAME.match(name):
            return None
        out = {"kieu": "mcp", "ten": name}
        cmd, args = a.get("lenh"), a.get("doi_so")
        argv = clean_launch(cmd, args)
        if argv:
            out.update(lenh=cmd, doi_so=argv)
            env = clean_env(a.get("env"), name)
            if env is None:
                return None
            if env:
                out["env"] = env
        url = _https(a.get("url"))
        if url:
            out["url"] = url
        return out if ("lenh" in out or "url" in out) else None
    if a.get("kieu") == "skill":
        path = _text(a.get("duong_dan"), 200).strip("/")
        if path and ".." not in path.split("/") and re.match(r"^[A-Za-z0-9_./-]+$", path):
            return {"kieu": "skill", "duong_dan": path}
    return None


def _clean(r: dict) -> dict | None:
    rid = _text(r.get("id"), 201)
    if not REPO_ID.match(rid):
        return None
    branch = _text(r.get("nhanh"), 100) or "main"
    # Every segment must be a real name: "..", "." or an empty segment would let the ZIP link
    # walk out of this repo into another one once the URL is normalised.
    if not SAFE_BRANCH.match(branch):
        branch = "main"
    parts = r.get("diem_chi_tiet") if isinstance(r.get("diem_chi_tiet"), dict) else {}
    readme = _text(r.get("readme"), 300)
    if readme and (readme.startswith(("/", "http:", "https:", "//")) or ".." in readme.split("/")
                   or not readme.endswith(".md")):
        readme = ""
    return {
        "id": rid,
        "nhom": _text(r.get("nhom"), 40),
        "du_an": [p for p in (r.get("du_an") or []) if p in PROJECTS] if isinstance(r.get("du_an"), list) else [],
        "ghi_chu": _text(r.get("ghi_chu"), 600),
        "mo_ta": _text(r.get("mo_ta"), 300),
        "sao": _int(r.get("sao")),
        "fork": _int(r.get("fork")),
        "ngon_ngu": _text(r.get("ngon_ngu"), 40),
        "giay_phep": _text(r.get("giay_phep"), 40),
        "cap_nhat": _text(r.get("cap_nhat"), 10),
        "topics": [_text(t, 40) for t in (r.get("topics") or [])[:10] if isinstance(t, str)]
        if isinstance(r.get("topics"), list) else [],
        "trang_chu": _https(r.get("trang_chu")),
        "diem": min(100, _int(r.get("diem"))),
        "diem_chi_tiet": {k: min(100, _int(parts.get(k))) for k in SCORE_PARTS},
        "canh_bao": [_text(w, 200) for w in (r.get("canh_bao") or [])[:5] if isinstance(w, str)]
        if isinstance(r.get("canh_bao"), list) else [],
        "readme": readme,
        # Built here from the id rather than taken from the file: these are the links the user
        # clicks or copies, so they must point at GitHub and nowhere else.
        "github": f"https://github.com/{rid}",
        "zip": f"https://codeload.github.com/{rid}/zip/refs/heads/{branch}",
        "clone": f"git clone --depth 1 https://github.com/{rid}.git",
        "gan": clean_attach(r.get("gan")),
    }


def parse(raw: bytes) -> dict:
    d = json.loads(raw.decode("utf-8"))
    if not isinstance(d, dict) or str(d.get("format")) != FORMAT:
        raise ValueError(localefmt.chu("tệp này không phải Thư viện Repo của Civi",
                                       "this file is not a Civi repo library"))
    fv = _int(d.get("format_version"))
    if fv > FORMAT_VERSION:
        raise ValueError(localefmt.chu(f"thư viện cần bản Civi mới hơn (định dạng v{fv})",
                                       f"this library needs a newer Civi (format v{fv})"))
    groups = {}
    for k, v in (d.get("nhom") or {}).items() if isinstance(d.get("nhom"), dict) else []:
        if isinstance(k, str) and re.match(r"^[a-z0-9-]{1,40}$", k) and isinstance(v, dict):
            groups[k] = {"ten": _text(v.get("ten"), 80) or k,
                         "du_an": [p for p in (v.get("du_an") or []) if p in PROJECTS]}
    repos = [x for x in (_clean(r) for r in (d.get("repos") or [])[:MAX_REPOS] if isinstance(r, dict)) if x]
    return {"updated": _text(d.get("cap_nhat"), 10), "groups": groups, "repos": repos}


def library_url() -> str:
    import packs_store
    return urljoin(packs_store.url_kho(), LIBRARY_PATH)


def _read_json(path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_json(path, d: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


async def get(refresh: bool = False) -> dict:
    """The library plus this machine's saved list. Same three states as the pack catalog:
    fresh, stale (cached copy, network failed) and empty with an error."""
    cache = _read_json(CACHE)
    url = library_url()
    saved = saved_list()
    fresh = (time.time() - float(cache.get("fetched_at") or 0)) < TTL and cache.get("url") == url
    if cache.get("library") and fresh and not refresh:
        return {"ok": True, **cache["library"], "saved": saved, "stale": False,
                "fetched_at": cache.get("fetched_at"), "url": url}
    import packs_fetch
    try:
        lib = parse(await packs_fetch.tai(url, tran=MAX_INDEX))
        now = time.time()
        try:
            _write_json(CACHE, {"fetched_at": now, "url": url, "library": lib})
        except OSError:
            pass
        return {"ok": True, **lib, "saved": saved, "stale": False, "fetched_at": now, "url": url}
    except Exception as e:
        err = str(e) or type(e).__name__
        if cache.get("library"):
            return {"ok": True, **cache["library"], "saved": saved, "stale": True, "error": err,
                    "fetched_at": cache.get("fetched_at"), "url": url}
        return {"ok": False, "updated": "", "groups": {}, "repos": [], "saved": saved, "stale": False,
                "error": err, "url": url}


def find(repo_id: str) -> dict | None:
    lib = (_read_json(CACHE).get("library") or {})
    return next((r for r in lib.get("repos") or [] if r.get("id") == repo_id), None)


async def readme(repo_id: str) -> str:
    """README text of a library repo, from the Store (same host as the library). Plain text."""
    r = find(repo_id)
    if not r or not r.get("readme"):
        raise LookupError(localefmt.chu("Repo này chưa có README trong thư viện",
                                        "This repo has no README in the library"))
    base = library_url()
    url = urljoin(base, r["readme"])
    if urlparse(url).netloc != urlparse(base).netloc:
        raise LookupError(localefmt.chu("Đường dẫn README không hợp lệ", "Invalid README path"))
    import packs_fetch
    raw = await packs_fetch.tai(url, tran=MAX_README)
    return raw.decode("utf-8", "replace")


def saved_list() -> dict:
    d = _read_json(SAVED).get("repos")
    if not isinstance(d, dict):
        return {}
    return {k: {"note": _text(v.get("note"), MAX_NOTE), "saved_at": _int(v.get("saved_at"))}
            for k, v in d.items() if REPO_ID.match(str(k)) and isinstance(v, dict)}


def save(repo_id: str, saved: bool, note: str = "") -> dict:
    """Add, update or remove one repo in this machine's saved list."""
    if not REPO_ID.match(repo_id or ""):
        raise ValueError(localefmt.chu("Tên repo không hợp lệ", "Invalid repo name"))
    cur = saved_list()
    if saved:
        prev = cur.get(repo_id) or {}
        cur[repo_id] = {"note": _text(note or "", MAX_NOTE), "saved_at": prev.get("saved_at") or int(time.time())}
    else:
        cur.pop(repo_id, None)
    _write_json(SAVED, {"repos": cur})
    return cur
