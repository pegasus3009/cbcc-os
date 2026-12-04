"""CBCC OS - plugin Xưởng skill thẩm định (cbcc-skill).

Kỳ vọng:
  - 4 khung đạt Hiến chương Civi Store (dv-, name, description <= 150, group, Khi nào dùng, Nguồn đủ 3 dòng),
    không gạch dài, ô trống mang nhãn [CẦN BỔ SUNG], không bịa trích yếu cho văn bản chưa có bản gốc;
  - tạo từ khung vào brain, không ghi đè skill đã có, loại 'khac' cần tên;
  - gợi ý xếp đúng skill theo mô tả hồ sơ, kèm khối JAVIS_ASK có nút "Không dùng skill";
  - sửa mục: thiếu xac_nhan chỉ xem trước, không ghi; có xac_nhan thì lưu bản cũ, tăng phiên bản, ghi lịch sử;
  - khôi phục bản cũ giữ lại bản hiện tại;
  - đề xuất: lọc dữ liệu cá nhân, đóng zip trong exports/, trả đường dẫn issue mẫu, không gửi đi đâu;
  - cảnh báo căn cứ hết hiệu lực và skill quá 180 ngày;
  - đăng ký tool (op ghi ở mức safe) và đủ đường trang qua PluginContext thật.

Chạy:
    python tests/run.py cbcc_skill
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import tempfile
import zipfile
from pathlib import Path

import plugins_host  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


DIR = ROOT / "system/plugins/cbcc-skill"
spec = importlib.util.spec_from_file_location("cbcc_skill_plugin", DIR / "plugin.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

# ---- khung ----
khung = sorted(p.name for p in (DIR / "khung").iterdir() if p.is_dir())
check("đủ 4 khung", khung == sorted(h.LOAI_KHUNG.values()), str(khung))
VAULT = Path(tempfile.mkdtemp(prefix="cbcc-skill-"))
for slug in khung:
    text = (DIR / "khung" / slug / "SKILL.md").read_text(encoding="utf-8")
    fm, dau, cac = h.tach(text)
    sk = {"slug": slug, "duong": None, "text": text, "fm_tho": fm, "fm": h.doc_fm(fm), "dau": dau, "muc": cac}
    kt = h.kiem_tra(sk, "2026-12-04")
    check(f"khung {slug}: đạt Hiến chương", not kt["loi"], str(kt["loi"]))
    check(f"khung {slug}: đủ mục", [t for t, _ in cac] == [t for _, t in h.MUC], str([t for t, _ in cac]))
    check(f"khung {slug}: không gạch dài", "\u2014" not in text)
    check(f"khung {slug}: đủ 8 mục đầu ra và 3 nguyên tắc", "8. CĂN CỨ ĐÃ SỬ DỤNG" in text and "KHÔNG SAI THẨM QUYỀN" in text)
    check(f"khung {slug}: căn cứ tỉnh để trống có nhãn", h.NHAN_TRONG in (h._noi_muc(sk, "can_cu") or ""))
gcn = (DIR / "khung/dv-tham-dinh-gcn-lan-dau/SKILL.md").read_text(encoding="utf-8")
check("GCN giữ quy tắc NĐ 49/2026 và mốc 01/3/2027 của skill gốc",
      "NĐ 49/2026/NĐ-CP" in gcn and "01/3/2027" in gcn and "THIẾU CĂN CỨ" in gcn)
check("GCN không bịa trích yếu NĐ 151, NĐ 131", gcn.count("[CẦN BỔ SUNG: trích yếu theo bản gốc]") == 2)


class Ctx:
    vault_root = str(VAULT)


def tool(**a):
    return h._tool(a, Ctx)


# ---- tạo ----
check("chưa có skill: hướng dẫn cài hoặc tạo", "Chưa có skill thẩm định" in tool(op="danh_sach"))
check("tạo GCN", "Đã tạo dv-tham-dinh-gcn-lan-dau" in tool(op="tao", loai="gcn-lan-dau"))
check("tạo chuyển mục đích", "Đã tạo" in tool(op="tao", loai="chuyen-muc-dich"))
check("không tạo trùng", "Đã có skill" in tool(op="tao", loai="gcn-lan-dau"))
check("loại khác cần tên", tool(op="tao", loai="khac").startswith("ERROR"))
check("loại lạ bị từ chối", tool(op="tao", loai="xyz").startswith("ERROR"))
kq = h.tao(str(VAULT), "khac", "Tách thửa, hợp thửa đất")
check("tạo loại khác: slug từ tên, trạng thái khung", kq["ok"] and kq["slug"] == "dv-tham-dinh-tach-thua-hop-thua-dat"
      and kq["tom_tat"]["trang_thai"] == "khung", str(kq))
check("skill tạo ra nằm trong skills/<slug>/SKILL.md", (VAULT / "skills/dv-tham-dinh-gcn-lan-dau/SKILL.md").is_file())
ds = h.danh_sach(str(VAULT))
check("danh sách 3 skill, có % hoàn thiện", len(ds) == 3 and all(0 < s["phan_tram"] < 100 for s in ds), str([(s["slug"], s["phan_tram"]) for s in ds]))
(VAULT / "skills/khac-khong-lien-quan").mkdir(parents=True)
(VAULT / "skills/khac-khong-lien-quan/SKILL.md").write_text("---\nname: X\ngroup: Khác\n---\n## Khi nào dùng\n", encoding="utf-8")
check("skill ngoài nhóm thẩm định không lẫn vào", len(h.danh_sach(str(VAULT))) == 3)

# ---- gợi ý ----
gy = h.goi_y(str(VAULT), "Đơn đề nghị chuyển mục đích sử dụng đất trồng cây lâu năm sang đất ở")
check("gợi ý: chuyển mục đích đứng đầu", gy and gy[0]["slug"] == "dv-tham-dinh-chuyen-muc-dich", str([(s["slug"], s["diem"]) for s in gy]))
gy = h.goi_y(str(VAULT), "Hồ sơ đăng ký đất đai, cấp giấy chứng nhận quyền sử dụng đất lần đầu")
check("gợi ý: cấp GCN lần đầu đứng đầu", gy and gy[0]["slug"] == "dv-tham-dinh-gcn-lan-dau", str([(s["slug"], s["diem"]) for s in gy]))
ra = tool(op="goi_y", mo_ta="chuyển mục đích sử dụng đất")
check("goi_y: dặn hỏi người dùng, có JAVIS_ASK, có nút không dùng skill",
      "HỎI người dùng" in ra and "<!-- JAVIS_ASK:" in ra and "Không dùng skill" in ra)
check("JAVIS_ASK tối đa 4 nút", h.khoi_hoi(h.goi_y(str(VAULT), "x", 9)).count('"label"') <= 4)

# ---- sửa mục ----
S = "dv-tham-dinh-chuyen-muc-dich"
truoc = (VAULT / f"skills/{S}/SKILL.md").read_text(encoding="utf-8")
ra = tool(op="sua_muc", slug=S, muc="thanh_phan", noi_dung="| STT | Giấy tờ |\n|---|---|\n| 1 | Đơn đề nghị |")
check("thiếu xac_nhan: chỉ xem trước", ra.startswith("XEM TRƯỚC, CHƯA GHI"))
check("thiếu xac_nhan: tệp không đổi", (VAULT / f"skills/{S}/SKILL.md").read_text(encoding="utf-8") == truoc)
ra = tool(op="sua_muc", slug=S, muc="Thành phần hồ sơ", noi_dung="| STT | Giấy tờ |\n|---|---|\n| 1 | Đơn đề nghị \u2014 bản chính |",
          ly_do="theo QĐ công bố TTHC", xac_nhan=True)
sau = (VAULT / f"skills/{S}/SKILL.md").read_text(encoding="utf-8")
check("sửa mục theo tên tiếng Việt: ghi, tăng minor", "v1.1.0" in ra and "version: 1.1.0" in sau, ra)
check("bản cũ được lưu", (VAULT / f"Javis/cbcc/skill-phien-ban/{S}/1.0.0.md").read_text(encoding="utf-8") == truoc)
check("lịch sử phiên bản có dòng mới kèm lý do", "1.1.0 (" in sau and "theo QĐ công bố TTHC" in sau)
check("không ghi gạch dài", "\u2014" not in sau)
check("mục khác giữ nguyên", h.tach(sau)[2][0] == h.tach(truoc)[2][0])
ra = tool(op="sua_muc", slug=S, muc="loi_thuong_gap", noi_dung="Nhầm hạn mức với diện tích xin chuyển", cach="them", xac_nhan=True)
sk = h.doc_skill(str(VAULT), S)
check("bài học thay dòng mẫu, tăng patch", "v1.1.1" in ra and h._noi_muc(sk, "loi_thuong_gap") == "- Nhầm hạn mức với diện tích xin chuyển")
check("không sửa được mục lịch sử", tool(op="sua_muc", slug=S, muc="lich_su", noi_dung="x", xac_nhan=True).startswith("ERROR"))
check("slug lạ bị từ chối", tool(op="sua_muc", slug="../x", muc="rui_ro", noi_dung="x", xac_nhan=True).startswith("ERROR"))

# ---- khôi phục ----
check("khôi phục thiếu xac_nhan: xem trước", tool(op="khoi_phuc", slug=S, phien_ban="1.0.0").startswith("XEM TRƯỚC"))
ra = tool(op="khoi_phuc", slug=S, phien_ban="1.0.0", xac_nhan=True)
check("khôi phục về 1.0.0, giữ bản 1.1.1", "Đã khôi phục" in ra
      and (VAULT / f"skills/{S}/SKILL.md").read_text(encoding="utf-8") == truoc
      and (VAULT / f"Javis/cbcc/skill-phien-ban/{S}/1.1.1.md").is_file(), ra)
check("phiên bản không hợp lệ bị từ chối", tool(op="khoi_phuc", slug=S, phien_ban="../../x", xac_nhan=True).startswith("ERROR"))

# ---- kiểm tra: hạn, độ cũ ----
sk = h.doc_skill(str(VAULT), "dv-tham-dinh-gcn-lan-dau")
check("NĐ 131/2025 cảnh báo khi qua 01/3/2027", any("NĐ 131/2025" in c for c in h.kiem_tra(sk, "2027-03-02")["canh_bao"]))
check("NĐ 131/2025 chưa cảnh báo hôm nay", not h.can_cu_het_hieu_luc(sk, "2026-12-04"))
check("quá 180 ngày chưa cập nhật thì cảnh báo", any("180 ngày" in c for c in h.kiem_tra(sk, "2027-08-01")["canh_bao"]))

# ---- lọc dữ liệu cá nhân, đề xuất ----
sach, n = h.loc_ca_nhan("Ông Nguyễn Văn An, CCCD 079123456789, ĐT 0903 123 456, thửa đất số 123, tờ bản đồ số 45, a.b@gmail.com. Bà con hỗ trợ.")
check("lọc: tên, CCCD, điện thoại, thửa, tờ, email", n == 6 and "079123456789" not in sach and "Nguyễn Văn An" not in sach
      and "0903" not in sach and "123," not in sach and "gmail" not in sach and "Bà con" in sach, sach)
S2 = "dv-tham-dinh-gcn-lan-dau"
h.sua_muc(str(VAULT), S2, "rui_ro", "- Ví dụ: hộ ông Trần Văn Bình, thửa đất số 77 lệch diện tích", "", "thay", True)
check("đề xuất thiếu xac_nhan: chỉ xem trước", tool(op="de_xuat", slug=S2).startswith("XEM TRƯỚC"))
check("chưa ghi gì vào exports khi xem trước", not (VAULT / "exports").exists())
kq = h.de_xuat(str(VAULT), S2, "chạy thử 3 hồ sơ", True)
z = VAULT / kq["tep"]
check("đề xuất: tạo zip trong exports/de-xuat-skill", kq["ok"] and z.is_file(), str(kq))
with zipfile.ZipFile(z) as f:
    ten = f.namelist()
    noi = f.read(f"{S2}/SKILL.md").decode("utf-8")
check("zip có SKILL.md và phiếu đề xuất", f"{S2}/SKILL.md" in ten and "PHIEU-DE-XUAT.md" in ten, str(ten))
check("zip đã ẩn dữ liệu cá nhân", "Trần Văn Bình" not in noi and "số 77" not in noi and kq["so_cho_da_an"] >= 2)
check("skill trong brain giữ nguyên (chỉ bản gửi bị ẩn)", "Trần Văn Bình" in (VAULT / f"skills/{S2}/SKILL.md").read_text(encoding="utf-8"))
check("trả đường dẫn issue mẫu Civi Store", kq["url"].startswith("https://github.com/pegasus3009/cbcc-store/issues/new?")
      and "de-xuat-skill" in kq["url"])
(VAULT / "skills/dv-tham-dinh-hong/").mkdir(parents=True)
(VAULT / "skills/dv-tham-dinh-hong/SKILL.md").write_text("---\nname: Hỏng\ngroup: Thẩm định hồ sơ\n---\n# x\n", encoding="utf-8")
check("skill không đạt Hiến chương thì không đóng gói", h.de_xuat(str(VAULT), "dv-tham-dinh-hong", "", True)["ok"] is False)

# ---- câu nhờ Civi ----
for b in range(1, 10):
    c = h.cau_nho_civi(S, b, "X")
    check(f"câu nhờ Civi bước {b}", bool(c) and S in c)
check("bước sửa mục dặn chờ đồng ý và không lấy từ trí nhớ",
      "xac_nhan=true" in h.cau_nho_civi(S, 3) and "trí nhớ" in h.cau_nho_civi(S, 3))

# ---- đăng ký qua PluginContext thật ----
ctx = plugins_host.PluginContext("cbcc-skill", "bundled", DIR, str(VAULT))
h.register(ctx)
t = next((x for x in ctx._tools if x["name"] == "cbcc_skill"), None)
check("đăng ký tool cbcc_skill", t is not None)
check("op ghi ở mức safe, op đọc ở readonly", t and t["min_mode"] == "readonly"
      and all(t["op_modes"][o] == "safe" for o in ("tao", "sua_muc", "khoi_phuc", "de_xuat"))
      and all(t["op_modes"][o] == "readonly" for o in ("danh_sach", "goi_y", "xem", "kiem_tra", "lich_su")))
duong = {x["path"] for x in ctx._http}
check("đủ đường trang", {"", "api/danh-sach", "api/xem", "api/tao", "api/luu-muc", "api/lich-su", "api/khoi-phuc", "api/de-xuat"} <= duong, str(duong))
check("có trang hướng dẫn 9 bước", "Xưởng skill thẩm định" in (DIR / "page.html").read_text(encoding="utf-8"))

print()
if fails:
    print(f"FAILED {len(fails)}: {fails}")
    raise SystemExit(1)
print("ALL OK")
