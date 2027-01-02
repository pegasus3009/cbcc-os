"""Owner administration and separation of Civi members."""
from _paths import ROOT
import os
import tempfile
from pathlib import Path
brains = Path(tempfile.mkdtemp())
os.environ["BRAINS_DIR"] = str(brains)
for name in ["shared", "private"]:
    (brains / name).mkdir()
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
from fastapi.testclient import TestClient
import main
import config
import access
import accounts

cfg = config.read_settings()
cfg["auth"] = {"username": "Admin", **dict(zip(("password_hash", "salt"), config.hash_password("admin-password")))}
config.write_settings(cfg)
owner, member = [TestClient(main.app, base_url="https://testserver") for _ in range(2)]
path = "/civi-users"
header = {"X-Civi-Users": "1"}
assert member.post(path, headers=header, json={}).status_code == 401
owner.cookies.set("javis_session", config.new_session())
def run(action, **kw):
    return owner.post(path, headers=header, json=dict(action=action, id="lan", **kw))

assert run("list").status_code == 200
assert owner.post(path, json={"action":"list"}).status_code == 403
password = "test-member-12345"
assert run("create", password=password, role="owner").status_code == 400
assert run("create", password=password, role="read", brain="unknown").status_code == 400
assert run("create", password=password).status_code == 200
assert password not in run("list").text and "password_hash" not in run("list").text
assert member.post("/auth/login", data=dict(username="lan", password=password)).status_code == 200
assert member.post(path, headers=header, json={"action":"list"}).status_code == 403
assert member.get("/settings").status_code == 403
assert member.get("/me/brains").json()["brains"] == []
assert not access.brain_allowed("lan", "private")
assert owner.get("/static/civi-users.html").status_code == 200
assert run("grant", brain="shared", role="read").status_code == 200
assert access.brain_allowed("lan", "shared") and not access.brain_writable("lan", "shared")
assert member.get("/me/prefs").status_code == 401
assert member.post("/auth/login", data=dict(username="lan", password=password)).status_code == 200
assert main._member_default_brain("lan") == str(brains / "shared")
visible = member.get("/me/brains").json()["brains"]
assert [(b["name"], b["writable"]) for b in visible] == [("shared", False)], visible
assert access.allowed(main.identity.user("lan"), "member", kind="socket", path="/ws")
assert run("grant", brain="shared", role="write").status_code == 200
assert access.brain_writable("lan", "shared") and not access.brain_allowed("lan", "private")
assert run("lock").status_code == 200
assert not access.account_open("lan")
assert run("unlock").status_code == 200
assert member.get("/me/prefs").status_code == 401
assert run("password", password="changed-password").status_code == 200
assert not accounts.sign_in("lan", password)
assert run("grant").status_code == 200 and not access.brain_allowed("lan", "shared")
