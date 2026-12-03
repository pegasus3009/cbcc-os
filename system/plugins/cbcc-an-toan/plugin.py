"""CBCC OS - An toàn công vụ: ba rào bằng code cho ba nguyên tắc đang chỉ nằm trong lời prompt.

1. MỨC QUYỀN. AI không tự nâng việc chạy sau (nhắc hẹn, loop, việc Kanban) lên Toàn quyền.
   Mặc định đã là `auto` (ghi nháp). Model truyền `full` cho `javis_schedule`, `javis_task`, hoặc tự
   ghi `mode: full` vào `Javis/loops/*.md` thì bị từ chối kèm lời dặn: chỉ người dùng nâng mức ở
   trang Việc. Không chặn người dùng: form trang Việc không đi qua tool của model.

2. MỨC ĐỘ TÀI LIỆU (`muc_do` trong frontmatter: cong-khai | noi-bo | mat).
   - `mat` (hoặc tệp mở đầu bằng dấu độ mật MẬT / TỐI MẬT / TUYỆT MẬT): KHÔNG đọc, KHÔNG ghi vào
     brain, KHÔNG tìm nội dung trong thư mục có tệp đó.
   - `noi-bo`: chỉ đọc, tìm khi model chính của máy nằm trong danh sách được đơn vị phê duyệt.
     Mặc định chỉ có `ollama-local` (chạy trên máy). Người dùng duyệt thêm ở trang hồ sơ công vụ.
   - Không có `muc_do`: coi như công khai (tài liệu cá nhân, ghi chú). Skill tiếp nhận văn bản gán
     `muc_do` cho mọi văn bản đến.

3. TỆP CẤU HÌNH AN TOÀN. AI không sửa được `Javis/cbcc/zalo-guard.json` (quyền gửi Zalo) và tệp
   duyệt model của plugin này. Người dùng sửa bằng trang hoặc trình soạn của dashboard.

Phạm vi phủ (nói thẳng để không ai tin quá mức):
  - Mọi tool qua MCP Hub, mọi engine: hook `pre_tool_call`.
  - Tool riêng của Claude Code (Read, Grep, Write, Edit...): hook PreToolUse qua claude_secret_hook.EXTRA_HOOKS.
  - KHÔNG phủ lệnh shell (`cat`, `grep` trong Bash/terminal) ở mức Toàn quyền, và tool riêng của
    Codex, Grok, Antigravity. Vì vậy tài liệu MẬT không được để trong brain ngay từ đầu; plugin chỉ
    là lưới chặn và có tool `cbcc_an_toan op=quet` để rà.

Hỏng thì ĐÓNG: lỗi khi kiểm một tệp được coi như tệp đó là mật.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

CAU_HINH_TEN = "cbcc-an-toan.json"
MODEL_DUYET_MAC_DINH = ["ollama-local"]
CAP_DO = ("cong-khai", "noi-bo", "mat")
DUOI_VAN_BAN = {".md", ".txt", ".markdown"}
DOC_DAU = 4096
CACHE_GIAY = 60
TRAN_TEP_QUET = 20000

_STATE_DIR: Path | None = None
_CACHE: dict = {}          # vault_root -> (het_han, {rel: muc_do})

_FM = re.compile(r"\A﻿?---\s*\n(.*?)\n---\s*(\n|\Z)", re.S)
_MUC_DO = re.compile(r"^\s*muc_do\s*:\s*[\"']?([a-z_-]+)", re.M)
_DAU_MAT = re.compile(r"^\s*(TUYỆT\s+MẬT|TỐI\s+MẬT|MẬT)\s*$", re.M)
_CHUAN = {"cong-khai": "cong-khai", "congkhai": "cong-khai", "noi-bo": "noi-bo", "noibo": "noi-bo", "mat": "mat",
          "toi-mat": "mat", "tuyet-mat": "mat"}
_MODE_DONG = re.compile(r"^\s*mode\s*:\s*\S", re.M)
_MODE_FULL = re.compile(r"^\s*mode\s*:\s*[\"']?full\b", re.M)

TEP_BAO_VE = (("Javis", "cbcc", "zalo-guard.json"),)

_JOB_FIELD = {"javis_schedule": "muc_quyen", "javis_task": "mode"}
_HUB_DOC = {"javis_read_file"}
_HUB_GHI = {"javis_write_file", "javis_edit_file"}
_HUB_TIM = {"javis_search_files"}
_CLAUDE_DOC = {"Read", "NotebookRead"}
_CLAUDE_GHI = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
_CLAUDE_TIM = {"Grep"}
_MARK = "_cbcc_an_toan_hook"


# ---------------- cấu hình (máy, ngoài brain) ----------------
def _tep_cau_hinh() -> Path | None:
    d = _STATE_DIR
    if d is None:
        env = os.environ.get("JAVIS_STATE_DIR")
        d = Path(env) if env else None
    return (Path(d) / CAU_HINH_TEN) if d else None


def doc_cau_hinh() -> dict:
    cfg = {"model_duoc_duyet": list(MODEL_DUYET_MAC_DINH), "lich_su": []}
    p = _tep_cau_hinh()
    try:
        if p and p.is_file():
            d = json.loads(p.read_text(encoding="utf-8") or "{}")
            if isinstance(d, dict):
                ds = d.get("model_duoc_duyet")
                if isinstance(ds, list):
                    cfg["model_duoc_duyet"] = [str(x).strip() for x in ds if str(x).strip()]
                if isinstance(d.get("lich_su"), list):
                    cfg["lich_su"] = d["lich_su"][-50:]
    except Exception:  # noqa: BLE001 - tệp hỏng: về mặc định chặt nhất
        pass
    return cfg


def ghi_duyet(provider: str, duyet: bool, nguoi: str = "") -> dict:
    """Chỉ trang (người dùng đã đăng nhập) gọi hàm này. Model không có đường nào tới đây."""
    provider = str(provider or "").strip()
    if not provider or not re.fullmatch(r"[a-z0-9-]{2,40}", provider):
        return {"ok": False, "loi": "mã model không hợp lệ"}
    cfg = doc_cau_hinh()
    ds = [x for x in cfg["model_duoc_duyet"] if x != provider]
    if duyet:
        ds.append(provider)
    cfg["model_duoc_duyet"] = ds
    cfg["lich_su"].append({"t": int(time.time()), "provider": provider, "duyet": bool(duyet), "nguoi": nguoi[:60]})
    p = _tep_cau_hinh()
    if p is None:
        return {"ok": False, "loi": "không xác định được thư mục trạng thái"}
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
    return {"ok": True, "model_duoc_duyet": ds}


def provider_chinh() -> str:
    """Model chính của máy. Không đọc được -> "" (coi như chưa duyệt)."""
    try:
        import config
        main = sys.modules.get("main")
        if main is not None and hasattr(main, "_effective_main"):
            return str(main._effective_main(config.read_settings()).get("provider") or "")
        m = (config.read_settings() or {}).get("model", {})
        return str((m.get("main") or {}).get("provider") or "anthropic-cli")
    except Exception:  # noqa: BLE001
        return ""


def duoc_duyet(provider: str) -> bool:
    return bool(provider) and provider in doc_cau_hinh()["model_duoc_duyet"]


# ---------------- phân loại tệp ----------------
def phan_loai_noi_dung(text: str) -> str:
    """'mat' | 'noi-bo' | 'cong-khai' | '' (không ghi mức)."""
    head = (text or "")[:DOC_DAU]
    m = _FM.match(head)
    if m:
        md = _MUC_DO.search(m.group(1))
        if md:
            v = _CHUAN.get(md.group(1).strip().lower().replace("_", "-"), "mat")   # ghi mức lạ -> chặt nhất
            return v
    body = head[m.end():] if m else head
    if _DAU_MAT.search("\n".join(body.splitlines()[:15])):
        return "mat"
    return ""


def phan_loai_tep(p: Path) -> str:
    try:
        if p.suffix.lower() not in DUOI_VAN_BAN or not p.is_file():
            return ""
        with p.open("r", encoding="utf-8", errors="replace") as f:
            return phan_loai_noi_dung(f.read(DOC_DAU))
    except Exception:  # noqa: BLE001 - hỏng thì đóng
        return "mat"


def _bo_qua(rel_parts) -> bool:
    return any(x.startswith(".") or x in ("node_modules", "__pycache__") for x in rel_parts)


def chi_muc(vault_root) -> dict:
    """{rel_posix: muc_do} cho các tệp CÓ mức noi-bo/mat trong brain. Cache CACHE_GIAY giây."""
    if not vault_root:
        return {}
    key = str(vault_root)
    now = time.time()
    hit = _CACHE.get(key)
    if hit and hit[0] > now:
        return hit[1]
    root = Path(key)
    out: dict = {}
    dem = 0
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = Path(dirpath).relative_to(root)
            dirnames[:] = [d for d in dirnames if not _bo_qua((d,))]
            for fn in filenames:
                if Path(fn).suffix.lower() not in DUOI_VAN_BAN:
                    continue
                dem += 1
                if dem > TRAN_TEP_QUET:
                    break
                p = Path(dirpath) / fn
                v = phan_loai_tep(p)
                if v in ("noi-bo", "mat"):
                    out[(rel_dir / fn).as_posix()] = v
    except Exception:  # noqa: BLE001
        pass
    _CACHE[key] = (now + CACHE_GIAY, out)
    return out


def _xoa_cache(vault_root):
    _CACHE.pop(str(vault_root or ""), None)


def _giai_duong(vault_root, raw) -> Path | None:
    if not raw:
        return None
    try:
        p = Path(str(raw)).expanduser()
        if not p.is_absolute():
            if not vault_root:
                return None
            p = Path(str(vault_root)) / p
        return p.resolve()
    except (OSError, ValueError):
        return None


def _rel(vault_root, p: Path) -> str | None:
    try:
        return p.relative_to(Path(str(vault_root)).resolve()).as_posix()
    except (ValueError, OSError, TypeError):
        return None


# ---------------- các câu từ chối ----------------
def _cau_mat(ten: str) -> str:
    return (f"CBCC OS: '{ten}' là tài liệu MẬT. Tài liệu mật không bao giờ được nạp vào AI (Luật Bảo vệ bí mật nhà "
            "nước). Không đọc, không trích, không tìm cách khác để mở tệp này. Báo người dùng: tệp cần được chuyển ra "
            "khỏi brain và xử lý theo quy định về bí mật nhà nước.")


def _cau_noi_bo(ten: str, provider: str) -> str:
    return (f"CBCC OS: '{ten}' là tài liệu NỘI BỘ, mà model đang dùng ({provider or 'không xác định'}) chưa được đơn "
            "vị phê duyệt cho dữ liệu nội bộ. Không đọc tệp này. Báo người dùng: chuyển sang model đã được duyệt, hoặc "
            "người có thẩm quyền duyệt model này tại trang Hồ sơ công vụ (/ext/cbcc-ho-so/), mục An toàn dữ liệu.")


def _cau_tim(so_mat: int, so_noi_bo: int, provider: str) -> str:
    phan = []
    if so_mat:
        phan.append(f"{so_mat} tài liệu mật")
    if so_noi_bo:
        phan.append(f"{so_noi_bo} tài liệu nội bộ (model {provider or 'không xác định'} chưa được duyệt)")
    return ("CBCC OS: không tìm theo nội dung ở phạm vi này vì trong đó có " + " và ".join(phan) + ". Thu hẹp `path` "
            "vào thư mục không chứa các tệp đó, hoặc tìm theo tên tệp (target='files').")


def _cau_full() -> str:
    return ("CBCC OS: AI không được tự đặt mức Toàn quyền (full) cho việc chạy sau. Bỏ trống mức quyền (mặc định "
            "auto: chỉ ghi nháp) hoặc dùng 'suggest'. Nếu người dùng thật sự cần Toàn quyền, nói họ tự nâng mức ở trang "
            "Việc sau khi đọc lại nội dung việc.")


def _cau_bao_ve(rel: str) -> str:
    return (f"CBCC OS: '{rel}' là tệp cấu hình an toàn, chỉ người dùng tự sửa (trang hoặc trình soạn của dashboard). "
            "AI không ghi vào tệp này. Nếu cần đổi danh sách nhóm Zalo, dùng tool cbcc_zalo_guard.")


# ---------------- quyết định ----------------
def _la_bao_ve(rel: str | None) -> bool:
    return bool(rel) and any(rel == "/".join(t) for t in TEP_BAO_VE)


def kiem_muc_quyen(ten: str, args: dict) -> str:
    field = _JOB_FIELD.get(ten)
    if not field:
        return ""
    v = str((args or {}).get(field) or "").strip().lower()
    return _cau_full() if v == "full" else ""


def kiem_doc(vault_root, raw_path, provider: str) -> str:
    p = _giai_duong(vault_root, raw_path)
    if p is None:
        return ""
    v = phan_loai_tep(p)
    if v == "mat":
        return _cau_mat(p.name)
    if v == "noi-bo" and not duoc_duyet(provider):
        return _cau_noi_bo(p.name, provider)
    return ""


def _la_tep_cau_hinh(p: Path | None) -> bool:
    c = _tep_cau_hinh()
    try:
        return p is not None and c is not None and p == c.resolve()
    except (OSError, ValueError):
        return False


def kiem_ghi(vault_root, raw_path, noi_dung_moi: str, ghi_ca_tep: bool) -> str:
    p = _giai_duong(vault_root, raw_path)
    rel = _rel(vault_root, p) if p is not None else None
    if _la_bao_ve(rel) or _la_tep_cau_hinh(p):
        return _cau_bao_ve(rel or (p.name if p is not None else str(raw_path)))
    text = str(noi_dung_moi or "")
    if ghi_ca_tep and phan_loai_noi_dung(text) == "mat":
        return _cau_mat(p.name if p is not None else str(raw_path))
    if not ghi_ca_tep and (re.search(r"^\s*muc_do\s*:\s*[\"']?mat\b", text, re.M) or _DAU_MAT.search(text)):
        return _cau_mat(p.name if p is not None else str(raw_path))
    if rel and rel.startswith("Javis/loops/") and rel.endswith(".md"):
        if _MODE_FULL.search(text):
            return _cau_full()
        # Loop thiếu dòng mode chạy ở mặc định của bộ chạy loop Javis (full): bắt ghi rõ mức.
        if ghi_ca_tep and not _MODE_DONG.search(text):
            return ("CBCC OS: tệp loop phải ghi rõ mức quyền trong frontmatter: thêm dòng `mode: auto` (hoặc "
                    "`mode: suggest`). Tốt hơn: tạo loop bằng javis_schedule op=create.")
    if p is not None and not ghi_ca_tep and phan_loai_tep(p) == "mat":
        return _cau_mat(p.name)
    return ""


def kiem_tim(vault_root, raw_path, provider: str) -> str:
    idx = chi_muc(vault_root)
    if not idx:
        return ""
    base = _giai_duong(vault_root, raw_path) if raw_path else Path(str(vault_root)).resolve()
    if base is None:
        return ""
    rel_base = _rel(vault_root, base)
    if rel_base is None:
        return ""
    pre = "" if rel_base in ("", ".") else rel_base.rstrip("/") + "/"
    trong = [v for k, v in idx.items() if not pre or k.startswith(pre) or k == rel_base]
    so_mat = sum(1 for v in trong if v == "mat")
    so_nb = 0 if duoc_duyet(provider) else sum(1 for v in trong if v == "noi-bo")
    if so_mat or so_nb:
        return _cau_tim(so_mat, so_nb, provider)
    return ""


def kiem_hub(tool_name, args, vault_root, provider: str | None = None) -> str:
    """Lý do từ chối một lời gọi tool qua Hub, hoặc ""."""
    ten = str(tool_name or "").split("__")[-1].strip()
    a = args if isinstance(args, dict) else {}
    why = kiem_muc_quyen(ten, a)
    if why:
        return why
    if ten in _HUB_DOC:
        return kiem_doc(vault_root, a.get("path"), provider_chinh() if provider is None else provider)
    if ten in _HUB_GHI:
        if ten == "javis_write_file":
            why = kiem_ghi(vault_root, a.get("path"), a.get("content"), True)
        else:
            why = kiem_ghi(vault_root, a.get("path"), a.get("new_string"), False)
        if not why:
            _xoa_cache(vault_root)
        return why
    if ten in _HUB_TIM and str(a.get("target") or "content").strip().lower() != "files":
        return kiem_tim(vault_root, a.get("path"), provider_chinh() if provider is None else provider)
    return ""


def kiem_claude(tool_name, tool_input, vault_root, provider: str = "anthropic-cli") -> str:
    """Lý do từ chối một tool riêng của Claude Code, hoặc ""."""
    inp = tool_input if isinstance(tool_input, dict) else {}
    duong = inp.get("file_path") or inp.get("notebook_path") or inp.get("path")
    if tool_name in _CLAUDE_DOC:
        return kiem_doc(vault_root, duong, provider)
    if tool_name in _CLAUDE_GHI:
        if tool_name == "Write":
            return kiem_ghi(vault_root, duong, inp.get("content"), True)
        if tool_name == "MultiEdit":
            moi = "\n".join(str(e.get("new_string") or "") for e in (inp.get("edits") or []) if isinstance(e, dict))
            return kiem_ghi(vault_root, duong, moi, False)
        return kiem_ghi(vault_root, duong, inp.get("new_string") or inp.get("new_source"), False)
    if tool_name in _CLAUDE_TIM and vault_root:
        return kiem_tim(vault_root, duong, provider)
    return ""


# ---------------- hook Hub ----------------
def _hook(tool_name=None, args=None, mode=None, vault_root=None, turn=None, **_kw):
    try:
        why = kiem_hub(tool_name, args, vault_root)
    except Exception as e:  # noqa: BLE001 - đóng với đọc/ghi tệp và đặt mức quyền
        ten = str(tool_name or "").split("__")[-1]
        if ten in _HUB_DOC | _HUB_GHI | _HUB_TIM or ten in _JOB_FIELD:
            return {"deny": f"CBCC OS: rào an toàn gặp lỗi ({type(e).__name__}), chặn lời gọi này cho an toàn."}
        return None
    return {"deny": why} if why else None


# ---------------- hook Claude Code (PreToolUse) ----------------
def tim_brain(p) -> str | None:
    """Gốc brain chứa đường dẫn: thư mục cha gần nhất có cả `memory/` và `Javis/`."""
    try:
        q = Path(str(p)).expanduser().resolve()
    except (OSError, ValueError):
        return None
    for d in [q, *q.parents]:
        if (d / "memory").is_dir() and (d / "Javis").is_dir():
            return str(d)
    return None


async def cbcc_claude_hook(input_data, tool_use_id, context):
    """PreToolUse cho tool riêng của Claude Code. Đóng khi lỗi với các tool đọc, ghi, tìm."""
    name = str((input_data or {}).get("tool_name") or "")
    if name not in _CLAUDE_DOC | _CLAUDE_GHI | _CLAUDE_TIM:
        return {}
    inp = (input_data or {}).get("tool_input") or {}
    try:
        duong = (inp.get("file_path") or inp.get("notebook_path") or inp.get("path") or os.getcwd()) \
            if isinstance(inp, dict) else os.getcwd()
        why = kiem_claude(name, inp, tim_brain(duong))
    except Exception as e:  # noqa: BLE001
        why = f"CBCC OS: rào an toàn không kiểm được lời gọi {name} ({type(e).__name__}), đã chặn."
    if not why:
        return {}
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": why}}


def cai_hook_claude() -> bool:
    """Gắn hook vào danh sách EXTRA_HOOKS của claude_secret_hook (idempotent). Không bọc ClaudeSDK._options."""
    try:
        import claude_secret_hook
    except Exception:  # noqa: BLE001
        return False
    ds = getattr(claude_secret_hook, "EXTRA_HOOKS", None)
    if not isinstance(ds, list):
        return False
    ds[:] = [h for h in ds if not getattr(h, _MARK, False)]   # bản cũ của plugin (nạp lại) -> thay bằng bản mới
    ds.append(cbcc_claude_hook)
    return True


def go_hook_claude() -> None:
    try:
        import claude_secret_hook
        ds = getattr(claude_secret_hook, "EXTRA_HOOKS", None)
        if isinstance(ds, list):
            ds[:] = [h for h in ds if not getattr(h, _MARK, False)]
    except Exception:  # noqa: BLE001
        pass


setattr(cbcc_claude_hook, _MARK, True)


# ---------------- tool ----------------
def quet(vault_root) -> dict:
    _xoa_cache(vault_root)
    idx = chi_muc(vault_root)
    return {"mat": sorted(k for k, v in idx.items() if v == "mat"),
            "noi_bo": sorted(k for k, v in idx.items() if v == "noi-bo")}


def trang_thai() -> dict:
    prov = provider_chinh()
    cfg = doc_cau_hinh()
    return {"provider": prov, "duoc_duyet": duoc_duyet(prov), "model_duoc_duyet": cfg["model_duoc_duyet"],
            "cuc_bo": prov in ("ollama-local",)}


def _tool(args, ctx) -> str:
    root = str(getattr(ctx, "vault_root", "") or "")
    op = str((args or {}).get("op") or "xem").strip().lower()
    if op == "xem":
        t = trang_thai()
        return (f"Model chính: {t['provider'] or 'không xác định'} - "
                f"{'ĐÃ' if t['duoc_duyet'] else 'CHƯA'} được duyệt cho tài liệu nội bộ. "
                f"Danh sách được duyệt: {', '.join(t['model_duoc_duyet']) or 'trống'}. Việc duyệt chỉ người dùng làm ở "
                "trang /ext/cbcc-ho-so/, mục An toàn dữ liệu. Mức quyền mặc định của việc chạy sau: auto.")
    if op == "quet":
        if not root:
            return "ERROR: lượt này không gắn với brain nào."
        k = quet(root)
        dong = [f"Tài liệu MẬT trong brain: {len(k['mat'])}" + (" - CẦN CHUYỂN RA NGAY: " + "; ".join(k["mat"][:30])
                                                                  if k["mat"] else "."),
                f"Tài liệu nội bộ: {len(k['noi_bo'])}."]
        return "\n".join(dong)
    return "ERROR: op phải là xem hoặc quet."


# ---------------- trang (HTTP) ----------------
async def _json(request) -> dict:
    try:
        d = await request.json()
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _api_trang_thai(request, ctx):
    return trang_thai()


async def _api_duyet(request, ctx):
    d = await _json(request)
    return ghi_duyet(d.get("provider") or provider_chinh(), d.get("duyet") is True, "dashboard")


def register(ctx):
    global _STATE_DIR
    sd = str(getattr(ctx, "state_dir", "") or "")
    _STATE_DIR = Path(sd) if sd else None
    ctx.register_hook("pre_tool_call", _hook)
    ctx.register_tool(
        "cbcc_an_toan",
        "Rào an toàn công vụ CBCC OS. op=xem: model chính đã được duyệt cho tài liệu nội bộ chưa, mức quyền mặc định. "
        "op=quet: rà brain tìm tài liệu mật (phải chuyển ra) và đếm tài liệu nội bộ. Không có op nào để duyệt model "
        "hay nâng quyền: việc đó chỉ người dùng làm trên trang.",
        _tool,
        schema={"type": "object", "properties": {"op": {"type": "string", "enum": ["xem", "quet"]}},
                "required": ["op"]},
        min_mode="readonly",
        emoji="🛡️",
    )
    ctx.register_http("api/trang-thai", _api_trang_thai)
    ctx.register_http("api/duyet", _api_duyet, methods=("POST",))
    try:
        if not cai_hook_claude():
            print("[cbcc-an-toan] bản Javis này chưa có claude_secret_hook.EXTRA_HOOKS: Claude Code không được rào",
                  file=sys.stderr)
        else:
            ctx.on_unload(go_hook_claude)
    except Exception as e:  # noqa: BLE001
        print(f"[cbcc-an-toan] không gắn được hook Claude Code: {type(e).__name__}: {e}", file=sys.stderr)
