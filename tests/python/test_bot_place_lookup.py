"""VIETMAP search for explicitly addressed Zalo turns, without provider or model calls."""
from _paths import SERVER  # noqa: F401

import asyncio
import os
from unittest.mock import patch
from pathlib import Path

import bot_place_lookup as places
import chatbot_runtime


def run(text, **extra):
    meta = {"user_id": "123", "chat_type": "group", "mentioned": True, **extra}
    return asyncio.run(places.reply(CFG, meta, "zalo_personal", text))


CFG = {"reply_policy": {"trainer_ids": ["123"]}, "muc_quyen": "read_docs", "id": "bot-test"}
places.localefmt.chu = lambda vi, en: vi


def fake_provider(path, api_key, **params):
    assert api_key == "test-key"
    if path == "place/v4":
        assert params == {"refid": "moc"}
        return {"lat": 10.77, "lng": 106.69}
    if params["text"] == "Mốc A, TP.HCM":
        return [{"ref_id": "moc", "display": "Mốc A, TP.HCM"}]
    assert params["text"] == "cà phê"
    assert params["layers"] == "POI"
    assert params["circle_center"] == params["focus"] == "10.77,106.69"
    assert params["circle_radius"] == 2000
    return [
        {"name": "Quán Gần", "address": "Đường A", "distance": 0.4},
        {"name": "Quán Xa", "distance": 12},
        {"name": "Quán Thiếu Khoảng Cách"},
        {"name": "Quán Gần", "address": "Đường A", "distance": 0.4},
    ]


with patch.dict(os.environ, {"VIETMAP_API_KEY": "test-key"}):
    with patch.object(places, "_fetch", side_effect=fake_provider) as fetch:
        command = "@Fine /gan cà phê gần Mốc A, TP.HCM"
        assert run("Hỏi bình thường") is None
        assert run(command, mentioned=False) is None
        assert run(command, user_id="456")["im_lang"]
        assert "địa điểm công cộng" in run("/gan số 012345678901")["text"]
        assert fetch.call_count == 0
        answer = run(command)["text"]
        assert fetch.call_count == 3
        assert "Quán Gần · Đường A" in answer and answer.count("Quán Gần") == 1
        assert "Quán Xa" not in answer and "Quán Thiếu" not in answer
        assert "0.4 km từ mốc" in answer and "chỗ đậu ô tô chưa được xác minh" in answer
        assert "https://www.google.com/maps/search/?api=1" in answer
        assert "giới hạn" in run(command)["text"] and fetch.call_count == 3

    places._RECENT_LOOKUPS.clear()
    with patch.object(places, "_fetch", side_effect=OSError("URL contains test-key")):
        answer = run("/gan quán ăn")["text"]
        assert "chưa lấy được" in answer and "test-key" not in answer

    places._RECENT_LOOKUPS.clear()
    with patch.object(places, "_fetch", return_value=[{"display": "Chợ Bến Thành, TP.HCM"}]) as fetch:
        assert "Chợ Bến Thành" in run("/gan Chợ Bến Thành")["text"]
        assert fetch.call_count == 1

with patch.dict(os.environ, {"VIETMAP_API_KEY": ""}):
    with patch.object(places, "_fetch") as fetch:
        assert "chưa có khóa" in run("/gan Chợ Bến Thành")["text"]
        fetch.assert_not_called()

# Validate the live answer entry point with real command dispatch and fake persistence/transport.
async def live_turn():
    with (
        patch.object(chatbot_runtime.chatbot_store, "get_bot", return_value=CFG),
        patch.object(chatbot_runtime, "apply_chat_partner", return_value=CFG),
        patch.object(chatbot_runtime, "_rp_named_meta", side_effect=lambda _, __, meta: meta),
        patch.object(chatbot_runtime, "_nho_neu_khong_goi"),
        patch.object(chatbot_runtime, "_nen_tra_loi", return_value=True),
        patch.object(chatbot_runtime, "_tai_khoan_cua", return_value=("account", "zalo_personal")),
        patch.object(chatbot_runtime, "record_customer_message"),
        patch.object(chatbot_runtime, "record_bot_message"),
        patch.dict(chatbot_runtime._deps, {"brain_root": lambda _: Path.cwd()}),
        patch.object(chatbot_runtime.chatbot_log, "ghi"),
        patch.object(chatbot_runtime.conversations, "che_do", return_value="draft"),
        patch.object(chatbot_runtime.conversations, "conversation_id_of", return_value="conv"),
        patch.object(chatbot_runtime.conversations, "last_customer_message_id", return_value=1),
        patch.object(chatbot_runtime.conversations, "save_draft") as save,
        patch.object(chatbot_runtime, "_tra_tai_lieu") as documents,
        patch.dict(os.environ, {"VIETMAP_API_KEY": ""}),
    ):
        answer = chatbot_runtime._make_answer_fn("bot-test")
        out = await answer("@Fine /gan Chợ Bến Thành",
                           {"chat_id": "987", "user_id": "123", "chat_type": "group", "mentioned": True})
        assert out["draft"] and "chưa có khóa" in save.call_args.args[1]
        documents.assert_not_called()


asyncio.run(live_turn())
print("ok: VIETMAP lookup, owner and mention gating, safe fallback, and Zalo draft path")
