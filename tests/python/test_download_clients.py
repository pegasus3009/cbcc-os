"""Public client landing page and the release workflow use the same asset names."""
from _paths import ROOT
import os
import re
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="download-clients-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient
import main
import fastyaml

client = TestClient(main.app, base_url="https://cbcc.fineai.vn")
page = client.get("/download")
assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
assert client.get("/download/private").status_code == 401
assert client.get("/agents").status_code == 401
assert 'href="/download"' in client.get("/").text
for asset in ["page.css", "page.js", "coast.svg", "qr.svg"]:
    assert client.get("/static/download/" + asset).status_code == 200
jobs = fastyaml.safe_load((ROOT / ".github/workflows/cbcc-clients.yml").read_text(encoding="utf-8"))["jobs"]
publish = jobs["publish"]
assert publish["needs"] == "build" and "refs/heads/main" in publish["if"]
names = re.findall('data-file="([^"]+)"', page.text)
assert len(set(names)) == 4
script = publish["steps"][-1]["run"]
assert all("public/" + name in script for name in names)
assert "gh release create" in script and "--prerelease" in script
print("Public download page and client release checks passed")

assert 'id="online"' in page.text and 'id="local"' in page.text
for installer in ("CBCCOS-Setup.exe", "JavisOS-macOS.dmg"):
    assert "/releases/download/desktop/" + installer in page.text
    assert installer not in names
