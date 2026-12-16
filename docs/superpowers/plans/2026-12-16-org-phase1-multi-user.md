# Organization mode, Phase 1: Multi-user Accounts and Roles. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One CBCC OS install serves many people. An admin creates accounts with three roles (`admin`, `staff`, `viewer`). Each person works in their own brain. Every route is admin-only unless the policy table opens it. The personal mode stays exactly as it is today.

**Architecture:**
- **New modules hold all the logic** (`org_users`, `org_policy`, `org_scope`, `org_quota`, `routes/org.py`, `dashboard/org.js`). `main.py` gets only one-line hooks.
- **The user comes from the session.** Identity rides on `SESSION_META[token]["user_id"]` and is read once in `_auth_guard`. It is placed in a ContextVar (`org_scope.CURRENT`) for the request.
- **Brain access is enforced at one choke point.** Every brain read goes through `main._brain_root` / `_brain_key`, which feature modules also receive via `Deps`. These call `org_scope.resolve_brain`.
- **The MCP hub gets the user from the turn.** It learns the user from `turn_context` (the per-turn key that already exists), never from a request header.

**Tech Stack:** Python 3.12, FastAPI/Starlette, existing `config.py` crypto (`hash_password`, `secrets_store`), `totp.py`, vanilla JS dashboard with `dashboard/i18n/{vi,en}.json`.

**Spec:** `docs/superpowers/specs/2026-12-14-to-chuc-va-lien-ket-don-vi-design.md` (section 5, Phase 1; sections 6–9).

## Global Constraints

- `settings.json["org"]["mode"]` takes one of three values: `"personal"` (default, also when missing), `"organization"`, `"community"`. Personal mode must behave byte-for-byte as before: no policy, no scoping, no new UI.
- **Switching modes.** Changing from personal to organization/community is one-way, unless only one user exists.
- **Account store.** Accounts live in `STATE_DIR/users.json`. Fields: `id, username, display_name, role, password_hash, salt, totp, status ("active"|"locked"), brain, created, last_login, is_editor`.
  - `totp.secret` is encrypted with `secrets_store`, the same way as `auth.totp.secret`.
  - No CCCD, phone number or date of birth is ever stored.
- **Roles.** Exactly three: `admin`, `staff`, `viewer`.
  - `viewer` never chats with the AI and never writes.
  - `staff` never reaches admin pages and never installs packs.
- **Activation codes.** One use only, valid for 72 hours, stored hashed. The admin never sets or sees a user's password.
- **Default deny.** A route missing from the policy table is admin-only.
- **Old sessions.** A session token without `user_id` belongs to the first admin, so nobody is logged out on upgrade.
- **Locking.** Locking an account revokes all of that person's sessions immediately.
- **Brain access for non-admins.** They may use only their own brain (read and write) and `kho-chung` (read; write only when `is_editor`). Anything else gets 403 and a `security_log` entry.
- **AI engines in org mode.**
  - Non-admin turns may use only API-key engines (`aux_engine.API_PROVIDERS`).
  - Subscription CLI engines (Claude Code, Codex, Grok Build, Antigravity) run only for admin.
- **Background runs.** For non-admin users they run at `auto` or `suggest`, never `full`.
- **Repo conventions.**
  - New identifiers are in English. Screen text goes through i18n, with keys in both `vi.json` and `en.json`. Server text uses `localefmt.chu(vi, en)`.
  - No em dashes in UI copy.
  - One `changelog.d/org-multi-user.md` fragment, with `bump: minor`.
  - Never edit `VERSION`/`CHANGELOG*`.
  - Do not quote the repo owner anywhere.
- **Route snapshot.** Any route add must be followed by `python tests/run.py route_table --update`, committed together with the change.
- **Request path.** Always read the path with `duong_dan_router(request)`, never `request.url.path`.
- **Tests.** Each test is a standalone script under `tests/python/`. It sets `JAVIS_STATE_DIR` and `BRAINS_DIR` to temp dirs before `import main`, and runs with `python tests/run.py <name>`.

## Review Focus

1. **Brain spellings.** A staff user passes another user's brain under any spelling: name, absolute path, `path:` prefix, `..`, trailing slash, a symlink inside `BRAINS_DIR`. Each must get 403, not a fallback to some brain. Pinned in Task 4, `test_org_scope.py::test_brain_spellings_denied`.
2. **MCP hub forgery.** A staff chat turn's engine sends a forged `X-Javis-Vault` pointing at another brain, or `X-Javis-Mode: full`. The hub must ignore both for that turn's user. Pinned in Task 5.
3. **Upgrade path.** A personal-mode install upgrades with a live session, then switches to organization. The existing browser stays logged in as admin, and the old `auth` block still works for env recovery. Pinned in Task 2 and Task 9.
4. **Locking mid-session.** A user is locked while a WebSocket chat is open. The next message on `/ws` must be refused, not just new HTTP requests. Pinned in Task 3.
5. **Brain listings.** Listings that walk every brain (`GET /brains`, kanban `_brain_roots`, `/sessions/search`, agents unread) must return only the caller's brains for staff. Pinned in Task 4.

---

### Task 1: Account store and org mode (`server/org_users.py`)

**Files:**
- Create: `server/org_users.py`
- Test: `tests/python/test_org_users.py`

**Interfaces:**
- Produces:
  - `MODES = ("personal","organization","community")`; `ROLES = ("admin","staff","viewer")`
  - `mode(cfg=None) -> str` (reads `settings["org"]["mode"]`, unknown → `"personal"`); `org_active(cfg=None) -> bool` (mode != personal)
  - `enable(mode: str) -> dict`: migrates the owner from `settings["auth"]` into users.json as the first `admin`, with the same hash/salt/totp, `brain` = the current default brain dir name. It creates the empty brain `BRAINS_DIR/kho-chung`, writes the mode and returns the admin user. Calling it again with org users present only changes `mode`.
  - `disable() -> None`: allowed only when exactly one user exists; otherwise raises `OrgError("multiple_users")`.
  - `list_users() -> list[dict]` (without hash, salt or totp secret); `get(user_id) -> dict|None`; `by_username(name) -> dict|None` (case-insensitive)
  - `first_admin() -> dict|None`
  - `create(username, display_name, role) -> tuple[dict, str]`: returns the user and a raw activation code. Status is `active` with an empty password, and the user cannot log in until activated. The personal brain is created from the brain template under `BRAINS_DIR/<safe username>`.
  - `issue_activation(user_id) -> str` (also used for resets); `activate(code, password) -> dict` (code is single-use, 72h, `OrgError("code_invalid")` otherwise)
  - `set_role(user_id, role)`; `lock(user_id)`; `unlock(user_id)`
  - `delete(user_id, archive_days: int) -> None`: moves the brain to `STATE_DIR/org-archive/<id>-<ts>/`
  - Last-admin guard: `set_role`, `lock` and `delete` refuse to remove the last active admin (`OrgError("last_admin")`).
  - `verify_login(username, password) -> dict|None`; `set_password(user_id, password)`; per-user TOTP helpers mirroring `config.totp_*`: `totp_secret(user)`, `totp_set(user_id, ...)`, `totp_use_recovery(user_id, code)`
  - `mark_login(user_id)`
  - `class OrgError(Exception)` carries `.code: str`
- Consumes: `config.hash_password`, `config.read_settings/write_settings`, `secrets_store.encrypt/decrypt`, `main._safe_brain_name`. For brain creation, move or copy the template logic used by `POST /brains/new` into a function both can call. Keep it a one-line call in `main.py`.

- [ ] **Step 1: Write failing tests** in `test_org_users.py`. Each case asserts one behaviour:
  - `test_default_mode_personal`: a fresh state gives `mode()=="personal"`, and `org_active()` is False.
  - `test_enable_migrates_owner`: owner `admin`/`matkhau123` with TOTP enabled. After `enable("organization")`:
    - `verify_login("ADMIN","matkhau123")["role"]=="admin"`;
    - `totp_secret(first_admin())` equals the old secret;
    - `settings["auth"]` is unchanged;
    - the `kho-chung` dir exists.
  - `test_create_and_activate`: `create("lan","Lan","staff")` gives the user and a code. `verify_login("lan", "")` is None. `activate(code,"pw12345678")` succeeds. A second `activate(code, ...)` raises `code_invalid`. A code older than 72h raises `code_invalid` (patch `time.time`).
  - `test_codes_stored_hashed`: the raw code string is absent from `users.json` bytes.
  - `test_totp_secret_encrypted`: the raw TOTP secret is absent from `users.json` bytes.
  - `test_last_admin_guard`: `lock`, `set_role(…,"staff")` and `delete` on the only admin each raise `last_admin`.
  - `test_disable_only_single_user`: with 2 users, `disable()` raises `multiple_users`.
  - `test_no_personal_fields`: `create` rejects keys other than username/display_name/role (signature only).
  - `test_delete_archives_brain`: after delete, the brain dir is moved under `org-archive`, and the user is gone from `list_users()`.
- [ ] **Step 2:** Run `python tests/run.py org_users`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `server/org_users.py`.**
  - Write `users.json` atomically (tmp + `os.replace`) under a module `threading.Lock`.
  - Store activation codes as `{hash, salt, expires, user_id}` in `users.json["codes"]`.
- [ ] **Step 4:** Run `python tests/run.py org_users`. Expected: PASS.
- [ ] **Step 5: Commit** with the message `org: account store, activation codes, mode switch`.

### Task 2: Sessions bound to a user; login and activation

**Files:**
- Modify: `server/config.py` (session helpers), `server/main.py` (`/auth/login`, `/auth/password`, 2FA routes, `_new_login_session`, `/auth/status`; add `POST /auth/activate` and `GET /auth/me`)
- Test: `tests/python/test_org_sessions.py`

**Interfaces:**
- Consumes: Task 1 `org_users.*`.
- Produces:
  - `config.new_session(ip="", ua="", remember=True, user_id="") -> str` (stores `SESSION_META[t]["user_id"]`; `.sessions.json` keeps `{token: ts}`)
  - `config.session_user_id(token) -> str`: returns `""` if missing. In org mode, a missing id maps to `org_users.first_admin()["id"]` (done in `org_scope`, not in config)
  - `config.drop_user_sessions(user_id, keep="") -> int`
  - `GET /auth/me` returns `{"mode", "user": {"id","username","display_name","role","is_editor"} | null}`. In personal mode `user` is null.
  - `POST /auth/activate` (public) takes form `code, password`, sets the password and returns `{"ok":true}`. Rate-limited with the same `_LOGIN_FAILS` helper as login.
- Behaviour in org mode:
  - `/auth/login` checks `org_users.verify_login` plus that user's TOTP. A locked user gets the same generic error as a wrong password.
  - `/auth/password` changes the caller's own password and calls `drop_user_sessions(caller, keep=new)` instead of `clear_sessions()`.
  - 2FA routes act on the caller's own TOTP.
  - `provision_admin_from_env` / `restore_admin_from_env` keep writing `settings["auth"]`. In org mode they also reset the first admin's password in `users.json`.
  - Personal mode: every one of these routes is unchanged.

- [ ] **Step 1: Write failing tests:**
  - `test_personal_login_unchanged`: the existing flow passes, and `/auth/me` gives `user is None`.
  - `test_org_login_per_user`: two users exist. Logging in as `lan` and calling `/auth/me` returns role `staff`. A wrong password and a locked user both return the same 401 body.
  - `test_legacy_session_is_first_admin`: create a session in personal mode, enable org, then `/auth/me` with the old cookie returns the admin.
  - `test_password_change_scoped`: when lan changes password, the admin session stays valid and lan's other session is dropped.
  - `test_activate_route`: activating twice gives 400 on the second call, and the response never echoes the password.
  - `test_env_recovery_org`: `JAVIS_ADMIN_PASSWORD` change → the first admin can log in with the new password.
- [ ] **Step 2:** Run `python tests/run.py org_sessions`. Expected: FAIL.
- [ ] **Step 3: Implement** with minimal edits to the named routes. Branch on `org_users.org_active()`.
- [ ] **Step 4:** Run `python tests/run.py org_sessions`, then `2fa_totp`, `admin_env_password`, `security`. Expected: all PASS.
- [ ] **Step 5:** Run `python tests/run.py route_table --update` and commit the result with the message `org: sessions carry the user; per-user login, 2FA, activation`.

### Task 3: Route policy and the auth gate (`server/org_policy.py`)

**Files:**
- Create: `server/org_policy.py`, `tests/python/org_open_routes.json` (snapshot)
- Modify: `server/main.py` (`_auth_guard`: one call; `/ws`, `/ws/terminal`, `/ws/voice-live` checks: one call each)
- Test: `tests/python/test_org_policy.py`

**Interfaces:**
- Produces:
  - `LEVELS = ("public","viewer","self","admin")`
  - `POLICY: list[tuple[str, str, str]]`: entries are `(method or "*", path pattern, level)`. A pattern is an exact path or a prefix ending in `/` or `*`. Only routes NOT admin-only are listed; anything missing is admin-only.
  - `level_for(method, path) -> str`
  - `allowed(role, level) -> bool`: admin is allowed anything. `staff` is allowed `self`/`viewer`. `viewer` is allowed `viewer` only.
  - `check(request) -> JSONResponse | None`: called by `_auth_guard` after authentication when `org_active()`. It sets `request.state.org_user` and `org_scope.CURRENT`, and returns 403 `{"error":"forbidden"}` plus a `security_log` entry `org_denied` (user, path) when not allowed.
  - `ws_allowed(ws, path) -> bool` (same rule for the three sockets)
- Initial open set (ruling, edit only with review):
  - **`self`** (staff and admin):
    - chat: `/chat`, `/chat/*`, `/ws`, `/sessions*`, `/projects*`
    - files and memory: `/files/*`, `/memory/*`, `/reflect`
    - work: `/my-tasks*`, `/reminders*`, `/kanban*` (own brain only, via Task 4)
    - account and profile: `/auth/me`, `/auth/password`, `/auth/2fa/*`, `/auth/logout`, `/auth/sessions/revoke`, `/brains` (filtered list)
    - store and settings view: `GET /packs*` (read-only), `GET /settings/ui` (theme/lang only, if it exists; otherwise none)
  - **`viewer`:** `GET /files/list`, `GET /files/read`, `GET /files/search`, `GET /brains`, `/auth/me`, `/auth/logout`, `/auth/password`, `/auth/2fa/*`
  - **admin only:** everything else, including `/ws/terminal`, `/ws/voice-live`, `/auth/tokens*`, `/settings*`, `/plugins*`, `/mcp*`, `/packs/install*`, `/brains/new|delete|default|export|import`, `/backup*`, `/org/*`.
  - **API tokens** (`_token_ok`): in org mode they act as the first admin, and only admins can mint them, since `/auth/tokens*` is admin-only.
- Every existing `_AUTH_PUBLIC_*` path stays `public` and never reaches `check`.

- [ ] **Step 1: Write failing tests:**
  - `test_personal_mode_no_policy`: in personal mode, a session reaches `/settings` as before.
  - `test_default_deny`: for every route from `_paths.moi_duong_dan(main.app)` that `level_for` maps to `admin`, a staff session gets 403. A generated loop over GET routes without path params is enough.
  - `test_viewer_no_chat_no_write`: a viewer gets 403 on `POST /chat`, `POST /files/write`, `/ws`.
  - `test_staff_no_admin_pages`: a staff user gets 403 on `/settings`, `/plugins`, `POST /packs/install`, `/ws/terminal`.
  - `test_open_routes_snapshot`: the sorted list of `(method, path)` from the app where `level_for != "admin"` equals `org_open_routes.json`. Update with `--update`, the same pattern as `test_route_table`.
  - `test_lock_closes_ws`: lock lan while `/ws` is connected, then the next send is closed with 1008. Re-check `valid_session` and user status on each received message in `_chat_socket` through `org_policy.ws_allowed`.
  - `test_denied_is_logged`: a 403 appends an `org_denied` event with `user` set.
- [ ] **Step 2:** Run `python tests/run.py org_policy`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `_auth_guard`, a single line after a valid session: `deny = org_policy.check(request); if deny: return deny`.
- [ ] **Step 4:** Run `python tests/run.py org_policy`, then `security`, `route_table`. Expected: PASS.
- [ ] **Step 5: Commit** with the message `org: default-deny route policy for staff and viewer`.

### Task 4: Brain scoping (`server/org_scope.py`)

**Files:**
- Create: `server/org_scope.py`
- Modify:
  - `server/main.py`: `_brain_root`, `_brain_key`, `_brain_keys`, and `_list_brains_sync` each get a one-line hook. Add an exception handler for `BrainDenied` that returns 403.
  - `/brains/{brain_name}/{path:path}`: one-line check.
  - `server/tasks.py`: `_brain_roots` filtered through `org_scope.visible_roots`.
- Test: `tests/python/test_org_scope.py`

**Interfaces:**
- Consumes: Task 3 sets `CURRENT`.
- Produces:
  - `CURRENT: ContextVar[dict|None]`: the user dict for the request or turn. None means personal mode or system.
  - `class BrainDenied(Exception)`
  - `resolve_brain(user: dict|None, requested: str, *, write: bool=False) -> str`: returns an absolute dir.
    - `user is None` returns the old behaviour unchanged.
    - `""`/`"brain"` returns the user's own brain.
    - The requested value is resolved to a realpath. The result must equal the own brain realpath, or `kho-chung` (`write` only if admin or `is_editor`), or anything when admin.
    - Any other value raises `BrainDenied` and logs `org_brain_denied`.
  - `visible_roots(roots: list[str]) -> list[str]`
  - `KHO = "kho-chung"`
- `_brain_root(brain)` becomes `org_scope.resolve_brain(org_scope.CURRENT.get(), brain)` when a user is set, else the existing body. Write intent: routes under `POST /files/*`, `/memory/edit`, `/reflect` pass `write=True` through a small wrapper `_brain_root_w`. List the routes changed in the commit message.

- [ ] **Step 1: Write failing tests:**
  - `test_own_brain_ok`: lan reads and writes files in her own brain.
  - `test_brain_spellings_denied`: lan requests `minh`'s brain as `"minh"`, as the absolute path, as `"path:"+abs`, as `abs+"/"`, as `BRAINS_DIR/lan/../minh`, and through a symlink `BRAINS_DIR/lan/link -> ../minh`. Each gives 403, and no file of minh is returned.
  - `test_kho_chung_read_only_for_staff`: read gives 200; `POST /files/write` gives 403. After `is_editor=True`, the write gives 200.
  - `test_listings_filtered`: `GET /brains` as lan lists only lan's brain and kho-chung. `/kanban` and `/sessions/search` show none of minh's rows.
  - `test_admin_unrestricted`: admin reads minh's brain and gets 200.
  - `test_personal_unchanged`: personal mode keeps the old `_brain_root` fallback behaviour (existing tests `files_*` pass).
  - `test_generated_brain_routes`: for every GET route whose handler has a `brain` parameter (introspect `route.dependant.query_params`), calling it as lan with `brain=<minh abs path>` returns 403 or 404, never 200 with content from minh.
- [ ] **Step 2:** Run `python tests/run.py org_scope`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `python tests/run.py org_scope`, then the existing `files`, `memory`, `kanban`, `reminders`, `loops` tests, then `--py` on one shard. Expected: PASS.
- [ ] **Step 5: Commit** with the message `org: per-user brain scoping at the brain resolver`.

### Task 5: MCP hub and engines follow the turn's user

**Files:**
- Modify:
  - `server/turn_context.py`: add keys `user_id`, `role`, documented in the module docstring.
  - The host place that builds the dashboard turn dict: it sets `user_id`/`role` from `org_scope.CURRENT`.
  - `server/mcp_hub.py`:
    - `handle_http`: after `turn_context.bind`, call `org_scope.bind_turn_user()`.
    - `resolve_vault`: one-line check through `org_scope.resolve_brain`.
    - The mode header is capped for non-admin.
    - Chat engine selection: refuse subscription engines for non-admin.
- Test: `tests/python/test_org_hub.py`

**Interfaces:**
- Produces:
  - `org_scope.bind_turn_user() -> None`: reads `turn_context.current()` and sets `CURRENT` from `org_users.get(user_id)` (a locked or missing user binds nobody and the call is refused).
  - `org_scope.cap_mode(mode: str) -> str`: non-admin `full` becomes `auto`.
  - `org_scope.engine_allowed(engine: str) -> bool`: non-admin is allowed only engines in `aux_engine.API_PROVIDERS`.
- Rules:
  - A hub call with no turn key in org mode is treated as admin only when it comes from an admin-run CLI engine. It already carries the hub Bearer; behaviour is unchanged.
  - A call whose turn key maps to a non-admin user:
    - the vault is forced into allowed brains;
    - `x-javis-mode` is capped;
    - `OWNER_ONLY_TOOLS` are hidden;
    - the tool allowlist is intersected with Task 6 connector permissions.
- Background runs (loops, kanban workers) started by a non-admin store `owner_user_id` in their existing record. They bind `CURRENT` when they run, with mode capped to `auto`/`suggest`.

- [ ] **Step 1: Write failing tests:**
  - `test_forged_vault_ignored`: lan's turn key plus `X-Javis-Vault: <minh brain>` makes `javis_read_file` fail with a denied error.
  - `test_forged_mode_capped`: lan's turn plus `X-Javis-Mode: full` yields the effective mode `auto`.
  - `test_owner_only_hidden_for_staff`: `tools/list` for lan's turn contains no `javis_memory`.
  - `test_subscription_engine_refused`: lan `POST /chat` with engine `claude-code` returns a clear refusal through `localefmt.chu`. Engine `openrouter` is accepted (fake engine env).
  - `test_admin_turn_unchanged`: the admin turn keeps vault and mode as sent.
  - `test_loop_runs_as_owner`: a loop saved by lan with mode `full` runs with `auto`.
- [ ] **Step 2:** Run `python tests/run.py org_hub`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `python tests/run.py org_hub`, then the existing `mcp_hub*` tests. Expected: PASS.
- [ ] **Step 5: Commit** with the message `org: hub and engines take the user from the turn, never from headers`.

### Task 6: Connector permissions and AI quotas

**Files:**
- Create: `server/org_quota.py`
- Modify:
  - `server/mcp_hub.py`: tool filter, one call.
  - The chat entry points (`POST /chat`, `_chat_socket` turn start): a quota check, one call each.
- Test: `tests/python/test_org_quota.py`

**Interfaces:**
- Produces:
  - Connector access lives in `settings["org"]["connectors"][<connector id>] = {"who": "admin"|"staff"|"users", "users": [ids], "max_mode": "suggest"|"auto"}`. Default when missing: `"admin"`.
  - `org_scope.allowed_tools(user, tools: list[dict]) -> list[dict]` keeps the built-in brain tools and drops tools from connectors the user may not use. The connector id comes from the hub's existing tool source metadata. If the hub does not carry it, add it at tool registration in a minimal way and note that in the commit.
  - `org_quota.check_and_count(user) -> tuple[bool, int]` returns (allowed, turns left today).
    - The limit is `users.json` `quota_turns_per_day`, falling back to `settings["org"]["quota_turns_per_day"]` (default `100`). `0` means unlimited.
    - Admin is never limited.
    - Counters are kept in `STATE_DIR/org_usage.json`, keyed by local date (`Asia/Ho_Chi_Minh`).
  - When the quota is used up, chat returns a visible message: `localefmt.chu("Bạn đã dùng hết lượt AI hôm nay ({n} lượt). Hạn mức đặt lại lúc 0 giờ. Nhờ quản trị tăng hạn mức nếu cần.", "You have used today's AI turns ({n}). The limit resets at midnight. Ask your admin to raise it if needed.")`. Never stop silently.

- [ ] **Step 1: Write failing tests:**
  - `test_connector_default_admin_only`: tools of a fake connector are absent for lan and present for admin.
  - `test_connector_users_list`: `who:"users", users:[lan]` makes the tool visible to lan only.
  - `test_quota_blocks_with_message`: limit 2, the third chat returns the message, and no engine is called.
  - `test_quota_resets_next_day`: patch the date to the next day and the turn is allowed again.
  - `test_admin_unlimited`.
- [ ] **Step 2:** Run `python tests/run.py org_quota`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `python tests/run.py org_quota`. Expected: PASS.
- [ ] **Step 5: Commit** with the message `org: per-connector access and daily AI turn limits`.

### Task 7: Admin API (`server/routes/org.py`)

**Files:**
- Create: `server/routes/org.py`, registered from `main.py` with one `register(app, Deps(...))` line in the style of the other feature modules.
- Test: `tests/python/test_org_routes.py`

**Interfaces:**
- Consumes: Tasks 1, 2 and 6.
- Produces (all admin-only by default deny; every mutation logs a `security_log` event `org_<action>` with `user` = caller):
  - Mode: `GET /org/state` returns `{mode, users_count, quota_default}`; `POST /org/mode` takes form `mode`.
  - Users: `GET /org/users`; `POST /org/users` takes form `username, display_name, role` and returns `{user, code}` (the code is shown once).
  - Account actions:
    - `POST /org/users/{id}/reset` returns `{code}`;
    - `/org/users/{id}/lock` and `/org/users/{id}/unlock`;
    - `/org/users/{id}/role` takes form `role`;
    - `/org/users/{id}/editor` takes form `on`;
    - `/org/users/{id}/quota` takes form `turns`;
    - `/org/users/{id}/delete`.
  - Connectors: `GET /org/connectors` and `POST /org/connectors/{id}` take form `who, users, max_mode`.
  - Usage: `GET /org/usage` returns per-user metadata only: last login, number of sessions, turns today. It never includes conversation content.
  - Log: `GET /auth/security` accepts an optional `user` query filter.
- Errors map `OrgError.code` to HTTP 400 `{"error": code}`.

- [ ] **Step 1: Write failing tests** for each route. Each test checks the happy path, the 403 for staff, the logged event, and that `GET /org/usage` contains no message text.
- [ ] **Step 2:** Run `python tests/run.py org_routes`. Expected: FAIL.
- [ ] **Step 3: Implement**, then run `route_table --update`.
- [ ] **Step 4:** Run `python tests/run.py org_routes`, then `route_table`. Expected: PASS.
- [ ] **Step 5: Commit** with the message `org: admin API for users, connectors, usage`.

### Task 8: Dashboard: Organization page, activation, role-aware rail

**Files:**
- Create: `dashboard/org.js`
- Modify:
  - `dashboard/console.js`: `RAIL_ITEMS`, `RAIL_GROUPS` (`he_thong`), `VIEW_META`, `renderPage`, `NHOM_TRANG`, and a rail filter by role from `/auth/me`.
  - `dashboard/index.html`: lazy group `org`.
  - The login view: an "Activate account" form that posts to `/auth/activate`.
  - `dashboard/i18n/vi.json`, `en.json`.
- Test: `tests/js/test_org_rail.mjs`, plus the existing `tests/js/test_i18n.mjs`.

**Interfaces:**
- Consumes: `/auth/me`, `/org/*` from Task 7.
- Page id `org`. The rail entry is visible to admins only, and only when mode is not personal. The "Bật chế độ tổ chức" card is visible on the Account page in personal mode.
- Rail filter: `staff` sees `home, chat, files, tasks, conversations, account, packs` (packs read-only, install buttons hidden). `viewer` sees `home, files, account`. Hiding is UX only; the server policy is the real gate.
- The page has five sections:
  - **Người dùng:** a table of name, role, status and last login, with buttons Tạo, Khoá/Mở, Phát mã đặt lại, Đổi vai trò, Biên tập kho chung, Xoá. Generated codes are shown once with a copy button.
  - **Hạn mức AI:** a default plus per-user overrides.
  - **Kết nối:** who may use each connector.
  - **Chế độ:** the current mode; turning it off is disabled when there is more than one user.
  - **Nhật ký:** the security log filtered by user.
- Follow `docs/dev/design-style.md`: explanations go in (i) buttons, and the body does not repeat the title.
- New i18n keys use the prefix `org.`, plus `page.org.label` / `page.org.sub`. Vietnamese labels: Tổ chức; Người dùng; Quản trị; Cán bộ; Chỉ xem; Đang hoạt động; Đã khoá; Mã kích hoạt (dùng một lần, hết hạn sau 72 giờ); Hạn mức AI mỗi ngày; Ai được dùng; Kích hoạt tài khoản.

- [ ] **Step 1: Write failing JS test** `test_org_rail.mjs`: given role `staff`, the rail filter function `orgRailFilter(items, me)` (exported from `org.js` on `window.JavisOrg`) returns exactly the staff list above. For `viewer` it returns the viewer list. For personal mode (`me.user == null`) it returns the items unchanged.
- [ ] **Step 2:** Run `node tests/js/test_org_rail.mjs`. Expected: FAIL.
- [ ] **Step 3: Implement** the page, the activation form, the rail filter and the i18n keys in both languages.
- [ ] **Step 4:** Run `node tests/js/test_org_rail.mjs` and `node tests/js/test_i18n.mjs`. Expected: PASS.
- [ ] **Step 5:** Manual check with `/run` or Playwright at 390px: admin creates lan, opens the activation form in a fresh context, logs in as lan, and sees only the staff rail. Save screenshots in the PR.
- [ ] **Step 6: Commit** with the message `org: Organization page, account activation, role-aware rail`.

### Task 9: End-to-end isolation, upgrade test, changelog

**Files:**
- Create: `tests/python/test_org_e2e.py`, `changelog.d/org-multi-user.md`
- Modify: `docs/` user guide if one exists for accounts. Add a short section on organization mode; do not touch CLAUDE.md, which has a token budget.

- [ ] **Step 1: Write the e2e test:**
  - A personal install with a live cookie and a chat session switches to organization. The old cookie is the admin, and the old sessions are listed.
  - The admin creates lan (staff) and huong (viewer), and both activate.
  - lan chats through a fake API engine and writes a file. huong cannot chat.
  - lan cannot list, read or search the admin's files, sessions, tasks or reminders through any route in Tasks 3 to 5.
  - The admin locks lan, and lan's next request returns 401.
  - `users.json` contains no plaintext password, code or TOTP secret.
- [ ] **Step 2:** Run `python tests/run.py org_e2e`. Expected: PASS. Fix the owning task's code if it fails.
- [ ] **Step 3: Write the fragment.** `changelog.d/org-multi-user.md` uses `bump: minor` and the title `Organization mode: multiple users and roles`. The vi section is `### Thêm mới` and the en section is `### Added`, with the same bullets: org mode, three roles, activation codes, private brains, default-deny, AI limits, connector access. Validate with `python tools/release.py check`.
- [ ] **Step 4:** Run the full suite `python tests/run.py --py --jobs 4` and the JS tests. Expected: no new failures compared with `main`, and the failures that already exist on `main` are listed in the PR.
- [ ] **Step 5: Commit** with the message `org: end-to-end isolation test, changelog`.

## Rulings made while planning (owner to check)

1. **The policy table lists only non-admin routes.** Everything else is admin-only. A snapshot of the open list stands in for "every route has a row". The protection is the same and the table is far smaller. *Cost if wrong:* add rows later; behaviour unchanged.
2. **Isolation comes from the brain, not new owner columns.** Chat sessions, Kanban, reminders and loops are already keyed by brain. Scoping the brain isolates them, so `owner_user_id` is added only where no brain key exists (background runs, chat jobs). *Cost if wrong:* add columns in a later task.
3. **`kho-chung` is created empty in Phase 1.** It is readable by all users and writable by admin or editors. Proposals and approval flow wait for Phase 2. *Cost if wrong:* none; Phase 2 builds on it.
4. **Initial staff/viewer open routes** are as listed in Task 3. The terminal, voice-live, settings, plugins, tokens and backups pages are admin-only. *Cost if wrong:* one row each to open later.
5. **API tokens in org mode act as the admin**, and only admins can mint them. *Cost if wrong:* per-user tokens later.
6. **The default AI quota is 100 turns per person per day**, editable by the admin. *Cost if wrong:* change one number.
