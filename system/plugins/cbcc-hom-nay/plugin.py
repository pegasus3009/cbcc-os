"""CBCC OS - trang Hôm nay: việc sắp đến hạn, văn bản đến, thư mới trên một màn hình (/ext/cbcc-hom-nay/).

Đọc là chính. Việc GHI duy nhất: nạp tệp văn bản đến người dùng thả vào trang (`nap_van_ban`), vào
<brain>/sources/van-ban-den/<năm>/, sau khi kiểm tra đuôi, cỡ và dấu mật. Kiểm tra dấu mật chạy trên bản
tạm NGOÀI brain: tệp mật không lúc nào nằm trong brain (đồng bộ git, lập chỉ mục không thể chạm tới nó).
Giới hạn: bản scan, ảnh không có lớp chữ thì không đọc được dấu mật ở bước này; skill tiếp nhận kiểm tra lại.
Trang không trích việc, không lập phiếu: nó đưa câu "Tiếp nhận văn bản đến: <tệp>" để người dùng dán cho
Civi, skill dv-tiep-nhan-van-ban-den làm tiếp và chờ người dùng xác nhận như cũ. Nguồn:
- Việc: Việc của tôi (<brain>/Javis/my-tasks.json), cùng luật "mở trong ngày" của `my_tasks.open_on`; quá hạn
  tính như bản tin sáng (`my_tasks.agenda`): việc một lần, chưa xong, hạn trước hôm nay.
- Văn bản đến: <brain>/sources/van-ban-den/, nơi skill dv-tiep-nhan-van-ban-den lưu. Tệp gốc (PDF, Word, ảnh)
  chưa có tệp .md đi kèm (cùng tên, hoặc được ghi ở `tep_goc`) là "chờ tiếp nhận", chỉ hiện tên tệp. Tệp .md
  được phân mức bằng đúng hàm của plugin cbcc-an-toan; mức mật (hoặc không xác định được) thì chỉ đếm, không
  hiện số ký hiệu, trích yếu.
- Thư: hòm thư của Civi (inbox.py), thư chưa đọc.
"""
from __future__ import annotations

import importlib.util
import json
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path

GOC = Path(__file__).resolve().parent
SO_NGAY = 3                  # "sắp đến hạn" = từ hôm nay tới hết ngày thứ 3
TOI_DA = 30                  # dòng tối đa mỗi danh sách gửi về trang
THU_MUC_VB = ("sources", "van-ban-den")
DUOI_GOC = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic"}
_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GIO = re.compile(r"^\d{2}:\d{2}$")


_ANH_EM: dict = {}


def _anh_em(ten: str):
    """Plugin cùng thư mục system/plugins (cbcc-an-toan, cbcc-ho-so), hoặc None. Nạp một lần rồi giữ, để
    mỗi lần mở trang không phải nạp lại và bộ nhớ đệm phân loại tệp của cbcc-an-toan còn tác dụng."""
    if ten in _ANH_EM:
        return _ANH_EM[ten]
    tep = GOC.parent / ten / "plugin.py"
    if not tep.is_file():
        return None
    spec = importlib.util.spec_from_file_location(ten.replace("-", "_") + "_cho_hom_nay", tep)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    _ANH_EM[ten] = m
    return m


# ---------------- việc ----------------
def doc_viec(root) -> list:
    p = Path(str(root)) / "Javis" / "my-tasks.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    ds = d.get("tasks") if isinstance(d, dict) else None
    return ds if isinstance(ds, list) else []


def viec_sap_han(tasks: list, hom_nay: date, so_ngay: int = SO_NGAY) -> list:
    """Việc và lịch hẹn mở trong `so_ngay` ngày tới (kể cả hôm nay) và việc quá hạn. Quá hạn đứng đầu."""
    import my_tasks
    ngay = [(hom_nay + timedelta(days=i)).isoformat() for i in range(so_ngay + 1)]
    ra = []
    for t in tasks or []:
        if not isinstance(t, dict) or my_tasks.is_habit(t):
            continue
        han = next((d for d in ngay if my_tasks.open_on(t, d)), None)
        qua_han = False
        if han is None:
            d = str(t.get("date") or "")
            if (t.get("repeat") or t.get("kind") == "appt" or t.get("status") == "done"
                    or not _NGAY.match(d) or d >= ngay[0]):
                continue
            han, qua_han = d, True
        gio = str(t.get("time") or "")
        ra.append({"id": str(t.get("id") or ""), "tieu_de": str(t.get("title") or "").strip() or "(không tên)",
                   "han": han, "gio": gio if _GIO.match(gio) else "", "qua_han": qua_han,
                   "lich_hen": t.get("kind") == "appt"})
    ra.sort(key=lambda x: (not x["qua_han"], x["han"], x["gio"] or "99:99", x["tieu_de"]))
    return ra


# ---------------- văn bản đến ----------------
def _frontmatter(p: Path) -> dict:
    try:
        dau = p.read_text(encoding="utf-8", errors="replace")[:8192]
    except OSError:
        return {}
    m = re.match(r"\A﻿?---[ \t]*\r?\n(.*?)\r?\n---", dau, re.S)
    if not m:
        return {}
    try:
        import yaml
        d = yaml.safe_load(m.group(1))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def van_ban_den(root, phan_loai=None) -> dict:
    """{cho: [tên tệp gốc chưa có phiếu], da_nhan: [{so_ky_hieu, trich_yeu, ngay_den, tep}], an_mat: n}.

    `phan_loai(path) -> 'mat' | 'noi-bo' | 'cong-khai' | ''`; mặc định dùng cbcc-an-toan, thiếu thì coi mọi tệp
    là mật (đóng khi hỏng)."""
    goc = Path(str(root)).joinpath(*THU_MUC_VB)
    kq = {"cho": [], "da_nhan": [], "an_mat": 0, "thu_muc": "/".join(THU_MUC_VB) + "/"}
    if not goc.is_dir():
        return kq
    if phan_loai is None:
        at = _anh_em("cbcc-an-toan")
        phan_loai = at.phan_loai_tep if at else (lambda _p: "mat")
    md, tep_goc = [], []
    for p in goc.rglob("*"):
        try:
            if not p.is_file() or any(x.startswith(".") for x in p.relative_to(goc).parts):
                continue
            moc = p.stat().st_mtime
        except OSError:          # tệp vừa bị xóa, đổi tên giữa lúc quét
            continue
        if p.suffix.lower() == ".md":
            md.append((p, moc))
        elif p.suffix.lower() in DUOI_GOC:
            tep_goc.append((p, moc))
    da_co = set()
    for p, moc in md:
        da_co.add((p.parent, p.stem.lower()))
        muc = phan_loai(p)
        fm = _frontmatter(p) if muc != "mat" else {}
        if fm.get("tep_goc"):
            da_co.add(Path(str(fm["tep_goc"])).name.lower())
        if muc == "mat":
            kq["an_mat"] += 1
            continue
        kq["da_nhan"].append({"so_ky_hieu": str(fm.get("so_ky_hieu") or "").strip(),
                              "trich_yeu": str(fm.get("trich_yeu") or "").strip() or p.stem,
                              "ngay_den": str(fm.get("ngay_den") or "").strip(),
                              "tep": p.relative_to(Path(str(root))).as_posix(),
                              "_mtime": moc})
    for p, moc in tep_goc:
        if (p.parent, p.stem.lower()) in da_co or p.name.lower() in da_co:
            continue
        tep = p.relative_to(Path(str(root))).as_posix()
        kq["cho"].append({"ten": p.name, "tep": tep, "cau": cau_nho_civi(tep), "_mtime": moc})
    for k in ("cho", "da_nhan"):
        kq[k].sort(key=lambda x: x["_mtime"], reverse=True)
        kq[k] = [{a: b for a, b in x.items() if a != "_mtime"} for x in kq[k][:TOI_DA]]
    return kq


# ---------------- thư ----------------
def thu_moi(gioi_han: int = 5) -> dict:
    try:
        import inbox
        ds = [x for x in inbox.danh_sach(200) if not x.get("read") and not x.get("filtered")]
    except Exception:  # noqa: BLE001
        return {"so": 0, "moi": []}
    return {"so": len(ds), "moi": [{"tieu_de": str(x.get("title") or ""), "tom_tat": str(x.get("summary") or ""),
                                   "ts": float(x.get("ts") or 0)} for x in ds[:gioi_han]]}


# ---------------- hồ sơ ----------------
def tom_tat_ho_so(root) -> dict:
    hs_mod = _anh_em("cbcc-ho-so")
    if not hs_mod or not root:
        return {}
    hs = (hs_mod.doc(root) or {}).get("ho_so") or {}
    if not hs:
        return {}
    try:
        cv = hs_mod._ten_cv(hs)
    except Exception:  # noqa: BLE001
        cv = ""
    return {"don_vi": str(hs.get("don_vi") or ""), "co_quan": str(hs.get("co_quan") or ""), "chuc_vu": cv}


# ---------------- trang ----------------
def _root_trang():
    try:
        import default_brain
        return default_brain.path(default_brain.brains_dir_from_env())
    except Exception:  # noqa: BLE001
        return None


def _hom_nay() -> date:
    try:
        import localefmt
        return localefmt.now().date()
    except Exception:  # noqa: BLE001
        return date.today()


def tong_hop(root, hom_nay: date) -> dict:
    viec = viec_sap_han(doc_viec(root), hom_nay) if root else []
    return {
        "ngay": hom_nay.isoformat(),
        "ho_so": tom_tat_ho_so(root),
        "viec": viec[:TOI_DA],
        "so_viec": len(viec),
        "so_qua_han": sum(1 for v in viec if v["qua_han"]),
        "van_ban": van_ban_den(root) if root else {"cho": [], "da_nhan": [], "an_mat": 0},
        "thu": thu_moi(),
    }


def _trang(request, ctx):
    return (GOC / "page.html").read_text(encoding="utf-8")


def _api_tong_hop(request, ctx):
    return tong_hop(_root_trang(), _hom_nay())


# ---------------- nạp văn bản ----------------
CO_TOI_DA = 25 * 1024 * 1024


_TEN_CAM_WIN = {"CON", "PRN", "AUX", "NUL"} | {f"{a}{i}" for a in ("COM", "LPT") for i in range(1, 10)}


def ten_an_toan(ten: str) -> str:
    """Tên tệp gốc bỏ đường dẫn và ký tự lạ; giữ chữ có dấu, số, gạch, chấm. Rỗng nếu không còn gì.
    Tên Windows dành riêng (CON, NUL, COM1...) được thêm tiền tố, vì bản cài Windows ghi thẳng ra đĩa."""
    ten = Path(str(ten or "").replace("\\", "/")).name.strip()
    ten = re.sub(r"[^\w.\- ]+", "", ten, flags=re.U).strip(" .")
    ten = re.sub(r"\s+", " ", ten)
    goc, duoi = Path(ten).stem, Path(ten).suffix
    if goc.split(".")[0].upper() in _TEN_CAM_WIN:
        ten = "vb-" + ten
    if len(ten) > 120:
        ten = goc[:120 - len(duoi)].rstrip(" .") + duoi
    return ten


def cau_nho_civi(tep: str) -> str:
    return f"Tiếp nhận văn bản đến: {tep}"


def nap_van_ban(root, ten: str, du_lieu: bytes, nam: int, phan_loai=None) -> dict:
    """Ghi một tệp văn bản đến vào sources/van-ban-den/<nam>/. Trả {ok, tep, cau} hoặc {ok: False, loi}."""
    if not root:
        return {"ok": False, "loi": "Chưa xác định được brain để lưu."}
    ten = ten_an_toan(ten)
    if not ten or Path(ten).suffix.lower() not in DUOI_GOC:
        return {"ok": False, "loi": "Chỉ nhận tệp PDF, Word, ODT, RTF hoặc ảnh (JPG, PNG, TIFF, HEIC)."}
    if not du_lieu:
        return {"ok": False, "loi": "Tệp rỗng."}
    if len(du_lieu) > CO_TOI_DA:
        return {"ok": False, "loi": "Tệp lớn hơn 25 MB."}
    if phan_loai is None:
        at = _anh_em("cbcc-an-toan")
        phan_loai = at.phan_loai_tep if at else (lambda _p: "mat")
    # Phân loại trên bản tạm NGOÀI brain; chỉ tệp đã qua kiểm tra mới được ghi vào brain.
    with tempfile.TemporaryDirectory(prefix="cbcc-nap-") as td:
        tam = Path(td) / ten
        tam.write_bytes(du_lieu)
        try:
            muc = phan_loai(tam)
        except Exception:  # noqa: BLE001 - không phân loại được thì đóng
            muc = "mat"
    if muc == "mat":
        return {"ok": False, "loi": "Văn bản có dấu chỉ độ mật (hoặc không kiểm tra được): không nạp, không lưu trên máy. "
                                    "Xử lý theo quy định bảo vệ bí mật nhà nước."}
    thu_muc = Path(str(root)).joinpath(*THU_MUC_VB, str(int(nam)))
    thu_muc.mkdir(parents=True, exist_ok=True)
    dich, i = thu_muc / ten, 2
    while True:
        try:
            with dich.open("xb") as f:      # "x": hai lần nạp cùng tên cùng lúc không ghi đè nhau
                f.write(du_lieu)
            break
        except FileExistsError:
            dich = thu_muc / f"{Path(ten).stem}-{i}{Path(ten).suffix}"
            i += 1
    tep = dich.relative_to(Path(str(root))).as_posix()
    return {"ok": True, "tep": tep, "cau": cau_nho_civi(tep)}


async def _api_nap(request, ctx):
    try:
        if int(request.headers.get("content-length") or 0) > CO_TOI_DA:
            return {"ok": False, "loi": "Tệp lớn hơn 25 MB."}
    except ValueError:
        pass
    from urllib.parse import unquote
    phan, co = [], 0
    async for khuc in request.stream():     # không tin content-length: dừng ngay khi vượt trần
        co += len(khuc)
        if co > CO_TOI_DA:
            return {"ok": False, "loi": "Tệp lớn hơn 25 MB."}
        phan.append(khuc)
    du_lieu = b"".join(phan)
    return nap_van_ban(_root_trang(), unquote(request.headers.get("x-ten-tep") or ""), du_lieu, _hom_nay().year)


def register(ctx):
    ctx.register_http("", _trang)
    ctx.register_http("api/tong-hop", _api_tong_hop)
    ctx.register_http("api/nap-van-ban", _api_nap, methods=("POST",))
