"""CBCC OS - plugin Hồ sơ công vụ (cbcc-ho-so).

Kỳ vọng:
  - bậc theo QĐ 368: HN/TP.HCM cao hơn nơi khác 1 bậc; kiêm nhiệm lấy bậc và quyền cao nhất;
  - công chức không giữ chức vụ: không có bậc, quyền soạn thảo;
  - bộ công cụ theo quyền và lĩnh vực, đánh dấu skill đã cài;
  - lưu: ghi ho-so.json, memory/facts/ho-so-cong-vu.md, một dòng MEMORY.md (không lặp), lịch sử đổi chức vụ;
  - thiếu trường bắt buộc hoặc mã chức vụ lạ: không ghi gì;
  - đăng ký tool và đủ đường trang qua PluginContext thật.

Chạy:
    python tests/run.py cbcc_ho_so
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import plugins_host  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


DIR = ROOT / "system/plugins/cbcc-ho-so"
spec = importlib.util.spec_from_file_location("cbcc_ho_so_plugin", DIR / "plugin.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

# ---- vùng ----
check("TP Hồ Chí Minh là HN/HCM", h.la_hn_hcm("TP Hồ Chí Minh") and h.la_hn_hcm("Thành phố Hà Nội") and h.la_hn_hcm("TP.HCM"))
check("Đồng Nai không phải HN/HCM", not h.la_hn_hcm("Đồng Nai"))

# ---- bậc, quyền ----
pt = h.phan_tich({"tinh": "TP Hồ Chí Minh", "chuc_vu": ["chu-tich-ubnd"], "linh_vuc": []})
check("Chủ tịch UBND phường TP.HCM: bậc 6, chủ trì", pt["bac"] == 6 and pt["quyen"] == "chu-tri", str(pt))
pt = h.phan_tich({"tinh": "Đồng Nai", "chuc_vu": ["chu-tich-ubnd"], "linh_vuc": []})
check("Chủ tịch UBND xã tỉnh khác: bậc 7", pt["bac"] == 7)
pt = h.phan_tich({"tinh": "TP Hồ Chí Minh", "chuc_vu": ["pho-phong-ubnd", "uv-bch"], "linh_vuc": []})
check("kiêm nhiệm: lấy bậc cao nhất (8)", pt["bac"] == 8)
pt = h.phan_tich({"tinh": "Hà Nội", "chuc_vu": ["cong-chuc"], "linh_vuc": ["Đất đai, địa chính"]})
check("công chức: không bậc, quyền soạn thảo", pt["bac"] is None and pt["quyen"] == "soan-thao")
bo = [m["skill"] for m in pt["bo_cong_cu"]]
check("công chức địa chính: có skill chung, soạn thảo và thẩm định NN&MT",
      {"dv-ho-so-cong-vu", "dv-tiep-nhan-van-ban-den", "dv-soan-ke-hoach-trien-khai", "dv-tham-dinh-gcn-lan-dau"} <= set(bo), str(bo))
check("công chức: không có skill tổng hợp giao ban của lãnh đạo", "dv-tong-hop-giao-ban" not in bo)
pt = h.phan_tich({"tinh": "Hà Nội", "chuc_vu": ["chu-tich-ubnd"], "linh_vuc": []})
check("lãnh đạo: có tổng hợp giao ban, kiểm căn cứ thẩm quyền",
      {"dv-tong-hop-giao-ban", "dv-kiem-tra-can-cu-tham-quyen"} <= {m["skill"] for m in pt["bo_cong_cu"]})
check("Chủ tịch UBND: gợi ý agent trợ lý lãnh đạo và skill trình ký",
      [m["agent"] for m in pt["agent_goi_y"]] == ["tro-ly-lanh-dao-ubnd"]
      and {"dv-trinh-ky-dat-dai", "dv-trinh-ky-xay-dung", "dv-trinh-ky-noi-vu", "dv-trinh-ky-y-te"}
      <= {m["skill"] for m in pt["bo_cong_cu"]}
      and sum(1 for m in pt["bo_cong_cu"] if m["skill"].startswith("dv-trinh-ky-")) == 12, str(pt))
pt2 = h.phan_tich({"tinh": "Hà Nội", "chuc_vu": ["pho-chu-tich-ubnd"], "linh_vuc": []})
check("Phó Chủ tịch UBND: cũng được gợi ý agent trợ lý lãnh đạo",
      [m["agent"] for m in pt2["agent_goi_y"]] == ["tro-ly-lanh-dao-ubnd"])
pt2 = h.phan_tich({"tinh": "Hà Nội", "chuc_vu": ["chu-tich-hdnd"], "linh_vuc": []})
check("Chủ tịch HĐND (cùng quyền chủ trì): không gợi ý agent UBND",
      not pt2["agent_goi_y"] and "dv-trinh-ky-dat-dai" not in {m["skill"] for m in pt2["bo_cong_cu"]})
pt2 = h.phan_tich({"tinh": "Hà Nội", "chuc_vu": ["cong-chuc"], "linh_vuc": ["Đất đai, địa chính"]})
check("công chức: không gợi ý agent trợ lý lãnh đạo", not pt2["agent_goi_y"])
check("mọi mã chức vụ trong luật bản đồ năng lực có thật",
      all(m in {c["ma"] for c in h.DANH_MUC["chuc_vu"]} for r in h.DANH_MUC["ban_do_nang_luc"] for m in r["khi"].get("chuc_vu", [])))
check("mọi mã chức vụ trong danh mục có quyền hợp lệ",
      all(c["quyen"] in h.DANH_MUC["quyen"] for c in h.DANH_MUC["chuc_vu"]))

# ---- lưu ----
VAULT = Path(tempfile.mkdtemp(prefix="cbcc-hoso-"))
(VAULT / "memory").mkdir()
(VAULT / "memory/MEMORY.md").write_text("# MEMORY\n- [Cũ](facts/cu.md) - giữ nguyên\n", encoding="utf-8")
(VAULT / "skills/dv-tiep-nhan-van-ban-den").mkdir(parents=True)
(VAULT / "skills/dv-tiep-nhan-van-ban-den/SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")

kq = h.luu(str(VAULT), {"don_vi": "UBND phường X"}, ngay="2026-12-01")
check("thiếu trường: từ chối, không ghi", not kq["ok"] and not (VAULT / "Javis/cbcc/ho-so.json").exists(), str(kq))
kq = h.luu(str(VAULT), {"don_vi": "UBND phường X", "tinh": "TP Hồ Chí Minh", "khoi": "ubnd", "chuc_vu": ["khong-co"]})
check("mã chức vụ lạ: từ chối", not kq["ok"])

hs = {"don_vi": "UBND phường X", "tinh": "TP Hồ Chí Minh", "khoi": "ubnd", "co_quan": "Phòng Kinh tế, Hạ tầng và Đô thị",
      "chuc_vu": ["truong-phong-ubnd"], "vi_tri_viec_lam": "Trưởng phòng", "linh_vuc": ["Đầu tư công"],
      "zalo_chinh": "Nguyễn A", "so_cccd": "012345678901"}
kq = h.luu(str(VAULT), hs, ngay="2026-12-01")
check("lưu hợp lệ", kq["ok"], str(kq))
check("không lưu trường lạ (CCCD)", "so_cccd" not in json.dumps(json.loads((VAULT / "Javis/cbcc/ho-so.json").read_text(encoding="utf-8"))))
md = (VAULT / "memory/facts/ho-so-cong-vu.md").read_text(encoding="utf-8")
check("tệp memory có frontmatter type: user", md.startswith("---\ntype: user"))
check("tệp memory ghi bậc 8 theo QĐ 368", "Bậc 8 theo QĐ 368-QĐ/TW" in md, md)
check("tệp memory: VTVL tự khai ghi chưa xác nhận", "chưa xác nhận" in md)
mem = (VAULT / "memory/MEMORY.md").read_text(encoding="utf-8")
check("MEMORY.md thêm đúng một dòng, giữ dòng cũ", mem.count("facts/ho-so-cong-vu.md") == 1 and "facts/cu.md" in mem)
check("skill đã cài được đánh dấu",
      any(m["skill"] == "dv-tiep-nhan-van-ban-den" and m["da_cai"] for m in kq["phan_tich"]["bo_cong_cu"]))

hs["chuc_vu"] = ["pho-chu-tich-ubnd"]
h.luu(str(VAULT), hs, ngay="2026-12-15")
mem = (VAULT / "memory/MEMORY.md").read_text(encoding="utf-8")
check("lưu lần hai không lặp dòng MEMORY.md", mem.count("facts/ho-so-cong-vu.md") == 1)
d = h.doc(str(VAULT))
check("lịch sử ghi đổi chức vụ", len(d["lich_su"]) == 2 and "đổi chức vụ" in d["lich_su"][1]["tom_tat"], str(d["lich_su"]))
md = (VAULT / "memory/facts/ho-so-cong-vu.md").read_text(encoding="utf-8")
check("memory giữ ngày tạo, cập nhật ngày mới", "created: 2026-12-01" in md and "updated: 2026-12-15" in md)
check("memory Phó Chủ tịch ghi agent gợi ý theo chức vụ", "Agent gợi ý theo chức vụ: `tro-ly-lanh-dao-ubnd`" in md, md)
(VAULT / "agents").mkdir(exist_ok=True)
(VAULT / "agents/tro-ly-lanh-dao-ubnd.md").write_text("---\ntype: agent\n---\n", encoding="utf-8")
kq2 = h.luu(str(VAULT), hs, ngay="2026-12-15")
check("agent gợi ý đã cài được đánh dấu",
      kq2["phan_tich"]["agent_goi_y"] == [{"agent": "tro-ly-lanh-dao-ubnd", "ly_do": kq2["phan_tich"]["agent_goi_y"][0]["ly_do"], "da_cai": True}],
      str(kq2["phan_tich"]["agent_goi_y"]))

# ---- tool ----


class Ctx:
    vault_root = str(VAULT)


out = h._tool({"op": "xem"}, Ctx())
check("tool xem: có bậc 7 (Phó Chủ tịch, TP.HCM)", "Bậc: 7" in out, out[:200])
check("tool xem: nêu agent trợ lý lãnh đạo đã cài", "`tro-ly-lanh-dao-ubnd` (đã cài)" in out, out)
check("tool danh_muc", "chu-tich-ubnd" in h._tool({"op": "danh_muc"}, Ctx()))


class Rong:
    vault_root = ""


check("tool không có brain: báo lỗi", h._tool({"op": "xem"}, Rong()).startswith("ERROR"))

# ---- đăng ký ----
# ---- vai trò theo vị trí công tác (gói cbcc.vai-tro) ----
DM = h.DANH_MUC
check("danh mục có đúng 25 vai trò, mã không trùng",
      len(DM["vai_tro"]) == 25 and len({v["ma"] for v in DM["vai_tro"]}) == 25)
check("mỗi vai trò có agent vt-<mã> và khối hợp lệ",
      all(v["agent"] == "vt-" + v["ma"].replace("Đ", "d").lower() and v["khoi"]
          and set(v["khoi"]) <= {k["ma"] for k in DM["khoi"]} for v in DM["vai_tro"]))
check("bảng gợi ý chỉ dùng mã chức vụ và vai trò có thật",
      set(DM["vai_tro_theo_chuc_vu"]) <= {c["ma"] for c in DM["chuc_vu"]}
      and set(DM["vai_tro_theo_chuc_vu"].values()) <= {v["ma"] for v in DM["vai_tro"]})
check("mọi chức vụ trừ công chức đều có gợi ý",
      {c["ma"] for c in DM["chuc_vu"]} - set(DM["vai_tro_theo_chuc_vu"]) == {"cong-chuc"})
hs = {"tinh": "TP Hồ Chí Minh", "chuc_vu": ["chu-tich-ubnd"]}
check("Chủ tịch UBND: gợi ý CQ-02", (h.phan_tich(hs)["tro_ly"] or {}).get("ma") == "CQ-02")
check("Chủ tịch UBND: trợ lý là gợi ý", (h.phan_tich(hs)["tro_ly"] or {}).get("nguon") == "goi_y")
hs = {"tinh": "TP Hồ Chí Minh", "chuc_vu": ["pho-phong-ubnd", "uv-bch"]}
check("kiêm nhiệm phó phòng + ủy viên BCH: theo chức vụ cao nhất (Đ-01)",
      (h.phan_tich(hs)["tro_ly"] or {}).get("ma") == "Đ-01", str(h.phan_tich(hs)["tro_ly"]))
check("công chức chưa chọn: không có trợ lý", h.phan_tich({"tinh": "x", "chuc_vu": ["cong-chuc"]})["tro_ly"] is None)
hs2, loi2 = h.chuan_hoa({"don_vi": "P", "tinh": "TP HCM", "khoi": "ubnd", "chuc_vu": ["cong-chuc"], "vai_tro": "CQ-04"})
check("công chức chọn CQ-04: hợp lệ", not loi2 and hs2["vai_tro"] == "CQ-04")
check("vai trò đã chọn thắng gợi ý", h.phan_tich({**hs2, "chuc_vu": ["chu-tich-ubnd"]})["tro_ly"]["ma"] == "CQ-04")
_, loi3 = h.chuan_hoa({"don_vi": "P", "tinh": "TP HCM", "khoi": "ubnd", "chuc_vu": ["cong-chuc"], "vai_tro": "TN-01"})
check("vai trò khu vực tư (TN-01) bị từ chối", any("Vai trò" in x for x in loi3))
V2 = Path(tempfile.mkdtemp(prefix="cbcc-hoso-vt-"))
(V2 / "memory").mkdir()
kq = h.luu(str(V2), {"don_vi": "Phường A", "tinh": "TP Hồ Chí Minh", "khoi": "ubnd", "chuc_vu": ["cong-chuc"],
                     "vai_tro": "CQ-04"}, ngay="2026-12-03")
check("lưu kèm vai trò", kq["ok"] and kq["phan_tich"]["tro_ly"]["agent"] == "vt-cq-04", str(kq)[:200])
check("agent chưa cài được báo chưa cài", kq["phan_tich"]["tro_ly"]["da_cai"] is False)
md = (V2 / "memory/facts/ho-so-cong-vu.md").read_text(encoding="utf-8")
check("tệp memory ghi trợ lý theo vị trí và agent", "Trợ lý theo vị trí: Công chức chuyên môn (CQ-04" in md and "`vt-cq-04`" in md, md)
(V2 / "agents").mkdir()
(V2 / "agents/vt-cq-04.md").write_text("---\ntype: agent\n---\n", encoding="utf-8")


class Ctx2:
    vault_root = str(V2)


out = h._tool({"op": "xem"}, Ctx2())
check("tool xem: trợ lý đã cài", "vt-cq-04" in out and "đã cài" in out.split("Trợ lý theo vị trí")[-1], out[-200:])
check("tool danh_muc liệt kê vai trò", "CQ-04 = Công chức chuyên môn" in h._tool({"op": "danh_muc"}, Ctx2()))
check("API danh mục trả vai trò cho trang", len(h._api_danh_muc(None, None)["vai_tro"]) == 25)
trang = (DIR / "page.html").read_text(encoding="utf-8")
check("trang có danh sách vai trò và gửi vai_tro", 'id="dsVaiTro"' in trang and 'vai_tro: vaiTroDaChon' in trang)

ctx = plugins_host.PluginContext("cbcc-ho-so", "bundled", DIR, str(VAULT))
h.register(ctx)
check("đăng ký tool cbcc_ho_so", any((t.get("name") or t.get("fn")) == "cbcc_ho_so" for t in ctx._tools))
duong = {r.get("path") for r in ctx._http}
check("đủ đường trang và API", {"", "api/danh-muc", "api/ho-so", "api/xem-truoc", "api/luu"} <= duong, str(duong))
check("không đường nào công khai", not any(r.get("public") for r in ctx._http))
check("trang HTML có 6 bước", (DIR / "page.html").read_text(encoding="utf-8").count('data-buoc="') == 6)

# Nhóm B (04/12/2026): "Chưa chọn" được giữ; trang lấy gợi ý từ máy chủ.
hs4, loi4 = h.chuan_hoa({"don_vi": "P", "tinh": "TP HCM", "khoi": "ubnd", "chuc_vu": ["chu-tich-ubnd"],
                         "vai_tro": "", "bo_goi_y_vai_tro": True})
check("B chọn 'Chưa chọn': giữ trong hồ sơ", not loi4 and hs4["bo_goi_y_vai_tro"] is True)
check("B chọn 'Chưa chọn': không áp vai trò gợi ý", h.phan_tich(hs4)["tro_ly"] is None)
hs5, _ = h.chuan_hoa({"don_vi": "P", "tinh": "TP HCM", "khoi": "ubnd", "chuc_vu": ["chu-tich-ubnd"],
                      "vai_tro": "CQ-04", "bo_goi_y_vai_tro": True})
check("B đã chọn vai trò thì cờ bỏ gợi ý không có tác dụng", hs5["bo_goi_y_vai_tro"] is False
      and h.phan_tich(hs5)["tro_ly"]["ma"] == "CQ-04")
hs6, _ = h.chuan_hoa({"don_vi": "P", "tinh": "TP HCM", "khoi": "ubnd", "chuc_vu": ["chu-tich-ubnd"]})
check("B không khai gì: vẫn theo gợi ý", hs6["bo_goi_y_vai_tro"] is False and h.phan_tich(hs6)["tro_ly"]["ma"] == "CQ-02")
pg = (Path(h.__file__).parent / "page.html").read_text(encoding="utf-8")
check("B trang không tự tính gợi ý (dùng goi_y_vai_tro của máy chủ)", "goi_y_vai_tro" in pg
      and "dm.vai_tro_theo_chuc_vu" not in pg)
import asyncio  # noqa: E402


class _R:
    async def json(self):
        return {"don_vi": "P", "tinh": "TP Hồ Chí Minh", "khoi": "ubnd", "chuc_vu": ["pho-phong-ubnd", "uv-bch"]}


_rt = h._root_trang
h._root_trang = lambda: ""
try:
    xt = asyncio.run(h._api_xem_truoc(_R(), None))
    check("B api/xem-truoc trả gợi ý theo chức vụ cao nhất (Đ-01)", xt.get("goi_y_vai_tro") == "Đ-01", str(xt)[:200])
except Exception as e:  # noqa: BLE001
    check("B api/xem-truoc trả gợi ý theo chức vụ cao nhất (Đ-01)", False, repr(e))
finally:
    h._root_trang = _rt

if fails:
    print(f"\nFAIL - test_cbcc_ho_so: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_ho_so: tất cả pass")
