"""CBCC OS - Rào Zalo công vụ: hook `pre_tool_call` đặt luật công vụ lên mọi tool `zalo_*`.

Vì sao có plugin này
--------------------
Trợ lý Zalo của CBCC OS chạy trên tài khoản Zalo PHỤ, đọc nhóm công việc để tóm tắt chỉ đạo và
trích nhiệm vụ. Mức quyền của MCP Hub (Chỉ đọc / Ghi nháp / Toàn quyền) đã là chốt chặn chính, và
CBCC OS đặt Zalo mặc định ở Chỉ đọc. Plugin này là lớp thứ hai, cho trường hợp người dùng đã nâng
kết nối lên Toàn quyền, và để giới hạn VIỆC ĐỌC vào đúng các nhóm công việc:

1. Hành động (gửi tin, gửi tệp, tag, nhắc hẹn, bình chọn, duyệt người vào nhóm...) bị CHẶN, trừ khi:
   - tệp cấu hình của brain bật `cho_phep_gui: true` (chỉ người dùng sửa tay, tool của plugin
     KHÔNG đổi được trường này, nên model không tự mở khoá cho mình được);
   - đang trong lượt chat trực tiếp của chủ máy (`turn.la_chu`). Việc nền, bot khách: chặn;
   - cuộc chat đích nằm trong danh sách nhóm được phép;
   - chưa vượt số tin tối đa mỗi giờ.
2. Đọc theo một cuộc chat cụ thể (có `threadId`) chỉ được với nhóm trong danh sách, khi danh sách
   không rỗng. Đọc bộ đệm chung (không có `threadId`) vẫn cho phép: đó là lý do dùng tài khoản phụ
   chỉ tham gia nhóm công việc.
3. Hỏng thì ĐÓNG với hành động (lỗi bất kỳ -> chặn), MỞ với việc đọc (lỗi -> cho đọc), để một tệp
   cấu hình hỏng không làm mất việc tóm tắt chỉ đạo nhưng cũng không bao giờ mở đường gửi tin.

Cấu hình: `<brain>/Javis/cbcc/zalo-guard.json`
    {"cho_phep_gui": false, "gui_toi_da_moi_gio": 10,
     "nhom_duoc_phep": [{"id": "1234567890", "ten": "Nhóm điều hành UBND"}]}
Nhật ký hành động được phép: `<brain>/Javis/cbcc/zalo-guard-log.jsonl`.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

CAU_HINH = ("Javis", "cbcc", "zalo-guard.json")
NHAT_KY = ("Javis", "cbcc", "zalo-guard-log.jsonl")
MAC_DINH = {"cho_phep_gui": False, "gui_toi_da_moi_gio": 10, "nhom_duoc_phep": []}

# Tool chỉ đọc (hoặc đánh dấu đã đọc). Mọi tool zalo_* KHÁC đều coi là hành động: thêm tool mới vào
# javis-zalo thì mặc định bị chặn cho tới khi được xếp vào đây, đúng chiều an toàn.
DOC = {
    "zalo_get_messages", "zalo_get_history", "zalo_search_history", "zalo_get_group_joins",
    "zalo_list_join_requests", "zalo_list_threads", "zalo_search_threads", "zalo_get_labels",
    "zalo_view_media", "zalo_read_images", "zalo_mark_read",
}
KHOA_THREAD = ("threadId", "thread_id", "threadID", "groupId", "group_id")


def _ten_goc(tool_name) -> str:
    return str(tool_name or "").split("__")[-1].strip().lower()


def _thread(args) -> str:
    a = args if isinstance(args, dict) else {}
    for k in KHOA_THREAD:
        v = a.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _duong(vault_root, phan) -> Path | None:
    if not vault_root:
        return None
    return Path(str(vault_root)).joinpath(*phan)


def doc_cau_hinh(vault_root) -> dict:
    """Cấu hình đã trộn mặc định. Tệp hỏng -> ném lỗi (người gọi quyết định đóng hay mở)."""
    p = _duong(vault_root, CAU_HINH)
    cfg = dict(MAC_DINH)
    if p is not None and p.is_file():
        d = json.loads(p.read_text(encoding="utf-8") or "{}")
        if not isinstance(d, dict):
            raise ValueError("zalo-guard.json phải là một object")
        cfg.update(d)
    cfg["cho_phep_gui"] = cfg.get("cho_phep_gui") is True
    try:
        cfg["gui_toi_da_moi_gio"] = max(0, int(cfg.get("gui_toi_da_moi_gio")))
    except (TypeError, ValueError):
        cfg["gui_toi_da_moi_gio"] = MAC_DINH["gui_toi_da_moi_gio"]
    nhom = cfg.get("nhom_duoc_phep")
    cfg["nhom_duoc_phep"] = [n for n in (nhom if isinstance(nhom, list) else [])
                             if isinstance(n, dict) and str(n.get("id") or "").strip()]
    return cfg


def _ghi_cau_hinh(vault_root, cfg: dict) -> None:
    p = _duong(vault_root, CAU_HINH)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def _id_duoc_phep(cfg) -> set:
    return {str(n["id"]).strip() for n in cfg["nhom_duoc_phep"]}


def _so_lan_gui_gio_qua(vault_root, bay_gio: float) -> int:
    p = _duong(vault_root, NHAT_KY)
    if p is None or not p.is_file():
        return 0
    dem = 0
    for dong in p.read_text(encoding="utf-8").splitlines()[-500:]:
        try:
            if bay_gio - float(json.loads(dong).get("t", 0)) < 3600:
                dem += 1
        except (ValueError, TypeError, AttributeError):
            continue
    return dem


def _ghi_nhat_ky(vault_root, tool: str, thread: str, bay_gio: float) -> None:
    p = _duong(vault_root, NHAT_KY)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": bay_gio, "tool": tool, "thread": thread}, ensure_ascii=False) + "\n")


def kiem(tool_name, args, vault_root, turn, bay_gio: float | None = None):
    """Quyết định cho một lời gọi tool. Trả None (cho chạy) hoặc {"deny": lý do}."""
    ten = _ten_goc(tool_name)
    if not ten.startswith("zalo_"):
        return None
    la_doc = ten in DOC
    thread = _thread(args)
    bay_gio = time.time() if bay_gio is None else bay_gio
    try:
        cfg = doc_cau_hinh(vault_root)
    except Exception as e:  # noqa: BLE001
        if la_doc:
            return None
        return {"deny": f"CBCC OS: tệp cấu hình Rào Zalo bị lỗi ({type(e).__name__}), nên mọi lệnh gửi đều bị "
                        "chặn. Báo người dùng sửa Javis/cbcc/zalo-guard.json; trong lúc chờ, đưa nội dung nháp để "
                        "người dùng tự gửi."}
    duoc = _id_duoc_phep(cfg)

    if la_doc:
        if thread and duoc and thread not in duoc:
            return {"deny": f"CBCC OS: cuộc chat {thread} không nằm trong danh sách nhóm công việc được phép đọc. "
                            "Chỉ đọc các nhóm đã chọn; nếu người dùng muốn thêm nhóm này, gọi cbcc_zalo_guard "
                            "op=them_nhom sau khi họ đồng ý."}
        return None

    if not cfg["cho_phep_gui"]:
        return {"deny": "CBCC OS: đơn vị chưa cho phép trợ lý tự gửi tin Zalo (cho_phep_gui đang tắt). Hãy trình "
                        "bày nội dung nháp trong chat để người dùng tự gửi bằng tài khoản của mình."}
    if not (isinstance(turn, dict) and turn.get("la_chu") is True):
        return {"deny": "CBCC OS: chỉ gửi tin Zalo trong lượt chat trực tiếp của chủ máy. Việc nền, lịch nhắc và "
                        "bot không được gửi; hãy để lại bản nháp cho người dùng."}
    if not thread:
        return {"deny": "CBCC OS: lệnh gửi phải nêu rõ threadId của nhóm đích để đối chiếu danh sách được phép."}
    if thread not in duoc:
        return {"deny": f"CBCC OS: nhóm {thread} không nằm trong danh sách nhóm được phép. Không gửi; hỏi người "
                        "dùng có muốn thêm nhóm này vào danh sách không."}
    tran = cfg["gui_toi_da_moi_gio"]
    if _so_lan_gui_gio_qua(vault_root, bay_gio) >= tran:
        return {"deny": f"CBCC OS: đã đạt giới hạn {tran} lệnh gửi Zalo trong 1 giờ. Dừng gửi, báo người dùng."}
    try:
        _ghi_nhat_ky(vault_root, ten, thread, bay_gio)
    except Exception as e:  # noqa: BLE001
        return {"deny": f"CBCC OS: không ghi được nhật ký gửi ({type(e).__name__}), nên không gửi."}
    return None


def _hook(tool_name=None, args=None, mode=None, vault_root=None, turn=None, **_kw):
    try:
        return kiem(tool_name, args, vault_root, turn)
    except Exception as e:  # noqa: BLE001  - hỏng thì đóng với hành động
        if _ten_goc(tool_name).startswith("zalo_") and _ten_goc(tool_name) not in DOC:
            return {"deny": f"CBCC OS: Rào Zalo gặp lỗi ({type(e).__name__}), chặn lệnh gửi cho an toàn."}
        return None


def _tool(args, ctx) -> str:
    root = str(getattr(ctx, "vault_root", "") or "")
    if not root:
        return "ERROR: lượt này không gắn với brain nào."
    a = args or {}
    op = str(a.get("op") or "").strip().lower()
    try:
        cfg = doc_cau_hinh(root)
    except Exception as e:  # noqa: BLE001
        return f"ERROR: tệp Javis/cbcc/zalo-guard.json bị lỗi ({type(e).__name__}: {e}). Người dùng cần sửa tay."
    if op == "xem":
        ds = "; ".join(f"{n.get('ten') or '(chưa đặt tên)'} [{n['id']}]" for n in cfg["nhom_duoc_phep"]) or "chưa có"
        return (f"Nhóm được phép: {ds}. Cho phép gửi: {'có' if cfg['cho_phep_gui'] else 'không'} "
                f"(chỉ người dùng sửa tay trong Javis/cbcc/zalo-guard.json). "
                f"Tối đa {cfg['gui_toi_da_moi_gio']} lệnh gửi mỗi giờ.")
    if op in ("them_nhom", "bo_nhom"):
        tid = str(a.get("id") or "").strip()
        if not tid:
            return "ERROR: cần id (threadId) của nhóm."
        cu = next((n for n in cfg["nhom_duoc_phep"] if str(n["id"]).strip() == tid), {})
        ds = [n for n in cfg["nhom_duoc_phep"] if str(n["id"]).strip() != tid]
        if op == "them_nhom":
            ds.append({"id": tid, "ten": (str(a.get("ten") or "").strip() or str(cu.get("ten") or ""))[:120]})
        cfg["nhom_duoc_phep"] = ds
        _ghi_cau_hinh(root, cfg)
        return ("Đã thêm" if op == "them_nhom" else "Đã bỏ") + f" nhóm {tid}. Hiện có {len(ds)} nhóm được phép."
    return "ERROR: op phải là xem, them_nhom hoặc bo_nhom."


def register(ctx):
    ctx.register_hook("pre_tool_call", _hook)
    ctx.register_tool(
        "cbcc_zalo_guard",
        "Rào Zalo công vụ của CBCC OS. op=xem: danh sách nhóm công việc được phép đọc/gửi và trạng thái cho phép gửi. "
        "op=them_nhom id=<threadId> ten=<tên nhóm> / op=bo_nhom id=<threadId>: sửa danh sách, CHỈ khi người dùng "
        "đã đồng ý rõ ràng trong chat. Không có op nào bật quyền gửi: việc đó người dùng tự sửa trong tệp cấu hình.",
        _tool,
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["xem", "them_nhom", "bo_nhom"]},
                "id": {"type": "string", "description": "threadId của nhóm Zalo"},
                "ten": {"type": "string", "description": "Tên nhóm để dễ nhận (op=them_nhom)"},
            },
            "required": ["op"],
        },
        min_mode="safe",
        emoji="🛡️",
    )


def reserve_result(ticket, meta, cfg):
    """Internal channel reply only. No MCP tool or background turn accepts this ticket."""
    import zalo_result
    if (not isinstance(ticket, zalo_result.Result) or ticket.identity != zalo_result.scope(meta)
            or not zalo_result.allowed(cfg, meta)):
        return "Không xác thực được người yêu cầu."
    root = ticket.root
    policy = doc_cau_hinh(root)
    thread = ticket.identity[2]
    if not policy["cho_phep_gui"]:
        return "Đơn vị chưa bật quyền gửi tệp."
    if ticket.identity[1] == "group" and thread not in _id_duoc_phep(policy):
        return "Nhóm chưa được phép nhận tệp."
    now = time.time()
    if _so_lan_gui_gio_qua(root, now) >= policy["gui_toi_da_moi_gio"]:
        return "Đã hết lượt gửi trong giờ này."
    _ghi_nhat_ky(root, "zalo_result", thread, now)
    return None
