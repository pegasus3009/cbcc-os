"""CBCC OS - plugin cbcc-mac-dinh: ẩn connector bán hàng, quảng cáo, lập trình đúng MỘT lần.

Kỳ vọng:
  - mọi id ẩn mặc định có thật trong catalog; không ẩn Zalo, Google Workspace, Gmail, Lịch;
  - lần đầu: gỡ qua core_off, ghi tệp đánh dấu;
  - người dùng cài lại một cái rồi plugin nạp lần nữa: KHÔNG gỡ lại;
  - lỗi trong plugin không làm hỏng việc nạp (register nuốt lỗi).

Chạy:
    python tests/run.py cbcc_go_mac_dinh
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import json
import sys
import re
import tempfile
from pathlib import Path

import core_off  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


spec = importlib.util.spec_from_file_location("cbcc_mac_dinh", ROOT / "system/plugins/cbcc-mac-dinh/plugin.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

cat = json.loads((ROOT / "system" / "mcp-catalog.json").read_text(encoding="utf-8"))
ids = {c["id"] for c in cat["connectors"]}
an = set(m.AN_MAC_DINH)
check("mọi id ẩn mặc định có trong catalog", an <= ids, str(an - ids))
check("không ẩn Zalo, Google Workspace, Gmail, Lịch", not ({"zalo", "google-workspace", "gmail", "google-calendar"} & an))

with tempfile.TemporaryDirectory() as td:
    goc = core_off.STORE
    core_off.STORE = Path(td) / "core-off.json"
    core_off._cache.update(sig=None, data={})
    try:
        check("trước khi áp: chưa gỡ gì", not core_off.la_da_go("connectors", "botcake"))
        class Cfg:
            data = {}
            def read_settings(self): return dict(self.data)
            def update_settings(self, patch): self.data.update(patch); return self.data
        cfg = Cfg()
        da = m.ap_dung(td, core_off, ids, cfg)
        check("lần đầu: tắt lời mời tặng sao tự động", cfg.data.get("star_nudge", {}).get("state") == "never")
        check("lần đầu: gỡ đủ danh sách", set(da) == an, str(da))
        check("có tệp đánh dấu", (Path(td) / m.TEP_DANH_DAU).is_file())
        check("zalo vẫn hiện", not core_off.la_da_go("connectors", "zalo"))
        core_off.dat("connectors", "google-ads", False)
        cfg.data = {"star_nudge": {"state": "done"}}
        check("đã tặng sao rồi thì không đổi", m.tat_moi_sao(cfg) is False and cfg.data["star_nudge"]["state"] == "done")
        check("lần nạp sau: không gỡ lại", m.ap_dung(td, core_off, ids, cfg) == []
              and not core_off.la_da_go("connectors", "google-ads"))
        class Ctx:
            pass   # không có state_dir: register phải nuốt lỗi, không ghi gì ra đĩa
        m.register(Ctx())
        check("register nuốt lỗi", True)
    finally:
        core_off.STORE = goc
        core_off._cache.update(sig=None, data={})

# ---- bộ màu CBCC OS (branding/theme.css) ----
mau = m.TEP_BO_MAU.read_text(encoding="utf-8")
check("bộ màu mở đầu bằng dấu nhận của CBCC OS", mau.startswith(m.DAU_BO_MAU))
check("bộ màu chọn tông sáng cho máy chưa chọn (trong 4096 byte đầu, đúng khuôn lõi đọc)",
      re.search(r"/\*\s*javis-default-mode:\s*light\s*\*/", mau[:4096]) is not None)
check("bộ màu đặt màu chính xanh hành chính", "--accent-solid: #1F4E8C" in mau)
check("bộ màu không có gạch dài", "—" not in mau)
with tempfile.TemporaryDirectory() as td:
    br = Path(td) / "branding"
    check("chưa có theme.css: ghi mới", m.dat_bo_mau(br) == "moi" and (br / "theme.css").read_text(encoding="utf-8") == mau)
    check("đã đúng bản: không ghi lại", m.dat_bo_mau(br) == "giu")
    (br / "theme.css").write_text(m.DAU_BO_MAU + " v0 */\n:root{--accent:red}\n", encoding="utf-8")
    check("bộ màu CBCC OS bản cũ: cập nhật", m.dat_bo_mau(br) == "cap-nhat"
          and (br / "theme.css").read_text(encoding="utf-8") == mau)
    (br / "theme.css").write_text(":root{--accent:#123456}\n", encoding="utf-8")
    check("theme.css người quản trị tự viết: giữ nguyên", m.dat_bo_mau(br) == "giu-cua-nguoi-dung"
          and (br / "theme.css").read_text(encoding="utf-8") == ":root{--accent:#123456}\n")
    check("không để lại tệp tạm", not list(br.glob("*.tmp")))

if fails:
    print(f"\nFAIL - test_cbcc_go_mac_dinh: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_go_mac_dinh: tất cả pass")
