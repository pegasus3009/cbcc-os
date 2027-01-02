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
    for invalid in (0, 3, True, "2"):
        assert lan.post(url, headers=headers, json=dict(payload, slot=invalid)).status_code == 400
    assert lan.post(url, headers=headers, json=dict(payload, slot=2)).status_code == 400
    second = lan.post(url, headers=headers, json=dict(payload, slot=2, token="654321:second_test_token"))
    assert second.status_code == 200 and second.json()["code"] != code
    other = z._live[("lan", 2)]
    other._send = AsyncMock()
    asyncio.run(other._dispatch(None, "22", second.json()["code"], {"chat_type": "private"}))
    accounts.forget()
    assert accounts.member_bot("lan", 2)["chat"] == "22"
    assert z._live["lan"] is bot and bot.code == code
    assert not hoa.get("/me/channel-links").json()["personal_zalo2"]["configured"]
    assert lan.post(url, headers=headers, json={"personal_zalo":"remove", "slot":2}).status_code == 200
    assert not accounts.member_bot("lan", 2) and bot.current()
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

# Simulate the login CLI in separate home directories. No network or real Zalo session.
import sys
import time
from pathlib import Path
import zalo_login as qr

accounts.set_status("lan", accounts.ACTIVE)
accounts.set_civi_grant("hoa", grant)
for client, uid in ((lan, "lan"), (hoa, "hoa")):
    client.cookies.clear()
    client.cookies.set("javis_session", config.new_session(user=uid))
fake = """import os,time,json,base64
from pathlib import Path
home = Path(os.environ['HOME'])
print(json.dumps(dict(event='qr', image='data:image/png;base64,'+base64.b64encode(home.name.encode()).decode())), flush=True)
while not (home/'scan').exists(): time.sleep(.02)
own = (home/'scan').read_text()
base = home/'.zalo-agent-cli'
base.mkdir()
(base/'accounts.json').write_text(json.dumps([dict(ownId=own,name=own)]))
print(json.dumps(dict(event='success',ownId=own,name=own)),flush=True)
"""


def call(client, action, slot):
    return client.post(url, headers=headers, json={"member_qr": action, "slot": slot, "uid": "lan"}).json()


def wait(slot, state):
    for _ in range(80):
        status = call(lan, "status", slot)
        if status.get("state") == state:
            return status
        time.sleep(.05)
    raise AssertionError(status)


with patch.object(qr, "_npx_argv", return_value=[sys.executable, "-c", fake]):
    assert not call(lan, "start", 3)["ok"]
    for n in (1, 2):
        assert call(lan, "start", n)["ok"]
    assert wait(1, "qr")["qr"] != wait(2, "qr")["qr"]
    assert call(hoa, "status", 2)["state"] == "empty"
    call(hoa, "cancel", 2)
    homes = {}
    for sid, sess in list(qr._sessions.items()):
        assert "qr" not in qr.status(sid)
        homes[sess["member"][1]] = Path(sess["home"])
    for n in (1, 2):
        (homes[n]/"scan").write_text(str(n))
        assert wait(n, "done")["name"] == str(n)
    accounts.forget()
    assert call(lan, "remove", 2)["ok"] and not homes[2].exists()
    assert homes[1].exists() and wait(1, "done")["name"] == "1"
    assert call(lan, "start", 2)["ok"]
    wait(2, "qr")
    (Path(list(qr._sessions.values())[-1]["home"])/"scan").write_text("1")
    wait(2, "error")
    assert wait(1, "done")["name"] == "1"
    assert accounts.remove("lan") and not homes[1].exists()
