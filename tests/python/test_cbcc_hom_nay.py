"""CBCC OS - plugin trang Hôm nay (cbcc-hom-nay).

Kỳ vọng:
  - việc: quá hạn đứng đầu; trong 3 ngày tới thì có, ngày thứ 4 thì không; việc xong, thói quen thì không;
    việc lặp lại lấy lần mở gần nhất; lịch hẹn quá ngày không tính quá hạn;
  - văn bản đến: tệp gốc chưa có .md đi kèm là "chờ"; có .md cùng tên hoặc ghi ở tep_goc thì không;
    .md mức mật chỉ đếm, không lộ số ký hiệu, trích yếu; không có hàm phân mức thì coi mọi tệp là mật;
  - tổng hợp chạy được khi chưa có brain;
  - nạp văn bản: đúng thư mục năm, không ghi đè, bỏ đường dẫn trong tên, từ chối đuôi lạ, tệp rỗng, quá cỡ;
    văn bản mật hoặc không phân loại được thì xóa ngay;
  - đăng ký đúng 3 đường, chỉ đường nạp nhận POST, không đường nào công khai; trang không tự gửi chat.

Chạy:
    python tests/run.py cbcc_hom_nay
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import plugins_host  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


DIR = ROOT / "system/plugins/cbcc-hom-nay"
spec = importlib.util.spec_from_file_location("cbcc_hom_nay_plugin", DIR / "plugin.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

HOM_NAY = date(2026, 12, 16)
tasks = [
    {"id": "a", "title": "Báo cáo giải ngân", "date": "2026-12-14", "status": "open"},           # quá hạn
    {"id": "b", "title": "Giao ban", "date": "2026-12-16", "time": "08:00", "status": "open"},   # hôm nay
    {"id": "c", "title": "Rà soát công trình", "date": "2026-12-19", "status": "open"},          # +3: có
    {"id": "d", "title": "Việc xa", "date": "2026-12-20", "status": "open"},                     # +4: không
    {"id": "e", "title": "Đã xong", "date": "2026-12-15", "status": "done"},                     # xong: không
    {"id": "f", "title": "Họp tổ dân phố", "kind": "appt", "date": "2026-12-10", "status": "open"},  # hẹn cũ: không
    {"id": "g", "title": "Uống nước", "date": "2026-12-01", "repeat": {"every": 1, "unit": "day"},
     "habit": {"target": 1}},                                                                     # thói quen: không
    {"id": "i", "title": "Tổng hợp tuần", "date": "2026-12-04", "repeat": {"every": 1, "unit": "week"}},  # lặp: thứ Sáu 18/12
]
v = h.viec_sap_han(tasks, HOM_NAY)
ids = [x["id"] for x in v]
check("việc quá hạn đứng đầu", ids[:1] == ["a"] and v[0]["qua_han"], str(ids))
check("hôm nay và +3 ngày có mặt", {"b", "c"} <= set(ids), str(ids))
check("ngày thứ 4, việc xong, hẹn cũ, thói quen không có", not ({"d", "e", "f", "g"} & set(ids)), str(ids))
check("việc lặp lại lấy lần mở gần nhất", any(x["id"] == "i" and x["han"] == "2026-12-18" for x in v), str(v))
check("giữ giờ của việc", any(x["id"] == "b" and x["gio"] == "08:00" for x in v))
check("sắp theo hạn", [x["han"] for x in v if not x["qua_han"]] == sorted(x["han"] for x in v if not x["qua_han"]))

with tempfile.TemporaryDirectory() as td:
    root = Path(td) / "brain"
    vb = root / "sources" / "van-ban-den" / "2026"
    vb.mkdir(parents=True)
    (vb / "1234-UBND-DT.pdf").write_bytes(b"%PDF-1.4")
    (vb / "1234-UBND-DT.md").write_text("---\ntype: source\nso_ky_hieu: 1234/UBND-ĐT\ntrich_yeu: Về rà soát công trình\n"
                                        "ngay_den: 2026-12-10\nmuc_do: noi-bo\nstatus: processed\n---\nTóm tắt.\n",
                                        encoding="utf-8")
    (vb / "cv-moi.docx").write_bytes(b"PK")
    (vb / "scan-01.jpg").write_bytes(b"\xff\xd8")
    (vb / "ghi-chu-55.md").write_text("---\ntype: source\nso_ky_hieu: 55/UBND\ntrich_yeu: Lịch tiếp dân\n"
                                      "muc_do: cong-khai\ntep_goc: sources/van-ban-den/2026/scan-01.jpg\n---\n", encoding="utf-8")
    (vb / "mat.md").write_text("---\nso_ky_hieu: 9/MAT\ntrich_yeu: KHONG DUOC HIEN\nmuc_do: mat\n---\n", encoding="utf-8")
    (vb / ".an.pdf").write_bytes(b"%PDF")

    kq = h.van_ban_den(root)
    cho = [x["ten"] for x in kq["cho"]]
    check("tệp gốc chưa có phiếu là chờ tiếp nhận", cho == ["cv-moi.docx"], str(cho))
    check("tệp gốc ghi ở tep_goc của .md khác tên không bị tính chờ", "scan-01.jpg" not in cho)
    check("bỏ qua tệp ẩn", ".an.pdf" not in cho)
    da = {x["so_ky_hieu"] for x in kq["da_nhan"]}
    check("văn bản đã tiếp nhận hiện số ký hiệu", {"1234/UBND-ĐT", "55/UBND"} == da, str(da))
    check("văn bản mật chỉ đếm, không lộ nội dung", kq["an_mat"] == 1
          and "KHONG DUOC HIEN" not in json.dumps(kq, ensure_ascii=False) and "9/MAT" not in json.dumps(kq))
    check("đường dẫn tệp tương đối với brain", all(not x["tep"].startswith("/") for x in kq["da_nhan"] + kq["cho"]))

    dong = h.van_ban_den(root, phan_loai=lambda _p: "mat")
    check("không phân mức được thì coi mọi tệp là mật", dong["da_nhan"] == [] and dong["an_mat"] == 3)

    (root / "Javis").mkdir()
    (root / "Javis" / "my-tasks.json").write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    th = h.tong_hop(root, HOM_NAY)
    check("tổng hợp: đếm việc và quá hạn", th["so_viec"] == len(v) and th["so_qua_han"] == 1, str(th["so_viec"]))
    check("tổng hợp: có đủ các phần", {"ngay", "ho_so", "viec", "van_ban", "thu"} <= set(th))
    check("tổng hợp: chưa khai hồ sơ thì hồ sơ rỗng", th["ho_so"] == {})

# ---- nạp văn bản ----
with tempfile.TemporaryDirectory() as td:
    root = Path(td) / "brain"
    sach = lambda _p: ""                                         # noqa: E731
    k = h.nap_van_ban(root, "CV 1234-UBND.pdf", b"%PDF-1.4 x", 2026, sach)
    check("nạp PDF: lưu vào sources/van-ban-den/<năm>/", k.get("ok") and k["tep"] == "sources/van-ban-den/2026/CV 1234-UBND.pdf"
          and (root / k["tep"]).read_bytes() == b"%PDF-1.4 x", str(k))
    check("nạp PDF: trả câu nhờ Civi có đường tệp", k.get("cau") == "Tiếp nhận văn bản đến: " + k.get("tep", ""))
    k2 = h.nap_van_ban(root, "CV 1234-UBND.pdf", b"%PDF-1.4 y", 2026, sach)
    check("trùng tên: không ghi đè, thêm hậu tố", k2.get("tep", "").endswith("CV 1234-UBND-2.pdf")
          and (root / k["tep"]).read_bytes() == b"%PDF-1.4 x", str(k2))
    k3 = h.nap_van_ban(root, "../../../etc/x.pdf", b"%PDF", 2026, sach)
    check("tên có đường dẫn: chỉ giữ tên, nằm trong thư mục văn bản", k3.get("tep") == "sources/van-ban-den/2026/x.pdf", str(k3))
    check("đuôi lạ bị từ chối", not h.nap_van_ban(root, "a.exe", b"MZ", 2026, sach)["ok"])
    check("tệp rỗng bị từ chối", not h.nap_van_ban(root, "a.pdf", b"", 2026, sach)["ok"])
    cu = h.CO_TOI_DA
    h.CO_TOI_DA = 4
    check("quá cỡ bị từ chối", not h.nap_van_ban(root, "lon.pdf", b"12345", 2026, sach)["ok"])
    h.CO_TOI_DA = cu
    thay = []
    km = h.nap_van_ban(root, "mat.pdf", b"%PDF", 2026, lambda p: thay.append(p) or "mat")
    check("phân loại chạy trên bản tạm ngoài brain", thay and root not in thay[0].parents, str(thay))
    check("văn bản mật: từ chối và xóa khỏi đĩa", not km["ok"] and not (root / "sources/van-ban-den/2026/mat.pdf").exists())
    kl = h.nap_van_ban(root, "hong.pdf", b"%PDF", 2026, lambda _p: 1 / 0)
    check("phân loại lỗi: coi như mật, xóa", not kl["ok"] and not (root / "sources/van-ban-den/2026/hong.pdf").exists())
    import io
    import zipfile
    from pypdf import PdfWriter
    w, buf = PdfWriter(), io.BytesIO()
    w.add_blank_page(width=200, height=200)
    w.write(buf)
    kt = h.nap_van_ban(root, "that.pdf", buf.getvalue(), 2026)
    check("phân loại thật (cbcc-an-toan): PDF không dấu mật được nạp", kt.get("ok"), str(kt))
    kv = h.nap_van_ban(root, "hong-that.pdf", b"%PDF-1.4 khong doc duoc", 2026)
    check("phân loại thật: PDF không đọc được thì coi như mật", not kv["ok"]
          and not (root / "sources/van-ban-den/2026/hong-that.pdf").exists())

    def docx(dong):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                       '<Default Extension="xml" ContentType="application/xml"/></Types>')
            z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
                       'wordprocessingml/2006/main"><w:body>' + "".join(f"<w:p><w:r><w:t>{x}</w:t></w:r></w:p>" for x in dong)
                       + "</w:body></w:document>")
        return b.getvalue()
    kd = h.nap_van_ban(root, "cv-mat.docx", docx(["MẬT", "UỶ BAN NHÂN DÂN", "Về việc ..."]), 2026)
    check("phân loại thật: Word có dấu MẬT bị từ chối và xóa", not kd["ok"]
          and not (root / "sources/van-ban-den/2026/cv-mat.docx").exists(), str(kd))
    kw = h.nap_van_ban(root, "cv-thuong.docx", docx(["UỶ BAN NHÂN DÂN", "Về việc rà soát công trình"]), 2026)
    check("phân loại thật: Word thường được nạp", kw.get("ok"), str(kw))
    cho = {x["ten"]: x for x in h.van_ban_den(root)["cho"]}
    check("tệp vừa nạp hiện ở chờ tiếp nhận kèm câu nhờ Civi", "x.pdf" in cho and cho["x.pdf"]["cau"].endswith("2026/x.pdf"))
class _Req:
    def __init__(self, ten, du_lieu, dai=None):
        self.headers = {"x-ten-tep": ten, "content-length": str(len(du_lieu) if dai is None else dai)}
        self._b = du_lieu

    async def stream(self):
        for i in range(0, len(self._b), 3):
            yield self._b[i:i + 3]


with tempfile.TemporaryDirectory() as td:
    import asyncio
    goc_root, goc_pl = h._root_trang, h._anh_em
    h._root_trang = lambda: Path(td)
    h._anh_em = lambda ten: type("AT", (), {"phan_loai_tep": staticmethod(lambda _p: "")})
    try:
        ka = asyncio.run(h._api_nap(_Req("C%C3%B4ng%20v%C4%83n%2012.docx", b"PK\x03\x04"), None))
        check("API nạp: giải mã tên tiếng Việt từ header", ka.get("tep", "").endswith("/Công văn 12.docx"), str(ka))
        kb = asyncio.run(h._api_nap(_Req("a.pdf", b"x", dai=h.CO_TOI_DA + 1), None))
        check("API nạp: content-length quá cỡ bị chặn trước khi đọc", not kb["ok"] and "25 MB" in kb["loi"])
        cu = h.CO_TOI_DA
        h.CO_TOI_DA = 5
        kc = asyncio.run(h._api_nap(_Req("b.pdf", b"%PDF-123456", dai=0), None))
        h.CO_TOI_DA = cu
        check("API nạp: thân lớn hơn trần bị chặn dù content-length nói dối", not kc["ok"]
              and not (Path(td) / "sources/van-ban-den").joinpath(str(h._hom_nay().year), "b.pdf").exists())
    finally:
        h._root_trang, h._anh_em = goc_root, goc_pl
check("chưa có brain: không nạp", not h.nap_van_ban(None, "a.pdf", b"%PDF", 2026)["ok"])
check("tên Windows dành riêng được thêm tiền tố", h.ten_an_toan("CON.pdf") == "vb-CON.pdf" and h.ten_an_toan("nul.docx") == "vb-nul.docx"
      and h.ten_an_toan("Console.pdf") == "Console.pdf")
check("tên quá dài: cắt phần tên, giữ đuôi", h.ten_an_toan("a" * 300 + ".pdf").endswith(".pdf") and len(h.ten_an_toan("a" * 300 + ".pdf")) == 120)
check("tên an toàn bỏ ký tự lạ", h.ten_an_toan('a<b>:"c|d?.pdf') == "abcd.pdf" and h.ten_an_toan("Công văn số 1.docx") == "Công văn số 1.docx")

check("chưa có brain: tổng hợp không lỗi", h.tong_hop(None, HOM_NAY)["so_viec"] == 0)
check("thư mục văn bản chưa có: rỗng", h.van_ban_den(Path(tempfile.gettempdir()) / "khong-co-brain-nay")["cho"] == [])

with tempfile.TemporaryDirectory() as td:
    ctx = plugins_host.PluginContext("cbcc-hom-nay", "bundled", DIR, td)
    h.register(ctx)
    duong = {r.get("path") for r in ctx._http}
    check("đủ đường trang và API", duong == {"", "api/tong-hop", "api/nap-van-ban"}, str(duong))
    check("chỉ đường nạp nhận POST", {r["path"] for r in ctx._http if "POST" in r["methods"]} == {"api/nap-van-ban"})
    check("không đường nào công khai", not any(r.get("public") for r in ctx._http))
    check("không đăng ký tool", not ctx._tools)

trang = (DIR / "page.html").read_text(encoding="utf-8")
check("trang chỉ POST tới đường nạp", trang.count('method: "POST"') == 1 and "/ext/cbcc-hom-nay/api/nap-van-ban" in trang)
check("trang có nút chép câu nhờ Civi, không tự gửi chat", "Chép câu nhờ Civi" in trang and "/chat" not in trang)
check("trang gọi đúng API", "/ext/cbcc-hom-nay/api/tong-hop" in trang)
check("trang không chèn HTML từ dữ liệu", "innerHTML" not in trang)
check("không có gạch dài", "—" not in trang and "—" not in (DIR / "plugin.py").read_text(encoding="utf-8"))

if fails:
    print(f"\nFAIL - test_cbcc_hom_nay: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_hom_nay: tất cả pass")
