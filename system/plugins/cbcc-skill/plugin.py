"""CBCC OS - Xưởng skill thẩm định: tạo, hoàn thiện, chọn, vá và đề xuất skill thẩm định hồ sơ.

Vì sao là plugin
----------------
Skill của Civi là `skills/<slug>/SKILL.md` trong brain, và lõi đã biết dùng (`javis_use_skill`).
Cái lõi chưa có là một QUY TRÌNH cho cán bộ không biết viết skill: dựng từ khung, điền từng phần
theo văn bản gốc, chạy thử, sửa dần khi thẩm định thật, rồi đề xuất lên Civi Store cho Admin
duyệt. Toàn bộ nằm ở đây để không phải sửa lõi:
- Tool `cbcc_skill` cho mọi engine (op ở hàm `register`).
- Trang `/ext/cbcc-skill/`: danh sách skill, trình hướng dẫn 9 bước, lịch sử, đề xuất.

Hình dạng skill
---------------
Một skill thẩm định là SKILL.md theo Hiến chương Civi Store, chia các mục `## <tên>` cố định
(MUC). Ô còn trống mang nhãn `[CẦN BỔ SUNG...]`; mức hoàn thiện đếm trên các mục bắt buộc còn
nhãn đó. Không có JSON đi kèm: SKILL.md là nguồn duy nhất, người dùng sửa tay vẫn đọc được.

An toàn
-------
- Mọi thay đổi skill qua tool đều phải có `xac_nhan=true`, nghĩa là người dùng đã đồng ý bản xem
  trước; thiếu thì chỉ trả bản xem trước. Trang web là người dùng bấm, nên tự coi là đã xác nhận.
- Mỗi lần ghi lưu bản cũ vào `<brain>/Javis/cbcc/skill-phien-ban/<slug>/<phiên bản>.md`.
- Đề xuất lên Civi Store: lọc dữ liệu cá nhân, đóng zip trên máy, trả đường dẫn issue mẫu.
  KHÔNG tự gửi: người dùng tự đính kèm và bấm gửi.
"""
from __future__ import annotations

import io
import json
import re
import time
import unicodedata
import urllib.parse
import zipfile
from pathlib import Path

GOC = Path(__file__).resolve().parent
KHUNG = GOC / "khung"
NHOM = "Thẩm định hồ sơ"
TIEN_TO = "dv-tham-dinh-"
NHAN_TRONG = "[CẦN BỔ SUNG"
THU_MUC_PHIEN_BAN = ("Javis", "cbcc", "skill-phien-ban")
THU_MUC_DE_XUAT = ("exports", "de-xuat-skill")
KHO = "pegasus3009/cbcc-store"
MO_TA_TOI_DA = 150
NGAY_CU = 180
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")

# Mục của một skill thẩm định: (khóa, tiêu đề ## trong SKILL.md)
MUC = [
    ("khi_nao_dung", "Khi nào dùng"),
    ("nguon", "Nguồn"),
    ("vai_tro", "Vai trò và thẩm quyền"),
    ("can_cu", "Căn cứ pháp lý"),
    ("thanh_phan", "Thành phần hồ sơ"),
    ("dieu_kien", "Điều kiện"),
    ("rui_ro", "Rủi ro thường gặp"),
    ("quy_trinh", "Quy trình bắt buộc"),
    ("dau_ra", "Định dạng đầu ra"),
    ("nguyen_tac", "Nguyên tắc sống còn"),
    ("phieu", "Phiếu tự kiểm tra"),
    ("loi_thuong_gap", "Lỗi thường gặp"),
    ("lich_su", "Lịch sử phiên bản"),
]
TEN_MUC = dict(MUC)
MUC_BAT_BUOC = ("khi_nao_dung", "nguon", "vai_tro", "can_cu", "thanh_phan", "dieu_kien", "rui_ro", "dau_ra")

# Trình hướng dẫn 9 bước: (số, tiêu đề, mục skill bước đó sửa hoặc None)
BUOC = [
    (1, "Loại hồ sơ", None),
    (2, "Vai trò và thẩm quyền", "vai_tro"),
    (3, "Căn cứ pháp lý", "can_cu"),
    (4, "Thành phần hồ sơ", "thanh_phan"),
    (5, "Điều kiện", "dieu_kien"),
    (6, "Rủi ro thường gặp", "rui_ro"),
    (7, "Mẫu đầu ra", "dau_ra"),
    (8, "Chạy thử", None),
    (9, "Lưu, đề xuất", None),
]

LOAI_KHUNG = {
    "gcn-lan-dau": "dv-tham-dinh-gcn-lan-dau",
    "chuyen-muc-dich": "dv-tham-dinh-chuyen-muc-dich",
    "chuyen-vi-tri-dat-o": "dv-tham-dinh-chuyen-vi-tri-dat-o",
    "dat-da-muc-dich": "dv-tham-dinh-dat-da-muc-dich",
}


# ---------------- chữ ----------------
def khong_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def tao_slug(ten: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", khong_dau(ten)).strip("-")
    return s[:48].strip("-")


def _ghi(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def _hom_nay() -> str:
    return time.strftime("%Y-%m-%d")


# ---------------- đọc, ghi SKILL.md ----------------
def tach(text: str) -> tuple[str, str, list]:
    """Trả (khối frontmatter thô gồm cả hai dấu ---, phần mở đầu, [(tiêu đề, nội dung)])."""
    fm, than = "", text
    if text.startswith("---"):
        phan = text.split("---", 2)
        if len(phan) == 3:
            fm, than = "---" + phan[1] + "---", phan[2]
    khoi = re.split(r"(?m)^## +", than)
    dau = khoi[0]
    cac = []
    for k in khoi[1:]:
        tieu_de, _, noi = k.partition("\n")
        cac.append((tieu_de.strip(), noi.strip("\n")))
    return fm, dau, cac


def ghep(fm: str, dau: str, cac: list) -> str:
    ra = fm + dau.rstrip("\n") + "\n"
    for tieu_de, noi in cac:
        ra += f"\n## {tieu_de}\n{noi.strip()}\n"
    return ra


def doc_fm(fm: str) -> dict:
    if not fm:
        return {}
    try:
        import yaml
        d = yaml.safe_load(fm.strip("-\n")) or {}
        return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in d.items()} if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def dat_fm(fm: str, khoa: str, gia_tri: str) -> str:
    """Đổi một khóa đơn dòng trong frontmatter, giữ nguyên phần còn lại; thiếu thì thêm."""
    dong = f"{khoa}: {gia_tri}"
    if re.search(rf"(?m)^{re.escape(khoa)}:.*$", fm):
        return re.sub(rf"(?m)^{re.escape(khoa)}:.*$", lambda _m: dong, fm, count=1)
    return fm[:-3].rstrip("\n") + "\n" + dong + "\n---" if fm.endswith("---") else fm


def _muc_tu_khoa(muc: str) -> str | None:
    m = str(muc or "").strip()
    if m in TEN_MUC:
        return m
    k = khong_dau(m)
    for khoa, ten in MUC:
        if khong_dau(ten) == k:
            return khoa
    return None


def _thu_muc_skill(root) -> Path:
    return Path(str(root)) / "skills"


def la_skill_tham_dinh(slug: str, fm: dict) -> bool:
    return slug.startswith(TIEN_TO) or str(fm.get("group") or "").strip() == NHOM


def doc_skill(root, slug: str) -> dict | None:
    if not SLUG_RE.match(slug or ""):
        return None
    p = _thu_muc_skill(root) / slug / "SKILL.md"
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8")
    fm, dau, cac = tach(text)
    return {"slug": slug, "duong": p, "text": text, "fm_tho": fm, "fm": doc_fm(fm), "dau": dau, "muc": cac}


def _noi_muc(sk: dict, khoa: str) -> str | None:
    ten = TEN_MUC[khoa]
    return next((noi for t, noi in sk["muc"] if t == ten), None)


# ---------------- đánh giá ----------------
def muc_do(sk: dict) -> dict:
    """Mức hoàn thiện: % mục bắt buộc đã có nội dung và không còn nhãn [CẦN BỔ SUNG]."""
    con_trong, xong = [], 0
    for k in MUC_BAT_BUOC:
        noi = _noi_muc(sk, k)
        if noi and noi.strip() and NHAN_TRONG not in noi:
            xong += 1
        else:
            con_trong.append(k)
    return {"phan_tram": round(100 * xong / len(MUC_BAT_BUOC)), "con_trong": con_trong,
            "so_nhan": sk["text"].count(NHAN_TRONG)}


def _ngay(s) -> str:
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(s or ""))
    if m:
        return m.group(0)
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", str(s or ""))
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else ""


def can_cu_het_hieu_luc(sk: dict, hom_nay: str | None = None) -> list:
    """Dòng trong bảng Căn cứ pháp lý có cột 'Hết hiệu lực' đã tới (so với hôm nay)."""
    hom_nay = hom_nay or _hom_nay()
    noi = _noi_muc(sk, "can_cu") or ""
    ra = []
    for dong in noi.splitlines():
        if not dong.startswith("|") or "---" in dong or "Số hiệu" in dong:
            continue
        o = [x.strip() for x in dong.strip().strip("|").split("|")]
        if len(o) >= 4 and _ngay(o[3]) and _ngay(o[3]) <= hom_nay:
            ra.append({"so_hieu": o[0], "het_hieu_luc": _ngay(o[3])})
    return ra


def kiem_tra(sk: dict, hom_nay: str | None = None) -> dict:
    """Kiểm theo Hiến chương Civi Store và độ mới. Trả {loi: [...], canh_bao: [...]}."""
    hom_nay = hom_nay or _hom_nay()
    fm, text, loi, cb = sk["fm"], sk["text"], [], []
    slug = sk["slug"]
    if not slug.startswith("dv-"):
        loi.append("slug phải bắt đầu bằng 'dv-'")
    if fm.get("slug") and fm["slug"] != slug:
        loi.append(f"slug trong frontmatter ('{fm['slug']}') khác tên thư mục")
    for k in ("name", "description", "group"):
        if not str(fm.get(k) or "").strip():
            loi.append(f"thiếu {k}")
    if len(str(fm.get("description") or "")) > MO_TA_TOI_DA:
        loi.append(f"description dài {len(str(fm['description']))} ký tự, tối đa {MO_TA_TOI_DA}")
    for k in ("khi_nao_dung", "nguon"):
        if _noi_muc(sk, k) is None:
            loi.append(f"thiếu mục '## {TEN_MUC[k]}'")
    nguon = _noi_muc(sk, "nguon") or ""
    for nhan in ("Bắt buộc", "Tham khảo", "Cấm"):
        if nhan not in nguon:
            loi.append(f"mục Nguồn thiếu dòng '{nhan}'")
    if "\u2014" in text:
        loi.append("có gạch dài (em dash)")
    md = muc_do(sk)
    if md["so_nhan"]:
        cb.append(f"còn {md['so_nhan']} chỗ [CẦN BỔ SUNG] ở: " + ", ".join(TEN_MUC[k] for k in md["con_trong"]))
    for r in can_cu_het_hieu_luc(sk, hom_nay):
        cb.append(f"căn cứ {r['so_hieu']} hết hiệu lực từ {r['het_hieu_luc']}: cập nhật văn bản thay thế")
    cn = _ngay(fm.get("cap_nhat"))
    if cn:
        try:
            tuoi = (time.mktime(time.strptime(hom_nay, "%Y-%m-%d")) - time.mktime(time.strptime(cn, "%Y-%m-%d"))) / 86400
            if tuoi > NGAY_CU:
                cb.append(f"đã {int(tuoi)} ngày chưa cập nhật (quá {NGAY_CU} ngày): rà lại căn cứ")
        except ValueError:
            pass
    return {"loi": loi, "canh_bao": cb}


def tom_tat(sk: dict) -> dict:
    fm = sk["fm"]
    md = muc_do(sk)
    kt = kiem_tra(sk)
    return {"slug": sk["slug"], "ten": fm.get("name") or sk["slug"], "phien_ban": str(fm.get("version") or ""),
            "trang_thai": fm.get("trang_thai") or ("khung" if md["so_nhan"] else "san-sang"),
            "loai": fm.get("loai_ho_so") or "", "tu_khoa": list(fm.get("tu_khoa") or []),
            "cap_nhat": _ngay(fm.get("cap_nhat")), "phan_tram": md["phan_tram"], "con_trong": md["con_trong"],
            "so_nhan": md["so_nhan"], "loi": kt["loi"], "canh_bao": kt["canh_bao"]}


def danh_sach(root) -> list:
    goc = _thu_muc_skill(root) if root else None
    if not goc or not goc.is_dir():
        return []
    ra = []
    for p in sorted(goc.iterdir()):
        if not p.is_dir() or not (p / "SKILL.md").is_file():
            continue
        sk = doc_skill(root, p.name)
        if sk and la_skill_tham_dinh(p.name, sk["fm"]):
            ra.append(tom_tat(sk))
    return ra


# ---------------- gợi ý skill cho một hồ sơ ----------------
def goi_y(root, mo_ta: str, toi_da: int = 3) -> list:
    """Xếp hạng skill theo mô tả hồ sơ (tên tệp, trích yếu, đoạn văn bản)."""
    t = khong_dau(mo_ta)
    ra = []
    for s in danh_sach(root):
        diem = 0
        for kw in s["tu_khoa"]:
            if khong_dau(kw) and khong_dau(kw) in t:
                diem += 3 + len(khong_dau(kw).split()) // 2
        ten = [w for w in re.findall(r"[a-z0-9]+", khong_dau(s["ten"])) if len(w) > 2 and w not in ("tham", "dinh", "ho")]
        diem += sum(1 for w in set(ten) if w in t)
        if s["loai"] and khong_dau(s["loai"]).replace("-", " ") in t:
            diem += 2
        ra.append({**s, "diem": diem})
    ra.sort(key=lambda x: (-x["diem"], -x["phan_tram"], x["slug"]))
    return ra[:toi_da]


def khoi_hoi(goi: list) -> str:
    """Khối JAVIS_ASK cho Civi hỏi người dùng chọn skill (tối đa 4 nút, nút cuối là không dùng)."""
    nut = []
    for s in goi[:3]:
        mo = f"v{s['phien_ban']}, hoàn thiện {s['phan_tram']}%" + (", còn chỗ trống" if s["so_nhan"] else "")
        nut.append({"label": s["ten"][:60], "desc": mo})
    nut.append({"label": "Không dùng skill", "desc": "Thẩm định theo quy định chung, ghi rõ CẦN XÁC MINH"})
    return "<!-- JAVIS_ASK: " + json.dumps({"question": "Thẩm định hồ sơ này bằng skill nào?", "header": "Skill thẩm định",
                                             "options": nut}, ensure_ascii=False) + " -->"


# ---------------- tạo, sửa, phiên bản ----------------
def _tthc(root, ma: str) -> dict | None:
    """Một dòng của danh mục TTHC (plugin cbcc-tthc cạnh đây), hoặc None."""
    import importlib.util
    tep = GOC.parent / "cbcc-tthc" / "plugin.py"
    if not tep.is_file():
        return None
    spec = importlib.util.spec_from_file_location("cbcc_tthc_cho_xuong", tep)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    kq = m.tra(root, str(ma).strip())
    if not kq:
        return None
    x = dict(kq[0])
    x["ket_luan_cap"] = m.ket_luan_cap(x)
    x["ten_cap"] = ", ".join(m.TEN_CAP[c] for c in x["cap"])
    x["cap_nhat_den"] = m.nap_du_lieu(root).get("_meta", {}).get("cap_nhat_den", "")
    return x


# Khung NN&MT được dùng lại cho thủ tục lĩnh vực khác: các mục chỉ đúng cho đất đai thay bằng bản chung.
VAI_TRO_CHUNG = ("Bạn là CHUYÊN VIÊN THẨM ĐỊNH HỒ SƠ thủ tục hành chính của UBND cấp xã, hoạt động theo mô hình chính "
                 "quyền địa phương 2 cấp (từ 01/7/2025).\nBạn chỉ RÀ SOÁT và ĐỀ XUẤT. Quyết định cuối cùng thuộc người có "
                 "thẩm quyền (Chủ tịch/UBND xã).\nĐơn vị, địa bàn, tên người ký: đọc từ hồ sơ công vụ của người dùng "
                 "(`cbcc_ho_so` op=xem), không ghi cứng.")
RUI_RO_CHUNG = ("- Thông tin không khớp giữa đơn, tờ khai và giấy tờ kèm theo (họ tên, ngày tháng, số liệu)\n"
                "- Hồ sơ không thuộc thẩm quyền cấp xã hoặc thuộc nơi cư trú, nơi có đất, nơi đặt trụ sở khác\n"
                "- Giấy tờ hết hiệu lực, bản sao chưa chứng thực khi quy định yêu cầu\n"
                "- Quá thời hạn giải quyết hoặc hồ sơ chuyển tiếp từ cấp huyện cũ (trước 01/7/2025)\n"
                "- [CẦN BỔ SUNG: rủi ro riêng của thủ tục này, rút từ hồ sơ thật]")


def _cat_tu(s: str, n: int) -> str:
    """Cắt chuỗi tối đa n ký tự tại ranh giới từ, bỏ dấu câu treo ở cuối."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(" ,;:(/-")


def _dien_tu_tthc(fm: str, cac: list, x: dict, dat_dai: bool) -> tuple[str, list]:
    qd = x.get("quyet_dinh_cong_bo") or "[CẦN BỔ SUNG: quyết định công bố]"
    fm = dat_fm(fm, "description", json.dumps(
        _cat_tu(f"Thẩm định hồ sơ thủ tục mã {x['ma']} ({x['linh_vuc']}) cấp xã: thẩm quyền, thành phần, điều kiện, rủi ro. "
                "Bản khung cần hoàn thiện.", MO_TA_TOI_DA), ensure_ascii=False))
    fm = dat_fm(fm, "ma_tthc", json.dumps(x["ma"]))
    fm = dat_fm(fm, "linh_vuc_tthc", json.dumps(x["linh_vuc"], ensure_ascii=False))
    fm = dat_fm(fm, "cap_thuc_hien", json.dumps(x["ten_cap"], ensure_ascii=False))
    fm = dat_fm(fm, "quyet_dinh_cong_bo", json.dumps(qd, ensure_ascii=False))
    nguon_dm = f"danh mục TTHC của tỉnh/thành (cập nhật đến {x.get('cap_nhat_den') or '?'}, tool `cbcc_tthc`)"
    moi = []
    for t, n in cac:
        if t == "Khi nào dùng":
            n = (f"- Người dùng gửi hồ sơ thủ tục \"{x['ten'][:160]}\" (mã {x['ma']}, lĩnh vực {x['linh_vuc']}) và nói: "
                 "\"thẩm định hồ sơ này\".\n- Không dùng cho biến thể khác của thủ tục (có yếu tố nước ngoài, đăng ký lại, lưu "
                 "động...) nếu biến thể đó có mã riêng: tra `cbcc_tthc` op=tra.")
        elif t == "Vai trò và thẩm quyền":
            n = ((n if dat_dai else VAI_TRO_CHUNG) + f"\n\nCấp thực hiện theo {nguon_dm}: **{x['ten_cap']}** => "
                 f"{x['ket_luan_cap']}. Quyết định công bố: {qd}. Trước mỗi lần thẩm định, tra lại `cbcc_tthc` op=tra "
                 f"q={x['ma']} vì danh mục có thể đã đổi.\n[CẦN BỔ SUNG: điều, khoản giao thẩm quyền cho xã]")
        elif t == "Căn cứ pháp lý":
            n = n.replace("| [CẦN BỔ SUNG: quyết định phân cấp và quyết định công bố TTHC của tỉnh/thành phố] | | | | |",
                          f"| {qd} | Quyết định công bố TTHC mã {x['ma']} (theo {nguon_dm}) | [CẦN BỔ SUNG] | | [CẦN BỔ SUNG: tệp trong kho] |\n"
                          "| [CẦN BỔ SUNG: quyết định phân cấp, ủy quyền của tỉnh/thành phố nếu có] | | | | |")
        elif t == "Thành phần hồ sơ":
            n = (f"Chép đúng danh mục giấy tờ của thủ tục mã {x['ma']} trong quyết định công bố {qd} (hoặc tra mã trên "
                 "Cổng dịch vụ công quốc gia). Không điền từ trí nhớ.\n\n" + n.split("\n\n", 1)[-1])
        elif t == "Rủi ro thường gặp" and not dat_dai:
            n = RUI_RO_CHUNG
        moi.append((t, n))
    return fm, moi


def tao(root, loai: str, ten: str = "", slug: str = "", ma_tthc: str = "") -> dict:
    if not root:
        return {"ok": False, "loi": "Không xác định được brain"}
    x = None
    if str(ma_tthc or "").strip():
        x = _tthc(root, ma_tthc)
        if not x:
            return {"ok": False, "loi": f"Không thấy mã {ma_tthc} trong danh mục TTHC (tool cbcc_tthc op=tra)"}
        loai = str(loai or "").strip() or "khac"
        ten = ten or _cat_tu(x["ten"], 70)
        slug = slug or (TIEN_TO + _cat_tu(tao_slug(x["ten"]).replace("-", " "), 38).replace(" ", "-") + "-" + x["ma"].replace(".", "-"))
    loai = str(loai or "").strip()
    goc_slug = LOAI_KHUNG.get(loai) or LOAI_KHUNG["chuyen-muc-dich"]
    if loai not in LOAI_KHUNG and loai != "khac":
        return {"ok": False, "loi": "loai phải là " + ", ".join(list(LOAI_KHUNG) + ["khac"])}
    if loai == "khac" and not str(ten).strip():
        return {"ok": False, "loi": "Loại 'khac' cần tên thủ tục (ten)"}
    slug = str(slug or "").strip() or (goc_slug if loai != "khac" else TIEN_TO + tao_slug(ten))
    if not slug.startswith("dv-") or not SLUG_RE.match(slug):
        return {"ok": False, "loi": "slug phải chữ thường không dấu, bắt đầu bằng 'dv-'"}
    dich = _thu_muc_skill(root) / slug / "SKILL.md"
    if dich.exists():
        return {"ok": False, "loi": f"Đã có skill {slug}; dùng op=xem để hoàn thiện, không tạo trùng", "slug": slug}
    text = (KHUNG / goc_slug / "SKILL.md").read_text(encoding="utf-8")
    fm, dau, cac = tach(text)
    fm = dat_fm(fm, "slug", slug)
    fm = dat_fm(fm, "cap_nhat", _hom_nay())
    if loai == "khac":
        ten_day = "Thẩm định hồ sơ " + re.sub(r"\s+", " ", str(ten)).strip()[:80]
        fm = dat_fm(fm, "name", ten_day)
        fm = dat_fm(fm, "description", json.dumps(f"{ten_day} cấp xã: thẩm quyền, thời hạn, thành phần, điều kiện, rủi ro, dự thảo. Bản khung cần hoàn thiện."[:MO_TA_TOI_DA], ensure_ascii=False))
        fm = dat_fm(fm, "loai_ho_so", tao_slug(ten))
        fm = dat_fm(fm, "trang_thai", "khung")
        fm = dat_fm(fm, "tu_khoa", json.dumps([str(ten).strip()[:80]], ensure_ascii=False))
        dau = re.sub(r"(?m)^# .*$", lambda _m: "# " + ten_day, dau, count=1)
        cac = [(t, "- Người dùng gửi hồ sơ " + str(ten).strip() + " và nói: \"thẩm định hồ sơ này\".\n- [CẦN BỔ SUNG: trường hợp KHÔNG dùng skill này]")
               if t == "Khi nào dùng" else (t, n) for t, n in cac]
    if x:
        fm, cac = _dien_tu_tthc(fm, cac, x, dat_dai=(x.get("skill") == "dv-trinh-ky-dat-dai"))
    _ghi(dich, ghep(fm, dau, cac))
    sk = doc_skill(root, slug)
    return {"ok": True, "slug": slug, "tom_tat": tom_tat(sk)}


def _tang(phien_ban: str, bac: str = "patch") -> str:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", str(phien_ban or ""))
    a, b, c = (int(x) for x in m.groups()) if m else (1, 0, 0)
    return f"{a}.{b + 1}.0" if bac == "minor" else f"{a}.{b}.{c + 1}"


def _thu_muc_phien_ban(root, slug: str) -> Path:
    return Path(str(root)).joinpath(*THU_MUC_PHIEN_BAN, slug)


def _luu_ban_cu(root, sk: dict) -> str:
    pb = str(sk["fm"].get("version") or "0.0.0")
    d = _thu_muc_phien_ban(root, sk["slug"])
    p = d / f"{pb}.md"
    if p.exists():
        p = d / f"{pb}-{int(time.time())}.md"
    _ghi(p, sk["text"])
    return p.name


def sua_muc(root, slug: str, muc: str, noi_dung: str, ly_do: str = "", cach: str = "thay",
            xac_nhan: bool = False) -> dict:
    """Sửa một mục. Chưa xác nhận thì chỉ trả bản xem trước, không ghi gì."""
    sk = doc_skill(root, slug)
    if not sk:
        return {"ok": False, "loi": f"Không có skill {slug}"}
    khoa = _muc_tu_khoa(muc)
    if not khoa or khoa == "lich_su":
        return {"ok": False, "loi": "muc phải là một trong: " + ", ".join(k for k, _ in MUC if k != "lich_su")}
    noi_dung = str(noi_dung or "").replace("\u2014", "-").strip()
    if not noi_dung:
        return {"ok": False, "loi": "Thiếu noi_dung"}
    cu = _noi_muc(sk, khoa)
    moi = (cu.rstrip() + "\n" + noi_dung) if (cach == "them" and cu) else noi_dung
    if khoa == "loi_thuong_gap" and cach == "them" and cu and "(bổ sung khi dùng thật" in cu:
        moi = noi_dung if noi_dung.startswith("- ") else "- " + noi_dung
    if not xac_nhan:
        return {"ok": True, "xem_truoc": True, "muc": TEN_MUC[khoa], "cu": cu or "", "moi": moi}
    ban_cu = _luu_ban_cu(root, sk)
    bac = "minor" if khoa in ("can_cu", "thanh_phan", "dieu_kien", "quy_trinh") else "patch"
    pb = _tang(sk["fm"].get("version"), bac)
    cac = list(sk["muc"])
    ten = TEN_MUC[khoa]
    if any(t == ten for t, _ in cac):
        cac = [(t, moi if t == ten else n) for t, n in cac]
    else:
        i = next((j for j, (t, _) in enumerate(cac) if t == TEN_MUC["lich_su"]), len(cac))
        cac.insert(i, (ten, moi))
    ly_do_gon = re.sub(r"\s+", " ", str(ly_do or "")).strip()[:200]
    dong_ls = f"- {pb} ({_hom_nay()}): sửa mục {ten}" + (f" - {ly_do_gon}" if ly_do_gon else "")
    if any(t == TEN_MUC["lich_su"] for t, _ in cac):
        cac = [(t, (n.rstrip() + "\n" + dong_ls) if t == TEN_MUC["lich_su"] else n) for t, n in cac]
    else:
        cac.append((TEN_MUC["lich_su"], dong_ls))
    fm = dat_fm(sk["fm_tho"], "version", pb)
    fm = dat_fm(fm, "cap_nhat", _hom_nay())
    text = ghep(fm, sk["dau"], cac)
    if sk["fm"].get("trang_thai") in ("khung", "dang-hoan-thien"):
        fm = dat_fm(fm, "trang_thai", "san-sang" if NHAN_TRONG not in text.split("---", 2)[-1] else "dang-hoan-thien")
        text = ghep(fm, sk["dau"], cac)
    _ghi(sk["duong"], text)
    return {"ok": True, "slug": slug, "phien_ban": pb, "ban_cu": ban_cu, "tom_tat": tom_tat(doc_skill(root, slug))}


def lich_su(root, slug: str) -> dict:
    sk = doc_skill(root, slug)
    if not sk:
        return {"ok": False, "loi": f"Không có skill {slug}"}
    d = _thu_muc_phien_ban(root, slug)
    ban = sorted((p.stem for p in d.glob("*.md")), reverse=True) if d.is_dir() else []
    return {"ok": True, "hien_tai": str(sk["fm"].get("version") or ""), "ban_luu": ban,
            "nhat_ky": _noi_muc(sk, "lich_su") or ""}


def khoi_phuc(root, slug: str, phien_ban: str, xac_nhan: bool = False) -> dict:
    sk = doc_skill(root, slug)
    if not sk:
        return {"ok": False, "loi": f"Không có skill {slug}"}
    if not re.match(r"^[0-9][0-9.\-]*$", str(phien_ban or "")):
        return {"ok": False, "loi": "phien_ban không hợp lệ"}
    p = _thu_muc_phien_ban(root, slug) / f"{phien_ban}.md"
    if not p.is_file():
        return {"ok": False, "loi": f"Không có bản lưu {phien_ban}"}
    if not xac_nhan:
        return {"ok": True, "xem_truoc": True, "phien_ban": phien_ban,
                "ghi_chu": f"Khôi phục sẽ thay bản hiện tại {sk['fm'].get('version')} bằng {phien_ban}; bản hiện tại được lưu lại."}
    ban_cu = _luu_ban_cu(root, sk)
    _ghi(sk["duong"], p.read_text(encoding="utf-8"))
    return {"ok": True, "slug": slug, "khoi_phuc": phien_ban, "ban_cu": ban_cu}


# ---------------- đề xuất lên Civi Store ----------------
_LOC = [
    (re.compile(r"\b\d{12}\b"), "[số định danh đã ẩn]"),
    (re.compile(r"\b\d{9}\b(?=[^\d]|$)"), "[số giấy tờ đã ẩn]"),
    (re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.]?\d){9}(?!\d)"), "[số điện thoại đã ẩn]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email đã ẩn]"),
    (re.compile(r"(?i)\b(thửa(?: đất)?(?: số)?)\s*\d+"), r"\1 [đã ẩn]"),
    (re.compile(r"(?i)\b(tờ bản đồ(?: số)?)\s*\d+"), r"\1 [đã ẩn]"),
    (re.compile(r"\b(Ông|Bà|ông|bà|Anh|Chị|hộ ông|hộ bà)\s+[A-ZĐÂĂÊÔƠƯÁÀẢÃẠ][\wÀ-ỹ]*(?:\s+[A-ZĐÂĂÊÔƠƯÁÀẢÃẠ][\wÀ-ỹ]*){1,3}"), r"\1 [họ tên đã ẩn]"),
]


def loc_ca_nhan(text: str) -> tuple[str, int]:
    dem = 0
    for re_, thay in _LOC:
        text, n = re_.subn(thay, text)
        dem += n
    return text, dem


def de_xuat(root, slug: str, ghi_chu: str = "", xac_nhan: bool = False) -> dict:
    sk = doc_skill(root, slug)
    if not sk:
        return {"ok": False, "loi": f"Không có skill {slug}"}
    kt = kiem_tra(sk)
    if kt["loi"]:
        return {"ok": False, "loi": "Chưa đạt Hiến chương: " + "; ".join(kt["loi"])}
    sach, so_an = loc_ca_nhan(sk["text"])
    pb = str(sk["fm"].get("version") or "1.0.0")
    if not xac_nhan:
        return {"ok": True, "xem_truoc": True, "canh_bao": kt["canh_bao"], "so_cho_da_an": so_an,
                "ghi_chu": "Gói sẽ đóng trên máy; bạn tự đính kèm và gửi. Civi không tự gửi lên kho công khai."}
    goc = Path(str(root)).joinpath(*THU_MUC_DE_XUAT)
    ten = f"{slug}-{pb}"
    ghi_chu_gon = re.sub(r"\s+", " ", str(ghi_chu or "")).strip()[:500]
    phieu = "\n".join([
        f"# Phiếu đề xuất skill {slug} {pb}", "",
        f"- Tên: {sk['fm'].get('name')}", f"- Loại hồ sơ: {sk['fm'].get('loai_ho_so') or ''}",
        f"- Phạm vi: {sk['fm'].get('pham_vi') or ''}", f"- Ngày đóng gói: {_hom_nay()}",
        f"- Chỗ đã ẩn dữ liệu cá nhân: {so_an}",
        "- Cảnh báo còn lại: " + ("; ".join(kt["canh_bao"]) or "không"),
        f"- Ghi chú của người đề xuất: {ghi_chu_gon or 'không'}", ""])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{slug}/SKILL.md", sach)
        ca_thu = sk["duong"].parent / "ca-thu.md"
        if ca_thu.is_file():
            z.writestr(f"{slug}/ca-thu.md", loc_ca_nhan(ca_thu.read_text(encoding="utf-8"))[0])
        z.writestr("PHIEU-DE-XUAT.md", phieu)
    goc.mkdir(parents=True, exist_ok=True)
    tep = goc / f"{ten}.zip"
    tep.write_bytes(buf.getvalue())
    _ghi(goc / f"{ten}.md", phieu)
    than = (f"**Skill:** {sk['fm'].get('name')} (`{slug}`)\n**Phiên bản:** {pb}\n"
            f"**Loại hồ sơ:** {sk['fm'].get('loai_ho_so') or ''}\n**Phạm vi áp dụng:** {sk['fm'].get('pham_vi') or ''}\n\n"
            f"Đính kèm tệp `{tep.name}` (kéo thả vào đây). Cảnh báo còn lại: " + ("; ".join(kt["canh_bao"]) or "không"))
    url = f"https://github.com/{KHO}/issues/new?" + urllib.parse.urlencode(
        {"template": "de-xuat-skill.md", "labels": "de-xuat-skill", "title": f"Đề xuất skill: {sk['fm'].get('name')} {pb}", "body": than})
    return {"ok": True, "tep": f"exports/de-xuat-skill/{tep.name}", "url": url, "so_cho_da_an": so_an,
            "canh_bao": kt["canh_bao"]}


# ---------------- nhờ Civi gợi ý (trang) ----------------
def cau_nho_civi(slug: str, buoc: int, ten: str = "") -> str:
    """Câu hỏi soạn sẵn để người dùng dán vào ô chat Civi ở mỗi bước."""
    muc = next((m for b, _, m in BUOC if b == buoc), None)
    chung = (f"Dùng tool cbcc_skill op=xem slug={slug} để xem skill thẩm định \"{ten or slug}\". ")
    if buoc == 1:
        return chung + "Gợi ý từ khóa nhận dạng loại hồ sơ này và các trường hợp KHÔNG dùng skill."
    if muc:
        rieng = {
            "vai_tro": "Gợi ý mục Vai trò và thẩm quyền: ai có thẩm quyền giải quyết thủ tục này ở cấp xã, căn cứ nào.",
            "can_cu": "Tìm trong kho (sources/ và tài liệu tôi đã tải) các văn bản điều chỉnh thủ tục này, gợi ý bảng Căn cứ pháp lý: chỉ văn bản có tệp trong kho, ghi đường dẫn tệp và ngày hiệu lực đúng bản gốc; văn bản chưa có tệp giữ nhãn [CẦN BỔ SUNG].",
            "thanh_phan": "Đọc quyết định công bố thủ tục hành chính trong kho, gợi ý bảng Thành phần hồ sơ đúng danh mục đó, mỗi dòng ghi căn cứ.",
            "dieu_kien": "Gợi ý bảng Điều kiện: mỗi điều kiện có căn cứ (điều, khoản trong văn bản có ở kho) và chứng cứ cần có trong hồ sơ.",
            "rui_ro": "Gợi ý thêm rủi ro, điểm nghi vấn thường gặp với loại hồ sơ này.",
            "dau_ra": "Rà mục Định dạng đầu ra 8 mục; nếu tôi có mẫu Word phiếu thẩm định trong kho thì gợi ý gắn đường dẫn mẫu.",
        }[muc]
        return (chung + rieng + " Không lấy số hiệu, điều, khoản từ trí nhớ. Trình bày để tôi duyệt; "
                f"tôi đồng ý thì gọi cbcc_skill op=sua_muc slug={slug} muc={muc} xac_nhan=true.")
    if buoc == 8:
        return (f"Thẩm định thử hồ sơ mẫu tôi đính kèm bằng skill {slug} (javis_use_skill). Xong thì liệt kê chỗ skill "
                "còn thiếu hoặc sai để tôi bổ sung; đề xuất bản vá bằng cbcc_skill op=sua_muc, chờ tôi đồng ý mới ghi.")
    return chung + f"Kiểm tra skill (cbcc_skill op=kiem_tra slug={slug}) và cho biết còn gì phải làm trước khi đề xuất lên Civi Store."


# ---------------- tool ----------------
def _md_tom_tat(s: dict) -> str:
    them = ""
    if s["con_trong"]:
        them += "; còn trống: " + ", ".join(TEN_MUC[k] for k in s["con_trong"])
    if s["canh_bao"]:
        them += "; cảnh báo: " + "; ".join(s["canh_bao"])
    return f"- {s['ten']} (`{s['slug']}`, v{s['phien_ban']}, {s['trang_thai']}, hoàn thiện {s['phan_tram']}%{them})"


def _tool(args, ctx) -> str:
    root = str(getattr(ctx, "vault_root", "") or "")
    a = args or {}
    op = str(a.get("op") or "").strip().lower()
    if not root:
        return "ERROR: lượt này không gắn với brain nào."
    slug = str(a.get("slug") or "").strip()
    xn = a.get("xac_nhan") is True
    if op == "danh_sach":
        ds = danh_sach(root)
        if not ds:
            return ("Chưa có skill thẩm định nào trong brain. Cài gói 'Thẩm định hồ sơ NN&MT' ở Kho cài đặt, hoặc tạo từ khung "
                    "(op=tao loai=gcn-lan-dau|chuyen-muc-dich|chuyen-vi-tri-dat-o|dat-da-muc-dich|khac) hay ở trang /ext/cbcc-skill/.")
        return "Skill thẩm định:\n" + "\n".join(_md_tom_tat(s) for s in ds)
    if op == "goi_y":
        mo_ta = str(a.get("mo_ta") or "")
        gy = goi_y(root, mo_ta)
        if not gy:
            return "Chưa có skill thẩm định nào. Thẩm định theo quy định chung, ghi rõ CẦN XÁC MINH CĂN CỨ, và gợi ý người dùng tạo skill ở /ext/cbcc-skill/."
        return ("Skill phù hợp (điểm khớp cao trước):\n" + "\n".join(f"{_md_tom_tat(s)} điểm {s['diem']}" for s in gy)
                + "\nHỎI người dùng chọn trước khi thẩm định, kể cả khi chỉ một skill khớp; skill còn chỗ trống thì nói rõ. "
                "Đặt khối sau ở cuối câu trả lời (và hỏi bằng lời):\n" + khoi_hoi(gy)
                + "\nNgười dùng chọn xong: javis_use_skill với slug tương ứng.")
    if op == "xem":
        sk = doc_skill(root, slug)
        if not sk:
            return f"ERROR: không có skill {slug}"
        s = tom_tat(sk)
        return _md_tom_tat(s) + "\n\n" + sk["text"]
    if op == "kiem_tra":
        sk = doc_skill(root, slug)
        if not sk:
            return f"ERROR: không có skill {slug}"
        kt = kiem_tra(sk)
        return ("Đạt Hiến chương." if not kt["loi"] else "Lỗi: " + "; ".join(kt["loi"])) + (
            "\nCảnh báo: " + "; ".join(kt["canh_bao"]) if kt["canh_bao"] else "")
    if op == "tao":
        kq = tao(root, a.get("loai"), a.get("ten") or "", a.get("slug_moi") or "", a.get("ma_tthc") or "")
        if not kq["ok"]:
            return "ERROR: " + kq["loi"]
        return (f"Đã tạo {kq['slug']} từ khung (hoàn thiện {kq['tom_tat']['phan_tram']}%). Hoàn thiện từng mục ở /ext/cbcc-skill/ "
                "hoặc qua op=sua_muc sau khi người dùng duyệt.")
    if op == "sua_muc":
        kq = sua_muc(root, slug, a.get("muc"), a.get("noi_dung") or "", a.get("ly_do") or "",
                     "them" if str(a.get("cach") or "") == "them" else "thay", xn)
        if not kq["ok"]:
            return "ERROR: " + kq["loi"]
        if kq.get("xem_truoc"):
            return (f"XEM TRƯỚC, CHƯA GHI. Mục {kq['muc']}.\n--- cũ ---\n{kq['cu']}\n--- mới ---\n{kq['moi']}\n"
                    "Trình người dùng; chỉ khi họ đồng ý mới gọi lại với xac_nhan=true.")
        return (f"Đã ghi {slug} v{kq['phien_ban']} (bản cũ lưu: {kq['ban_cu']}). Hoàn thiện {kq['tom_tat']['phan_tram']}%.")
    if op == "lich_su":
        kq = lich_su(root, slug)
        if not kq["ok"]:
            return "ERROR: " + kq["loi"]
        return f"Hiện tại v{kq['hien_tai']}. Bản lưu: {', '.join(kq['ban_luu']) or 'chưa có'}.\n{kq['nhat_ky']}"
    if op == "khoi_phuc":
        kq = khoi_phuc(root, slug, str(a.get("phien_ban") or ""), xn)
        if not kq["ok"]:
            return "ERROR: " + kq["loi"]
        if kq.get("xem_truoc"):
            return "XEM TRƯỚC, CHƯA GHI. " + kq["ghi_chu"] + " Chỉ gọi lại với xac_nhan=true khi người dùng đồng ý."
        return f"Đã khôi phục {slug} về bản {kq['khoi_phuc']} (bản trước đó lưu: {kq['ban_cu']})."
    if op == "de_xuat":
        kq = de_xuat(root, slug, a.get("ghi_chu") or "", xn)
        if not kq["ok"]:
            return "ERROR: " + kq["loi"]
        if kq.get("xem_truoc"):
            return (f"XEM TRƯỚC. Sẽ ẩn {kq['so_cho_da_an']} chỗ dữ liệu cá nhân. Cảnh báo: {'; '.join(kq['canh_bao']) or 'không'}. "
                    + kq["ghi_chu"] + " Người dùng đồng ý thì gọi lại với xac_nhan=true.")
        return (f"Đã đóng gói đề xuất: {kq['tep']} (ẩn {kq['so_cho_da_an']} chỗ dữ liệu cá nhân). Người dùng mở đường dẫn sau, "
                f"đính kèm tệp zip rồi tự bấm gửi; Civi không tự gửi: {kq['url']}")
    return "ERROR: op phải là danh_sach, goi_y, xem, kiem_tra, tao, sua_muc, lich_su, khoi_phuc hoặc de_xuat."


# ---------------- trang ----------------
def _root_trang():
    try:
        import default_brain
        return default_brain.path(default_brain.brains_dir_from_env())
    except Exception:  # noqa: BLE001
        return None


async def _json(request) -> dict:
    try:
        d = await request.json()
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _trang(request, ctx):
    return (GOC / "page.html").read_text(encoding="utf-8")


def _api_danh_sach(request, ctx):
    root = _root_trang()
    return {"skills": danh_sach(root) if root else [], "brain": Path(str(root)).name if root else "",
            "buoc": [{"so": b, "ten": t, "muc": m} for b, t, m in BUOC], "ten_muc": TEN_MUC,
            "loai": list(LOAI_KHUNG) + ["khac"]}


async def _api_xem(request, ctx):
    d = await _json(request)
    sk = doc_skill(_root_trang(), str(d.get("slug") or ""))
    if not sk:
        return {"ok": False, "loi": "Không có skill"}
    return {"ok": True, "tom_tat": tom_tat(sk), "fm": sk["fm"],
            "muc": {k: (_noi_muc(sk, k) or "") for k, _ in MUC},
            "nho_civi": {b: cau_nho_civi(sk["slug"], b, sk["fm"].get("name") or "") for b, _, _ in BUOC}}


async def _api_tao(request, ctx):
    d = await _json(request)
    return tao(_root_trang(), d.get("loai"), d.get("ten") or "", d.get("slug") or "", d.get("ma_tthc") or "")


async def _api_luu_muc(request, ctx):
    d = await _json(request)   # người dùng bấm Lưu trên trang = đã xác nhận
    return sua_muc(_root_trang(), str(d.get("slug") or ""), d.get("muc"), d.get("noi_dung") or "",
                   d.get("ly_do") or "sửa trên trang Xưởng skill", "thay", True)


async def _api_lich_su(request, ctx):
    d = await _json(request)
    return lich_su(_root_trang(), str(d.get("slug") or ""))


async def _api_khoi_phuc(request, ctx):
    d = await _json(request)
    return khoi_phuc(_root_trang(), str(d.get("slug") or ""), str(d.get("phien_ban") or ""), True)


async def _api_de_xuat(request, ctx):
    d = await _json(request)
    return de_xuat(_root_trang(), str(d.get("slug") or ""), d.get("ghi_chu") or "", d.get("xac_nhan") is True)


def register(ctx):
    ctx.register_tool(
        "cbcc_skill",
        "Xưởng skill thẩm định hồ sơ (CBCC OS). TRƯỚC KHI THẨM ĐỊNH một hồ sơ: op=goi_y mo_ta=<tên tệp, trích yếu, đoạn đầu> "
        "rồi HỎI người dùng chọn skill (khối JAVIS_ASK đi kèm kết quả), sau đó javis_use_skill. op=danh_sach | xem slug | "
        "kiem_tra slug | lich_su slug. Ghi (chỉ khi người dùng đã đồng ý bản xem trước, kèm xac_nhan=true; thiếu thì chỉ "
        "xem trước): op=tao loai=gcn-lan-dau|chuyen-muc-dich|chuyen-vi-tri-dat-o|dat-da-muc-dich|khac ten, hoặc op=tao ma_tthc=<mã> "
        "(dựng từ danh mục TTHC, xem cbcc_tthc op=uu_tien); op=sua_muc slug "
        "muc=vai_tro|can_cu|thanh_phan|dieu_kien|rui_ro|dau_ra|loi_thuong_gap|... noi_dung ly_do cach=thay|them (người dùng "
        "sửa kết luận thẩm định thì đề xuất bản vá loi_thuong_gap hoặc mục liên quan); op=khoi_phuc slug phien_ban; "
        "op=de_xuat slug (đóng gói đề xuất Civi Store, không tự gửi). Trang: /ext/cbcc-skill/.",
        _tool,
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["danh_sach", "goi_y", "xem", "kiem_tra", "tao", "sua_muc",
                                                  "lich_su", "khoi_phuc", "de_xuat"]},
                "slug": {"type": "string"},
                "mo_ta": {"type": "string", "description": "op=goi_y: mô tả hồ sơ"},
                "loai": {"type": "string", "description": "op=tao"},
                "ten": {"type": "string", "description": "op=tao loai=khac: tên thủ tục"},
                "slug_moi": {"type": "string", "description": "op=tao: slug tùy chọn, bắt đầu bằng dv-"},
                "ma_tthc": {"type": "string", "description": "op=tao: mã thủ tục trong danh mục (vd 1.001193); tự điền tên, cấp thực hiện, quyết định công bố"},
                "muc": {"type": "string", "description": "op=sua_muc: khóa mục"},
                "noi_dung": {"type": "string"},
                "ly_do": {"type": "string"},
                "cach": {"type": "string", "enum": ["thay", "them"]},
                "phien_ban": {"type": "string"},
                "ghi_chu": {"type": "string"},
                "xac_nhan": {"type": "boolean", "description": "true chỉ khi người dùng đã đồng ý bản xem trước"},
            },
            "required": ["op"],
        },
        min_mode="readonly",
        op_modes={"danh_sach": "readonly", "goi_y": "readonly", "xem": "readonly", "kiem_tra": "readonly",
                  "lich_su": "readonly", "tao": "safe", "sua_muc": "safe", "khoi_phuc": "safe", "de_xuat": "safe"},
        emoji="🧾",
    )
    ctx.register_http("", _trang)
    ctx.register_http("api/danh-sach", _api_danh_sach)
    ctx.register_http("api/xem", _api_xem, methods=("POST",))
    ctx.register_http("api/tao", _api_tao, methods=("POST",))
    ctx.register_http("api/luu-muc", _api_luu_muc, methods=("POST",))
    ctx.register_http("api/lich-su", _api_lich_su, methods=("POST",))
    ctx.register_http("api/khoi-phuc", _api_khoi_phuc, methods=("POST",))
    ctx.register_http("api/de-xuat", _api_de_xuat, methods=("POST",))
