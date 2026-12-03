"""CBCC OS - plugin An toàn công vụ (cbcc-an-toan).

Kỳ vọng:
  - mức quyền: model truyền full cho javis_schedule/javis_task, hoặc ghi `mode: full` vào loop -> bị chặn;
    bỏ trống, auto, suggest -> cho qua; mặc định của lõi đã là auto;
  - tài liệu mật (frontmatter hoặc dấu MẬT đầu văn bản): không đọc, không ghi, không tìm nội dung trong phạm vi chứa nó;
  - tài liệu nội bộ: chỉ đọc khi model chính được duyệt; mặc định chỉ ollama-local;
  - tệp cấu hình an toàn (zalo-guard.json, tệp duyệt model) không ghi được qua tool của AI;
  - hook Claude Code (Read, Write, Grep) theo cùng luật;
  - đăng ký qua PluginContext thật; duyệt model chỉ qua hàm của trang.

Chạy:
    python tests/run.py cbcc_an_toan
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

import plugins_host  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


DIR = ROOT / "system/plugins/cbcc-an-toan"
spec = importlib.util.spec_from_file_location("cbcc_an_toan_plugin", DIR / "plugin.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

STATE = Path(tempfile.mkdtemp(prefix="cbcc-at-state-"))
g._STATE_DIR = STATE
VAULT = Path(tempfile.mkdtemp(prefix="cbcc-at-vault-"))
(VAULT / "sources" / "mat").mkdir(parents=True)
(VAULT / "sources" / "noi-bo").mkdir(parents=True)
(VAULT / "notes").mkdir()
(VAULT / "Javis" / "loops").mkdir(parents=True)
(VAULT / "Javis" / "cbcc").mkdir(parents=True)
(VAULT / "sources/mat/kh-mat.md").write_text("---\nmuc_do: mat\n---\nNội dung", encoding="utf-8")
(VAULT / "sources/mat/dau-mat.md").write_text("ỦY BAN NHÂN DÂN\n\nMẬT\n\nKế hoạch", encoding="utf-8")
(VAULT / "sources/noi-bo/cv.md").write_text("---\nmuc_do: noi-bo\nso_ky_hieu: 12/UBND\n---\nCông văn", encoding="utf-8")
(VAULT / "sources/noi-bo/cv-go.md").write_text("---\nmuc_do: noi_bo\n---\nGõ gạch dưới", encoding="utf-8")
(VAULT / "notes/ghi-chu.md").write_text("Ghi chú thường, có chữ mật khẩu nhưng không phải dấu mật.", encoding="utf-8")
(VAULT / "notes/cong-khai.md").write_text("---\nmuc_do: cong-khai\n---\nThông báo", encoding="utf-8")
(VAULT / "khac").mkdir()
(VAULT / "khac/la.md").write_text("---\nmuc_do: bi-mat-gi-do\n---\nx", encoding="utf-8")
V = str(VAULT)


def hub(tool, args, provider="anthropic-cli"):
    return g.kiem_hub(tool, args, V, provider=provider)


# ---- mức quyền ----
check("schedule: full bị chặn", "Toàn quyền" in hub("javis_schedule", {"op": "create", "muc_quyen": "full"}))
check("schedule: tên có tiền tố hub vẫn bị chặn", hub("javis__javis_schedule", {"muc_quyen": "FULL"}) != "")
check("schedule: bỏ trống cho qua", hub("javis_schedule", {"op": "create", "prompt": "x"}) == "")
check("schedule: auto cho qua", hub("javis_schedule", {"op": "create", "muc_quyen": "auto"}) == "")
check("task: mode full bị chặn", hub("javis_task", {"op": "add", "title": "x", "mode": "full"}) != "")
check("task: suggest cho qua", hub("javis_task", {"op": "add", "title": "x", "mode": "suggest"}) == "")
check("loop: ghi mode full bị chặn",
      hub("javis_write_file", {"path": "Javis/loops/a.md", "content": "---\ntype: loop\nmode: full\n---\n"}) != "")
check("loop: ghi mode auto cho qua",
      hub("javis_write_file", {"path": "Javis/loops/a.md", "content": "---\ntype: loop\nmode: auto\n---\n"}) == "")
check("loop: ghi thiếu dòng mode bị chặn (bộ chạy loop coi thiếu là full)",
      "mode: auto" in hub("javis_write_file", {"path": "Javis/loops/c.md", "content": "---\ntype: loop\n---\nx"}))
check("loop: sửa thành mode: full bị chặn",
      hub("javis_edit_file", {"path": "Javis/loops/a.md", "old_string": "mode: auto", "new_string": "mode: full"}) != "")

import reminders  # noqa: E402
check("lõi: nhắc hẹn mặc định auto", reminders.MUC_QUYEN_MAC_DINH == "auto")
check("lõi: bản ghi cũ không có mức -> auto", reminders.muc_quyen_cua({"id": "r"}) == "auto")
sched = (ROOT / "system/plugins/javis-schedule/plugin.py").read_text(encoding="utf-8")
check("lõi: loop qua javis_schedule mặc định auto", '_LOOP_MODE_MAC_DINH = "auto"' in sched)
task = (ROOT / "system/plugins/javis-task/plugin.py").read_text(encoding="utf-8")
check("lõi: việc Kanban mặc định auto", '_MODE_MAC_DINH = "auto"' in task)
js = (ROOT / "dashboard/tasks.js").read_text(encoding="utf-8")
check("form trang Việc mặc định auto", 'var lv = f.mq || "auto";' in js and 'muc_quyen: "full", created_by' not in js)

# ---- tài liệu mật ----
check("mật (frontmatter): không đọc", "MẬT" in hub("javis_read_file", {"path": "sources/mat/kh-mat.md"}))
check("mật (dấu đầu văn bản): không đọc", "MẬT" in hub("javis_read_file", {"path": "sources/mat/dau-mat.md"}))
check("mật: đường dẫn tuyệt đối cũng bị chặn",
      hub("javis_read_file", {"path": str(VAULT / "sources/mat/kh-mat.md")}) != "")
check("mật: model đã duyệt vẫn không đọc", hub("javis_read_file", {"path": "sources/mat/kh-mat.md"}, "ollama-local") != "")
check("mật: không ghi văn bản mật vào brain",
      hub("javis_write_file", {"path": "sources/x.md", "content": "---\nmuc_do: mat\n---\nA"}) != "")
check("mật: không ghi văn bản có dấu TỐI MẬT",
      hub("javis_write_file", {"path": "sources/y.md", "content": "UBND\nTỐI MẬT\nNội dung"}) != "")
check("mật: không sửa tệp mật", hub("javis_edit_file", {"path": "sources/mat/kh-mat.md", "old_string": "a",
                                                          "new_string": "b"}) != "")
check("mức lạ trong frontmatter -> coi là mật", hub("javis_read_file", {"path": "khac/la.md"}) != "")
check("chữ 'mật khẩu' không bị nhầm là dấu mật", hub("javis_read_file", {"path": "notes/ghi-chu.md"}) == "")
check("tìm nội dung toàn brain bị chặn (có tệp mật)", hub("javis_search_files", {"pattern": "x"}) != "")
check("tìm nội dung trong notes/ (không có mật) cho qua",
      hub("javis_search_files", {"pattern": "x", "path": "notes"}, "ollama-local") == "")
check("tìm theo tên tệp cho qua", hub("javis_search_files", {"pattern": "*.md", "target": "files"}) == "")

# ---- tài liệu nội bộ ----
check("nội bộ: model chưa duyệt không đọc", "NỘI BỘ" in hub("javis_read_file", {"path": "sources/noi-bo/cv.md"}))
check("nội bộ: gõ noi_bo vẫn nhận là nội bộ", "NỘI BỘ" in hub("javis_read_file", {"path": "sources/noi-bo/cv-go.md"}))
check("nội bộ: ollama-local mặc định được duyệt",
      hub("javis_read_file", {"path": "sources/noi-bo/cv.md"}, "ollama-local") == "")
check("công khai: đọc được", hub("javis_read_file", {"path": "notes/cong-khai.md"}) == "")
check("tìm trong sources/noi-bo: model chưa duyệt bị chặn",
      hub("javis_search_files", {"pattern": "x", "path": "sources/noi-bo"}) != "")
kq = g.ghi_duyet("anthropic-cli", True, "test")
check("duyệt model qua hàm của trang", kq["ok"] and "anthropic-cli" in kq["model_duoc_duyet"])
check("nội bộ: model vừa duyệt đọc được", hub("javis_read_file", {"path": "sources/noi-bo/cv.md"}) == "")
check("tìm trong sources/noi-bo: model đã duyệt cho qua",
      hub("javis_search_files", {"pattern": "x", "path": "sources/noi-bo"}) == "")
g.ghi_duyet("anthropic-cli", False, "test")
check("bỏ duyệt có hiệu lực ngay", hub("javis_read_file", {"path": "sources/noi-bo/cv.md"}) != "")
check("mã model lạ bị từ chối", g.ghi_duyet("../x", True)["ok"] is False)

# ---- tệp cấu hình an toàn ----
check("không ghi zalo-guard.json qua tool",
      "cấu hình an toàn" in hub("javis_write_file", {"path": "Javis/cbcc/zalo-guard.json",
                                                      "content": '{"cho_phep_gui": true}'}))
check("không sửa zalo-guard.json qua tool",
      hub("javis_edit_file", {"path": "Javis/cbcc/zalo-guard.json", "old_string": "false", "new_string": "true"}) != "")
check("không ghi tệp duyệt model qua tool",
      hub("javis_write_file", {"path": str(STATE / "cbcc-an-toan.json"), "content": "{}"}) != "")
check("ghi tệp thường cho qua", hub("javis_write_file", {"path": "notes/moi.md", "content": "Ghi chú"}) == "")

# ---- Claude Code ----
cc = lambda n, i, p="anthropic-cli": g.kiem_claude(n, i, V, p)  # noqa: E731
check("Claude Read tệp mật bị chặn", cc("Read", {"file_path": str(VAULT / "sources/mat/kh-mat.md")}) != "")
check("Claude Read tệp nội bộ (chưa duyệt) bị chặn", cc("Read", {"file_path": str(VAULT / "sources/noi-bo/cv.md")}) != "")
check("Claude Read tệp thường cho qua", cc("Read", {"file_path": str(VAULT / "notes/ghi-chu.md")}) == "")
check("Claude Write zalo-guard.json bị chặn",
      cc("Write", {"file_path": str(VAULT / "Javis/cbcc/zalo-guard.json"), "content": "{}"}) != "")
check("Claude Write loop mode full bị chặn",
      cc("Write", {"file_path": str(VAULT / "Javis/loops/b.md"), "content": "---\nmode: full\n---\n"}) != "")
check("Claude MultiEdit chèn dấu mật bị chặn",
      cc("MultiEdit", {"file_path": str(VAULT / "notes/ghi-chu.md"), "edits": [{"old_string": "a",
                                                                               "new_string": "MẬT\n"}]}) != "")
check("Claude Grep toàn brain bị chặn", cc("Grep", {"pattern": "x", "path": V}) != "")
check("Claude Grep trong notes cho qua", cc("Grep", {"pattern": "x", "path": str(VAULT / "notes")}, "ollama-local") == "")


h = g.cbcc_claude_hook
out = asyncio.run(h({"tool_name": "Read", "tool_input": {"file_path": str(VAULT / "sources/mat/kh-mat.md")}}, "id", None))
check("hook Claude trả deny đúng dạng",
      out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny", str(out))
out = asyncio.run(h({"tool_name": "Bash", "tool_input": {"command": "ls"}}, "id", None))
check("hook Claude không đụng tool khác", out == {})
(VAULT / "memory").mkdir(exist_ok=True)
check("tìm gốc brain từ đường dẫn tệp", g.tim_brain(VAULT / "sources/mat/kh-mat.md") == str(VAULT.resolve()))
out = asyncio.run(h({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": str(VAULT)}}, "id", None))
check("hook Claude: Grep toàn brain bị chặn (tự tìm gốc brain)",
      out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny", str(out))

import claude_secret_hook  # noqa: E402
import claude_sdk_engine  # noqa: E402
check("gắn vào EXTRA_HOOKS của claude_secret_hook", g.cai_hook_claude() and h in claude_secret_hook.EXTRA_HOOKS)
check("gắn hai lần không nhân đôi", g.cai_hook_claude() and claude_secret_hook.EXTRA_HOOKS.count(h) == 1)
check("không bọc ClaudeSDK._options", vars(claude_sdk_engine.ClaudeSDK)["_options"].__module__ != spec.name)


class _Opts:
    hooks = None


try:
    import claude_agent_sdk  # noqa: F401
    o = claude_secret_hook.add_to_options(_Opts())
    ds = [x for m in (o.hooks or {}).get("PreToolUse", []) for x in (m.hooks or [])]
    check("mỗi lượt Claude có cả hook bí mật lẫn hook CBCC", claude_secret_hook.secret_guard_hook in ds and h in ds)
    o2 = claude_secret_hook.add_to_options(o)
    ds2 = [x for m in (o2.hooks or {}).get("PreToolUse", []) for x in (m.hooks or [])]
    check("thêm lần hai không nhân đôi hook", len(ds2) == len(ds))
except ImportError:
    print("(bỏ qua: máy test không có claude_agent_sdk)")
g.go_hook_claude()
check("gỡ plugin thì gỡ hook", h not in claude_secret_hook.EXTRA_HOOKS)

# ---- hook Hub, hỏng thì đóng ----
check("hook Hub trả deny", (g._hook("javis_read_file", {"path": "sources/mat/kh-mat.md"}, "full", V) or {}).get("deny"))
check("hook Hub bỏ qua tool khác", g._hook("javis_web_search", {"q": "x"}, "full", V) is None)
_goc = g.kiem_hub
g.kiem_hub = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
check("lỗi trong rào: chặn đọc tệp", (g._hook("javis_read_file", {"path": "a"}, "full", V) or {}).get("deny"))
check("lỗi trong rào: tool khác vẫn chạy", g._hook("javis_web_search", {}, "full", V) is None)
g.kiem_hub = _goc

# ---- tool ----


class Ctx:
    vault_root = V


q = g._tool({"op": "quet"}, Ctx())
check("tool quét: liệt kê tệp mật", "kh-mat.md" in q and "dau-mat.md" in q and "khac/la.md" in q, q)
check("tool quét: đếm tệp nội bộ", "Tài liệu nội bộ: 2" in q, q)
check("tool xem: không có cách duyệt từ tool", "chỉ người dùng" in g._tool({"op": "xem"}, Ctx()))

# ---- đăng ký qua PluginContext thật ----
ctx = plugins_host.PluginContext("cbcc-an-toan", "bundled", DIR, V)
g.register(ctx)
check("đăng ký hook pre_tool_call", bool(ctx._hooks.get("pre_tool_call")))
check("đăng ký tool cbcc_an_toan", any((t.get("name") or t.get("fn")) == "cbcc_an_toan" for t in ctx._tools))
check("đăng ký trang duyệt", any(r.get("path", "").endswith("api/duyet") for r in ctx._http), str(ctx._http))
man = (DIR / "plugin.yaml").read_text(encoding="utf-8")
check("manifest khai hook và tool khớp mã", "pre_tool_call" in man and "cbcc_an_toan" in man)

if fails:
    print(f"\nFAIL - test_cbcc_an_toan: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_an_toan: tất cả pass")
