"""A personal bot is only a transport for its own member."""
from _paths import ROOT
import asyncio
import os
import tempfile
from unittest.mock import AsyncMock, patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
from fastapi.testclient import TestClient
import config
import accounts
import access
import main
import member_zalo as z

cfg = config.read_settings()
cfg["auth"] = {"username": "Admin", **dict(zip(("password_hash", "salt"), config.hash_password("admin-password")))}
config.write_settings(cfg)
url = "/me/channel-link"
headers = {"X-Civi-Bot": "1"}
token = "123456:sample_test_token"
payload = {"personal_zalo": "connect", "token": token, "user_id": "hoa"}
grant = {"brain": "shared", "role": "read"}
clients = {}
for uid in ("lan", "hoa"):
    accounts.create_civi(uid, uid, "test-password-123", grant)
    client = clients[uid] = TestClient(main.app, base_url="https://testserver")
    client.cookies.set("javis_session", config.new_session(user=uid))
lan, hoa = clients.values()
assert lan.post(url, json=payload).status_code == 403
assert lan.post("/zalo-bot/restart").status_code == 403
assert lan.get("/settings").status_code == 403
assert not access.channel_allowed("lan", "zalo")
with patch.object(z.PrivateBot, "_hoi_danh_tinh", AsyncMock(return_value=True)), patch.object(z.PrivateBot, "start"):
    login = lan.post(url, headers=headers, json=payload)
    assert login.status_code == 200, login.text
    assert token not in login.text and token not in accounts.path().read_text()
    assert hoa.post(url, headers=headers, json=payload).status_code == 400
    assert not hoa.get("/me/channel-links").json()["personal_zalo"]["configured"]
    assert not accounts.member_bot("hoa")
    bot = z._live["lan"]
    code = login.json()["code"]
    assert code and code not in lan.get("/me/channel-links").text
    bot._send = AsyncMock()
    bot.answer = AsyncMock(return_value="OK")

    async def messages():
        private = {"chat_type": "private"}
        await bot._dispatch(None, "1", code, {"chat_type": "group"})
        await bot._dispatch(None, "2", "wrong", private)
        assert not bot._send.called and not bot.answer.called
        await bot._dispatch(None, "1", code, private)
        assert not bot.code and accounts.member_bot("lan")["chat"] == "1"
        await bot._dispatch(None, "2", code, private)
        assert not bot.answer.called
        await bot._dispatch(None, "1", "hello", private)
        bot.answer.assert_awaited_once_with("lan", "zalo", "1", "hello", private_bot=bot)
    assert bot._build_meta({"chat":{"id":"one","type":"GROUP"}})["chat_type"] == "group"
    asyncio.run(messages())
    bot.expire()
    assert bot.current()
    accounts.forget()
    z.refresh("lan", bot.answer)
    assert z.status("lan")["paired"]
    assert lan.post(url, headers=headers, json={"personal_zalo": "remove"}).status_code == 200
    assert not accounts.member_bot("lan") and "lan" not in z._live
    assert lan.post(url, headers=headers, json=payload).status_code == 200
    z._live["lan"].expire()
    assert "lan" not in z._live
    assert lan.post(url, headers=headers, json={"personal_zalo": "retry"}).status_code == 200
    accounts.set_status("lan", accounts.LOCKED)
    assert not z._live["lan"].current()
    accounts.set_civi_grant("hoa", dict(grant, bots=False, shared_channels=True))
    assert access.channel_allowed("hoa", "zalo") and access.channel_allowed("hoa", "telegram")
    assert not z.enabled("hoa")
    assert not access.brain_writable("hoa", "shared")
