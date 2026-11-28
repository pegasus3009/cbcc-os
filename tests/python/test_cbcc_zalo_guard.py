"""CBCC OS - plugin Rào Zalo công vụ (cbcc-zalo-guard).

Kỳ vọng:
  - tool không phải zalo_* thì không đụng tới;
  - mặc định (chưa có tệp cấu hình) mọi lệnh gửi bị chặn, việc đọc vẫn chạy;
  - đọc theo threadId ngoài danh sách bị chặn khi danh sách không rỗng;
  - bật cho_phep_gui vẫn chặn khi: không phải lượt của chủ, thiếu threadId, nhóm ngoài danh sách, vượt trần/giờ;
  - tệp cấu hình hỏng: chặn gửi, vẫn cho đọc;
  - tool cbcc_zalo_guard không bật được quyền gửi;
  - hook đăng ký được qua PluginContext thật.

Chạy:
    python tests/run.py cbcc_zalo_guard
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


DIR = ROOT / "system/plugins/cbcc-zalo-guard"
spec = importlib.util.spec_from_file_location("cbcc_zalo_guard_plugin", DIR / "plugin.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

VAULT = Path(tempfile.mkdtemp(prefix="cbcc-zalo-"))
CHU = {"kenh": "dashboard", "la_chu": True}
KHACH = {"kenh": "zalo", "la_chu": False}
NHOM = "111"


def ghi_cfg(d):
    p = VAULT / "Javis/cbcc/zalo-guard.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d), encoding="utf-8")


def bi_chan(r):
    return isinstance(r, dict) and bool(r.get("deny"))


# ---- không phải Zalo ----
check("tool khác Zalo: không đụng tới", g.kiem("javis_write_file", {}, str(VAULT), CHU) is None)

# ---- mặc định ----
check("mặc định: gửi tin bị chặn", bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU)))
check("mặc định: tên có namespace vẫn bị chặn", bi_chan(g.kiem("zalo__zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU)))
check("mặc định: tool zalo lạ (chưa xếp loại) coi là hành động, bị chặn", bi_chan(g.kiem("zalo_create_poll", {}, str(VAULT), CHU)))
check("mặc định: đọc lịch sử vẫn chạy", g.kiem("zalo_get_history", {"threadId": "999"}, str(VAULT), CHU) is None)
check("mặc định: đọc bộ đệm vẫn chạy", g.kiem("zalo_get_messages", {}, str(VAULT), None) is None)

# ---- danh sách nhóm ----
ghi_cfg({"nhom_duoc_phep": [{"id": NHOM, "ten": "Nhóm điều hành"}]})
check("đọc nhóm trong danh sách: chạy", g.kiem("zalo_get_history", {"threadId": NHOM}, str(VAULT), CHU) is None)
check("đọc nhóm ngoài danh sách: chặn", bi_chan(g.kiem("zalo_get_history", {"threadId": "999"}, str(VAULT), CHU)))
check("vẫn chặn gửi khi cho_phep_gui tắt", bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU)))

# ---- bật gửi ----
ghi_cfg({"cho_phep_gui": True, "gui_toi_da_moi_gio": 2, "nhom_duoc_phep": [{"id": NHOM}]})
check("bật gửi: lượt của chủ, đúng nhóm -> chạy", g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU, bay_gio=1000.0) is None)
check("bật gửi: không có turn (việc nền) -> chặn", bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), None, bay_gio=1001.0)))
check("bật gửi: lượt của khách -> chặn", bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), KHACH, bay_gio=1001.0)))
check("bật gửi: thiếu threadId -> chặn", bi_chan(g.kiem("zalo_send_message", {"message": "x"}, str(VAULT), CHU, bay_gio=1001.0)))
check("bật gửi: nhóm ngoài danh sách -> chặn", bi_chan(g.kiem("zalo_send_file", {"threadId": "999"}, str(VAULT), CHU, bay_gio=1001.0)))
check("bật gửi: lệnh thứ 2 trong giờ -> chạy", g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU, bay_gio=1002.0) is None)
check("bật gửi: vượt trần 2 lệnh/giờ -> chặn", bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU, bay_gio=1003.0)))
check("qua 1 giờ thì gửi lại được", g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU, bay_gio=1000.0 + 3700) is None)
check("cho_phep_gui phải đúng true, chuỗi 'true' không tính",
      (ghi_cfg({"cho_phep_gui": "true", "nhom_duoc_phep": [{"id": NHOM}]}) or True)
      and bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU, bay_gio=9e9)))

# ---- tệp hỏng ----
(VAULT / "Javis/cbcc/zalo-guard.json").write_text("{hỏng", encoding="utf-8")
check("tệp hỏng: chặn gửi", bi_chan(g.kiem("zalo_send_message", {"threadId": NHOM}, str(VAULT), CHU)))
check("tệp hỏng: vẫn cho đọc", g.kiem("zalo_get_history", {"threadId": NHOM}, str(VAULT), CHU) is None)
check("hook bọc ngoài: lỗi bất ngờ với lệnh gửi -> chặn", bi_chan(g._hook(tool_name="zalo_send_message", args=object(), vault_root=object(), turn=CHU)))

# ---- tool quản lý danh sách ----
(VAULT / "Javis/cbcc/zalo-guard.json").unlink()


class Ctx:
    vault_root = str(VAULT)


out = g._tool({"op": "them_nhom", "id": "222", "ten": "Nhóm Văn phòng"}, Ctx())
check("tool: thêm nhóm", "Đã thêm" in out, out)
cfg = g.doc_cau_hinh(str(VAULT))
check("tool: nhóm đã vào tệp", any(n["id"] == "222" for n in cfg["nhom_duoc_phep"]))
check("tool: thêm nhóm không bật quyền gửi", cfg["cho_phep_gui"] is False)
g._tool({"op": "them_nhom", "id": "222", "cho_phep_gui": True}, Ctx())
check("tool: tham số lạ cho_phep_gui bị bỏ qua", g.doc_cau_hinh(str(VAULT))["cho_phep_gui"] is False)
check("tool: xem", "Nhóm Văn phòng" in g._tool({"op": "xem"}, Ctx()))
g._tool({"op": "bo_nhom", "id": "222"}, Ctx())
check("tool: bỏ nhóm", not g.doc_cau_hinh(str(VAULT))["nhom_duoc_phep"])

# ---- đăng ký qua PluginContext thật ----
ctx = plugins_host.PluginContext("cbcc-zalo-guard", "bundled", DIR, str(VAULT))
g.register(ctx)
check("đăng ký hook pre_tool_call", bool(ctx._hooks.get("pre_tool_call")))
check("đăng ký tool cbcc_zalo_guard", any(t.get("name") == "cbcc_zalo_guard" or t.get("fn") == "cbcc_zalo_guard"
                                          for t in ctx._tools), str(ctx._tools[:1]))
man = (DIR / "plugin.yaml").read_text(encoding="utf-8")
check("manifest khai hook và tool khớp mã", "pre_tool_call" in man and "cbcc_zalo_guard" in man)

if fails:
    print(f"\nFAIL - test_cbcc_zalo_guard: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_zalo_guard: tất cả pass")
