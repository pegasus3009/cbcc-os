"""CBCC OS - plugin cbcc-tthc (danh mục thủ tục hành chính) và Xưởng skill tạo theo mã.

    python tests/run.py cbcc_tthc
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def nap_mod(ten, tep):
    spec = importlib.util.spec_from_file_location(ten, tep)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


DIR = ROOT / "system/plugins/cbcc-tthc"
t = nap_mod("cbcc_tthc", DIR / "plugin.py")
V = Path(tempfile.mkdtemp())

# ---- dữ liệu kèm theo ----
d = t.nap_du_lieu(str(V))
ds = d["thu_tuc"]
dem = lambda c: sum(1 for x in ds if c in x["cap"])  # noqa: E731
check("đọc đủ 2.039 dòng của danh mục TP.HCM", len(ds) == 2039, str(len(ds)))
check("số thủ tục theo cấp khớp dòng tổng của văn bản (xã 286, vừa tỉnh vừa xã 30, tỉnh-xã-khác 11, khác 46, liên thông 57)",
      (dem("xa"), dem("tinh_va_xa"), dem("tinh_xa_khac"), dem("khac"), dem("lien_thong")) == (286, 30, 11, 46, 57))
tk = t.thong_ke(str(V))
check("327 thủ tục có phần việc cấp xã", tk["xa"] == 327, str(tk["xa"]))
khong = {x["linh_vuc"] for x in ds if set(x["cap"]) & t.CAP_XA and not x.get("skill")}
check("thủ tục cấp xã chưa gắn skill chỉ thuộc an ninh, trật tự",
      khong <= {"Phòng cháy, chữa cháy", "Đăng ký, quản lý cư trú"}, str(khong))
skills_kho = {f"dv-trinh-ky-{s}" for s in ("van-phong", "tu-phap-ho-tich", "doi-ngoai", "tai-chinh-ke-hoach", "xay-dung",
              "cong-thuong", "dat-dai", "nong-nghiep-moi-truong", "noi-vu", "giao-duc", "van-hoa-khcn-thong-tin", "y-te")}
check("mọi skill được gán đều là 12 skill trình ký của gói cbcc.co-ban",
      {x["skill"] for x in ds if x.get("skill")} <= skills_kho)
check("dữ liệu ghi rõ nguồn và ngày cập nhật", d["_meta"].get("cap_nhat_den") == "2026-10-10" and d["_meta"].get("muc_do") == "cong-khai")

# ---- tra ----
kq = t.tra(str(V), "1.001193")
check("tra theo mã: Đăng ký khai sinh, cấp xã, skill tư pháp",
      len(kq) == 1 and kq[0]["ten"] == "Đăng ký khai sinh" and kq[0]["skill"] == "dv-trinh-ky-tu-phap-ho-tich")
check("kết luận cấp xã", t.ket_luan_cap(kq[0]).startswith("THUỘC CẤP XÃ"))
kq = t.tra(str(V), "đăng ký kết hôn")
check("tra theo tên: thủ tục gốc đứng đầu, chỉ các dòng khớp nguyên cụm",
      kq[0]["ma"] == "1.000894" and all("ket hon" in t.khong_dau(x["ten"]) for x in kq), str([x["ten"] for x in kq]))
tinh = next(x for x in ds if x["cap"] == ["tinh"])
check("thủ tục cấp tỉnh: kết luận xã không giải quyết", t.ket_luan_cap(tinh).startswith("THUỘC CẤP TỈNH"))
vua = next(x for x in ds if "tinh_va_xa" in x["cap"])
check("vừa tỉnh vừa xã: nhắc đọc quyết định công bố", "quyết định công bố" in t.ket_luan_cap(vua))
check("chi_cap_xa loại thủ tục cấp tỉnh",
      all(set(x["cap"]) & (t.CAP_XA | {"lien_thong"}) for x in t.tra(str(V), "giấy phép xây dựng", chi_cap_xa=True)))


class Ctx:
    vault_root = str(V)


out = t._tool({"op": "tra", "q": "không có thủ tục nào tên thế này xyz"}, Ctx())
check("không thấy: không kết luận từ trí nhớ", "Không kết luận thẩm quyền từ trí nhớ" in out)
check("tool tra nêu nguồn danh mục", "cập nhật đến 2026-10-10" in t._tool({"op": "tra", "q": "1.001193"}, Ctx()))

# ---- ưu tiên (tầng 3) ----
ut = t.uu_tien(str(V))
check("20 thủ tục ưu tiên đều có trong danh mục và có phần việc cấp xã",
      len(ut) == 20 and all(m["thu_tuc"] and set(m["thu_tuc"]["cap"]) & t.CAP_XA for m in ut))
check("danh sách ưu tiên ghi rõ là ước đoán", "ƯỚC ĐOÁN" in t._tool({"op": "uu_tien"}, Ctx()))

# ---- Xưởng skill tạo theo mã ----
sys.path.insert(0, str(ROOT / "server"))
x = nap_mod("cbcc_skill_t", ROOT / "system/plugins/cbcc-skill/plugin.py")
kq = x.tao(str(V), "", "", "", "1.001193")
check("Xưởng tạo skill theo mã", kq["ok"], str(kq))
sk = x.doc_skill(str(V), kq["slug"])
kt = x.kiem_tra(sk)
check("skill tạo theo mã đạt Hiến chương", not kt["loi"], str(kt["loi"]))
check("skill ghi mã, cấp thực hiện, quyết định công bố từ danh mục",
      'ma_tthc: "1.001193"' in sk["text"] and "1016/QĐ-UBND" in sk["text"] and "THUỘC CẤP XÃ" in sk["text"])
check("thủ tục ngoài đất đai không mang vai trò NN&MT của khung", "Nông nghiệp và Môi trường" not in sk["text"])
check("thành phần hồ sơ vẫn để trống chờ chép từ quyết định công bố", "Không điền từ trí nhớ" in sk["text"]
      and "[CẦN BỔ SUNG" in sk["text"])
check("ưu tiên nhận ra skill đã dựng", next(m for m in t.uu_tien(str(V)) if m["ma"] == "1.001193")["skill_tham_dinh"] == kq["slug"])
check("mã lạ: từ chối", not x.tao(str(V), "", "", "", "9.999999")["ok"])
check("không tạo trùng", not x.tao(str(V), "", "", "", "1.001193")["ok"])

# ---- nạp bản mới ----
# Dựng tệp thô (dạng bảng đọc từ PDF) từ chính danh mục kèm theo, rồi sửa 2 chỗ để có thay đổi.
raw = [{"stt": "1", "so": x["co_quan_quan_ly"], "ma": x["ma"], "ten": x["ten"], "lv": x["linh_vuc"],
        "cot": [c in x["cap"] for c in t._module("chuan_hoa").CAP], "qd": x["quyet_dinh_cong_bo"].replace(", ngày", " ngày"),
        "tt": x["dvc"] == "toan_trinh", "mp": x["dvc"] == "mot_phan", "pdg": x["phi_dia_gioi"]} for x in ds]
if raw:
    for r in raw:
        if r["ma"] == "1.001193":
            r["cot"] = [True, False, False, False, False, False]      # giả lập: chuyển lên tỉnh
    raw = [r for r in raw if r["ma"] != "1.000894"]                  # giả lập: bỏ một thủ tục
    tep = V / "sources" / "danh-muc-moi.json"
    tep.parent.mkdir(parents=True, exist_ok=True)
    tep.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    kq = t.nap(str(V), tep, "2026-12-31", "thử", xac_nhan=False, ngay="2026-12-15")
    check("nạp: không xác nhận thì chỉ xem trước, không ghi",
          kq.get("xem_truoc") and not (V / "Javis/cbcc/tthc/danh-muc.json").exists())
    bc = kq["bao_cao"]
    check("báo cáo nêu thủ tục bị bỏ và đổi cấp", "1.000894" in bc and "1.001193" in bc and "Đổi cấp thực hiện" in bc, bc[:500])
    kq = t.nap(str(V), tep, "2026-12-31", "thử", xac_nhan=True, ngay="2026-12-15")
    check("nạp có xác nhận: ghi bản của brain và báo cáo",
          (V / "Javis/cbcc/tthc/danh-muc.json").is_file() and (V / "exports/tthc-thay-doi-2026-12-15.md").is_file())
    check("sau khi nạp, tra dùng bản mới", t.tra(str(V), "1.001193")[0]["cap"] == ["tinh"])
    check("bản mới không mang trường nội bộ", "_tim" not in (V / "Javis/cbcc/tthc/danh-muc.json").read_text(encoding="utf-8"))
    tep.write_text("[]", encoding="utf-8")
    check("tệp không giống danh mục: từ chối, không ghi đè", not t.nap(str(V), tep, "", "", True)["ok"])

# ---- rào an toàn ----
g = nap_mod("cbcc_an_toan_t", ROOT / "system/plugins/cbcc-an-toan/plugin.py")
g._STATE_DIR = Path(tempfile.mkdtemp())
(V / "mat.json").write_text("---\nmuc_do: mat\n---\n", encoding="utf-8")
check("rào an toàn chặn cbcc_tthc nạp tệp mật", bool(g.kiem_hub("cbcc_tthc", {"op": "nap", "path": "mat.json"}, str(V), provider="x")))
check("rào an toàn cho qua op=tra", g.kiem_hub("cbcc_tthc", {"op": "tra", "q": "1.001193"}, str(V), provider="x") == "")

if fails:
    print(f"\nFAIL - test_cbcc_tthc: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_tthc: tất cả pass")
