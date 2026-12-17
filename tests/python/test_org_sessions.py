"""Organization mode, task 2: sessions carry the user; per-user login, 2FA, activation.

    python tests/run.py org_sessions      (no network)

Personal mode must not change at all. In organization mode users.json is the login source of truth, a session knows
whose it is (SESSION_META[token]["user_id"]), and a token made before the switch (no user_id) belongs to the first
admin, so nobody is signed out by the upgrade.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from unittest import mock

STATE = tempfile.mkdtemp(prefix="javis-orgsess-state-")
BRAINS = tempfile.mkdtemp(prefix="javis-orgsess-brains-")
os.environ["JAVIS_STATE_DIR"] = STATE
os.environ["BRAINS_DIR"] = BRAINS
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import org_scope          # noqa: E402
import org_users as ou    # noqa: E402
import totp               # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def client():
    return TestClient(main.app)


def login(cl, user, pw, code=""):
    main._LOGIN_FAILS.clear()
    return cl.post("/auth/login", data={"username": user, "password": pw, "code": code})


def me(cl):
    r = cl.get("/auth/me")
    return r.json() if r.status_code == 200 else {"status": r.status_code}


def token(cl):
    return cl.cookies.get("javis_session", "")


ADMIN_PW = "matkhau123"
LAN_PW = "lan-pass-123"
LEGACY = client()


def test_personal_login_unchanged():
    cfg = c.read_settings()
    cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(ADMIN_PW)))}
    c.write_settings(cfg)
    r = login(LEGACY, "admin", ADMIN_PW)
    check("personal: login ok", r.status_code == 200 and r.json().get("ok") is True)
    check("personal: /auth/me has no user", me(LEGACY) == {"mode": "personal", "user": None})
    check("personal: session carries no user id", c.session_user_id(token(LEGACY)) == "")
    check("personal: session_user is None", org_scope.session_user(token(LEGACY)) is None)
    r = login(client(), "admin", "nope-nope")
    check("personal: wrong password 401 as before",
          r.status_code == 401 and r.json()["error"] in ("Sai tài khoản hoặc mật khẩu.", "Wrong username or password."))
    r = client().post("/auth/activate", data={"code": "x" * 22, "password": "whatever-123"})
    check("personal: activate refused", r.status_code == 400)
    check("personal: /auth/status has no org flag (byte-for-byte as before)", "org" not in client().get("/auth/status").json())


def test_legacy_session_is_first_admin():
    ou.enable("organization")
    m = me(LEGACY)
    check("legacy cookie still signed in after the switch", m.get("mode") == "organization")
    check("legacy cookie is the first admin",
          (m.get("user") or {}).get("role") == "admin" and m["user"]["id"] == ou.first_admin()["id"])
    check("/auth/me exposes only the public fields",
          set(m["user"]) == {"id", "username", "display_name", "role", "is_editor"})
    check("the switch bound the old session to the first admin",
          c.session_user_id(token(LEGACY)) == ou.first_admin()["id"])


def test_unbound_session_refused_in_org():
    stray = c.new_session("1.2.3.4", "ua")   # no user_id: lost metadata, or made by something that never bound it
    cl = client()
    cl.cookies.set("javis_session", stray)
    check("org mode: a session with no account gets 401", me(cl) == {"status": 401})
    check("...and is never read as the admin", org_scope.session_user(stray) is None)
    check("...and /auth/status says not signed in", cl.get("/auth/status").json()["authed"] is False)
    c.drop_session(stray)


def test_activate_route():
    user, code = ou.create("lan", "Lan", "staff")
    st = client().get("/auth/status").json()
    check("signed out, /auth/status says organization mode so the sign-in box offers activation", st.get("org") is True)
    r = client().post("/auth/activate", data={"code": code, "password": "short"})
    check("weak password refused without spending the code", r.status_code == 400)
    r = client().post("/auth/activate", data={"code": code, "password": LAN_PW})
    check("activate ok", r.status_code == 200 and r.json() == {"ok": True})
    check("response never echoes the password", LAN_PW not in r.text)
    main._LOGIN_FAILS.clear()
    r2 = client().post("/auth/activate", data={"code": code, "password": LAN_PW})
    check("second activation 400", r2.status_code == 400 and LAN_PW not in r2.text)
    check("activate gives no session", "javis_session" not in r.cookies)
    main._LOGIN_FAILS.clear()


def test_org_login_per_user():
    lan = client()
    r = login(lan, "Lan", LAN_PW)
    check("staff login ok", r.status_code == 200 and r.json().get("ok") is True)
    m = me(lan)
    check("/auth/me returns staff lan", (m.get("user") or {}).get("role") == "staff" and m["user"]["username"] == "lan")
    check("session bound to lan", c.session_user_id(token(lan)) == ou.by_username("lan")["id"])
    check("last_login recorded", ou.by_username("lan")["last_login"] > 0)
    adm = client()
    check("first admin logs in with the old password", login(adm, "admin", ADMIN_PW).status_code == 200
          and me(adm)["user"]["role"] == "admin")
    k, code = ou.create("khoa", "Khoa", "viewer")
    ou.activate(code, "khoa-pass-123")
    ou.lock(k["id"])
    wrong = login(client(), "lan", "wrong-pass-1")
    unknown = login(client(), "nobody", "wrong-pass-1")
    locked = login(client(), "khoa", "khoa-pass-123")
    check("wrong password 401", wrong.status_code == 401)
    check("wrong, unknown and locked bodies are byte-identical",
          wrong.content == unknown.content == locked.content and unknown.status_code == locked.status_code == 401)
    check("locked user got no cookie", "javis_session" not in locked.cookies)
    main._LOGIN_FAILS.clear()


def test_password_change_scoped():
    l1, l2, adm = client(), client(), client()
    login(l1, "lan", LAN_PW)
    login(l2, "lan", LAN_PW)
    login(adm, "admin", ADMIN_PW)
    before = c.read_settings()["auth"]
    r = l1.post("/auth/password", data={"current_password": "bad-bad-bad", "password": "lan-new-456"})
    check("wrong current password refused", r.status_code == 401)
    r = l1.post("/auth/password", data={"current_password": LAN_PW, "password": "lan-new-456", "username": "lan"})
    check("lan changes own password", r.status_code == 200 and r.json().get("ok") is True)
    check("lan's device keeps a new session", (me(l1).get("user") or {}).get("username") == "lan")
    check("lan's other session dropped", me(l2) == {"status": 401})
    check("admin session untouched", (me(adm).get("user") or {}).get("role") == "admin")
    check("legacy admin session untouched", (me(LEGACY).get("user") or {}).get("role") == "admin")
    check("settings auth untouched by a staff change", c.read_settings()["auth"] == before)
    check("new password works, old does not",
          login(client(), "lan", "lan-new-456").status_code == 200 and login(client(), "lan", LAN_PW).status_code == 401)
    r = l1.post("/auth/password", data={"current_password": "lan-new-456", "username": "someone-else"})
    check("username change refused in org mode", r.status_code == 400 and ou.by_username("lan") is not None)
    main._LOGIN_FAILS.clear()


def test_first_admin_change_mirrors_auth():
    global ADMIN_PW
    adm, other = client(), client()
    login(adm, "admin", ADMIN_PW)
    lan = client()
    login(lan, "lan", "lan-new-456")
    r = adm.post("/auth/password", data={"current_password": ADMIN_PW, "password": "admin-new-789"})
    check("first admin changes password", r.status_code == 200)
    ADMIN_PW = "admin-new-789"
    check("settings auth follows the first admin", c.verify_password(ADMIN_PW, c.read_settings()))
    check("legacy session (bound at the switch) dropped with the first admin's", me(LEGACY) == {"status": 401})
    check("staff session survives the admin's change", (me(lan).get("user") or {}).get("username") == "lan")
    check("admin logs in with the new password", login(other, "admin", ADMIN_PW).status_code == 200)


def _enable_2fa(cl):
    s = cl.post("/auth/2fa/start").json()
    b = totp.buoc_hien_tai()
    r = cl.post("/auth/2fa/enable", data={"code": totp.ma_cua_buoc(s["secret"], b)})
    return s["secret"], b, r


def test_2fa_per_user():
    lan = client()
    login(lan, "lan", "lan-new-456")
    secret, b, r = _enable_2fa(lan)
    check("lan enables own 2FA", r.status_code == 200 and len(r.json().get("recovery") or []) > 0)
    rec = r.json()["recovery"]
    st = lan.get("/auth/status").json()
    check("status shows lan's 2FA", st["totp_enabled"] is True and st["username"] == "lan")
    check("settings auth 2FA not touched by staff", not c.totp_enabled(c.read_settings()))
    adm = client()
    check("admin still logs in without a code", login(adm, "admin", ADMIN_PW).status_code == 200)
    check("admin status shows admin's 2FA off", adm.get("/auth/status").json()["totp_enabled"] is False)
    r = login(client(), "lan", "lan-new-456")
    check("lan now needs a code", r.status_code == 401 and r.json().get("needs_2fa") is True)
    r = login(client(), "lan", "lan-new-456", totp.ma_cua_buoc(secret, b + 1))
    check("lan logs in with a code", r.status_code == 200)
    r = login(client(), "lan", "lan-new-456", totp.ma_cua_buoc(secret, b + 1))
    check("a used code is refused", r.status_code == 401 and r.json().get("needs_2fa") is True)
    r = lan.post("/auth/2fa/recovery", data={"password": "lan-new-456"})
    check("lan regenerates recovery codes", r.status_code == 200)
    rec = r.json()["recovery"]
    r = lan.post("/auth/2fa/disable", data={"password": "lan-new-456", "code": rec[0]})
    check("lan turns own 2FA off", r.status_code == 200 and not ou.totp_enabled(ou.by_username("lan")))
    # the first admin's 2FA is mirrored into settings["auth"]
    secret, b, r = _enable_2fa(adm)
    check("first admin enables 2FA", r.status_code == 200)
    cfg = c.read_settings()
    check("settings auth 2FA mirrors the first admin", c.totp_enabled(cfg) and c.totp_secret(cfg) == secret)
    r = adm.post("/auth/2fa/disable", data={"password": ADMIN_PW, "code": r.json()["recovery"][0]})
    check("first admin turns 2FA off, mirrored", r.status_code == 200 and not c.totp_enabled(c.read_settings()))
    main._LOGIN_FAILS.clear()


def test_lock_drops_sessions():
    lan = client()
    login(lan, "lan", "lan-new-456")
    check("lan signed in", (me(lan).get("user") or {}).get("username") == "lan")
    uid = ou.by_username("lan")["id"]
    ou.lock(uid)
    check("lock revokes lan's sessions at once", me(lan) == {"status": 401})
    check("no session left for lan", not [t for t in c.SESSIONS if c.session_user_id(t) == uid])
    ou.unlock(uid)


def test_env_recovery_org():
    os.environ["JAVIS_ADMIN_PASSWORD"] = "env-pass-999"
    try:
        check("env change resets", c.provision_admin_from_env() == "reset")
        check("first admin logs in with the env password", login(client(), "admin", "env-pass-999").status_code == 200)
        check("settings auth carries it too", c.verify_password("env-pass-999", c.read_settings()))
        check("staff account untouched", login(client(), "lan", "lan-new-456").status_code == 200)
    finally:
        os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
    main._LOGIN_FAILS.clear()


def test_env_reset_2fa_org():
    """I1: JAVIS_RESET_2FA in organization mode also turns the owner's 2FA off in users.json (the login source)."""
    adm = client()
    check("I1: the owner signs in", login(adm, "admin", "env-pass-999").status_code == 200)
    secret, b, r = _enable_2fa(adm)
    check("I1: the owner turns 2FA on", r.status_code == 200 and ou.totp_enabled(ou.first_admin()))
    r = login(client(), "admin", "env-pass-999")
    check("I1: the owner now needs a code", r.status_code == 401 and r.json().get("needs_2fa") is True)
    lan_id = ou.by_username("lan")["id"]
    ou.totp_set(lan_id, secret="JBSWY3DPEHPK3PXP", enabled=True)
    os.environ["JAVIS_RESET_2FA"] = "2026-12-20"
    try:
        check("I1: the env reset reports it ran", c.reset_2fa_from_env() == "reset")
    finally:
        os.environ.pop("JAVIS_RESET_2FA", None)
    check("I1: users.json no longer holds the owner's 2FA", not ou.totp_enabled(ou.first_admin()))
    r = login(client(), "admin", "env-pass-999")
    check("I1: the owner signs in with the password alone", r.status_code == 200 and r.json().get("ok") is True)
    check("I1: settings and users.json agree", not c.totp_enabled(c.read_settings()))
    check("I1: a staff account's 2FA is untouched", ou.totp_enabled(ou.get(lan_id)))
    ou.totp_set(lan_id, secret="", enabled=False, recovery=[], last_step=0)
    main._LOGIN_FAILS.clear()


def test_review_fixes():
    uid = ou.by_username("lan")["id"]
    ou.totp_set(uid, secret="JBSWY3DPEHPK3PXP", enabled=True)
    ou.totp_set(uid, enabled=False)
    check("totp_set without a secret keeps it", ou.totp_secret(uid) == "JBSWY3DPEHPK3PXP")
    ou.totp_set(uid, secret="", enabled=False, recovery=[], last_step=0)
    check("first_admin_raw is private", not hasattr(ou, "first_admin_raw") and hasattr(ou, "_first_admin_raw"))
    fa = ou.first_admin()
    check("first_admin hides hash, salt and secret",
          not {"password_hash", "salt"} & set(fa) and "secret" not in fa["totp"])
    with mock.patch.object(c, "hash_password", wraps=c.hash_password) as hp:
        ou.verify_login("nobody-here", "some-pass-1")
    check("unknown username still costs a hash", hp.call_count >= 1)
    check("session_user None for an unknown token", org_scope.session_user("nope") is None)


for fn in (test_personal_login_unchanged, test_legacy_session_is_first_admin, test_unbound_session_refused_in_org,
           test_activate_route,
           test_org_login_per_user, test_password_change_scoped, test_first_admin_change_mirrors_auth,
           test_2fa_per_user, test_lock_drops_sessions, test_env_recovery_org, test_env_reset_2fa_org, test_review_fixes):
    fn()

if _fails:
    print(f"\n{len(_fails)} FAILED: {_fails}")
    sys.exit(1)
print("\nall ok")
