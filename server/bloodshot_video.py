"""Bounded, silent Bloodshot scenes. Never accept paths, scripts or arbitrary CLI options."""
import asyncio
import shutil
import tempfile
from pathlib import Path

SCENES = ("copper_relay", "celadon")
_lock = asyncio.Lock()


def executable():
    runtime = Path.home() / ".local/opt/bloodshot-runtime/run"
    if runtime.is_file():
        return str(runtime)
    return shutil.which("bloodshot")


async def render(scene):
    if scene not in SCENES:
        raise ValueError("scene")
    program = executable()
    if not program:
        raise FileNotFoundError("bloodshot")
    if _lock.locked():
        raise BlockingIOError("busy")
    async with _lock:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "scene.mp4"
            proc = await asyncio.create_subprocess_exec(
                program, "demo", scene, "--render", str(out), "--size", "320x180" if scene == "celadon" else "640x360",
                "--fps", "6" if scene == "celadon" else "12", "--no-audio", "--no-verify", "--shutter-samples", "1",
                cwd=tmp, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            try:
                await asyncio.wait_for(proc.wait(), timeout=240)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            if proc.returncode or not out.is_file() or not 0 < out.stat().st_size <= 16000000:
                raise RuntimeError("render")
            return out.read_bytes()
