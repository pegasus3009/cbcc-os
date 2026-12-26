"""Turn a source-grounded Vietnamese script into a local, playable MP3."""
from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
import re
import shutil
import tempfile
import uuid
import wave

import voice_note
import winproc

MODEL = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
VOICES = ("Quỳnh Anh", "Mạnh Dũng")
MAX_CHARS = 12000
CHUNK = 220
_engine = None
_startup = asyncio.Lock()


def script(turns, mode):
    if mode not in ("dialogue", "read"):
        raise ValueError("Chọn dialogue hoặc read.")
    if not isinstance(turns, list) or not 1 <= len(turns) <= 100:
        raise ValueError("Cần từ 1 đến 100 lượt lời.")
    if mode == "dialogue" and len(turns) < 2:
        raise ValueError("Hội thoại cần ít nhất hai lượt lời.")
    if not all(isinstance(t, str) for t in turns) or sum(map(len, turns)) > MAX_CHARS:
        raise ValueError(f"Kịch bản cần là văn bản, tối đa {MAX_CHARS} ký tự mỗi phần.")
    parts = []
    for index, turn in enumerate(turns):
        text = voice_note.spoken(turn)
        if not text:
            raise ValueError(f"Lượt {index + 1} thiếu nội dung đọc.")
        speaker = index % 2 if mode == "dialogue" else 0
        while len(text) > CHUNK:
            # Prefer a sentence boundary, then a word. Keep the same speaker within a turn.
            stops = list(re.finditer(r"[.!?…;]\s", text[:CHUNK + 1]))
            cut = stops[-1].end() if stops else text.rfind(" ", 0, CHUNK + 1)
            if cut <= 0:
                cut = CHUNK
            parts.append((speaker, text[:cut].strip()))
            text = text[cut:].strip()
        if text:
            parts.append((speaker, text))
    return parts


async def connect(client):
    """Use an existing local server or wake the local Linux installation on demand."""
    import httpx
    global _engine
    try:
        response = await client.get("/v1/models", timeout=4)
    except httpx.ConnectError:
        home = Path(os.environ.get("CBCC_VOICE_STUDIO_DIR") or
                    Path(__file__).resolve().parents[1] / ".venv" / "voice-studio").resolve()
        binaries = home / "app/usr/bin"
        executable = binaries / "voice-studio-engine"
        if not executable.is_file():
            raise ValueError("Cần chạy Voice Studio ở cổng nội bộ đã cấu hình hoặc đặt CBCC_VOICE_STUDIO_DIR.") from None
        resources = home / "app/usr/lib/Voice Studio Pro Max"
        if _engine is None or _engine.returncode is not None:
            env = dict(VOICE_STUDIO_HOST="127.0.0.1", VOICE_STUDIO_PORT=str(client.base_url.port),
                       VOICE_STUDIO_PARENT_PID=str(os.getpid()),
                       VOICE_STUDIO_DATA_DIR=str(home / "data"), HF_HOME=str(home / "hf"),
                       VOICE_STUDIO_NATIVE_WORKERS_DIR=str(binaries),
                       VOICE_STUDIO_DRIVERS_DIR=str(resources / "engine/drivers"),
                       VOICE_STUDIO_SDK_DIR=str(resources / "adapter-sdk"),
                       OMP_NUM_THREADS="2", VOICE_STUDIO_LAN_MODE="false")
            for key in ("HOME", "PATH", "LANG", "TMPDIR", "LD_LIBRARY_PATH"):
                if key in os.environ:
                    env[key] = os.environ[key]
            with (home / "engine.log").open("ab") as log:
                _engine = await asyncio.create_subprocess_exec(
                    str(executable), cwd=home, env=env,
                    stdout=log, stderr=log, stdin=asyncio.subprocess.DEVNULL,
                    **winproc.kwargs_no_window())
        for _ in range(40):
            await asyncio.sleep(0.25)
            try:
                response = await client.get("/v1/models", timeout=4)
                break
            except httpx.ConnectError:
                continue
        else:
            raise ValueError("Voice Studio chưa khởi động được. Kiểm tra engine.log.") from None
    response.raise_for_status()
    if not any(row["id"] == MODEL for row in response.json()["data"]):
        raise ValueError(f"Cần cài {MODEL} trong Voice Studio.")


async def presets(client, count, *, narrator=False):
    response = await client.post("/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "list_voices", "arguments": {}},
    }, headers={"Accept": "application/json, text/event-stream"})
    response.raise_for_status()
    rows = response.json()["result"]["structuredContent"]["preset_voices"]
    available = {v["name"]: v["id"] for v in rows if v.get("hf_repo_id") == MODEL}
    names = VOICES[1:] if narrator else VOICES[:count]
    for name in names:
        if not available.get(name):
            raise ValueError(f"Voice Studio thiếu giọng {name} của VieNeu-TTS.")
    return [available[name] for name in names]


def append_audio(output, data, pause):
    with wave.open(io.BytesIO(data), "rb") as source:
        rate = source.getframerate()
        channels = source.getnchannels()
        width = source.getsampwidth()
        frames = source.readframes(source.getnframes())
        if not frames or len(frames) != source.getnframes() * width * channels:
            raise ValueError("Voice Studio trả về đoạn âm thanh thiếu dữ liệu.")
        if not output.getnframes():
            output.setparams(source.getparams())
        elif output.getparams()[:3] != source.getparams()[:3]:
            raise ValueError("Các đoạn âm thanh khác định dạng.")
        else:
            output.writeframesraw(bytes(int(rate * pause) * width * channels))
        output.writeframesraw(frames)


async def render(client, parts, voices, path):
    previous = None
    with wave.open(str(path), "wb") as output:
        # A valid empty header lets close() preserve an error on the first request.
        output.setparams((1, 2, 48000, 0, "NONE", ""))
        for speaker, words in parts:
            response = await client.post("/v1/audio/speech", json={
                "model": MODEL, "voice": voices[speaker], "input": words,
                "language": "vi", "response_format": "wav",
            })
            response.raise_for_status()
            append_audio(output, response.content, 0.38 if speaker != previous else 0.15)
            previous = speaker
        return output.getnframes() / output.getframerate()


async def make(root, turns, mode, style="standard", provider="local"):
    import httpx
    if not root:
        raise ValueError("Chưa chọn kho tài liệu.")
    parts = script(turns, mode)
    import story_reading
    if provider not in ("local", "edge"):
        raise ValueError("Nguồn giọng đọc không hợp lệ.")
    if style != "standard" and (style not in story_reading.STYLES or mode != "read"):
        raise ValueError("Chọn read và phong cách warm, wuxia hoặc night.")
    if provider == "edge" and style == "standard":
        raise ValueError("Chọn phong cách đọc truyện khi dùng Edge.")
    story = story_reading.plan(turns, style) if style != "standard" else None
    encoder = await asyncio.to_thread(shutil.which, "ffmpeg")
    if not encoder:
        raise ValueError("Cần cài FFmpeg để xuất MP3.")
    folder = Path(root).resolve() / "attachments" / "voice"
    if not folder.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError("Thư mục âm thanh nằm ngoài kho.")
    folder.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("CBCC_VOICE_STUDIO_PORT", "16868"))
    name = f"audio-{uuid.uuid4().hex}.mp3"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        wav = Path(tmp) / "speech.wav"
        mp3 = Path(tmp) / name
        if provider == "edge":
            async def edge_line(line):
                import edge_tts
                async def request():
                    stream = edge_tts.Communicate(line, "vi-VN-NamMinhNeural").stream()
                    data = b"".join([c["data"] async for c in stream if c["type"] == "audio"])
                    if not data:
                        raise ValueError("Edge trả về âm thanh trống.")
                    return data

                for attempt in range(3):
                    try:
                        return await asyncio.wait_for(request(), 22)
                    except Exception as exc:
                        if attempt == 2:
                            raise ValueError("Edge không đọc được câu, chưa tạo MP3.") from exc
                        await asyncio.sleep(1 + attempt)

            seconds = await story_reading.render(wav, story, encoder, edge_line)
        else:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                                         timeout=180) as client:
                async with _startup:
                    await connect(client)
                voices = (await presets(client, 1, narrator=True) if story else
                          await presets(client, 2 if mode == "dialogue" else 1))
                if story:
                    async def local_line(line):
                        result = await client.post("/v1/audio/speech", json={
                            "model": MODEL, "voice": voices[0], "input": line,
                            "language": "vi", "response_format": "wav",
                        })
                        result.raise_for_status()
                        return result.content

                    seconds = await story_reading.render(wav, story, encoder, local_line)
                else:
                    seconds = await render(client, parts, voices, wav)
        proc = await asyncio.create_subprocess_exec(
            encoder, "-nostdin", "-loglevel", "error", "-i", str(wav), "-ac", "1",
            "-ar", "24000", "-b:a", "96k", str(mp3), **winproc.kwargs_no_window())
        try:
            code = await proc.wait()
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if code or not mp3.stat().st_size:
            raise ValueError("FFmpeg không tạo được MP3.")
        mp3.chmod(0o600)
        mp3.replace(folder / name)
    return f"attachments/voice/{name}", round(seconds)
