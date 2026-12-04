"""CBCC OS - plugin cbcc-the-thuc: đo thể thức tệp Word.

    python tests/run.py cbcc_the_thuc
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import sys
import tempfile
from pathlib import Path

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


try:
    import docx
    from docx.shared import Mm, Pt
except ImportError:
    print("(bỏ qua: máy test không có python-docx)")
    print("\nOK - test_cbcc_the_thuc: bỏ qua")
    sys.exit(0)

DIR = ROOT / "system/plugins/cbcc-the-thuc"
spec = importlib.util.spec_from_file_location("cbcc_the_thuc", DIR / "plugin.py")
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)
V = Path(tempfile.mkdtemp(prefix="cbcc-tt-"))


def tao(ten, le=(20, 20, 30, 15), phong="Times New Roman", co=14, ngay="05", thang="02", tieu_ngu=t.TIEU_NGU,
        so="Số:      /BC-UBND", gian=1.15):
    d = docx.Document()
    nm = d.styles["Normal"]
    nm.font.name, nm.font.size = phong, Pt(co)
    s = d.sections[0]
    s.page_width, s.page_height = Mm(210), Mm(297)
    s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = (Mm(x) for x in le)
    tb = d.add_table(rows=2, cols=2)
    tb.cell(0, 0).text = "ỦY BAN NHÂN DÂN\nPHƯỜNG A"
    tb.cell(0, 1).text = t.QUOC_HIEU
    tb.cell(0, 1).add_paragraph(tieu_ngu)
    tb.cell(1, 0).text = so
    tb.cell(1, 1).text = f"Phường A, ngày {ngay} tháng {thang} năm 2026"
    d.add_paragraph("BÁO CÁO")
    for i in range(5):
        p = d.add_paragraph("Nội dung báo cáo đoạn " + str(i))
        p.paragraph_format.line_spacing = gian
        p.paragraph_format.space_after = Pt(6)
    d.add_paragraph("Nơi nhận:")
    p = V / ten
    d.save(p)
    return p


def kq(p, loai="hanh-chinh"):
    return {x["muc"]: x["ket_qua"] for x in t.do_docx(p, loai)["chi_tiet"]}


r = kq(tao("dung.docx"))
for muc in ("Khổ giấy", "Lề trên", "Lề dưới", "Lề trái", "Lề phải", "Phông chữ", "Cỡ chữ phần nội dung", "Giãn dòng",
            "Quốc hiệu", "Tiêu ngữ", "Số, ký hiệu", "Địa danh, ngày tháng", "Nơi nhận"):
    check(f"văn bản đúng: {muc} ĐẠT", r.get(muc) == "ĐẠT", str(r.get(muc)))
check("văn bản 1 trang không số trang: CẦN XEM chứ không LỖI", r.get("Số trang") == "CẦN XEM")

r = kq(tao("sai.docx", le=(10, 10, 20, 10), phong="Arial", co=12, ngay="5", thang="2",
           tieu_ngu="Độc lập – Tự do – Hạnh phúc", so="Số: 12/BC - UBND", gian=2.0))
for muc in ("Lề trên", "Lề trái", "Phông chữ", "Cỡ chữ phần nội dung", "Giãn dòng", "Tiêu ngữ", "Số, ký hiệu",
            "Địa danh, ngày tháng"):
    check(f"văn bản sai: {muc} LỖI", r.get(muc) == "LỖI", str(r.get(muc)))

r = kq(tao("qppl.docx", le=(18, 18, 30, 15)), "qppl")
check("VBQPPL lề trên 18 mm: ĐẠT theo thể thức VBQPPL", r.get("Lề trên") == "ĐẠT")
check("VBQPPL: cỡ chữ chưa xác minh thì CẦN XEM, không kết luận", r.get("Cỡ chữ phần nội dung") == "CẦN XEM")
check("cùng tệp theo văn bản hành chính: lề trên 18 mm là LỖI", kq(V / "qppl.docx").get("Lề trên") == "LỖI")


class Ctx:
    vault_root = str(V)


out = t._tool({"path": "dung.docx"}, Ctx())
check("tool trả bảng có căn cứ và lời nhắc người duyệt", "Nghị định 30/2020" in out and "người có trách nhiệm" in out, out[:200])
check("tool từ chối tệp không phải .docx", t._tool({"path": "a.pdf"}, Ctx()).startswith("ERROR"))
check("tool từ chối loai lạ", t._tool({"path": "dung.docx", "loai": "x"}, Ctx()).startswith("ERROR"))
check("không có em dash trong plugin", "—" not in (DIR / "plugin.py").read_text(encoding="utf-8"))

# Rào an toàn: tool đọc tệp nên tệp mật bị chặn trước khi tới plugin.
spec2 = importlib.util.spec_from_file_location("cbcc_an_toan_tt", ROOT / "system/plugins/cbcc-an-toan/plugin.py")
g = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(g)
g._STATE_DIR = Path(tempfile.mkdtemp())
d = docx.Document()
d.add_paragraph("UBND")
d.add_paragraph("MẬT")
d.save(V / "mat.docx")
check("rào an toàn chặn cbcc_kiem_the_thuc trên tệp mật",
      bool(g.kiem_hub("cbcc_kiem_the_thuc", {"path": "mat.docx"}, str(V), provider="x")))
check("rào an toàn cho qua tệp thường", g.kiem_hub("cbcc_kiem_the_thuc", {"path": "dung.docx"}, str(V), provider="x") == "")

if fails:
    print(f"\nFAIL - test_cbcc_the_thuc: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_the_thuc: tất cả pass")
