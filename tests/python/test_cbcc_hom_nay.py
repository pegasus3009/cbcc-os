"""CBCC OS - plugin trang Hôm nay (cbcc-hom-nay).

Kỳ vọng:
  - việc: quá hạn đứng đầu; trong 3 ngày tới thì có, ngày thứ 4 thì không; việc xong, thói quen thì không;
    việc lặp lại lấy lần mở gần nhất; lịch hẹn quá ngày không tính quá hạn;
  - văn bản đến: tệp gốc chưa có .md đi kèm là "chờ"; có .md cùng tên hoặc ghi ở tep_goc thì không;
    .md mức mật chỉ đếm, không lộ số ký hiệu, trích yếu; không có hàm phân mức thì coi mọi tệp là mật;
  - tổng hợp chạy được khi chưa có brain;
  - đăng ký đúng 2 đường, không đường nào công khai; trang chỉ đọc, không gửi POST.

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

check("chưa có brain: tổng hợp không lỗi", h.tong_hop(None, HOM_NAY)["so_viec"] == 0)
check("thư mục văn bản chưa có: rỗng", h.van_ban_den(Path(tempfile.gettempdir()) / "khong-co-brain-nay")["cho"] == [])

with tempfile.TemporaryDirectory() as td:
    ctx = plugins_host.PluginContext("cbcc-hom-nay", "bundled", DIR, td)
    h.register(ctx)
    duong = {r.get("path") for r in ctx._http}
    check("đủ đường trang và API", duong == {"", "api/tong-hop"}, str(duong))
    check("không đường nào công khai", not any(r.get("public") for r in ctx._http))
    check("không đăng ký tool", not ctx._tools)

trang = (DIR / "page.html").read_text(encoding="utf-8")
check("trang chỉ đọc: không gửi POST", "POST" not in trang)
check("trang gọi đúng API", "/ext/cbcc-hom-nay/api/tong-hop" in trang)
check("trang không chèn HTML từ dữ liệu", "innerHTML" not in trang)
check("không có gạch dài", "—" not in trang and "—" not in (DIR / "plugin.py").read_text(encoding="utf-8"))

if fails:
    print(f"\nFAIL - test_cbcc_hom_nay: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_hom_nay: tất cả pass")
