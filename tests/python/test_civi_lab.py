"""Civi Lab smoke tests with no user credentials or external requests."""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import os
import tempfile
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="civi-lab-")
from fastapi import FastAPI, Request, Response  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import civi_lab as lab  # noqa: E402

app = FastAPI()


@app.post("/civi-lab")
async def endpoint(job: lab.Job, request: Request, response: Response):
    lab.owner(request, response)
    return await lab.run(job, None, str)


client = TestClient(app)
body = {"action": "watch", "value": "a"}
headers = {"x-civi-lab": "1"}
assert client.post("/civi-lab", json=body, headers=headers).status_code == 403
with patch.object(lab.config, "session_user", return_value=lab.config.OWNER_USER):
    assert client.post("/civi-lab", json=body).status_code == 403
    assert client.post("/civi-lab", json=body, headers=headers).json() == {"events": []}
    assert client.post("/civi-lab", json=dict(body, provider="unknown"), headers=headers).status_code == 422
    assert client.post("/civi-lab", json=dict(body, action="read", value="file:///x"), headers=headers).status_code == 400
    with patch.object(lab.web_tools, "tim", return_value="1. Source\n   https://example.org\n2. Bad\n   javascript:x"):
        r = client.post("/civi-lab", json=dict(body, action="search"), headers=headers)
        assert r.json()["sources"] == [{"title": "Source", "url": "https://example.org"}]
lab.observe("a", "browser_click", "start")
assert len(lab.watch("a")) == 1 and not lab.watch("b")
lab.watchers["a"]["expires"] = 0
assert not lab.watch("a")


class Engine:
    def is_available(self):
        return True

    async def query(self, text):
        yield {"type": "final", "content": text}


async def compare():
    with patch.object(lab.aux_engine, "_links_for_step", return_value=[Engine()]), \
            patch.object(lab.aux_engine, "strip_tools", side_effect=lambda e, b: e):
        results = await asyncio.gather(*(lab.ask(p, "same", lambda *a, **kw: object())
                                         for p in ["anthropic-cli", "openai-oauth", "gemini"]))
        assert [r["text"] for r in results] == ["same"] * 3


asyncio.run(compare())
print("OK Civi Lab")

# Exercise the real screenshot save hook. No form values or call arguments reach observers.
import tool_images
with tempfile.TemporaryDirectory() as folder:
    lab.watch(folder)
    with tool_images.saving_to(folder, "browser_take_screenshot"):
        tool_images.note_for({"type": "image", "mimeType": "image/png", "data": "iVBORw0KGgo="})
    assert lab.watch(folder)[0]["image"].endswith(".png")

with patch("ollama_local.detect_specs", return_value={"ram_gb": 8, "gpu_name": "", "has_gpu": False, "vram_gb": 0}):
    info = lab.hardware()
    assert info["cpu"] and 0 < info["ram_gb"] <= 8
