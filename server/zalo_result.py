"""A requested reply attachment is scoped to one authenticated inbound event.
Never accept a destination, file path or delivery status from the model.
"""
import hashlib
import importlib.util
import json
import os
import re
import stat
import tempfile
import time
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

import bot_owner_identity
import doc_text

LIMIT = 10 * 1024 * 1024
REQUEST = re.compile(
    r"^(?:@[\w.-]+[ ,]+)?(?:fine[ ,]+)?(?:em\s+)?(?:hãy\s+)?"
    r"(?:export|edit and send|xuất|trả|gửi|tạo và gửi|sửa và gửi|sửa và xuất)\s+(?:lại\s+)?"
    r"(?:cho anh\s+)?(?:file|tệp|word|pdf|excel|docx|xlsx|zip)\b", re.I)
UNSAFE = re.compile(
    r"\b(?:tối mật|tuyệt mật|nội bộ|cccd|căn cước|hồ sơ bệnh án|số định danh|mật khẩu|private key|"
    r"create_product|dạ anh|em sẽ soạn|anh xác nhận|system prompt)\b|\b\d{12}\b|"
    r"(?:^|\n)\s*(?:mật|mat)\s*$|muc_do\s*:\s*(?:mat|noi-bo)", re.I | re.M)


@lru_cache(maxsize=2)
def _system(slug):
    path = Path(__file__).resolve().parents[1] / "system" / "plugins" / slug / "plugin.py"
    spec = importlib.util.spec_from_file_location(slug.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scope(meta):
    return tuple(str(meta.get(k) or "") for k in
                 ("account_id", "chat_type", "chat_id", "user_id", "message_id"))


def allowed(cfg, meta):
    account, kind, thread, sender, event = scope(meta)
    if kind == "group":
        from chatbot_runtime import _nhom_duoc_phep
        if not _nhom_duoc_phep(cfg, thread, meta):
            return False
    return (all((account, thread, sender, event)) and kind in ("private", "group")
            and cfg.get("zalo_result_" + kind) is True and cfg.get("muc_quyen") == "full"
            and not any(meta.get(k) for k in ("reaction", "member_join", "trial"))
            and bot_owner_identity.sender_is_owner(cfg, meta)
            and (thread == sender if kind == "private" else
                 bool(meta.get("mentioned") or meta.get("reply_to_bot"))))


@dataclass(frozen=True)
class Result:
    root: Path
    folder: Path
    identity: tuple
    started: int
    bundle: bool
    revision: bool

    def previous(self):
        key = hashlib.sha256(json.dumps(self.identity[:-1]).encode()).hexdigest()
        return self.claim().parent / ("last-" + key + ".json")

    def revision_hint(self):
        if not self.revision:
            return ""
        try:
            index = self.previous()
            if index.resolve() != index or index.stat().st_size > 4096:
                return ""
            record = json.loads(index.read_text())
            path = self.folder.parent / record["folder"] / record["name"]
            if (path.resolve() != path or path.parent.parent != self.folder.parent
                    or path.stat().st_nlink != 1 or not 0 < path.stat().st_size <= LIMIT
                    or hashlib.sha256(path.read_bytes()).hexdigest() != record["digest"]):
                return ""
            return (" If the request refers to the last successful single file, use only this verified "
                    "earlier output in this same conversation as revision input: " + json.dumps(str(path)) + ".")
        except (OSError, ValueError, KeyError, TypeError):
            return ""

    def instruction(self):
        return ("\n[The authenticated owner explicitly requested a new attachment here. "
                "Write only the finished, newly generated files for this request to the empty directory "
                + str(self.folder) + ". Allowed: docx, xlsx, pdf, txt, md. Up to ten. The server bundles them. "
                "Never copy existing files, include source files, private records or classified content. "
                "For revisions regenerate from the authorized context. No tools to send. "
                + self.revision_hint() +
                " If the revision target is ambiguous, ask the owner to quote the source instead. "
                "Return only RESULT_READY on success. Otherwise leave the folder empty and explain.]")

    def claim(self):
        key = hashlib.sha256(json.dumps(self.identity).encode()).hexdigest()
        return self.root / "Javis" / "cbcc" / "result-receipts" / (key + ".json")


def begin(cfg, meta, root):
    text = meta.get("_result_command", "")
    if (not allowed(cfg, meta) or not REQUEST.match(text) or UNSAFE.search(text)
            or re.search(r"\b(?:không gửi|đừng gửi|chưa gửi|gửi riêng|sang nhóm|chuyển cho|do not send)\b", text, re.I)):
        return None
    root = Path(root).resolve()
    parent = root / "exports" / "zalo-results"
    if parent.resolve() != parent:
        return None
    parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=parent))
    return Result(root, folder, scope(meta), folder.stat().st_mtime_ns,
                  bool(re.search(r"\bzip\b", text, re.I)), bool(re.search(r"\b(sửa|edit)\b", text, re.I)))


def verify(path):
    ext = path.suffix.lower()
    if ext in (".docx", ".xlsx"):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            main = "word/document.xml" if ext == ".docx" else "xl/workbook.xml"
            if (main not in names or "[Content_Types].xml" not in names or len(names) > 1500
                    or len(set(names)) != len(names)
                    or sum(i.file_size for i in archive.infolist()) > 32 * 1024 * 1024
                    or any(n.startswith("/") or ".." in n.split("/") for n in names)
                    or any(n.lower().endswith((".bin", ".exe")) or "/embeddings/" in n for n in names)):
                raise ValueError
            for name in names:
                if name.endswith((".xml", ".rels")):
                    raw = archive.read(name).decode("utf-8")
                    if "<!DOCTYPE" in raw or "<!ENTITY" in raw:
                        raise ValueError
                    tree = ElementTree.fromstring(raw)
                    if (any(node.get("TargetMode") == "External" for node in tree.iter())
                            or UNSAFE.search("".join(tree.itertext()))):
                        raise ValueError
    if ext == ".pdf":
        import pypdf
        reader = pypdf.PdfReader(str(path), strict=True)
        if (not 0 < len(reader.pages) <= doc_text.MAX_PDF_PAGES or reader.is_encrypted
                or reader.attachments or "/OpenAction" in reader.root_object
                or any(not (page.extract_text() or "").strip() for page in reader.pages)):
            raise ValueError
    if ext in (".docx", ".xlsx", ".pdf"):
        text = doc_text.extract(path)
    elif ext in (".txt", ".md"):
        text = path.read_text(encoding="utf-8")
    else:
        raise ValueError
    if (not text.strip() or "gần như không có chữ" in text or "trang không có lớp chữ" in text
            or "đã cắt ở" in text or "chỉ đọc " in text and "hàng đầu" in text
            or "\x00" in text or text.startswith("ERROR:") or UNSAFE.search(text)
            or _system("cbcc-an-toan").phan_loai_noi_dung(text) in ("mat", "noi-bo")):
        raise ValueError


def snapshot(ticket, dest):
    folder = ticket.folder
    if folder.resolve() != folder or folder.parent != ticket.root / "exports" / "zalo-results":
        raise ValueError
    files = list(folder.iterdir())
    if not 1 <= len(files) <= 10:
        raise ValueError
    total = 0
    for source in files:
        info = source.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mtime_ns < ticket.started
                or not re.fullmatch(r"[\w][\w .()-]{0,115}", source.name) or UNSAFE.search(source.name)):
            raise ValueError
        with source.open("rb") as stream:
            if not os.path.samestat(os.fstat(stream.fileno()), info):
                raise ValueError
            data = stream.read(LIMIT - total + 1)
        total += len(data)
        if not data or total > LIMIT:
            raise ValueError
        target = dest / source.name
        target.write_bytes(data)
        verify(target)
    if len(files) == 1 and not ticket.bundle:
        return target
    bundle = dest / "Ket-qua.zip"
    with zipfile.ZipFile(bundle, "x", zipfile.ZIP_DEFLATED) as archive:
        for source in files:
            archive.write(dest / source.name, source.name)
    if bundle.stat().st_size > LIMIT:
        raise ValueError
    return bundle


def _claim_delivery(receipt):
    if receipt.resolve() != receipt:
        raise ValueError
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open("x") as log:
        log.write(json.dumps({"time": time.time(), "status": "pending"}))


def _record_delivery(ticket, receipt, path, ok):
    receipt.write_text(json.dumps({"time": time.time(), "status": "accepted" if ok else "unconfirmed"}))
    if ok:
        try:
            index = ticket.previous()
            if path.suffix == ".zip":
                index.unlink(missing_ok=True)
            else:
                record = {"folder": ticket.folder.name, "name": path.name,
                          "digest": hashlib.sha256(path.read_bytes()).hexdigest()}
                pending = receipt.with_suffix(".tmp")
                with pending.open("x") as stream:
                    json.dump(record, stream)
                pending.replace(index)
        except OSError:
            return "Zalo đã nhận tệp nhưng chưa lưu được thông tin để sửa tiếp."
        return "Zalo đã nhận tệp kết quả."
    return "Zalo chưa xác nhận tệp. Hãy kiểm tra cuộc trò chuyện trước khi yêu cầu lại."


async def deliver(ticket, meta, account, kind, thread, current, connection, send):
    import asyncio
    if (not isinstance(ticket, Result) or scope(meta) != ticket.identity
            or ticket.identity[:3] != (account, kind, thread)):
        return "Đã chặn tệp vì cuộc trò chuyện không khớp."
    receipt = ticket.claim()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = await asyncio.to_thread(snapshot, ticket, Path(tmp))
            if not allowed(current() or {}, meta):
                return "Quyền trả tệp đã thay đổi."
            conn = connection(account) or {}
            if conn.get("perm") != "full" or "zalo_send_file" in (conn.get("deny_tools") or []):
                return "Kết nối Zalo chưa cho phép gửi tệp."
            guard = _system("cbcc-zalo-guard")
            await asyncio.to_thread(_claim_delivery, receipt)
            reason = guard.reserve_result(ticket, meta, current() or {})
            if reason:
                await asyncio.to_thread(receipt.write_text, '{"status":"blocked"}')
                return reason
            ok, _ = await send({"id": account}, thread, str(path), chat_type=kind)
            return await asyncio.to_thread(_record_delivery, ticket, receipt, path, ok)
    except FileExistsError:
        return "Yêu cầu này đã được xử lý, không gửi lặp."
    except Exception:
        return ("Chưa xác nhận được việc gửi tệp." if await asyncio.to_thread(receipt.exists) else
                "Không gửi được tệp. Kiểm tra nội dung, định dạng và giới hạn 10 MB.")
