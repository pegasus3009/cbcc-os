"""Organization mode, task 1: the account store (server/org_users.py).

    python tests/run.py org_users      (no network)
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import inspect
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

STATE = tempfile.mkdtemp(prefix="javis-orgusers-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orgusers-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS

import config as c        # noqa: E402
import main               # noqa: E402,F401  (registers the brain template)
import org_users as ou    # noqa: E402
import totp               # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def raises(code, fn, *a, **k):
    try:
        fn(*a, **k)
    except ou.OrgError as e:
        return e.code == code
    except Exception:
        return False
    return False


def users_bytes():
    return (Path(STATE) / "users.json").read_bytes()


def test_default_mode_personal():
    check("default mode is personal", ou.mode() == "personal" and ou.org_active() is False)
    check("unknown mode reads as personal", ou.mode({"org": {"mode": "bogus"}}) == "personal")


SECRET = totp.sinh_secret()


def test_enable_migrates_owner():
    cfg = c.read_settings()
    cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
    c.write_settings(cfg)
    c.totp_set(secret=SECRET, enabled=True, recovery=["ABCD-EFGH"])
    before = c.read_settings()["auth"]
    admin = ou.enable("organization")
    check("mode is organization", ou.mode() == "organization" and ou.org_active())
    check("owner is the first admin", admin["role"] == "admin" and ou.first_admin()["id"] == admin["id"])
    check("login works case-insensitively", (ou.verify_login("ADMIN", "matkhau123") or {}).get("role") == "admin")
    check("wrong password refused", ou.verify_login("admin", "nope") is None)
    check("totp secret carried over", ou.totp_secret(ou.first_admin()) == SECRET)
    check("settings auth unchanged", c.read_settings()["auth"] == before)
    check("shared brain exists", (Path(BRAINS) / "kho-chung").is_dir())
    check("admin brain is the default brain", (Path(BRAINS) / admin["brain"]).is_dir())
    check("public view hides secrets", not {"password_hash", "salt"} & set(admin) and "secret" not in admin["totp"])
    n = len(ou.list_users())
    ou.enable("community")
    check("enable again only changes mode", ou.mode() == "community" and len(ou.list_users()) == n)
    ou.enable("organization")
    check("recovery code works once",
          ou.totp_use_recovery(admin["id"], "ABCD-EFGH") and not ou.totp_use_recovery(admin["id"], "ABCD-EFGH"))


def test_create_and_activate():
    user, code = ou.create("Lan", "Lan", "staff")
    check("create returns user and code", user["username"] == "lan" and user["role"] == "staff" and len(code) >= 16)
    check("personal brain created", (Path(BRAINS) / "lan").is_dir() and user["brain"] == "lan")
    check("cannot log in before activation", ou.verify_login("lan", "") is None and ou.verify_login("lan", "x") is None)
    check("short password refused", raises("password_weak", ou.activate, code, "short"))
    ou.activate(code, "pw12345678")
    check("login after activation", (ou.verify_login("lan", "pw12345678") or {}).get("id") == user["id"])
    check("second use of a code refused", raises("code_invalid", ou.activate, code, "pw12345678"))
    _, code2 = ou.create("old", "Old", "viewer")
    with mock.patch("time.time", return_value=time.time() + 72 * 3600 + 5):
        check("code older than 72h refused", raises("code_invalid", ou.activate, code2, "pw12345678"))
    code3 = ou.issue_activation(ou.by_username("old")["id"])
    check("reissue works", ou.activate(code3, "pw12345678")["username"] == "old")
    check("duplicate username refused", raises("username_taken", ou.create, "LAN", "x", "staff"))
    check("bad role refused", raises("role_invalid", ou.create, "zed", "x", "root"))
    check("bad username refused", raises("username_invalid", ou.create, "../x", "x", "staff"))
    check("shared brain name refused", raises("brain_exists", ou.create, "kho-chung", "x", "staff"))
    ou.lock(user["id"])
    check("locked account cannot log in", ou.verify_login("lan", "pw12345678") is None)
    ou.unlock(user["id"])
    check("unlocked account can", ou.verify_login("lan", "pw12345678") is not None)


def test_codes_stored_hashed():
    _, code = ou.create("hashed", "H", "staff")
    check("raw code absent from users.json", code.encode() not in users_bytes())


def test_totp_secret_encrypted():
    check("raw totp secret absent from users.json", SECRET.encode() not in users_bytes())
    u = ou.by_username("lan")
    ou.totp_set(u["id"], secret="JBSWY3DPEHPK3PXP", enabled=True)
    check("new secret encrypted and readable",
          b"JBSWY3DPEHPK3PXP" not in users_bytes() and ou.totp_secret(u) == "JBSWY3DPEHPK3PXP" and ou.totp_enabled(u))


def test_last_admin_guard():
    a = ou.first_admin()
    check("lock last admin refused", raises("last_admin", ou.lock, a["id"]))
    check("demote last admin refused", raises("last_admin", ou.set_role, a["id"], "staff"))
    check("delete last admin refused", raises("last_admin", ou.delete, a["id"], 30))
    b, code = ou.create("second", "Second", "admin")
    ou.lock(b["id"])
    check("locked admin does not count", raises("last_admin", ou.lock, a["id"]))
    ou.unlock(b["id"])
    ou.set_role(b["id"], "staff")
    ou.set_role(b["id"], "admin")
    check("with two admins one can be demoted", ou.set_role(a["id"], "staff")["role"] == "staff")
    ou.set_role(a["id"], "admin")


def test_delete_archives_brain():
    u, _ = ou.create("gone", "Gone", "staff")
    (Path(BRAINS) / "gone" / "note.md").write_text("hi", encoding="utf-8")
    ou.delete(u["id"], 30)
    check("user gone from list", ou.by_username("gone") is None and all(x["id"] != u["id"] for x in ou.list_users()))
    check("brain dir moved", not (Path(BRAINS) / "gone").exists())
    hits = list((Path(STATE) / "org-archive").glob(f"{u['id']}-*/gone/note.md"))
    check("brain archived under org-archive", len(hits) == 1)


def test_no_personal_fields():
    check("create takes only username, display_name, role",
          list(inspect.signature(ou.create).parameters) == ["username", "display_name", "role"])
    try:
        ou.create("x1", "x", "staff", phone="1")
        ok = False
    except TypeError:
        ok = True
    check("create rejects extra keys", ok)
    check("no personal keys stored", not {"cccd", "phone", "dob"} & set(ou.by_username("lan")))


def test_disable_only_single_user():
    check("disable refused with several users", raises("multiple_users", ou.disable))
    keep = ou.first_admin()["id"]
    for u in ou.list_users():
        if u["id"] != keep:
            ou.delete(u["id"], 0)
    check("the owner's password before the switch back", ou.verify_login("admin", "matkhau123") is not None)
    sess = c.new_session("1.2.3.4", "ua", user_id=keep)
    ou.disable()
    check("disable with one user returns to personal", ou.mode() == "personal")
    check("disable clears the account records", ou.list_users() == [])
    check("...and the sessions' account", c.session_user_id(sess) == "")
    _SESS[0] = sess


_SESS = [""]


def test_reenable_takes_fresh_owner():
    """Task 3 ruling: a password changed in personal mode is the one that works after switching back."""
    cfg = c.read_settings()
    name = cfg["auth"]["username"]
    a = dict(cfg["auth"])
    a["password_hash"], a["salt"] = c.hash_password("personal-new-456")
    cfg["auth"] = a
    c.write_settings(cfg)
    owner = ou.enable("organization")
    check("re-enable migrates the owner from settings auth", ou.verify_login(name, "personal-new-456") is not None)
    check("the old password fails", ou.verify_login(name, "matkhau123") is None)
    check("the owner is pinned again", ou.first_admin()["id"] == owner["id"])
    check("a session from personal mode is the new owner's", c.session_user_id(_SESS[0]) == owner["id"])


for fn in (test_default_mode_personal, test_enable_migrates_owner, test_create_and_activate,
           test_codes_stored_hashed, test_totp_secret_encrypted, test_last_admin_guard,
           test_delete_archives_brain, test_no_personal_fields, test_disable_only_single_user,
           test_reenable_takes_fresh_owner):
    fn()

if _fails:
    print(f"\n{len(_fails)} FAILED: {_fails}")
    sys.exit(1)
print("\nall ok")
