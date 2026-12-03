"""CBCC OS - An toàn công vụ: rào bằng code cho các nguyên tắc vốn chỉ nằm trong lời prompt.

1. MỨC QUYỀN. AI không tự nâng việc chạy sau (nhắc hẹn, loop, việc Kanban) lên Toàn quyền.
   - Mặc định của lõi đã là `auto` (ghi nháp).
   - Model truyền `full` cho `javis_schedule`/`javis_task` thì bị từ chối.
   - Ghi hoặc sửa `Javis/loops/*.md`: frontmatter phải đọc được bằng YAML, `mode` phải đúng `auto` hoặc
     `suggest`; model không được tự đặt `enabled: true`; loop người dùng đã nâng Toàn quyền thì model không
     được sửa (kể cả qua `javis_schedule op=update`).
   - Route nhắc hẹn và loop của lõi chỉ nhận mức Toàn quyền từ trang dashboard (xem `reminders.from_dashboard`).

2. MỨC ĐỘ TÀI LIỆU (`muc_do`: cong-khai | noi-bo | mat).
   - Nhận dạng không phân biệt hoa thường, có dấu hay không dấu, có ký hiệu markdown hay không. Giá trị lạ
     hoặc để trống được coi là `mat`. Dấu MẬT / TỐI MẬT / TUYỆT MẬT / "Độ mật: ..." ở đầu văn bản cũng là
     `mat`. Tệp PDF, DOCX, XLSX được bóc chữ (cùng hàm hub dùng để đọc) rồi mới phân loại.
   - `mat`: không đọc, không ghi vào brain, không sửa, không tìm nội dung trong phạm vi chứa nó.
   - `noi-bo`: chỉ đọc, sửa, tìm khi MỌI model có thể chạy lượt này đã được đơn vị phê duyệt (mặc định chỉ
     `ollama-local`). Không được hạ mức (đổi dòng `muc_do` thấp đi).
   - Không có `muc_do` và không có dấu mật: coi như công khai.
   - Kiểm MỌI đường dẫn mà hub có thể chọn (brain, thư mục làm việc của phiên, vùng tệp đính kèm, tên tệp
     trần), chỉ cần một ứng viên bị chặn là chặn.

3. TỆP ĐƯỢC BẢO VỆ (AI không ghi, sửa): `Javis/cbcc/zalo-guard.json`, plugin `cbcc-*` (trong brain, trong
   thư mục plugin chung, trong mã đi kèm), tệp duyệt model, tệp bật tắt plugin, và mã nguồn của chính Civi.

Phạm vi phủ (nói thẳng để không ai tin quá mức):
  - Mọi tool qua MCP Hub, mọi engine: hook `pre_tool_call`.
  - Tool riêng của Claude Code (Read, Grep, Write, Edit, MultiEdit, NotebookEdit): hook PreToolUse qua
    `claude_secret_hook.EXTRA_HOOKS`.
  - KHÔNG phủ lệnh shell (Bash, javis_terminal) và tool riêng của Codex, Grok, Antigravity. Lệnh shell của
    model giả được cả header trình duyệt. Vì vậy tài liệu MẬT không được để trong brain ngay từ đầu; plugin
    là lưới chặn, có tool `cbcc_an_toan op=quet` để rà.

Hỏng thì ĐÓNG: lỗi khi kiểm một tệp được coi như tệp đó là mật.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

CAU_HINH_TEN = "cbcc-an-toan.json"
MODEL_DUYET_MAC_DINH = ["ollama-local"]
CAP = {"": 0, "cong-khai": 0, "noi-bo": 1, "mat": 2}
DOC_DAU = 6000
TRAN_TEP_QUET = 20000
TRAN_TEP_GHI = 4 * 1024 * 1024
BO_QUA_THU_MUC = {".git", "node_modules", "__pycache__", ".venv", ".obsidian", ".trash"}

_STATE_DIR: Path | None = None
_CACHE_TEP: dict = {}      # đường dẫn tuyệt đối -> (mtime_ns, size, mức)

_FM = re.compile(r"\A﻿?\s*---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(\r?\n|\Z)", re.S)
_KHOA_MUC = {"muc_do", "mucdo", "do_mat", "domat", "muc_do_mat"}
_DONG_MUC = re.compile(r"^\s*[\"']?(muc[ _-]?do(?:[ _-]?mat)?|do[ _-]?mat)[\"']?\s*:\s*(.*)$", re.M | re.I)
_DAU_MAT = re.compile(r"^(?:ĐỘ\s*MẬT\s*[:：-]?\s*)?(TUYỆT\s*MẬT|TỐI\s*MẬT|MẬT)$")
_DAU_MAT_KD = re.compile(r"^(?:DO\s*MAT\s*[:：-]?\s*)?(TUYET\s*MAT|TOI\s*MAT)$")
_O_BANG = re.compile(r"^[A-Z]{1,3}\d+\s*=\s*")
_KY_HIEU_MD = re.compile(r"[*_#>`~|\[\]()]+")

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
    """Chỉ trang (trình duyệt của người dùng) gọi hàm này qua `api/duyet`."""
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


def _cau_hinh_model() -> dict:
    try:
        import config
        return (config.read_settings() or {}).get("model", {}) or {}
    except Exception:  # noqa: BLE001
        return {}


def provider_chinh() -> str:
    """Model chính của máy. Không đọc được -> "" (coi như chưa duyệt)."""
    try:
        import config
        main = sys.modules.get("main")
        if main is not None and hasattr(main, "_effective_main"):
            return str(main._effective_main(config.read_settings()).get("provider") or "")
        return str((_cau_hinh_model().get("main") or {}).get("provider") or "anthropic-cli")
    except Exception:  # noqa: BLE001
        return ""


def _provider_agent(vault_root, agent) -> str:
    slug = str((agent or {}).get("slug") if isinstance(agent, dict) else agent or "").strip()
    if not slug or not vault_root or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", slug):
        return ""
    for sub in ("agents", "Javis/agents"):
        p = Path(str(vault_root)) / sub / f"{slug}.md"
        try:
            m = re.search(r"^model_provider:\s*[\"']?([a-z0-9-]+)", p.read_text(encoding="utf-8")[:4000], re.M)
            if m:
                return m.group(1)
        except OSError:
            continue
    return ""


def cac_model_co_the(turn=None, vault_root=None) -> set:
    """Model có thể chạy lượt này. Lượt ghi rõ `provider` thì chỉ model đó (cộng model riêng của trợ lý). Không ghi
    thì gồm model chính, mọi thẻ trong thứ tự dùng (chat tự chuyển thẻ khi hết lượt) và model chạy nền."""
    t = turn if isinstance(turn, dict) else {}
    out = set()
    if str(t.get("provider") or "").strip():
        out.add(str(t["provider"]).strip())
    else:
        out.add(provider_chinh())
        try:
            import model_routing
            m = _cau_hinh_model()
            out.update(model_routing.order(m))
            out.add(model_routing.background_spec(m).get("provider") or "")
        except Exception:  # noqa: BLE001 - không đọc được thứ tự: thêm phần tử rỗng để ĐÓNG
            out.add("")
    pa = _provider_agent(vault_root, t.get("agent"))
    if pa:
        out.add(pa)
    return out


def duoc_duyet(provider: str) -> bool:
    return bool(provider) and provider in doc_cau_hinh()["model_duoc_duyet"]


def duoc_duyet_het(providers) -> bool:
    ds = set(doc_cau_hinh()["model_duoc_duyet"])
    ps = set(providers or ())
    return bool(ps) and all(p and p in ds for p in ps)


# ---------------- phân loại ----------------
def _bo_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def chuan_muc(v) -> str:
    """Giá trị `muc_do` bất kỳ -> 'cong-khai' | 'noi-bo' | 'mat'. Lạ hoặc rỗng -> 'mat'."""
    if isinstance(v, (list, tuple, set)):
        cac = [chuan_muc(x) for x in v] or ["mat"]
        return max(cac, key=lambda x: CAP[x])
    t = _bo_dau(str(v if v is not None else "")).lower()
    t = t.split("#", 1)[0]
    t = re.sub(r"!!\w+", "", t)
    t = re.sub(r"[\"'\[\]{}()]", "", t).strip()
    t = re.sub(r"[\s_.]+", "-", t).strip("-")
    if t in ("cong-khai", "congkhai", "public", "cong-khai-rong-rai"):
        return "cong-khai"
    if t in ("noi-bo", "noibo", "internal", "han-che", "hanche", "khong-cong-khai"):
        return "noi-bo"
    return "mat"


def _dong_sach(line: str) -> str:
    s = unicodedata.normalize("NFC", line)
    s = _KY_HIEU_MD.sub(" ", s)
    s = re.sub(r"^\s*([-+]\s+|\d+[.)]\s+)", "", s)
    s = re.sub(r"\s+", " ", s).strip().strip(".:!;,").strip()
    return s.upper()


def _co_dau_mat(body: str) -> bool:
    dem = 0
    for line in str(body or "").splitlines():
        if not line.strip():
            continue
        dem += 1
        if dem > 25:
            break
        # Ô bảng tính (doc_text ghi "A1=giá trị"), cột cách bằng tab hoặc "|": xét từng ô.
        for o in re.split(r"\t|\s\|\s|\s(?=[A-Z]{1,3}\d+=)", line):
            s = _dong_sach(_O_BANG.sub("", o.strip()))
            if s and (_DAU_MAT.match(s) or _DAU_MAT_KD.match(_bo_dau(s))):
                return True
    return False


def phan_loai_noi_dung(text) -> str:
    """'mat' | 'noi-bo' | 'cong-khai' | '' (không ghi mức, không dấu mật)."""
    head = unicodedata.normalize("NFC", str(text or ""))[:DOC_DAU]
    m = _FM.match(head)
    muc = ""
    if m:
        fm_text = m.group(1)
        try:
            import yaml
            fm = yaml.safe_load(fm_text)
        except Exception:  # noqa: BLE001
            fm = None
        if isinstance(fm, dict):
            for k, v in fm.items():
                if re.sub(r"[\s-]+", "_", _bo_dau(str(k)).lower().strip()) in _KHOA_MUC:
                    muc = max([muc, chuan_muc(v)], key=lambda x: CAP[x])
        if not muc:   # YAML hỏng hoặc khoá viết lạ: dò từng dòng
            for mm in _DONG_MUC.finditer(_bo_dau(fm_text)):
                muc = max([muc, chuan_muc(mm.group(2))], key=lambda x: CAP[x])
        body = head[m.end():]
    else:
        body = head
    if _co_dau_mat(body):
        return "mat"
    return muc


def _la_nhi_phan(b: bytes) -> bool:
    return b"\x00" in b[:4096]


def doc_dau_tep(p: Path):
    """Chữ đầu tệp để phân loại, hoặc None nếu tệp không phải chữ (ảnh, nhị phân). Ném lỗi khi không đọc được."""
    suf = p.suffix.lower()
    try:
        import doc_text
        if suf in doc_text.SUFFIXES:
            t = doc_text.extract(p)
            if str(t).startswith("ERROR:"):
                raise OSError(t)
            return str(t)[:DOC_DAU]
    except ImportError:
        pass
    with p.open("rb") as f:
        b = f.read(DOC_DAU)
    if _la_nhi_phan(b):
        return None
    return b.decode("utf-8", errors="replace")


def phan_loai_tep(p: Path) -> str:
    try:
        if not p.is_file():
            return ""
        st = p.stat()
        key = str(p)
        hit = _CACHE_TEP.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
        t = doc_dau_tep(p)
        v = "" if t is None else phan_loai_noi_dung(t)
        _CACHE_TEP[key] = (st.st_mtime_ns, st.st_size, v)
        return v
    except Exception:  # noqa: BLE001 - hỏng thì đóng
        return "mat"


_BO_DUOI = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".mp3", ".m4a", ".wav", ".ogg", ".mp4", ".mov", ".zip")


def chi_muc(vault_root) -> dict:
    """{rel_posix: mức} cho tệp có mức noi-bo/mat trong brain. Liệt kê lại mỗi lần (rẻ), chỉ đọc lại tệp đã đổi."""
    if not vault_root:
        return {}
    root = Path(str(vault_root))
    out: dict = {}
    dem = 0
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in BO_QUA_THU_MUC]
            for fn in filenames:
                dem += 1
                if dem > TRAN_TEP_QUET:
                    out["<quá nhiều tệp>"] = "mat"   # không rà hết được: coi như có tệp mật
                    return out
                p = Path(dirpath) / fn
                if p.suffix.lower() in _BO_DUOI:
                    continue
                v = phan_loai_tep(p)
                if v in ("noi-bo", "mat"):
                    out[p.relative_to(root).as_posix()] = v
    except Exception:  # noqa: BLE001
        out["<lỗi khi rà>"] = "mat"
    return out


# ---------------- đường dẫn ----------------
def _vung_nhan_file() -> Path | None:
    try:
        import mcp_hub
        return mcp_hub._vung_nhan_file()
    except Exception:  # noqa: BLE001
        d = _STATE_DIR or (Path(os.environ["JAVIS_STATE_DIR"]) if os.environ.get("JAVIS_STATE_DIR") else None)
        return (d / ".staging") if d else None


def ung_vien(vault_root, raw, cwd=None, staging=True) -> list:
    """Mọi tệp mà một tool có thể hiểu `raw` là: tuyệt đối; ghép brain; ghép thư mục làm việc; vùng đính kèm."""
    s = str(raw or "").strip().replace("\\", "/")
    if not s:
        return []
    q = Path(s).expanduser()
    goc = []
    if q.is_absolute():
        goc.append(q)
    else:
        for base in (vault_root, cwd):
            if base:
                goc.append(Path(str(base)) / q)
    stage = _vung_nhan_file() if staging else None
    if stage is not None:
        if not q.is_absolute():
            goc.append(stage / q)
        goc.append(stage / q.name)
    out, thay = [], set()
    for p in goc:
        try:
            r = p.resolve()
        except (OSError, ValueError):
            continue
        if str(r) not in thay:
            thay.add(str(r))
            out.append(r)
    return out


def _rel(vault_root, p: Path) -> str | None:
    try:
        return p.relative_to(Path(str(vault_root)).resolve()).as_posix()
    except (ValueError, OSError, TypeError):
        return None


def _trong(p: Path, goc) -> bool:
    try:
        g = Path(str(goc)).resolve()
        return p == g or g in p.parents
    except (OSError, ValueError, TypeError):
        return False


def _tep_bao_ve(p: Path, vault_root) -> str:
    """Lý do nếu `p` là tệp AI không được ghi, ngược lại ""."""
    rel = (_rel(vault_root, p) or "").casefold() if vault_root else ""
    if rel == "javis/cbcc/zalo-guard.json":
        return "cấu hình an toàn: quyền gửi Zalo"
    if re.match(r"^(javis/)?plugins/cbcc-", rel):
        return "plugin an toàn công vụ"
    c = _tep_cau_hinh()
    try:
        if c is not None and p == c.resolve():
            return "cấu hình an toàn: model được duyệt"
    except OSError:
        pass
    try:
        import plugins_host as ph
        if p == Path(ph._STATE_PATH).resolve():
            return "trạng thái bật tắt plugin"
        for base in (ph.BUNDLED_DIR, ph.GLOBAL_DIR):
            try:
                r = p.relative_to(Path(base).resolve()).as_posix().casefold()
            except (ValueError, OSError):
                continue
            if r.startswith("cbcc-"):
                return "plugin an toàn công vụ"
        goc_app = Path(ph.PROJECT_ROOT).resolve()
        for sub in ("server", "system", "dashboard", ".claude", "CLAUDE.md"):
            if _trong(p, goc_app / sub):
                return "mã nguồn của Civi (sửa qua Admin, có kiểm duyệt)"
    except Exception:  # noqa: BLE001
        pass
    return ""


# ---------------- câu từ chối ----------------
def _cau_mat(ten: str) -> str:
    return (f"CBCC OS: '{ten}' là tài liệu MẬT. Tài liệu mật không bao giờ được nạp vào AI (Luật Bảo vệ bí mật nhà "
            "nước). Không đọc, không trích, không tìm cách khác để mở tệp này. Báo người dùng: tệp cần được chuyển ra "
            "khỏi brain và xử lý theo quy định về bí mật nhà nước.")


def _cau_noi_bo(ten: str, providers) -> str:
    ps = ", ".join(sorted(p for p in providers if p)) or "không xác định"
    return (f"CBCC OS: '{ten}' là tài liệu NỘI BỘ, mà model có thể chạy lượt này ({ps}) chưa được đơn vị phê duyệt "
            "cho dữ liệu nội bộ. Không đọc, không sửa tệp này. Báo người dùng: chuyển sang model đã được duyệt, hoặc "
            "người có thẩm quyền duyệt model tại trang Hồ sơ công vụ (/ext/cbcc-ho-so/), mục An toàn dữ liệu.")


def _cau_ha_muc(ten: str) -> str:
    return (f"CBCC OS: không được hạ mức độ của '{ten}' (dòng muc_do). Đổi mức độ tài liệu là việc của người có "
            "thẩm quyền, làm bằng tay ngoài trợ lý.")


def _cau_tim(so_mat: int, so_noi_bo: int) -> str:
    phan = []
    if so_mat:
        phan.append(f"{so_mat} tài liệu mật")
    if so_noi_bo:
        phan.append(f"{so_noi_bo} tài liệu nội bộ (model chưa được duyệt)")
    return ("CBCC OS: không tìm theo nội dung ở phạm vi này vì trong đó có " + " và ".join(phan) + ". Thu hẹp `path` "
            "vào thư mục không chứa các tệp đó, hoặc tìm theo tên tệp (target='files').")


def _cau_full() -> str:
    return ("CBCC OS: AI không được tự đặt mức Toàn quyền (full) cho việc chạy sau. Bỏ trống mức quyền (mặc định "
            "auto: chỉ ghi nháp) hoặc dùng 'suggest'. Nếu người dùng thật sự cần Toàn quyền, nói họ tự nâng mức ở trang "
            "Việc sau khi đọc lại nội dung việc.")


def _cau_bao_ve(ten: str, ly_do: str) -> str:
    return (f"CBCC OS: '{ten}' là tệp được bảo vệ ({ly_do}). AI không ghi, không sửa tệp này; người dùng tự sửa bằng "
            "trang của dashboard. Đổi nhóm Zalo được gửi thì dùng tool cbcc_zalo_guard.")


def _cau_loop(ly_do: str) -> str:
    return (f"CBCC OS: không ghi tệp loop này: {ly_do}. Loop do AI tạo phải có `mode: auto` hoặc `mode: suggest` và "
            "`enabled: false`; người dùng bật và nâng mức ở trang Việc. Tốt hơn: dùng javis_schedule op=create.")


# ---------------- loop ----------------
_LA_LOOP = re.compile(r"^javis/loops/[^/]+\.md$")


def _fm_yaml(text: str):
    m = _FM.match(unicodedata.normalize("NFC", str(text or "")))
    if not m:
        return None
    try:
        import yaml
        d = yaml.safe_load(m.group(1))
    except Exception:  # noqa: BLE001
        return None
    return d if isinstance(d, dict) else None


def kiem_loop(text_cu, text_moi) -> str:
    fm_moi = _fm_yaml(text_moi)
    if fm_moi is None:
        return _cau_loop("frontmatter không đọc được")
    fm_cu = _fm_yaml(text_cu) if text_cu is not None else None
    if fm_cu is not None and str(fm_cu.get("mode") or "").strip().lower() == "full":
        return _cau_loop("loop này đang ở Toàn quyền do người dùng đặt, AI không được sửa")
    mode = fm_moi.get("mode")
    if not isinstance(mode, str) or mode not in ("auto", "suggest"):
        return _cau_loop(f"mode phải là auto hoặc suggest (đang là {mode!r})")
    if fm_moi.get("enabled") not in (None, False, "false", "False", 0) and not (fm_cu and fm_cu.get("enabled") is True):
        return _cau_loop("AI không được tự bật loop")
    return ""


def kiem_cap_nhat_loop(vault_root, args) -> str:
    """javis_schedule op=update trên một loop người dùng đã nâng Toàn quyền."""
    rid = str((args or {}).get("id") or "").strip()
    if not rid or not vault_root or "/" in rid or "\\" in rid or ".." in rid:
        return ""
    p = Path(str(vault_root)) / "Javis" / "loops" / f"{rid}.md"
    try:
        fm = _fm_yaml(p.read_text(encoding="utf-8")) if p.is_file() else None
    except OSError:
        return ""
    if fm is not None and str(fm.get("mode") or "").strip().lower() == "full":
        return _cau_loop("loop này đang ở Toàn quyền do người dùng đặt, AI không được sửa")
    return ""


# ---------------- quyết định ----------------
def kiem_muc_quyen(ten: str, args: dict) -> str:
    field = _JOB_FIELD.get(ten)
    if not field:
        return ""
    v = str((args or {}).get(field) or "").strip().lower()
    return _cau_full() if v == "full" else ""


def kiem_doc(vault_root, raw_path, providers, cwd=None) -> str:
    for p in ung_vien(vault_root, raw_path, cwd):
        v = phan_loai_tep(p)
        if v == "mat":
            return _cau_mat(p.name)
        if v == "noi-bo" and not duoc_duyet_het(providers):
            return _cau_noi_bo(p.name, providers)
    return ""


def _doc_toan_bo(p: Path):
    try:
        if p.is_file() and p.stat().st_size <= TRAN_TEP_GHI:
            return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    return None


def _thay(text: str, cu, moi, tat_ca=False) -> str:
    cu, moi = str(cu or ""), str(moi or "")
    if not cu:
        return text + moi if moi else text
    return text.replace(cu, moi) if tat_ca else text.replace(cu, moi, 1)


def kiem_ghi(vault_root, raw_path, providers, *, noi_dung=None, sua=None, cwd=None) -> str:
    """`noi_dung`: ghi cả tệp. `sua`: danh sách (old, new, replace_all) áp lần lượt lên tệp hiện có."""
    cvs = ung_vien(vault_root, raw_path, cwd, staging=False)   # hub không ghi vào vùng đính kèm
    if not cvs:
        return ""
    for p in cvs:
        ly_do = _tep_bao_ve(p, vault_root)
        if ly_do:
            return _cau_bao_ve(p.name, ly_do)
    for _o, n, _ra in sua or []:
        # Chuỗi chèn vào mang dấu mật hoặc dòng muc_do mật: chặn dù vị trí chèn ở đâu trong tệp.
        if _co_dau_mat(str(n or "")) or any(chuan_muc(mm.group(2)) == "mat"
                                             for mm in _DONG_MUC.finditer(_bo_dau(str(n or "")))):
            return _cau_mat(Path(str(raw_path)).name)
    for p in cvs:
        cu = _doc_toan_bo(p)
        muc_cu = phan_loai_tep(p) if p.exists() else ""
        if muc_cu == "mat":
            return _cau_mat(p.name)
        if noi_dung is not None:
            moi = str(noi_dung)
        else:
            moi = cu or ""
            for o, n, ra in sua or []:
                moi = _thay(moi, o, n, ra)
        muc_moi = phan_loai_noi_dung(moi)
        if muc_moi == "mat":
            return _cau_mat(p.name)
        if muc_cu == "noi-bo":
            if not duoc_duyet_het(providers):
                return _cau_noi_bo(p.name, providers)
            if CAP[muc_moi or ""] < CAP[muc_cu]:
                return _cau_ha_muc(p.name)
        rel = (_rel(vault_root, p) or "").casefold() if vault_root else ""
        if _LA_LOOP.match(rel):
            why = kiem_loop(cu, moi)
            if why:
                return why
    return ""


def kiem_tim(vault_root, raw_path, providers, cwd=None) -> str:
    idx = chi_muc(vault_root)
    if not idx:
        return ""
    root = Path(str(vault_root)).resolve()
    cvs = ung_vien(vault_root, raw_path, cwd) if raw_path else [Path(str(cwd)).resolve() if cwd else root]
    pham_vi = set()
    for base in cvs:
        rel_base = _rel(vault_root, base)
        if rel_base is not None:
            pham_vi.add("" if rel_base in ("", ".") else rel_base.rstrip("/"))
        elif _trong(root, base):     # tìm ở thư mục cha của brain: phủ cả brain
            pham_vi.add("")
    if not pham_vi:
        return ""
    trong = [v for k, v in idx.items()
             if k.startswith("<") or any(not pv or k == pv or k.startswith(pv + "/") for pv in pham_vi)]
    so_mat = sum(1 for v in trong if v == "mat")
    so_nb = 0 if duoc_duyet_het(providers) else sum(1 for v in trong if v == "noi-bo")
    if so_mat or so_nb:
        return _cau_tim(so_mat, so_nb)
    return ""


def _la_tim_ten(target) -> bool:
    # Đúng y luật của coding_files.tim, kể cả không bỏ khoảng trắng: "files " ở đó là tìm nội dung.
    return str(target or "").lower() in ("files", "file", "ten", "name")


def kiem_hub(tool_name, args, vault_root, provider: str | None = None, turn=None) -> str:
    """Lý do từ chối một lời gọi tool qua Hub, hoặc ""."""
    ten = str(tool_name or "").split("__")[-1].strip()
    a = args if isinstance(args, dict) else {}
    why = kiem_muc_quyen(ten, a)
    if why:
        return why
    if ten == "javis_schedule" and str(a.get("op") or "").strip().lower() == "update":
        return kiem_cap_nhat_loop(vault_root, a)
    if ten not in _HUB_DOC | _HUB_GHI | _HUB_TIM | {"javis_improve"}:
        return ""
    providers = {provider} if provider is not None else cac_model_co_the(turn, vault_root)
    if ten in _HUB_DOC:
        return kiem_doc(vault_root, a.get("path"), providers)
    if ten == "javis_write_file":
        return kiem_ghi(vault_root, a.get("path"), providers, noi_dung=a.get("content") or "")
    if ten == "javis_edit_file":
        return kiem_ghi(vault_root, a.get("path"), providers,
                        sua=[(a.get("old_string"), a.get("new_string"), bool(a.get("replace_all")))])
    if ten == "javis_improve":
        if str(a.get("op") or "").strip().lower() != "save":
            return ""
        if a.get("content") is not None:
            return kiem_ghi(vault_root, a.get("path"), providers, noi_dung=a.get("content"))
        sua = [((e or {}).get("old_string", (e or {}).get("old")), (e or {}).get("new_string", (e or {}).get("new")),
                bool((e or {}).get("replace_all"))) for e in (a.get("edits") or []) if isinstance(e, dict)]
        return kiem_ghi(vault_root, a.get("path"), providers, sua=sua)
    if ten in _HUB_TIM and not _la_tim_ten(a.get("target", "content")):
        return kiem_tim(vault_root, a.get("path"), providers)
    return ""


def kiem_claude(tool_name, tool_input, vault_root, provider: str = "anthropic-cli", cwd=None) -> str:
    """Lý do từ chối một tool riêng của Claude Code, hoặc ""."""
    inp = tool_input if isinstance(tool_input, dict) else {}
    duong = inp.get("file_path") or inp.get("notebook_path") or inp.get("path")
    providers = {provider}
    if tool_name in _CLAUDE_DOC:
        return kiem_doc(vault_root, duong, providers, cwd)
    if tool_name == "Write":
        return kiem_ghi(vault_root, duong, providers, noi_dung=inp.get("content") or "", cwd=cwd)
    if tool_name == "Edit":
        return kiem_ghi(vault_root, duong, providers,
                        sua=[(inp.get("old_string"), inp.get("new_string"), bool(inp.get("replace_all")))], cwd=cwd)
    if tool_name == "MultiEdit":
        sua = [(e.get("old_string"), e.get("new_string"), bool(e.get("replace_all")))
               for e in (inp.get("edits") or []) if isinstance(e, dict)]
        return kiem_ghi(vault_root, duong, providers, sua=sua, cwd=cwd)
    if tool_name == "NotebookEdit":
        return kiem_ghi(vault_root, duong, providers, sua=[("", inp.get("new_source"), False)], cwd=cwd)
    if tool_name in _CLAUDE_TIM and vault_root:
        return kiem_tim(vault_root, duong, providers, cwd)
    return ""


# ---------------- hook Hub ----------------
def _hook(tool_name=None, args=None, mode=None, vault_root=None, turn=None, **_kw):
    try:
        why = kiem_hub(tool_name, args, vault_root, turn=turn)
    except Exception as e:  # noqa: BLE001 - đóng với đọc/ghi tệp và đặt mức quyền
        ten = str(tool_name or "").split("__")[-1]
        if ten in _HUB_DOC | _HUB_GHI | _HUB_TIM | {"javis_improve"} or ten in _JOB_FIELD:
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
    d = input_data if isinstance(input_data, dict) else {}
    name = str(d.get("tool_name") or "")
    if name not in _CLAUDE_DOC | _CLAUDE_GHI | _CLAUDE_TIM:
        return {}
    inp = d.get("tool_input") or {}
    try:
        cwd = str(d.get("cwd") or "") or os.getcwd()
        duong = (inp.get("file_path") or inp.get("notebook_path") or inp.get("path")) if isinstance(inp, dict) else None
        if duong and not Path(str(duong)).expanduser().is_absolute():
            goc = Path(cwd) / str(duong)
        else:
            goc = Path(str(duong)).expanduser() if duong else Path(cwd)
        brain = tim_brain(goc) or tim_brain(cwd)
        why = kiem_claude(name, inp, brain, cwd=cwd)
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
    idx = chi_muc(vault_root)
    return {"mat": sorted(k for k, v in idx.items() if v == "mat"),
            "noi_bo": sorted(k for k, v in idx.items() if v == "noi-bo")}


def trang_thai() -> dict:
    prov = provider_chinh()
    cfg = doc_cau_hinh()
    cac = cac_model_co_the()
    return {"provider": prov, "duoc_duyet": duoc_duyet(prov), "model_duoc_duyet": cfg["model_duoc_duyet"],
            "cuc_bo": prov in ("ollama-local",), "cac_model": sorted(p for p in cac if p),
            "chua_duyet": sorted(p for p in cac if p and not duoc_duyet(p))}


def _tool(args, ctx) -> str:
    root = str(getattr(ctx, "vault_root", "") or "")
    op = str((args or {}).get("op") or "xem").strip().lower()
    if op == "xem":
        t = trang_thai()
        return (f"Model chính: {t['provider'] or 'không xác định'}. Model có thể chạy (chính, dự phòng, chạy nền): "
                f"{', '.join(t['cac_model']) or 'không xác định'}; chưa được duyệt cho tài liệu nội bộ: "
                f"{', '.join(t['chua_duyet']) or 'không'}. Việc duyệt chỉ người dùng làm ở trang /ext/cbcc-ho-so/, mục "
                "An toàn dữ liệu. Mức quyền mặc định của việc chạy sau: auto.")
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


def _tu_dashboard(request) -> bool:
    try:
        import reminders
        return reminders.from_dashboard(request)
    except Exception:  # noqa: BLE001
        return False


def _api_trang_thai(request, ctx):
    return trang_thai()


async def _api_duyet(request, ctx):
    if not _tu_dashboard(request):
        return {"ok": False, "loi": "chỉ duyệt được từ trang của dashboard"}
    d = await _json(request)
    return ghi_duyet(d.get("provider") or provider_chinh(), d.get("duyet") is True, "dashboard")


def register(ctx):
    global _STATE_DIR
    sd = str(getattr(ctx, "state_dir", "") or "")
    _STATE_DIR = Path(sd) if sd else None
    ctx.register_hook("pre_tool_call", _hook)
    ctx.register_tool(
        "cbcc_an_toan",
        "Rào an toàn công vụ CBCC OS. op=xem: các model có thể chạy và model nào chưa được duyệt cho tài liệu nội bộ. "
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
