"""One private, paired Zalo Bot API transport per Civi member."""
import asyncio
import re
import secrets
import time

import accounts
import channel_accounts
import config
import httpx
import secrets_store
from zalo_bot import ZaloBot

_live = {}
_loop = None


def enabled(uid):
    grant = accounts.civi_grant(uid) or {}
    return bool(accounts.usable(uid) and grant.get("brain") and grant.get("role") in ("read", "write")
                and grant.get("bots", True) is True)


def key(uid, slot):
    return uid if slot == 1 else (uid, slot)


def reserved(token, uid, slot):
    if token == (config.read_settings().get("zalo_bot") or {}).get("token"):
        return True
    if any(channel_accounts.get_token(row["id"]) == token for row in channel_accounts.list_accounts("zalo")):
        return True
    return any((row["id"], n) != (uid, slot) and secrets_store.decrypt(accounts.member_bot(row["id"], n).get("secret")) == token
               for row in accounts.listed() for n in (1, 2))


class PrivateBot(ZaloBot):
    def __init__(self, uid, token, record, answer, slot=1):
        self.slot, self.key = slot, key(uid, slot)
        super().__init__(token, "", None, download_ok_fn=lambda *_: False)
        self.uid, self.record, self.answer = uid, record, answer
        self.session = ""
        self.code = "" if record.get("chat") else secrets.token_hex(6)
        self.deadline = time.monotonic() + 300

    def expire(self):
        if self.code and _live.get(self.key) is self:
            _live.pop(self.key)
            self.stop()

    async def _loop(self):
        timer = asyncio.get_running_loop().call_at(self.deadline, self.expire) if self.code else None
        try:
            await super()._loop()
        finally:
            if timer:
                timer.cancel()

    async def _api(self, client, method, **payload):
        # A member cannot take down another integration's webhook. Keep the first pairing message.
        if method == "deleteWebhook" or (method == "getUpdates" and payload.get("timeout") == 1 and self.code):
            return {"ok": True, "result": []}
        result = await super()._api(client, method, **payload)
        if not result.get("ok"):
            result["description"] = "Zalo API unavailable"
        return result

    def _build_meta(self, msg):
        meta = super()._build_meta(msg)
        kind = (msg.get("chat") or {}).get("chat_type") or (msg.get("chat") or {}).get("type")
        if str(kind or "").lower() not in ("private", "") or (not kind and meta["user_id"] != meta["chat_id"]):
            meta["chat_type"] = "group"
        return meta

    async def _ingest_attachment(self, client, ev, msg):
        return ""

    def current(self):
        return _live.get(self.key) is self and enabled(self.uid) and accounts.member_bot(self.uid, self.slot) == self.record

    async def _dispatch(self, client, chat, text, meta):
        if meta.get("chat_type") != "private" or not chat or not self.current():
            return
        if self.code:
            if time.monotonic() >= self.deadline or not secrets.compare_digest(text.strip().encode(), self.code.encode()):
                return
            paired = dict(self.record, chat=chat)
            accounts.save_member_bot(self.uid, paired, self.slot)
            self.record, self.code = paired, ""
            await self._send(client, chat, "Đã ghép nối Zalo Bot với tài khoản Civi của bạn.")
        elif chat == self.record.get("chat"):
            result = await self.answer(self.uid, "zalo", chat, text, private_bot=self)
            if self.current():
                await self._send(client, chat, result)


def refresh(uid, answer, slot=None, pairing=False):
    if slot is None:
        for n in (1, 2):
            refresh(uid, answer, n)
        return
    old = _live.pop(key(uid, slot), None)
    if old:
        old.stop()
    record = accounts.member_bot(uid, slot)
    if not record or not enabled(uid) or (not record.get("chat") and not pairing):
        return
    token = secrets_store.decrypt(record.get("secret"))
    if not token or reserved(token, uid, slot):
        return
    bot = _live[key(uid, slot)] = PrivateBot(uid, token, record, answer, slot)
    bot.start()


def start(answer):
    global _loop
    _loop = asyncio.get_running_loop()
    for item in accounts.listed():
        refresh(item["id"], answer)


def changed(uid, answer):
    if _loop and not _loop.is_closed():
        _loop.call_soon_threadsafe(refresh, uid, answer)


def status(uid, slot=1):
    bot = _live.get(key(uid, slot))
    record = accounts.member_bot(uid, slot)
    return {"allowed": enabled(uid), "configured": bool(record), "paired": bool(record.get("chat")),
            "name": record.get("name", ""), "status": bot.status if bot else "off"}


async def configure(uid, body, answer):
    if accounts.civi_grant(uid) is None or not accounts.usable(uid):
        return {"ok": False}
    slot = body.get("slot", 1)
    if type(slot) is not int or slot not in (1, 2):
        return {"ok": False}
    action = body.get("personal_zalo")
    if action == "remove":
        accounts.save_member_bot(uid, {}, slot)
    elif action == "connect" and enabled(uid):
        token = str(body.get("token") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{12,512}", token):
            return {"ok": False}
        before = accounts.member_bot(uid, slot)
        probe = PrivateBot(uid, token, {}, answer)
        async with httpx.AsyncClient(timeout=12) as client:
            if not await probe._hoi_danh_tinh(client, lan=1):
                return {"ok": False}
        if not enabled(uid) or before != accounts.member_bot(uid, slot) or reserved(token, uid, slot):
            return {"ok": False}
        try:
            secret = secrets_store.encrypt_required(token)
        except RuntimeError:
            return {"ok": False}
        accounts.save_member_bot(uid, {"secret": secret, "name": probe.bot_username[:80]}, slot)
    elif action != "retry" or not enabled(uid) or not accounts.member_bot(uid, slot):
        return {"ok": False}
    refresh(uid, answer, slot, pairing=True)
    bot = _live.get(key(uid, slot))
    return {"ok": bool(bot) or action == "remove", "code": bot.code if bot else "", **status(uid, slot)}
