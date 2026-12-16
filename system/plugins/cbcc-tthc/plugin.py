"""CBCC OS - Danh mục thủ tục hành chính (TTHC): tra cứu, kết luận cấp thực hiện, nạp bản mới.

Vì sao là plugin
----------------
Thẩm quyền tiếp nhận, giải quyết một thủ tục là DỮ LIỆU do tỉnh công bố, không phải thứ để model
đoán. Plugin giữ danh mục dạng bảng và trả lời bằng tra cứu:
- Tool `cbcc_tthc` cho mọi engine: op=tra (mã hoặc tên), op=linh_vuc (thống kê theo skill),
  op=uu_tien (20 thủ tục nên dựng skill thẩm định chi tiết), op=nap (nạp bản danh mục mới, báo thay đổi).
- Bản kèm theo: `danh-muc-hcm.json` (TP.HCM, cập nhật đến 10/10/2026). Đơn vị nạp bản mới thì bản
  của brain nằm ở `<brain>/Javis/cbcc/tthc/danh-muc.json` và được dùng trước.

An toàn
-------
- Chỉ đọc, trừ op=nap: ghi bản danh mục của brain và báo cáo thay đổi, chỉ khi xac_nhan=true.
- Tệp nạp đi qua rào `cbcc-an-toan` (tool nằm trong nhóm đọc tệp), nên tệp `muc_do: mat` bị chặn.
- Danh mục là văn bản công khai; không chứa dữ liệu cá nhân.
"""
from __future__ import annotations

import importlib.util
import json
import re
import time
import unicodedata
from pathlib import Path

GOC = Path(__file__).resolve().parent
TEP_KEM = GOC / "danh-muc-hcm.json"
TEP_UU_TIEN = GOC / "uu-tien.json"
THU_MUC_BRAIN = ("Javis", "cbcc", "tthc")
CAP_XA = {"xa", "tinh_va_xa", "tinh_xa_khac"}
TEN_CAP = {"tinh": "cấp tỉnh", "xa": "cấp xã", "tinh_va_xa": "vừa tỉnh vừa xã", "tinh_xa_khac": "tỉnh, xã và cơ quan khác",
           "khac": "cơ quan khác", "lien_thong": "liên thông"}
_CACHE: dict = {}


def khong_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _tep_brain(root) -> Path | None:
    return Path(str(root)).joinpath(*THU_MUC_BRAIN, "danh-muc.json") if root else None


def nap_du_lieu(root=None) -> dict:
    """Danh mục đang dùng: bản của brain nếu có, không thì bản kèm plugin."""
    p = _tep_brain(root)
    tep = p if p and p.is_file() else TEP_KEM
    khoa = (str(tep), tep.stat().st_mtime)
    if _CACHE.get("khoa") != khoa:
        d = json.loads(tep.read_text(encoding="utf-8"))
        for x in d["thu_tuc"]:
            x["_tim"] = " ".join(re.split(r"\W+", khong_dau(x["ten"]) + " " + khong_dau(x["linh_vuc"])))
        _CACHE.update(khoa=khoa, du_lieu=d, nguon="brain" if tep != TEP_KEM else "kem-theo")
    return {**_CACHE["du_lieu"], "_nguon_tep": _CACHE["nguon"]}


def ket_luan_cap(x: dict) -> str:
    cap = set(x.get("cap") or [])
    if "xa" in cap and cap <= {"xa", "khac"}:
        return "THUỘC CẤP XÃ" + (" (có cả cơ quan khác cùng thực hiện)" if "khac" in cap else "")
    if cap & {"tinh_va_xa", "tinh_xa_khac"}:
        return "VỪA TỈNH VỪA XÃ: đọc quyết định công bố để biết phần việc của xã"
    if "lien_thong" in cap:
        return "LIÊN THÔNG: xã làm phần việc của mình theo quy trình liên thông"
    if "tinh" in cap:
        return "THUỘC CẤP TỈNH: xã không giải quyết; hướng dẫn nộp đúng nơi hoặc chuyển"
    if "khac" in cap:
        return "THUỘC CƠ QUAN KHÁC: xã không giải quyết"
    return "CHƯA XÁC ĐỊNH: danh mục không đánh dấu cấp"


def tra(root, q: str, chi_cap_xa: bool = False, toi_da: int = 8) -> list:
    d = nap_du_lieu(root)
    q = str(q or "").strip()
    ds = d["thu_tuc"]
    if chi_cap_xa:
        ds = [x for x in ds if set(x["cap"]) & (CAP_XA | {"lien_thong"})]
    if re.fullmatch(r"\d+(\.\d+)+", q):
        return [x for x in ds if x["ma"] == q][:toi_da]
    cum = " ".join(re.split(r"\W+", khong_dau(q))).strip()
    nguyen = [x for x in ds if cum and cum in x["_tim"]]
    if nguyen:    # khớp nguyên cụm thì chỉ trả các dòng đó, thủ tục gốc (tên ngắn) trước
        return sorted(nguyen, key=lambda x: len(x["ten"]))[:toi_da]
    tu = [t for t in re.split(r"\W+", khong_dau(q)) if len(t) > 1]
    if not tu:
        return []
    cham = []
    for x in ds:
        diem = sum(1 for t in tu if re.search(rf"\b{re.escape(t)}\b", x["_tim"]))
        if diem:
            # ưu tiên khớp nhiều từ, rồi tên ngắn (thủ tục gốc trước biến thể)
            cham.append((-diem, len(x["ten"]), x))
    cham.sort(key=lambda c: (c[0], c[1]))
    nguong = max(1 if len(tu) == 1 else 2, -(-len(tu) * 3 // 5))     # khớp ít nhất 60% số từ
    cham = [c for c in cham if -c[0] >= nguong]
    if cham:
        tot = -cham[0][0]
        cham = [c for c in cham if -c[0] >= max(nguong, tot - 1)]
    return [c[2] for c in cham[:toi_da]]


def mo_ta_dong(x: dict) -> str:
    dvc = {"toan_trinh": "DVC trực tuyến toàn trình", "mot_phan": "DVC trực tuyến một phần"}.get(x.get("dvc"), "chưa có DVC trực tuyến")
    return (f"- {x['ma'] or '(không mã)'} | {x['ten']} | lĩnh vực {x['linh_vuc']} | {', '.join(TEN_CAP[c] for c in x['cap'])} "
            f"=> {ket_luan_cap(x)} | QĐ công bố {x['quyet_dinh_cong_bo'] or 'không ghi'} | {dvc}"
            f"{' | làm phi địa giới' if x.get('phi_dia_gioi') else ''} | skill: {x.get('skill') or 'chưa có skill lĩnh vực'}")


def thong_ke(root) -> dict:
    d = nap_du_lieu(root)
    xa = [x for x in d["thu_tuc"] if set(x["cap"]) & CAP_XA]
    theo_skill: dict = {}
    for x in xa:
        theo_skill.setdefault(x.get("skill") or "", []).append(x)
    return {"tong": len(d["thu_tuc"]), "xa": len(xa), "theo_skill": theo_skill, "meta": d.get("_meta", {})}


def _skill_da_co(root, ma: str) -> str:
    goc = Path(str(root)) / "skills" if root else None
    if not goc or not goc.is_dir():
        return ""
    for p in goc.glob("*/SKILL.md"):
        try:
            dau = p.read_text(encoding="utf-8")[:1500]
        except OSError:
            continue
        if re.search(rf"(?m)^ma_tthc:\s*\"?{re.escape(ma)}\"?\s*$", dau):
            return p.parent.name
    return ""


def uu_tien(root) -> list:
    cfg = json.loads(TEP_UU_TIEN.read_text(encoding="utf-8"))
    d = {x["ma"]: x for x in nap_du_lieu(root)["thu_tuc"] if x["ma"]}
    return [{"ma": m, "thu_tuc": d.get(m), "skill_tham_dinh": _skill_da_co(root, m)} for m in cfg["ma"]]


# ---------------- nạp bản mới ----------------
def _module(ten: str):
    spec = importlib.util.spec_from_file_location(f"cbcc_tthc_{ten}", GOC / f"{ten}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def doc_tep(p: Path) -> list:
    """Đọc tệp danh mục mới thành danh sách thủ tục đã chuẩn hóa."""
    ch = _module("chuan_hoa")
    if p.suffix.lower() == ".json":
        d = json.loads(p.read_text(encoding="utf-8"))
        ds = d["thu_tuc"] if isinstance(d, dict) else d
        if ds and "cot" in ds[0]:
            return ch.chuan_hoa(ds)
        return ds
    if p.suffix.lower() == ".pdf":
        try:
            import pdfplumber  # noqa: F401
        except ImportError as e:
            raise RuntimeError("Máy chưa có thư viện pdfplumber để đọc bảng trong PDF. Dùng bản Excel/JSON của danh mục, "
                               "hoặc nhờ quản trị cài pdfplumber.") from e
        return ch.chuan_hoa(_module("doc_pdf").doc(str(p)))
    raise RuntimeError("Chỉ nạp được tệp .pdf (mẫu Thông báo danh mục TTHC) hoặc .json.")


def so_sanh(cu: list, moi: list) -> dict:
    k = lambda x: x["ma"] or ("#" + khong_dau(x["ten"]))  # noqa: E731
    a, b = {k(x): x for x in cu}, {k(x): x for x in moi}
    doi_cap = [(a[m], b[m]) for m in a.keys() & b.keys() if set(a[m]["cap"]) != set(b[m]["cap"])]
    doi_qd = [(a[m], b[m]) for m in a.keys() & b.keys()
              if a[m]["quyet_dinh_cong_bo"] != b[m]["quyet_dinh_cong_bo"] and set(a[m]["cap"]) == set(b[m]["cap"])]
    return {"them": [b[m] for m in b.keys() - a.keys()], "bo": [a[m] for m in a.keys() - b.keys()],
            "doi_cap": doi_cap, "doi_qd": doi_qd}


def bao_cao_md(ss: dict, nguon: str, ngay: str) -> str:
    def xa(x):
        return bool(set(x["cap"]) & CAP_XA)
    dong = [f"# Thay đổi danh mục thủ tục hành chính ({ngay})", f"Nguồn mới: {nguon}", "",
            f"Thêm {len(ss['them'])}, bỏ {len(ss['bo'])}, đổi cấp thực hiện {len(ss['doi_cap'])}, "
            f"đổi quyết định công bố {len(ss['doi_qd'])}. Dòng có dấu * liên quan cấp xã.", ""]
    for tieu_de, ds in (("Thêm", ss["them"]), ("Bỏ", ss["bo"])):
        if ds:
            dong.append(f"## {tieu_de}")
            dong += [f"- {'*' if xa(x) else ''}{x['ma']} {x['ten']} ({', '.join(TEN_CAP[c] for c in x['cap'])})" for x in ds]
            dong.append("")
    if ss["doi_cap"]:
        dong.append("## Đổi cấp thực hiện")
        dong += [f"- {'*' if xa(c) or xa(m) else ''}{m['ma']} {m['ten']}: {', '.join(TEN_CAP[x] for x in c['cap'])} -> "
                 f"{', '.join(TEN_CAP[x] for x in m['cap'])}" for c, m in ss["doi_cap"]]
        dong.append("")
    if ss["doi_qd"]:
        dong.append("## Đổi quyết định công bố")
        dong += [f"- {'*' if xa(m) else ''}{m['ma']} {m['ten']}: {c['quyet_dinh_cong_bo']} -> {m['quyet_dinh_cong_bo']}"
                 for c, m in ss["doi_qd"]]
    dong.append("\nSkill thẩm định có `ma_tthc` trùng mã bị bỏ hoặc đổi cấp: rà lại mục Vai trò và thẩm quyền.")
    return "\n".join(dong) + "\n"


def nap(root, p: Path, cap_nhat_den: str, nguon: str, xac_nhan: bool, ngay: str | None = None) -> dict:
    moi = doc_tep(p)
    if len(moi) < 50:
        return {"ok": False, "loi": f"Chỉ đọc được {len(moi)} dòng; tệp không giống danh mục TTHC. Không ghi gì."}
    cu = nap_du_lieu(root)["thu_tuc"]
    ss = so_sanh(cu, moi)
    ngay = ngay or time.strftime("%Y-%m-%d")
    bc = bao_cao_md(ss, nguon or p.name, ngay)
    if not xac_nhan:
        return {"ok": True, "xem_truoc": True, "so_dong": len(moi), "bao_cao": bc}
    dich = _tep_brain(root)
    dich.parent.mkdir(parents=True, exist_ok=True)
    meta = {"nguon": nguon or p.name, "cap_nhat_den": cap_nhat_den, "nap_ngay": ngay, "muc_do": "cong-khai",
            "ghi_chu": "Đọc bằng máy; đối chiếu bản gốc khi dùng cho kết luận chính thức."}
    sach = [{k: v for k, v in x.items() if not k.startswith("_")} for x in moi]
    tmp = dich.with_name(dich.name + ".tmp")
    tmp.write_text(json.dumps({"_meta": meta, "thu_tuc": sach}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(dich)
    tep_bc = Path(str(root)) / "exports" / f"tthc-thay-doi-{ngay}.md"
    tep_bc.parent.mkdir(parents=True, exist_ok=True)
    tep_bc.write_text(bc, encoding="utf-8")
    _CACHE.clear()
    return {"ok": True, "so_dong": len(moi), "bao_cao": bc, "tep_bao_cao": str(tep_bc.relative_to(Path(str(root))))}


# ---------------- tool ----------------
def _tool(args, ctx) -> str:
    root = str(getattr(ctx, "vault_root", "") or "")
    a = args if isinstance(args, dict) else {}
    op = str(a.get("op") or "tra").strip().lower()
    if op == "tra":
        q = str(a.get("q") or "").strip()
        if not q:
            return "ERROR: cần q (mã thủ tục như 1.001193, hoặc vài từ trong tên)."
        kq = tra(root, q, a.get("chi_cap_xa") is True)
        meta = nap_du_lieu(root).get("_meta", {})
        dau = (f"Danh mục: {meta.get('nguon', '')} (cập nhật đến {meta.get('cap_nhat_den', '?')}, phạm vi "
               f"{meta.get('pham_vi', 'theo tệp đã nạp')}).")
        if not kq:
            return dau + f"\nKhông thấy thủ tục khớp '{q}'. Không kết luận thẩm quyền từ trí nhớ; hỏi lại tên đầy đủ hoặc mã."
        return (dau + "\n" + "\n".join(mo_ta_dong(x) for x in kq)
                + "\nNhiều dòng khớp thì hỏi người dùng đúng thủ tục nào trước khi kết luận. Thành phần hồ sơ, thời hạn: đọc "
                "quyết định công bố hoặc tra mã trên Cổng dịch vụ công quốc gia.")
    if op == "linh_vuc":
        tk = thong_ke(root)
        dong = [f"{tk['xa']}/{tk['tong']} thủ tục có phần việc cấp xã (cập nhật đến {tk['meta'].get('cap_nhat_den', '?')})."]
        for sk, ds in sorted(tk["theo_skill"].items(), key=lambda kv: -len(kv[1])):
            lv = sorted({x["linh_vuc"] for x in ds})
            dong.append(f"- {sk or 'chưa có skill (an ninh, trật tự)'}: {len(ds)} thủ tục; lĩnh vực: {', '.join(lv)}")
        return "\n".join(dong)
    if op == "uu_tien":
        ds = uu_tien(root)
        dong = ["20 thủ tục nên dựng skill thẩm định chi tiết. Danh sách ƯỚC ĐOÁN, chưa theo số hồ sơ thật của đơn vị:"]
        for m in ds:
            x = m["thu_tuc"]
            ten = x["ten"] if x else "(mã không còn trong danh mục)"
            trang = f"đã có skill {m['skill_tham_dinh']}" if m["skill_tham_dinh"] else "chưa có: cbcc_skill op=tao ma_tthc=" + m["ma"]
            dong.append(f"- {m['ma']} {ten[:90]} - {trang}")
        return "\n".join(dong)
    if op == "nap":
        raw = str(a.get("path") or "").strip()
        if not raw or not root:
            return "ERROR: cần path tới tệp danh mục trong brain."
        try:
            import mcp_hub
            p = mcp_hub._safe_read_path(root, raw, cho_phep_staging=True)
        except Exception as e:  # noqa: BLE001
            return f"ERROR: {e}"
        if not p or not Path(p).is_file():
            return f"ERROR: không có tệp {raw}"
        try:
            kq = nap(root, Path(p), str(a.get("cap_nhat_den") or ""), str(a.get("nguon") or ""), a.get("xac_nhan") is True)
        except RuntimeError as e:
            return f"ERROR: {e}"
        if not kq["ok"]:
            return "ERROR: " + kq["loi"]
        if kq.get("xem_truoc"):
            return (f"XEM TRƯỚC, CHƯA GHI. Đọc được {kq['so_dong']} thủ tục.\n{kq['bao_cao'][:3000]}\nTrình người dùng; đồng ý thì "
                    "gọi lại với xac_nhan=true.")
        return f"Đã nạp {kq['so_dong']} thủ tục. Báo cáo thay đổi: {kq['tep_bao_cao']}.\n{kq['bao_cao'][:2000]}"
    return "ERROR: op phải là tra, linh_vuc, uu_tien hoặc nap."


def register(ctx):
    ctx.register_tool(
        "cbcc_tthc",
        "Danh mục thủ tục hành chính (TTHC) của tỉnh/thành. op=tra q=<mã như 1.001193 hoặc vài từ trong tên> [chi_cap_xa]: "
        "trả cấp thực hiện (tỉnh, xã, vừa tỉnh vừa xã), quyết định công bố, DVC trực tuyến, skill trình ký theo lĩnh vực. DÙNG "
        "TRƯỚC KHI KẾT LUẬN THẨM QUYỀN với hồ sơ TTHC; không đoán thẩm quyền từ trí nhớ. op=linh_vuc: thống kê thủ tục cấp xã "
        "theo skill. op=uu_tien: 20 thủ tục nên dựng skill thẩm định. op=nap path [cap_nhat_den nguon] xac_nhan: nạp bản "
        "danh mục mới (PDF mẫu Thông báo hoặc JSON), báo thêm, bỏ, đổi cấp; chỉ ghi khi người dùng đã đồng ý bản xem trước.",
        _tool,
        schema={"type": "object", "properties": {
            "op": {"type": "string", "enum": ["tra", "linh_vuc", "uu_tien", "nap"]},
            "q": {"type": "string"}, "chi_cap_xa": {"type": "boolean"},
            "path": {"type": "string"}, "cap_nhat_den": {"type": "string"}, "nguon": {"type": "string"},
            "xac_nhan": {"type": "boolean"}}, "required": ["op"]},
        min_mode="readonly",
        op_modes={"tra": "readonly", "linh_vuc": "readonly", "uu_tien": "readonly", "nap": "safe"},
        emoji="📋",
    )
