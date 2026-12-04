"""CBCC OS - Đo thể thức tệp .docx: phần máy đo được thì đo, không để model đoán.

Tool `cbcc_kiem_the_thuc` (chỉ đọc) mở một tệp Word trong brain và trả về:
- khổ giấy, hướng trang, lề (mm) của từng section;
- phông và cỡ chữ thực tế (đếm theo số ký tự), giãn dòng, giãn đoạn, có đánh số trang không;
- vài kiểm tra chữ ở phần đầu: Quốc hiệu, Tiêu ngữ, dòng "Số:", dòng địa danh ngày tháng, "Nơi nhận:".

So với thông số trong `quy-tac.json` (Phụ lục I NĐ 30/2020/NĐ-CP cho văn bản hành chính; Phụ lục I NĐ 78/2025/NĐ-CP sửa
đổi bởi NĐ 187/2025/NĐ-CP cho VBQPPL). Mỗi dòng kết quả là ĐẠT, LỖI hoặc CẦN XEM (máy không kết luận được).

Không thay người kiểm: vị trí các ô thể thức, chữ ký, dấu, cách viết hoa, nội dung là việc của skill
`dv-kiem-tra-the-thuc` và người duyệt. Tệp `muc_do: mat` hoặc nội bộ (model chưa duyệt) bị rào `cbcc-an-toan` chặn
trước khi tới đây (tool nằm trong danh sách đọc tệp của rào).
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

GOC = Path(__file__).resolve().parent
QUY_TAC = json.loads((GOC / "quy-tac.json").read_text(encoding="utf-8"))
EMU_MM = 36000          # 1 mm = 36000 EMU
QUOC_HIEU = "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"
TIEU_NGU = "Độc lập - Tự do - Hạnh phúc"
TEN_LE = {"tren": "trên", "duoi": "dưới", "trai": "trái", "phai": "phải"}


def _nfc(s) -> str:
    return unicodedata.normalize("NFC", str(s or ""))


def _mm(v):
    return None if v is None else round(int(v) / EMU_MM, 1)


def _trong(v, khoang) -> bool:
    return v is not None and khoang[0] - 0.6 <= v <= khoang[1] + 0.6     # dung sai làm tròn của Word


def _dong(muc, ket_qua, ghi_chu="") -> dict:
    return {"muc": muc, "ket_qua": ket_qua, "ghi_chu": ghi_chu}


def _phong_cua(run, para, doc) -> tuple:
    """(tên phông, cỡ pt) hiệu lực của một run: run -> style đoạn -> style Normal."""
    ten = run.font.name
    co = run.font.size.pt if run.font.size else None
    st = para.style
    while st is not None and (ten is None or co is None):
        if ten is None and st.font is not None and st.font.name:
            ten = st.font.name
        if co is None and st.font is not None and st.font.size:
            co = st.font.size.pt
        st = st.base_style
    if ten is None or co is None:
        nm = doc.styles["Normal"].font
        ten = ten or nm.name
        co = co or (nm.size.pt if nm.size else None)
    return ten, co


def _gian_dong(pf) -> float | None:
    ls = pf.line_spacing
    if ls is None:
        return 1.0
    if isinstance(ls, float):
        return round(ls, 2)
    return None      # giãn dòng tính bằng pt (Exactly/At least): máy không quy ra "lines" chắc chắn được


def _co_so_trang(doc) -> bool:
    for sec in doc.sections:
        for hd in (sec.header, sec.first_page_header):
            try:
                if "PAGE" in hd._element.xml:
                    return True
            except Exception:  # noqa: BLE001
                continue
    return False


def do_docx(path: Path, loai: str = "hanh-chinh") -> dict:
    import docx

    qt = QUY_TAC.get(loai) or QUY_TAC["hanh-chinh"]
    d = docx.Document(str(path))
    kq = []

    for i, sec in enumerate(d.sections, 1):
        w, h = _mm(sec.page_width), _mm(sec.page_height)
        ngang = w is not None and h is not None and w > h
        kho = sorted([w or 0, h or 0])
        ten = f"Section {i}: " if len(d.sections) > 1 else ""
        kq.append(_dong(f"{ten}Khổ giấy", "ĐẠT" if _trong(kho[0], [210, 210]) and _trong(kho[1], [297, 297]) else "LỖI",
                        f"{w} x {h} mm" + (" (trang ngang: chỉ dùng cho bảng biểu, phụ lục)" if ngang else "")))
        for k, ten_le in (("tren", "top_margin"), ("duoi", "bottom_margin"), ("trai", "left_margin"),
                          ("phai", "right_margin")):
            v = _mm(getattr(sec, ten_le))
            kq.append(_dong(f"{ten}Lề {TEN_LE[k]}",
                            "ĐẠT" if _trong(v, qt["le_mm"][k]) else "LỖI", f"{v} mm, quy định {qt['le_mm'][k][0]}-"
                            f"{qt['le_mm'][k][1]} mm"))

    phong, co, dong, doan = Counter(), Counter(), Counter(), Counter()
    for p in d.paragraphs:
        chu = sum(len(r.text) for r in p.runs)
        if not chu:
            continue
        for r in p.runs:
            if r.text.strip():
                t, c = _phong_cua(r, p, d)
                phong[t or "(không rõ)"] += len(r.text)
                if c:
                    co[c] += len(r.text)
        gd = _gian_dong(p.paragraph_format)
        dong[gd if gd is not None else "theo pt"] += chu
        sa = p.paragraph_format.space_after
        doan[round(sa.pt) if sa is not None else 0] += chu
    tong = sum(phong.values()) or 1
    lech = {t: n for t, n in phong.items() if t != qt["phong"]}
    kq.append(_dong("Phông chữ", "ĐẠT" if not lech else "LỖI",
                    ", ".join(f"{t} {round(100 * n / tong)}%" for t, n in phong.most_common(4))
                    + f"; quy định {qt['phong']}, Unicode"))
    if co:
        co_chinh = co.most_common(1)[0][0]
        if qt.get("co_noi_dung"):
            kq.append(_dong("Cỡ chữ phần nội dung", "ĐẠT" if _trong(co_chinh, qt["co_noi_dung"]) else "LỖI",
                            f"cỡ dùng nhiều nhất {co_chinh:g}; quy định {qt['co_noi_dung'][0]}-{qt['co_noi_dung'][1]}"))
        else:
            kq.append(_dong("Cỡ chữ phần nội dung", "CẦN XEM", f"cỡ dùng nhiều nhất {co_chinh:g}; {qt.get('_chua_xac_minh')}"))
    if qt.get("gian_dong"):
        ds = [v for v in dong if isinstance(v, float)]
        sai = [v for v in ds if not (qt["gian_dong"][0] - 0.01 <= v <= qt["gian_dong"][1] + 0.01)]
        kq.append(_dong("Giãn dòng", "LỖI" if sai else ("CẦN XEM" if "theo pt" in dong else "ĐẠT"),
                        "đang dùng: " + ", ".join(f"{v}" for v in dong) + f"; quy định từ dòng đơn đến 1,5 lines"))
    if qt.get("gian_doan_toi_thieu_pt"):
        it = sum(n for v, n in doan.items() if v < qt["gian_doan_toi_thieu_pt"])
        tl = round(100 * it / (sum(doan.values()) or 1))
        kq.append(_dong("Giãn đoạn", "ĐẠT" if tl <= 20 else "CẦN XEM",
                        f"{tl}% nội dung có khoảng sau đoạn dưới {qt['gian_doan_toi_thieu_pt']}pt"))
    kq.append(_dong("Số trang", "ĐẠT" if _co_so_trang(d) else ("CẦN XEM" if len(d.paragraphs) < 40 else "LỖI"),
                    "có trường PAGE ở đầu trang" if _co_so_trang(d) else "không thấy số trang (văn bản 1 trang thì không cần)"))

    # Chữ ở phần đầu: lấy cả ô bảng (quốc hiệu thường nằm trong bảng 2 cột).
    dau = []
    for tb in d.tables[:2]:
        for row in tb.rows:
            for c in row.cells:
                dau += [_nfc(x.text).strip() for x in c.paragraphs if x.text.strip()]
    dau += [_nfc(p.text).strip() for p in d.paragraphs[:30] if p.text.strip()]
    kq.append(_dong("Quốc hiệu", "ĐẠT" if QUOC_HIEU in dau else "LỖI", "đúng chữ, in hoa" if QUOC_HIEU in dau
                    else f"không thấy dòng '{QUOC_HIEU}'"))
    tn = next((x for x in dau if _nfc(x).replace("\u2013", "-").replace("\u2014", "-").startswith("Độc lập")), "")
    kq.append(_dong("Tiêu ngữ", "ĐẠT" if tn == TIEU_NGU else ("LỖI" if tn else "LỖI"),
                    "đúng chữ, gạch nối có cách hai bên" if tn == TIEU_NGU else (f"đang là '{tn}', phải là '{TIEU_NGU}'"
                                                                             if tn else "không thấy tiêu ngữ")))
    so = next((x for x in dau if re.match(r"^Số\s*:", x)), "")
    if so:
        ky_hieu = so.split("/", 1)[1] if "/" in so else ""
        gon = re.sub(r"\s+", "", so)
        if ky_hieu and re.search(r"\s", ky_hieu.strip()):
            kq.append(_dong("Số, ký hiệu", "LỖI", f"'{so[:60]}': ký hiệu không được có dấu cách"))
        elif re.match(r"^Số:(\d+|\.+|…)?/[A-ZĐ][A-ZĐ0-9]*(-[A-ZĐ0-9]+)*$", gon):
            kq.append(_dong("Số, ký hiệu", "ĐẠT", so[:60]))
        else:
            kq.append(_dong("Số, ký hiệu", "CẦN XEM", so[:60]))
    else:
        kq.append(_dong("Số, ký hiệu", "CẦN XEM", "không thấy dòng 'Số:' (giấy mời, phụ lục... có thể khác)"))
    nt = next((x for x in dau if re.search(r"ngày\s+\S+\s+tháng\s+\S+\s+năm\s+\d{4}", x)), "")
    if nt:
        m = re.search(r"ngày\s+(\S+)\s+tháng\s+(\S+)\s+năm", nt)
        ngay, thang = m.group(1), m.group(2)
        sai = []
        if ngay.isdigit() and int(ngay) < 10 and not ngay.startswith("0"):
            sai.append("ngày dưới 10 phải có số 0 phía trước")
        if thang.isdigit() and int(thang) in (1, 2) and not thang.startswith("0"):
            sai.append("tháng 1, 2 phải có số 0 phía trước")
        kq.append(_dong("Địa danh, ngày tháng", "LỖI" if sai else "ĐẠT", "; ".join(sai) or nt[:60]))
    else:
        kq.append(_dong("Địa danh, ngày tháng", "CẦN XEM", "không thấy dòng '..., ngày ... tháng ... năm ...'"))
    toan = [_nfc(p.text).strip() for p in d.paragraphs]
    for tb in d.tables:
        for row in tb.rows:
            for c in row.cells:
                toan += [_nfc(x.text).strip() for x in c.paragraphs]
    kq.append(_dong("Nơi nhận", "ĐẠT" if any(x.startswith("Nơi nhận:") for x in toan) else "CẦN XEM",
                    "" if any(x.startswith("Nơi nhận:") for x in toan) else "không thấy 'Nơi nhận:'"))

    dem = Counter(x["ket_qua"] for x in kq)
    return {"tep": path.name, "loai": loai, "can_cu": qt["can_cu"], "kiem_tra_hieu_luc": QUY_TAC["kiem_tra_hieu_luc"],
            "tong": dict(dem), "chi_tiet": kq}


def _bang(r: dict) -> str:
    dong = [f"Đo thể thức '{r['tep']}' ({'VBQPPL' if r['loai'] == 'qppl' else 'văn bản hành chính'}), căn cứ {r['can_cu']} "
            f"(kiểm tra hiệu lực {r['kiem_tra_hieu_luc']}). ĐẠT {r['tong'].get('ĐẠT', 0)}, LỖI {r['tong'].get('LỖI', 0)}, "
            f"CẦN XEM {r['tong'].get('CẦN XEM', 0)}."]
    dong += [f"- [{x['ket_qua']}] {x['muc']}: {x['ghi_chu']}" for x in r["chi_tiet"]]
    dong.append("Máy chỉ đo được phần trên. Vị trí các ô thể thức, cách viết hoa, chữ ký, dấu, nơi nhận đúng thẩm "
                "quyền: kiểm theo skill dv-kiem-tra-the-thuc, người có trách nhiệm duyệt.")
    return "\n".join(dong)


def _tool(args, ctx) -> str:
    a = args if isinstance(args, dict) else {}
    raw = str(a.get("path") or "").strip()
    loai = str(a.get("loai") or "hanh-chinh").strip().lower()
    if loai not in ("hanh-chinh", "qppl"):
        return "ERROR: loai phải là hanh-chinh hoặc qppl."
    if not raw.lower().endswith(".docx"):
        return "ERROR: chỉ đo được tệp .docx. Tệp PDF, ảnh: kiểm bằng mắt theo skill dv-kiem-tra-the-thuc."
    root = str(getattr(ctx, "vault_root", "") or "")
    try:
        import mcp_hub
        p = mcp_hub._safe_read_path(root, raw, cho_phep_staging=True)
    except Exception as e:  # noqa: BLE001
        return f"ERROR: {e}"
    if not p or not Path(p).is_file():
        return f"ERROR: không có tệp {raw}"
    try:
        return _bang(do_docx(Path(p), loai))
    except ImportError:
        return "ERROR: máy chưa có python-docx."
    except Exception as e:  # noqa: BLE001
        return f"ERROR: không mở được tệp Word ({type(e).__name__})."


def register(ctx):
    ctx.register_tool(
        "cbcc_kiem_the_thuc",
        "Đo thể thức tệp .docx theo Phụ lục I NĐ 30/2020/NĐ-CP (loai=hanh-chinh) hoặc thể thức VBQPPL (loai=qppl): khổ "
        "giấy, lề, phông, cỡ chữ, giãn dòng, số trang, quốc hiệu, tiêu ngữ, số ký hiệu, ngày tháng. Chỉ đọc.",
        _tool,
        schema={"type": "object", "properties": {"path": {"type": "string"},
                                                 "loai": {"type": "string", "enum": ["hanh-chinh", "qppl"]}},
                "required": ["path"]},
        min_mode="readonly",
        emoji="📐",
    )
