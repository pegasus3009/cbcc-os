"""Exercise the bundled tool without downloading models or contacting a live server."""
import asyncio
import io
import runpy
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from _paths import ROOT
import httpx
import audio_overview as audio

tools = {}
plugin = runpy.run_path(str(ROOT / "system/plugins/voice-note/plugin.py"))
plugin["register"](SimpleNamespace(register_tool=lambda **tool: tools.update({tool["name"]: tool})))
tool = tools["javis_audio_overview"]
assert tool["min_mode"] == "safe"
assert "javis_voice_note" in tools
long_turn = "Đọc báo cáo. " * 50
parts = audio.script([long_turn, "Cảm ơn."], "dialogue")
assert len(parts) > 2 and all(i == 0 and len(t) <= audio.CHUNK for i, t in parts[:-1])
assert " ".join(t for i, t in parts[:-1]) == long_turn.strip()
assert parts[-1] == (1, "Cảm ơn.")
assert audio.script(["**Một**", "Hai"], "read") == [(0, "Một"), (0, "Hai")]


async def main(root):
    ctx = SimpleNamespace(vault_root=root)
    for invalid in ([], ["Một"], ["Một", ""], ["a", 2], ["a", "x" * audio.MAX_CHARS]):
        assert (await tool["handler"]({"turns": invalid}, ctx)).startswith("ERROR:")
    data = io.BytesIO()
    with wave.open(data, "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", ""))
        output.writeframes(bytes(4800))
    calls = []

    async def fake_post(self, url, json, **kwargs):
        request = httpx.Request("POST", "http://127.0.0.1" + url)
        calls.append(json["voice"])
        return httpx.Response(200, request=request, content=data.getvalue())

    with patch.object(httpx.AsyncClient, "post", fake_post):
        path = Path(root) / "test.wav"
        async with httpx.AsyncClient() as client:
            duration = await audio.render(client, parts, ["a", "b"], path)
        assert calls == ["a"] * (len(parts) - 1) + ["b"]
        assert duration > len(parts) * 0.1

    async def unavailable(self, *args, **kwargs):
        raise httpx.ReadTimeout("offline")

    with patch.object(audio, "connect"), patch.object(audio, "presets", return_value=["a", "b"]), \
            patch.object(httpx.AsyncClient, "post", unavailable), patch.object(audio.shutil, "which", return_value="ffmpeg"):
        result = await tool["handler"]({"turns": ["Một", "Hai"]}, ctx)
        assert "ReadTimeout" in result, result
        assert not list((Path(root) / "attachments/voice").iterdir())


with tempfile.TemporaryDirectory() as root:
    asyncio.run(main(root))
print("PASS audio overview")
