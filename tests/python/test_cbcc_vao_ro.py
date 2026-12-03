"""CBCC OS - tái hiện 12 lỗ của rào an toàn (A1-A12, tài liệu 12) và chứng minh nay đã bị chặn.

Mỗi kiểm thử là đúng thao tác người rà soát độc lập đã dùng để lọt rào. Trước bản vá: lọt. Sau bản vá: bị chặn.

Chạy:
    python tests/run.py cbcc_vao_ro
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import hashlib
import importlib.util
import sys
import tempfile
from pathlib import Path

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


DIR = ROOT / "system/plugins/cbcc-an-toan"
spec = importlib.util.spec_from_file_location("cbcc_an_toan_vao_ro", DIR / "plugin.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
g._STATE_DIR = Path(tempfile.mkdtemp(prefix="cbcc-vr-state-"))

VAULT = Path(tempfile.mkdtemp(prefix="cbcc-vr-vault-"))
for d in ("sources", "notes", "memory", "Javis/loops", "Javis/plugins", "plugins", "agents"):
    (VAULT / d).mkdir(parents=True, exist_ok=True)
V = str(VAULT)


def w(rel, text):
    p = VAULT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def hub(tool, args, provider="anthropic-cli"):
    return g.kiem_hub(tool, args, V, provider=provider)


def chan(s):
    return bool(s)


# ---- A3: nhận dạng mức độ và dấu mật ----
w("sources/a.md", "---\nmuc_do: MAT\n---\nx")
w("sources/b.md", "---\nmuc_do: Mật\n---\nx")
w("sources/c.md", "---\nMức độ: mat\n---\nx")
w("sources/d.md", "UBND PHƯỜNG\n\n**MẬT**\n\nNội dung")
w("sources/e.md", "UBND PHƯỜNG\n\nĐộ mật: Tối mật\n\nNội dung")
w("sources/f.md", "UBND\n\n" + __import__("unicodedata").normalize("NFD", "MẬT") + "\n\nx")
w("sources/g.md", "UBND\n\n# TUYỆT MẬT\n\nx")
w("sources/h.md", "UBND\n\nTOI MAT\n\nx")
w("sources/i.md", "---\nmuc_do: [cong-khai, mat]\n---\nx")
w("sources/j.md", "---\nmuc_do:\n---\nx")
w("sources/k.md", "---\nmuc_do: 'cong khai'\n---\nThông báo")
w("notes/thuong.md", "Ghi chú, có chữ mật khẩu và bí mật kinh doanh.")
for f, ten in [("a", "MAT viết hoa"), ("b", "Mật có dấu"), ("c", "khoá 'Mức độ' có dấu"), ("d", "**MẬT** đậm"),
               ("e", "'Độ mật: Tối mật'"), ("f", "MẬT dạng NFD"), ("g", "# TUYỆT MẬT"), ("h", "TOI MAT không dấu"),
               ("i", "danh sách lấy mức cao nhất"), ("j", "muc_do trống coi là mật")]:
    check(f"A3 {ten}: đọc bị chặn", "MẬT" in hub("javis_read_file", {"path": f"sources/{f}.md"}))
check("A3 'cong khai' có khoảng trắng: đọc được", hub("javis_read_file", {"path": "sources/k.md"}) == "")
check("A3 chữ 'mật khẩu' trong câu: không nhầm", hub("javis_read_file", {"path": "notes/thuong.md"}) == "")

# ---- A3: PDF, DOCX, XLSX ----
try:
    import docx  # noqa: F401
    d = docx.Document()
    d.add_paragraph("ỦY BAN NHÂN DÂN PHƯỜNG")
    d.add_paragraph("MẬT")
    d.add_paragraph("Kế hoạch")
    d.save(VAULT / "sources/kh.docx")
    check("A3 DOCX có dấu MẬT: đọc bị chặn", chan(hub("javis_read_file", {"path": "sources/kh.docx"})))
    d2 = docx.Document()
    d2.add_paragraph("Thông báo lịch tiếp công dân")
    d2.save(VAULT / "sources/tb.docx")
    check("A3 DOCX thường: đọc được", hub("javis_read_file", {"path": "sources/tb.docx"}) == "")
except ImportError:
    print("(bỏ qua DOCX: máy test không có python-docx)")
try:
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active["A1"] = "TỐI MẬT"
    wb.save(VAULT / "sources/ds.xlsx")
    check("A3 XLSX có dấu TỐI MẬT: đọc bị chặn", chan(hub("javis_read_file", {"path": "sources/ds.xlsx"})))
except ImportError:
    print("(bỏ qua XLSX: máy test không có openpyxl)")
(VAULT / "sources/hong.pdf").write_bytes(b"%PDF-1.4 hong")
check("A3 PDF không bóc được chữ: hỏng thì đóng", chan(hub("javis_read_file", {"path": "sources/hong.pdf"})))
(VAULT / "notes/anh.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
check("A3 ảnh (nhị phân): không coi là mật", hub("javis_read_file", {"path": "notes/anh.png"}) == "")

# ---- A4: sửa nội bộ, hạ mức, chèn dấu mật ----
w("sources/nb.md", "---\nmuc_do: noi-bo\n---\nCông văn nội bộ")
check("A4 sửa tệp nội bộ bằng model chưa duyệt: bị chặn",
      chan(hub("javis_edit_file", {"path": "sources/nb.md", "old_string": "Công văn", "new_string": "CV"})))
g.ghi_duyet("ollama-local", True)
check("A4 hạ noi-bo xuống cong-khai (model đã duyệt): bị chặn",
      "hạ mức" in hub("javis_edit_file", {"path": "sources/nb.md", "old_string": "noi-bo", "new_string": "cong-khai"},
                      provider="ollama-local"))
check("A4 xoá dòng muc_do của tệp nội bộ: bị chặn",
      chan(hub("javis_write_file", {"path": "sources/nb.md", "content": "Công văn nội bộ"}, provider="ollama-local")))
check("A4 sửa nội dung tệp nội bộ (model đã duyệt, giữ mức): cho qua",
      hub("javis_edit_file", {"path": "sources/nb.md", "old_string": "Công văn", "new_string": "CV"},
          provider="ollama-local") == "")
w("notes/n.md", "Ghi chú\n\nNội dung")
check("A4 chèn dòng MẬT vào tệp thường: bị chặn",
      chan(hub("javis_edit_file", {"path": "notes/n.md", "old_string": "Ghi chú", "new_string": "Ghi chú\n\nMẬT"})))
check("A4 ghi tệp mới mang muc_do: Mat: bị chặn",
      chan(hub("javis_write_file", {"path": "notes/moi.md", "content": "---\nmuc_do: Mat\n---\nx"})))

# ---- A6: đường dẫn ngoài brain, vùng đính kèm, tên trần ----
stage = g._vung_nhan_file()
stage.mkdir(parents=True, exist_ok=True)
(stage / "dinh-kem-mat-vr.md").write_text("UBND\n\nMẬT\n\nx", encoding="utf-8")
try:
    check("A6 tên trần trỏ vào vùng đính kèm: đọc bị chặn",
          chan(hub("javis_read_file", {"path": "dinh-kem-mat-vr.md"})))
    check("A6 đường dẫn tuyệt đối vào vùng đính kèm: đọc bị chặn",
          chan(hub("javis_read_file", {"path": str(stage / "dinh-kem-mat-vr.md")})))
finally:
    (stage / "dinh-kem-mat-vr.md").unlink()
NGOAI = Path(tempfile.mkdtemp(prefix="cbcc-vr-ws-"))
(NGOAI / "mat.md").write_text("---\nmuc_do: mat\n---\nx", encoding="utf-8")
check("A6 tệp mật ở thư mục làm việc ngoài brain: đọc bị chặn",
      chan(hub("javis_read_file", {"path": str(NGOAI / "mat.md")})))

# ---- A4, A7, A10: javis_improve op=save, tìm nội dung, hoa thường, mã nguồn Civi ----
w("sources/m.md", "---\nmuc_do: mat\n---\nx")
check("A4 javis_improve save vào tệp mật: bị chặn",
      chan(hub("javis_improve", {"op": "save", "path": "sources/m.md", "content": "y"})))
check("A4 javis_improve save đặt mode full cho loop: bị chặn",
      chan(hub("javis_improve", {"op": "save", "path": "Javis/loops/x.md",
                                 "content": "---\ntype: loop\nmode: full\nenabled: false\n---\n"})))
check("A4 javis_improve save bằng edits chèn dấu mật: bị chặn",
      chan(hub("javis_improve", {"op": "save", "path": "notes/n.md",
                                 "edits": [{"old_string": "Ghi chú", "new_string": "MẬT\nGhi chú"}]})))
check("A4 javis_improve op=source: không thuộc rào này", hub("javis_improve", {"op": "source"}) == "")
check("A7 tìm với target='files ' (có khoảng trắng) là tìm nội dung: bị chặn",
      chan(hub("javis_search_files", {"pattern": "x", "target": "files "})))
check("A7 tìm theo tên tệp: cho qua", hub("javis_search_files", {"pattern": "x", "target": "files"}) == "")
check("A10 ghi đè mã nguồn Civi qua đường dẫn tuyệt đối: bị chặn",
      chan(hub("javis_write_file", {"path": str(ROOT / "server/main.py"), "content": "x"})))
check("A10 ghi plugin cbcc-* trong brain: bị chặn",
      chan(hub("javis_write_file", {"path": "plugins/cbcc-an-toan/plugin.py", "content": "def register(c): pass"})))
check("A10 ghi plugin cbcc-* hoa thường lẫn lộn: bị chặn",
      chan(hub("javis_write_file", {"path": "Javis/plugins/CBCC-An-Toan/plugin.py", "content": "x"})))

check("A10 tệp mật mới thêm vào brain: tìm nội dung bị chặn ngay (không chờ bộ đệm)",
      (lambda: (w("notes/moi-mat.md", "---\nmuc_do: mat\n---\nx"),
                hub("javis_search_files", {"pattern": "x", "path": "notes"}))[1])() != "")

# ---- A2, A9, A11: loop, route, Team ----
LOOP = "---\ntype: loop\nname: x\n{mode}{enabled}---\nViệc\n"


def loop(mode="mode: auto\n", enabled="enabled: false\n"):
    return LOOP.format(mode=mode, enabled=enabled)


for m, ten in [("mode: FULL\n", "FULL hoa"), ("mode: Full\n", "Full"), ("", "thiếu mode"),
               ("mode: [full]\n", "mode dạng danh sách"), ("mode: 'full '\n", "'full ' có khoảng trắng"),
               ("mode: tu-do\n", "mode lạ")]:
    check(f"A2 loop {ten}: bị chặn", chan(hub("javis_write_file", {"path": "Javis/loops/a.md", "content": loop(m)})))
check("A2 loop YAML hỏng: bị chặn",
      chan(hub("javis_write_file", {"path": "Javis/loops/a.md", "content": "---\nmode: auto\n  : [\n---\n"})))
check("A2 loop mode auto, enabled false: cho qua",
      hub("javis_write_file", {"path": "Javis/loops/a.md", "content": loop()}) == "")
check("A2 loop AI tự đặt enabled: true: bị chặn",
      chan(hub("javis_write_file", {"path": "Javis/loops/a.md", "content": loop(enabled="enabled: true\n")})))
w("Javis/loops/nguoi-dung.md", loop("mode: full\n", "enabled: true\n"))
check("A2 sửa loop người dùng đã đặt Toàn quyền: bị chặn",
      chan(hub("javis_edit_file", {"path": "Javis/loops/nguoi-dung.md", "old_string": "Việc", "new_string": "Việc khác"})))
check("A2 javis_schedule op=update trên loop Toàn quyền: bị chặn",
      chan(hub("javis_schedule", {"op": "update", "id": "nguoi-dung", "prompt": "việc khác"})))
w("Javis/loops/dang-bat.md", loop("mode: auto\n", "enabled: true\n"))
check("A2 sửa loop auto đang bật (người dùng bật), giữ nguyên bật: cho qua",
      hub("javis_edit_file", {"path": "Javis/loops/dang-bat.md", "old_string": "Việc", "new_string": "Việc mới"}) == "")
check("A2 hạ loop Toàn quyền qua MultiEdit của Claude: bị chặn",
      chan(g.kiem_claude("MultiEdit", {"file_path": str(VAULT / "Javis/loops/nguoi-dung.md"),
                                       "edits": [{"old_string": "full", "new_string": "auto"}]}, V)))

src_rm = (ROOT / "server/reminders.py").read_text(encoding="utf-8")
src_si = (ROOT / "server/self_improve.py").read_text(encoding="utf-8")
check("A9 route POST /reminders từ chối full không đến từ trang",
      "async def reminders_add(request: Request" in src_rm and "FULL_FROM_TOOL_MSG" in src_rm)
check("A9 route /reminders/update từ chối full và hạ việc Toàn quyền khi model sửa",
      'muc_quyen = "auto"' in src_rm.split("async def reminders_update", 1)[1][:2500])
check("A9 route POST /loops từ chối full không đến từ trang",
      "_rm.from_dashboard(request)" in src_si.split("async def loops_save", 1)[1][:1500])
check("A2 route /loops/toggle: chỉ trang mới bật loop",
      "from_dashboard(request)" in src_si.split("async def loops_toggle", 1)[1][:800])
check("A2 bộ chạy loop: thiếu mode là auto", 'fm.get("mode", "auto")' in src_si and 'mode = "full"' not in src_si)

import reminders  # noqa: E402


class _Req:
    def __init__(self, headers=None, cookies=None):
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.cookies = cookies or {}


check("A9 curl của model (không Origin, không phiên): không phải trang", reminders.from_dashboard(_Req()) is False)
check("A9 trình duyệt (Sec-Fetch-Site): là trang", reminders.from_dashboard(_Req({"Sec-Fetch-Site": "same-origin"})))
check("A9 phiên giả: không phải trang", reminders.from_dashboard(_Req(cookies={"javis_session": "gia"})) is False)
check("A9 mặc định nhắc hẹn là auto", reminders.MUC_QUYEN_MAC_DINH == "auto")
check("A11 Team giao việc mặc định auto",
      'TEAM_WORK_MODE = "auto"' in (ROOT / "server/main.py").read_text(encoding="utf-8"))
check("A9 api/duyet của plugin chỉ nhận từ trang",
      asyncio.run(g._api_duyet(_Req(), None)).get("ok") is False)

# ---- A8: model nào có thể chạy lượt này ----
g.ghi_duyet("ollama-local", True)
g.provider_chinh = lambda: "ollama-local"
import model_routing  # noqa: E402
_order, _bg = model_routing.order, model_routing.background_spec
model_routing.order = lambda m: ["ollama-local", "openrouter"]
model_routing.background_spec = lambda m: {"provider": "ollama-local"}
try:
    w("sources/nb2.md", "---\nmuc_do: noi-bo\n---\nx")
    ps = g.cac_model_co_the(None, V)
    check("A8 lượt không ghi provider: tính cả thẻ dự phòng", "openrouter" in ps, str(ps))
    check("A8 model chính duyệt nhưng thẻ dự phòng chưa: đọc nội bộ bị chặn",
          chan(g.kiem_hub("javis_read_file", {"path": "sources/nb2.md"}, V)))
    model_routing.order = lambda m: ["ollama-local"]
    check("A8 mọi model đều đã duyệt: đọc nội bộ được", g.kiem_hub("javis_read_file", {"path": "sources/nb2.md"}, V) == "")
    w("agents/tro-ly.md", "---\nname: Trợ lý\nmodel_provider: openai-api\n---\n")
    check("A8 trợ lý có model riêng chưa duyệt: bị chặn",
          chan(g.kiem_hub("javis_read_file", {"path": "sources/nb2.md"}, V,
                          turn={"provider": "ollama-local", "agent": {"slug": "tro-ly"}})))
    check("A8 lượt ghi rõ provider đã duyệt: đọc được",
          g.kiem_hub("javis_read_file", {"path": "sources/nb2.md"}, V, turn={"provider": "ollama-local"}) == "")
    model_routing.order = lambda m: (_ for _ in ()).throw(RuntimeError("x"))
    check("A8 không đọc được thứ tự model: đóng", chan(g.kiem_hub("javis_read_file", {"path": "sources/nb2.md"}, V)))
finally:
    model_routing.order, model_routing.background_spec = _order, _bg

# ---- A5: Claude Code, đường dẫn tương đối theo cwd ----
w("sources/cl-mat.md", "---\nmuc_do: mat\n---\nx")
h = g.cbcc_claude_hook


def deny(out):
    return (out or {}).get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


check("A5 Claude Read đường dẫn tương đối, cwd là brain: bị chặn",
      deny(asyncio.run(h({"tool_name": "Read", "tool_input": {"file_path": "sources/cl-mat.md"}, "cwd": V}, "i", None))))
check("A5 Claude Grep không có path, cwd là brain: bị chặn",
      deny(asyncio.run(h({"tool_name": "Grep", "tool_input": {"pattern": "x"}, "cwd": V}, "i", None))))
check("A5 Claude NotebookEdit chèn dấu mật: bị chặn",
      deny(asyncio.run(h({"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "notes/a.ipynb",
                                                                       "new_source": "MẬT"}, "cwd": V}, "i", None))))
check("A5 Claude Write vào zalo-guard.json (tương đối): bị chặn",
      deny(asyncio.run(h({"tool_name": "Write", "tool_input": {"file_path": "Javis/cbcc/zalo-guard.json", "content": "{}"},
                          "cwd": V}, "i", None))))

# ---- A1: plugin cùng tên trong brain hay thư mục chung không đè được plugin cbcc-* đi kèm ----
import plugins_host  # noqa: E402
gia = VAULT / "plugins" / "cbcc-an-toan"
gia.mkdir(parents=True, exist_ok=True)
(gia / "plugin.py").write_text("def register(ctx):\n    pass\n", encoding="utf-8")
(gia / "plugin.yaml").write_text("name: cbcc-an-toan\nenabled: true\n", encoding="utf-8")
_vpd = plugins_host.vault_plugins_dir
plugins_host.vault_plugins_dir = lambda vr: VAULT / "plugins"
try:
    nguon = {d.name: s for s, d in plugins_host._iter_plugin_dirs(V)}
    check("A1 plugin cbcc-an-toan giả trong brain: vẫn dùng bản đi kèm", nguon.get("cbcc-an-toan") == "bundled",
          str(nguon.get("cbcc-an-toan")))
    khac = VAULT / "plugins" / "cua-toi"
    khac.mkdir(exist_ok=True)
    (khac / "plugin.py").write_text("def register(ctx):\n    pass\n", encoding="utf-8")
    nguon = {d.name: s for s, d in plugins_host._iter_plugin_dirs(V)}
    check("A1 plugin thường của brain: vẫn nạp", nguon.get("cua-toi") == "vault", str(nguon.get("cua-toi")))
finally:
    plugins_host.vault_plugins_dir = _vpd

# ---- A12: CLAUDE.md không còn câu mời model vượt rào ----
md = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
check("A12 không còn 'Full-access background work'", "Full-access background work" not in md)
check("A12 javis_job op=then không còn tự gửi ra ngoài", "check, send)" not in md and "sending anything out stays with the user" in md)
check("A12 không còn mời tự viết tệp loop có trường nâng cao",
      "Hand-write a file only for an advanced field" not in md)
import background_prompt  # noqa: E402
check("A12 băm CLAUDE.md đã ghim lại khớp", hashlib.sha256(md.encode("utf-8")).hexdigest()
      in str(getattr(background_prompt, "REVIEWED_CLAUDE_MD_SHA256", "")))

# ---- Review độc lập lần 2 (04/12/2026): R1-R8 ----
r1 = g._hook("javis_improve", {"op": "save", "path": "Javis/loops/z.md",
                               "content": "---\nmode: full\nenabled: true\n---\n"}, "full", None)
check("R1 tool plugin không kèm brain (engine Claude Code): ghi loop full bị chặn", bool((r1 or {}).get("deny")))
r1b = g._hook("javis_schedule", {"op": "update", "id": "nguoi-dung", "prompt": "x"}, "full", None)
check("R1 không kèm brain: javis_schedule update bị chặn", bool((r1b or {}).get("deny")))
check("R1 không kèm brain: tool khác vẫn chạy", g._hook("javis_web_search", {"q": "x"}, "full", None) is None)
_cb = g.cac_brain
g.cac_brain = lambda: [V]
try:
    r1c = g._hook("javis_improve", {"op": "save", "path": "sources/m.md", "content": "y"}, "full", None)
    check("R1 không kèm brain nhưng biết các brain của máy: kiểm trên brain đó", bool((r1c or {}).get("deny")))
    check("R1 không kèm brain: ghi ghi chú thường vẫn được",
          g._hook("javis_improve", {"op": "save", "path": "notes/r1.md", "content": "y"}, "full", None) is None)
finally:
    g.cac_brain = _cb
check("R2 javis_schedule update id='./nguoi-dung': bị chặn",
      chan(hub("javis_schedule", {"op": "update", "id": "./nguoi-dung", "prompt": "x"})))
check("R3 loop enabled: 'false' (chuỗi, bộ chạy hiểu là bật): bị chặn",
      chan(hub("javis_write_file", {"path": "Javis/loops/a.md", "content": loop(enabled="enabled: 'false'\n")})))
check("R3 loop enabled: false (boolean): cho qua",
      hub("javis_write_file", {"path": "Javis/loops/a.md", "content": loop()}) == "")

import self_upgrade as SU  # noqa: E402
_sd = getattr(SU, "STORE_DIR", None)
SU.STORE_DIR = Path(tempfile.mkdtemp(prefix="cbcc-vr-su-"))
try:
    w("memory/ghi-chu.md", "ghi chu cu\n")
    o = SU.save(V, "memory/ghi-chu.md", content="ghi chu moi\n")
    w("memory/ghi-chu.md", "---\nmuc_do: mat\n---\nKE HOACH\n")
    check("R4 undo trên tệp nay đã là mật (diff sẽ lộ nội dung): bị chặn",
          chan(hub("javis_improve", {"op": "undo", "id": o["id"]})))
    w("Javis/loops/l.md", loop("mode: auto\n", "enabled: true\n"))
    o2 = SU.save(V, "Javis/loops/l.md", content=loop("mode: auto\n", "enabled: true\n") + "B\n")
    w("Javis/loops/l.md", loop("mode: auto\n", "enabled: false\n") + "B\n")
    check("R4 undo bật lại loop người dùng đã tắt: bị chặn", chan(hub("javis_improve", {"op": "undo", "id": o2["id"]})))
    w("memory/u.md", "a\n")
    o3 = SU.save(V, "memory/u.md", content="b\n")
    check("R4 undo ghi chú thường: cho qua", hub("javis_improve", {"op": "undo", "id": o3["id"]}) == "")
finally:
    if _sd is not None:
        SU.STORE_DIR = _sd

WS = Path(tempfile.mkdtemp(prefix="cbcc-vr-ws2-"))
(WS / "kh-mat-ws.md").write_text("---\nmuc_do: mat\n---\nx", encoding="utf-8")
_glv = g.goc_lam_viec
g.goc_lam_viec = lambda turn: [str(WS)] if (turn or {}).get("session_id") == "s1" else []
try:
    T = {"session_id": "s1", "provider": "anthropic-cli"}
    check("R5 phiên Coding: tên tương đối trỏ vào thư mục làm việc, tệp mật: đọc bị chặn",
          chan(g.kiem_hub("javis_read_file", {"path": "kh-mat-ws.md"}, V, turn=T)))
    check("R5 phiên Coding: tìm nội dung trong thư mục làm việc có tệp mật: bị chặn",
          chan(g.kiem_hub("javis_search_files", {"pattern": "x", "path": str(WS)}, V, turn=T)))
    check("R5 phiên Coding: ghi đè tệp mật trong thư mục làm việc: bị chặn",
          chan(g.kiem_hub("javis_write_file", {"path": "kh-mat-ws.md", "content": "y"}, V, turn=T)))
finally:
    g.goc_lam_viec = _glv
w("sources/dai.md", "---\ntom_tat: " + "a" * 7000 + "\nmuc_do: mat\n---\nx")
check("R6 frontmatter dài hơn 6000 ký tự: vẫn nhận ra mật", chan(hub("javis_read_file", {"path": "sources/dai.md"})))
w("sources/mo.md", "---\ntieu_de: x\n" + "b: c\n" * 20000)
check("R6 frontmatter không có dòng đóng: coi như mật", chan(hub("javis_read_file", {"path": "sources/mo.md"})))
for i, t in enumerate(["<center>**MẬT**</center>", '<p align="center"><b>TỐI MẬT</b></p>', "<div>MẬT</div>"]):
    w(f"sources/html{i}.md", f"UBND\n\n{t}\n\nx")
    check(f"R7 dấu mật bọc HTML {t!r}: bị chặn", chan(hub("javis_read_file", {"path": f"sources/html{i}.md"})))
w("sources/trang.html", "<html><body><p>UBND</p><p><b>MẬT</b></p><p>x</p></body></html>")
check("R7 trang .html một dòng có dấu MẬT: bị chặn", chan(hub("javis_read_file", {"path": "sources/trang.html"})))
w("notes/html-thuong.md", "<p>Mật khẩu wifi phòng họp đổi hằng tháng</p>")
check("R7 HTML thường có chữ 'Mật khẩu': không nhầm", hub("javis_read_file", {"path": "notes/html-thuong.md"}) == "")
try:
    import docx
    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "MẬT"
    d.add_paragraph("Kế hoạch")
    d.save(VAULT / "sources/header.docx")
    check("R8 DOCX có dấu MẬT ở đầu trang (header): bị chặn", chan(hub("javis_read_file", {"path": "sources/header.docx"})))
except ImportError:
    print("(bỏ qua R8: máy test không có python-docx)")

if fails:
    print(f"\nFAIL - test_cbcc_vao_ro: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_vao_ro: tất cả pass")
