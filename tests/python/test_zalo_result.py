"""Explicit, scoped Zalo result attachments. No live account or network."""
from _paths import SERVER  # noqa: F401
import asyncio
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
import chatbot_runtime as runtime
import chatbot_store
import zalo_result as result

root = Path(tempfile.mkdtemp()).resolve()
guard = root / "Javis/cbcc/zalo-guard.json"
guard.parent.mkdir(parents=True)
policy = {"cho_phep_gui": True, "nhom_duoc_phep": [{"id": "123"}]}
guard.write_text(json.dumps(policy))
cfg = dict(groups=["123"], zalo_result_group=True, zalo_result_private=True, muc_quyen="full",
           reply_policy={"trainer_ids": ["789"]}, brain="b")
meta = dict(chat_id="123", chat_type="group", account_id="a", user_id="789",
            message_id="001", mentioned=True, _result_command="@Fine Xuất file Word")
for changes in [dict(user_id="111"), dict(member_join=True), dict(mentioned=False),
                dict(reaction=True), dict(message_id=""), dict(_result_command="không gửi file"),
                dict(_result_command="xem thử"), dict(_result_command="Xuất file nội bộ")]:
    assert result.begin(cfg, dict(meta, **changes), root) is None, changes
for changes in [dict(zalo_result_group=False), dict(muc_quyen="suggest"), dict(reply_policy={})]:
    assert result.begin(dict(cfg, **changes), meta, root) is None

sent = []


async def fake(account, thread, path, chat_type):
    item = Path(path)
    if item.suffix == ".zip":
        with zipfile.ZipFile(item) as archive:
            assert sorted(archive.namelist()) == ["a.txt", "b.md"]
    sent.append((account["id"], thread, chat_type, item.name))
    return True, ""


def attempt(ticket, event=meta, perm="full", send=fake):
    return asyncio.run(result.deliver(ticket, event, "a", event["chat_type"], event["chat_id"],
                                      lambda: cfg, lambda _: {"perm": perm}, send))


old = root / "existing.txt"
old.write_text("Old document")
for name, data in [("bad.exe", b"x"), ("old.zip", b"invalid"), ("bad.docx", b"x"),
                   ("note.md", "MẬT\n".encode()), ("note.md", b"create_product"),
                   ("note.md", b"123456789012"), ("empty.md", b""), ("huge.txt", b"x" * (result.LIMIT + 1))]:
    ticket = result.begin(cfg, meta, root)
    (ticket.folder / name).write_bytes(data)
    attempt(ticket)
    assert not sent, name
if os.name != "nt":
    for link in (os.link, os.symlink):
        ticket = result.begin(cfg, meta, root)
        link(old, ticket.folder / "file.txt")
        attempt(ticket)
        assert not sent
ticket = result.begin(cfg, meta, root)
(ticket.folder / "a.txt").write_text("Test")
(ticket.folder / "b.md").write_text("Test")
attempt(ticket, dict(meta, chat_id="555"))
attempt(ticket, perm="readonly")
assert not sent
print(attempt(ticket))
attempt(ticket)
assert sent == [("a", "123", "group", "Ket-qua.zip")], sent
for change in [dict(cho_phep_gui=False), dict(nhom_duoc_phep=[]), dict(gui_toi_da_moi_gio=1)]:
    event = dict(meta, message_id=next(iter(change)))
    guard.write_text(json.dumps(dict(policy, **change)))
    ticket = result.begin(cfg, event, root)
    (ticket.folder / "new.txt").write_text("Test")
    attempt(ticket, event)
    assert len(sent) == 1
guard.write_text(json.dumps(policy))
private = dict(meta, chat_id="789", chat_type="private", message_id="004", _kenh="zalo_personal",
               _result_command="Sửa và gửi file Word")
bid, error = chatbot_store.create_bot(dict(cfg, name="Test", agent_slug="test", xac_nhan_rui_ro=True))
assert bid, error
assert chatbot_store.get_bot(bid)["zalo_result_private"]


async def answer(text, *args, **kwargs):
    folder = Path(re.search(r"empty directory (.+?)\. Allowed:", text)[1])
    with zipfile.ZipFile(folder / "new.docx", "w") as archive:
        archive.writestr("[Content_Types].xml", '<Types/>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Demo</w:t></w:r></w:p></w:body></w:document>')
    return {"text": "RESULT_READY", "files": [str(old)]}


runtime.wire(answer=answer, brain_root=lambda _: str(root),
             read_agent=lambda *args: ({"name": "Test", "role": "Test"}, "Test"),
             session_probe=lambda key: ("sid", 0), session_undo=lambda key, keep: None)
out = asyncio.run(runtime._make_answer_fn(bid)(private["_result_command"], private))
assert not out.get("files") and "_result_ticket" in out, out
print(attempt(out["_result_ticket"], private))
assert sent[-1] == ("a", "789", "private", "new.docx"), sent
next_edit = result.begin(cfg, dict(private, message_id="005"), root)
assert "new.docx" in next_edit.revision_hint()
assert not result.begin(cfg, dict(meta, _result_command="@Fine Sửa và gửi file"), root).revision_hint()
(out["_result_ticket"].folder / "new.docx").write_bytes(b"changed")
assert not next_edit.revision_hint()
calls = []


async def uncertain(*args, **kwargs):
    calls.append(1)
    return False, "timeout"


retry = dict(private, message_id="006")
item = result.begin(cfg, retry, root)
(item.folder / "note.txt").write_text("Test")
assert "chưa xác nhận" in attempt(item, retry, send=uncertain)
assert "không gửi lặp" in attempt(item, retry, send=uncertain)
assert calls == [1]
chatbot_store.update_bot(bid, {"zalo_result_private": "0"})
assert chatbot_store.get_bot(bid)["zalo_result_private"] is False
print("OK")

# Run a complete group turn through the actual transport. Only network I/O is replaced.
import time
import zalo_personal_channel as channel
import zalo_cli

account = {"id": "zalo-1", "label": "Fine", "connector_id": "zalo", "perm": "full"}
channel._ket_noi = lambda: [dict(account)]
channel.NHUONG_GIAY = 0.01
channel.THU_LAI_TEN_GIAY = 0
replies = []
feed = [{"id": "m223", "threadId": "123", "threadType": "group", "senderId": "789",
         "senderName": "Example", "text": "@Fine Xuất file Word", "type": "text",
         "timestamp": int(time.time() * 1000) - 1000, "isSelf": False}]


async def mock_call(conn, tool, args):
    if tool == "zalo_get_labels":
        return {"labels": []}
    if tool == "zalo_list_threads":
        return {"threads": [{"threadId": "123", "name": "Test", "type": "group"}]}
    if tool == "zalo_get_messages":
        return {"messages": list(feed), "nextCursor": "c1"}
    if tool == "zalo_send_message":
        replies.append(args)
        return {"success": True, "messageId": "s1"}
    return {}


async def mock_send(cid, home, thread, files, thread_type=0, caption=""):
    sent.append((cid, thread, thread_type, files[0].name))
    return True, {"success": True}, ""


async def mock_cli(*args, **kwargs):
    replies.append(args)
    return True, {}, ""


zalo_cli.run_cli = mock_cli
zalo_cli.start_install = lambda: None
channel._goi = mock_call
zalo_cli.send_files = mock_send
zalo_cli.home_of = lambda _: str(root)
group_bot, error = chatbot_store.create_bot(dict(cfg, name="Fine", agent_slug="fine", account_ids=["zalo-1"],
                                                 reply_when="mention", groups=["123"], xac_nhan_rui_ro=True))
assert group_bot, error


async def run():
    ok, error = runtime.start_bot(group_bot)
    assert ok, error
    await channel.doc_mot_lan(dict(account))
    for _ in range(150):
        await asyncio.sleep(.02)
        if not channel._VIEC:
            break
    assert sent[-1] == ("zalo-1", "123", 1, "new.docx"), (sent, replies)
    assert "Zalo đã nhận" in str(replies), replies


asyncio.run(run())
