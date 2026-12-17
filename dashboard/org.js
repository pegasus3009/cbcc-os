/* Organization page (Organization mode, Phase 1): accounts, AI limits, connector access, the mode, the security log.
 *
 * Built like packs.js: console.js draws the frame and calls window.JavisOrg.render(el). The file loads lazily (group
 * "org" in index.html) for an admin on this page, and for a staff or viewer account at start-up, because the rail
 * filter below lives here.
 *
 * Hiding pages from the rail is UX only. server/org_policy.py is the real gate: every /org/* route is admin-only there.
 *
 * Activation codes: the raw code exists only in the answer of create and reset. It is shown once, with a copy button,
 * and kept in no storage of the browser; leaving or redrawing the page drops it.
 */
(function () {
  "use strict";

  // ---- Rail by role ----
  // The pages each role sees. An admin sees everything; personal mode (no account) is untouched.
  const ROLE_PAGES = {
    staff: ["home", "chat", "files", "tasks", "conversations", "account", "packs"],
    viewer: ["home", "files", "account"],
  };

  // `me` is the answer of GET /auth/me: {mode, user: {id, username, display_name, role, is_editor} | null}.
  function orgRailFilter(items, me) {
    if (!me || !me.user) return items;
    const role = String(me.user.role || "");
    if (role === "admin") return items;
    const allow = ROLE_PAGES[role] || ["account"];
    return items.filter((i) => i && allow.indexOf(i.id) >= 0);
  }

  // ---- Shared bits ----
  const esc = (s) => (s == null ? "" : String(s))
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  function ic(name, opt) { return (typeof window !== "undefined" && window.ic) ? window.ic(name, opt) : ""; }
  function t(key, vars) { return (typeof window !== "undefined" && window.t) ? window.t(key, vars) : key; }
  // A key built from a fixed prefix and a value (org.role.staff); every such key is in vi.json and en.json.
  function tk(prefix, value) { const key = prefix + value; return t(key); }
  function infoBtn() { const J = window.JavisInfo; return J ? J.btn(t("info.more")) : ""; }
  function infoBody(html) { const J = window.JavisInfo; return J ? J.body(html) : '<div class="info-body">' + html + "</div>"; }

  const ERR_CODES = ["username_invalid", "username_taken", "brain_exists", "role_invalid", "last_admin", "not_found",
    "quota_invalid", "multiple_users", "no_owner", "bad_mode", "connector_invalid"];
  function errText(code) {
    return ERR_CODES.indexOf(code) >= 0 ? tk("org.err.", code) : t("org.err.generic");
  }

  async function getJson(url) {
    const r = await fetch(url);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d && d.error ? errText(d.error) : t("org.err.generic"));
    return d;
  }
  // POST a form. Resolves to the JSON answer; rejects with a readable message.
  async function post(url, fields) {
    const fd = new FormData();
    Object.keys(fields || {}).forEach((k) => fd.append(k, fields[k] == null ? "" : String(fields[k])));
    let r;
    try { r = await fetch(url, { method: "POST", body: fd }); } catch (e) { throw new Error(t("cs.ch_net_err")); }
    const d = await r.json().catch(() => ({}));
    if (!r.ok || (d && d.error)) throw new Error(errText(d && d.error));
    return d;
  }

  const ROLES = ["admin", "staff", "viewer"];
  const roleLabel = (r) => (ROLES.indexOf(r) >= 0 ? tk("org.role.", r) : String(r || ""));
  const statusLabel = (s) => t(s === "locked" ? "org.status.locked" : "org.status.active");
  const LOC = () => (window.JavisI18n && window.JavisI18n.locale()) || "vi-VN";
  function when(ts) {
    const n = Number(ts || 0);
    if (!n) return t("org.never");
    try { return new Date(n * 1000).toLocaleString(LOC(), { dateStyle: "short", timeStyle: "short" }); }
    catch (e) { return new Date(n * 1000).toISOString(); }
  }
  const nameOf = (u) => (u.display_name && u.display_name !== u.username ? u.display_name : u.username) || "?";

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* older browser: fall through */ }
    const ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    return ok;
  }

  // A one-time code, shown in the users section until the page is redrawn. Never stored.
  function codeBox(host, user, code) {
    host.hidden = false;
    host.innerHTML = '<div class="org-code">'
      + '<div class="org-code-lbl">' + esc(t("org.code_label")) + ' · <b>' + esc(nameOf(user)) + '</b></div>'
      + '<div class="org-code-row"><code class="org-code-val">' + esc(code) + '</code>'
      + '<button type="button" class="gcard-btn" data-org-copy>' + ic("copy") + ' ' + esc(t("org.copy")) + '</button>'
      + '<button type="button" class="gcard-btn ghost org-icon-btn" data-org-code-close aria-label="' + esc(t("common.close")) + '" title="' + esc(t("common.close")) + '">' + ic("x") + '</button></div>'
      + '<div class="gcard-meta" data-org-copy-st></div></div>';
    host.querySelector("[data-org-copy]").onclick = async () => {
      const ok = await copyText(code);
      host.querySelector("[data-org-copy-st]").textContent = t(ok ? "org.copied" : "org.copy_failed");
    };
    host.querySelector("[data-org-code-close]").onclick = () => { host.innerHTML = ""; host.hidden = true; };
  }

  function confirmBox(text) {
    return typeof window.confirm === "function" ? window.confirm(text) : true;
  }

  // ---- The page ----
  let _el = null;
  let _logUser = "";

  async function render(el) {
    _el = el;
    el.innerHTML = '<div class="pg-loading pg-page">' + esc(t("common.loading")) + '</div>';
    let state, users, usage, conns;
    try {
      [state, users, usage, conns] = await Promise.all([
        getJson("/org/state"), getJson("/org/users"), getJson("/org/usage"), getJson("/org/connectors")]);
    } catch (e) {
      if (_el !== el) return;
      el.innerHTML = '<div class="cview-placeholder">' + esc(e.message || t("org.err.generic")) + '</div>';
      return;
    }
    if (_el !== el) return;
    const list = (users && users.users) || [];
    const usageBy = {};
    ((usage && usage.users) || []).forEach((u) => { usageBy[u.id] = u; });
    el.innerHTML = '<div class="org-page">'
      + usersSection(list)
      + quotaSection(state, list, usageBy)
      + connectorsSection(conns, list)
      + modeSection(state)
      + logSection(list)
      + '</div>';
    wireUsers(el, list);
    wireQuota(el);
    wireConnectors(el);
    wireMode(el, state);
    wireLog(el, list);
  }

  // A section: its title with the (i) button, then the explanation already folded by infoBody(), then the body.
  function section(id, title, info, inner) {
    return '<div class="cview-section org-sec" id="' + id + '">'
      + '<h3>' + esc(title) + (info ? infoBtn() : "") + '</h3>'
      + (info || "")
      + inner + '</div>';
  }

  // -- Users --
  function usersSection(list) {
    const roleOpts = (cur) => ROLES.map((r) => '<option value="' + r + '"' + (r === cur ? " selected" : "") + '>' + esc(roleLabel(r)) + '</option>').join("");
    const rows = list.map((u) => {
      const locked = u.status === "locked";
      return '<tr class="org-u" data-uid="' + esc(u.id) + '">'
        + '<td class="org-u-name"><b>' + esc(nameOf(u)) + '</b>' + (nameOf(u) !== u.username ? '<span class="org-sub">' + esc(u.username) + '</span>' : "") + '</td>'
        + '<td data-l="' + esc(t("org.col.role")) + '"><span class="org-badge org-role-' + esc(u.role) + '">' + esc(roleLabel(u.role)) + '</span></td>'
        + '<td data-l="' + esc(t("org.col.status")) + '"><span class="org-badge ' + (locked ? "org-st-locked" : "org-st-active") + '">' + esc(statusLabel(u.status)) + '</span>'
        + (u.has_password ? "" : ' <span class="org-badge">' + esc(t("org.not_activated")) + '</span>') + '</td>'
        + '<td data-l="' + esc(t("org.col.last_login")) + '">' + esc(when(u.last_login)) + '</td>'
        + '<td><div class="org-u-act">'
        + '<button type="button" class="gcard-btn ghost" data-act="' + (locked ? "unlock" : "lock") + '">' + ic("lock") + ' ' + esc(t(locked ? "org.unlock" : "org.lock")) + '</button>'
        + '<button type="button" class="gcard-btn ghost" data-act="reset">' + ic("key-round") + ' ' + esc(t("org.reset")) + '</button>'
        + '<label class="org-inline"><span>' + esc(t("org.change_role")) + '</span><select class="js-input" data-act="role" aria-label="' + esc(t("org.change_role")) + '">' + roleOpts(u.role) + '</select></label>'
        + '<label class="org-inline org-check"><input type="checkbox" data-act="editor"' + (u.is_editor ? " checked" : "") + '><span>' + esc(t("org.editor")) + '</span></label>'
        + '<button type="button" class="gcard-btn ghost org-danger" data-act="delete">' + ic("trash-2") + ' ' + esc(t("org.delete")) + '</button>'
        + '</div></td></tr>';
    }).join("");
    const create = '<div class="gcard org-create" id="orgCreate" hidden>'
      + '<form class="org-form" onsubmit="return false">'
      + '<label class="js-lbl" for="orgNewUser">' + esc(t("org.username")) + '</label>'
      + '<input class="js-input" id="orgNewUser" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="' + esc(t("org.username_ph")) + '">'
      + '<label class="js-lbl" for="orgNewName">' + esc(t("org.display_name")) + '</label>'
      + '<input class="js-input" id="orgNewName" autocomplete="off">'
      + '<label class="js-lbl" for="orgNewRole">' + esc(t("org.col.role")) + '</label>'
      + '<select class="js-input" id="orgNewRole">' + roleOpts("staff") + '</select>'
      + '<div class="js-actions"><button type="button" class="gcard-btn" id="orgNewGo">' + esc(t("org.create")) + '</button>'
      + '<button type="button" class="gcard-btn ghost" id="orgNewCancel">' + esc(t("common.cancel")) + '</button></div>'
      + '<div class="gcard-meta" id="orgNewSt"></div></form></div>';
    const head = '<div class="org-bar"><button type="button" class="gcard-btn" id="orgAdd">' + ic("user-plus") + ' ' + esc(t("org.create")) + '</button></div>';
    return section("orgUsers", t("org.users"), infoBody(esc(t("org.users_info"))),
      head + create + '<div id="orgCode" hidden></div>'
      + '<div class="gcard org-card"><table class="org-table"><thead><tr>'
      + '<th>' + esc(t("org.col.name")) + '</th><th>' + esc(t("org.col.role")) + '</th><th>' + esc(t("org.col.status")) + '</th>'
      + '<th>' + esc(t("org.col.last_login")) + '</th><th aria-label="' + esc(t("org.col.actions")) + '"></th></tr></thead>'
      + '<tbody>' + rows + '</tbody></table><div class="gcard-meta" id="orgUsersSt"></div></div>');
  }

  function wireUsers(el, list) {
    const box = el.querySelector("#orgCreate");
    const codeHost = el.querySelector("#orgCode");
    const st = el.querySelector("#orgUsersSt");
    el.querySelector("#orgAdd").onclick = () => { box.hidden = false; el.querySelector("#orgNewUser").focus(); };
    el.querySelector("#orgNewCancel").onclick = () => { box.hidden = true; };
    el.querySelector("#orgNewGo").onclick = async () => {
      const nst = el.querySelector("#orgNewSt");
      nst.textContent = "";
      try {
        const d = await post("/org/users", { username: el.querySelector("#orgNewUser").value.trim(),
          display_name: el.querySelector("#orgNewName").value.trim(), role: el.querySelector("#orgNewRole").value });
        await render(el);
        const host = el.querySelector("#orgCode");
        if (host) codeBox(host, d.user, d.code);
      } catch (e) { nst.textContent = e.message; }
    };
    el.querySelectorAll("tr.org-u").forEach((tr) => {
      const id = tr.dataset.uid;
      const u = list.find((x) => x.id === id) || {};
      const run = async (fn) => {
        st.textContent = "";
        try { await fn(); } catch (e) { st.textContent = nameOf(u) + ": " + e.message; }
      };
      tr.querySelectorAll("button[data-act]").forEach((b) => {
        b.onclick = () => run(async () => {
          const act = b.dataset.act;
          if (act === "lock" || act === "unlock") {
            await post("/org/users/" + encodeURIComponent(id) + "/" + act, {});
            return render(el);
          }
          if (act === "reset") {
            if (!confirmBox(t("org.reset_confirm", { name: nameOf(u) }))) return;
            const d = await post("/org/users/" + encodeURIComponent(id) + "/reset", {});
            codeBox(codeHost, u, d.code);
            return;
          }
          if (act === "delete") {
            if (!confirmBox(t("org.delete_confirm", { name: nameOf(u) }))) return;
            await post("/org/users/" + encodeURIComponent(id) + "/delete", {});
            return render(el);
          }
        });
      });
      const sel = tr.querySelector('select[data-act="role"]');
      sel.onchange = () => run(async () => {
        try { await post("/org/users/" + encodeURIComponent(id) + "/role", { role: sel.value }); }
        catch (e) { sel.value = u.role; throw e; }
        return render(el);
      });
      const chk = tr.querySelector('input[data-act="editor"]');
      chk.onchange = () => run(async () => {
        try { await post("/org/users/" + encodeURIComponent(id) + "/editor", { on: chk.checked ? "1" : "0" }); }
        catch (e) { chk.checked = !chk.checked; throw e; }
      });
    });
  }

  // -- AI limits --
  function quotaSection(state, list, usageBy) {
    const def = Number((state && state.quota_default) || 0);
    // An admin's turns are never limited (org_quota), so only staff and viewers get a row.
    const rows = list.filter((u) => u.role !== "admin").map((u) => {
      const us = usageBy[u.id] || {};
      const own = u.quota_turns_per_day;
      const lim = Number(us.quota || 0);
      return '<div class="sec-row org-q" data-uid="' + esc(u.id) + '">'
        + '<span class="org-q-name"><b>' + esc(nameOf(u)) + '</b><span class="org-sub">'
        + esc(t("org.quota_used", { n: Number(us.turns_today || 0), max: lim ? String(lim) : t("org.quota_unlimited") })) + '</span></span>'
        + '<span class="org-line"><input class="js-input org-num" type="number" min="0" step="1" inputmode="numeric" value="' + (own == null ? "" : esc(own))
        + '" placeholder="' + esc(t("org.quota_default_ph")) + '" aria-label="' + esc(t("org.quota_user", { name: nameOf(u) })) + '">'
        + '<button type="button" class="gcard-btn ghost" data-q-save>' + esc(t("common.save")) + '</button></span></div>';
    }).join("");
    return section("orgQuota", t("org.quota"), infoBody(esc(t("org.quota_info"))),
      '<div class="gcard org-card">'
      + '<label class="js-lbl" for="orgQDef">' + esc(t("org.quota_daily")) + '</label>'
      + '<div class="org-line"><input class="js-input org-num" id="orgQDef" type="number" min="0" step="1" inputmode="numeric" value="' + esc(def) + '">'
      + '<button type="button" class="gcard-btn" id="orgQDefSave">' + esc(t("common.save")) + '</button></div>'
      + '<div class="gcard-meta" id="orgQDefSt"></div>'
      + '<div class="org-sub-h">' + esc(t("org.quota_overrides")) + '</div>'
      + '<div class="sec-list">' + (rows || '<div class="gcard-meta">' + esc(t("org.no_people")) + '</div>') + '</div><div class="gcard-meta" id="orgQSt"></div></div>');
  }

  function wireQuota(el) {
    el.querySelector("#orgQDefSave").onclick = async () => {
      const st = el.querySelector("#orgQDefSt");
      st.textContent = "";
      try {
        const d = await post("/org/quota", { turns: el.querySelector("#orgQDef").value.trim() });
        st.textContent = t("org.saved");
        el.querySelector("#orgQDef").value = d.quota_default;
      } catch (e) { st.textContent = e.message; }
    };
    el.querySelectorAll(".org-q").forEach((row) => {
      row.querySelector("[data-q-save]").onclick = async () => {
        const st = el.querySelector("#orgQSt");
        st.textContent = "";
        try {
          await post("/org/users/" + encodeURIComponent(row.dataset.uid) + "/quota", { turns: row.querySelector("input").value.trim() });
          await render(el);
        } catch (e) { st.textContent = e.message; }
      };
    });
  }

  // -- Connectors --
  function connectorsSection(conns, list) {
    const rules = (conns && conns.connectors) || {};
    const known = ((conns && conns.available) || []).slice();
    Object.keys(rules).forEach((id) => { if (!known.some((c) => c.id === id)) known.push({ id: id, name: id }); });
    const people = list.filter((u) => u.role !== "admin");
    const rows = known.map((c) => {
      const r = rules[c.id] || {};
      const who = ["admin", "staff", "users"].indexOf(r.who) >= 0 ? r.who : "admin";
      const picked = r.users || [];
      return '<div class="org-conn" data-cid="' + esc(c.id) + '">'
        + '<div class="org-conn-name"><b>' + esc(c.name || c.id) + '</b><span class="org-sub">' + esc(c.id) + '</span></div>'
        + '<label class="org-inline"><span>' + esc(t("org.who")) + '</span><select class="js-input" data-c-who>'
        + ["admin", "staff", "users"].map((w) => '<option value="' + w + '"' + (w === who ? " selected" : "") + '>' + esc(tk("org.who.", w)) + '</option>').join("")
        + '</select></label>'
        + '<div class="org-conn-users"' + (who === "users" ? "" : " hidden") + '>'
        + (people.length ? people.map((u) => '<label class="org-inline org-check"><input type="checkbox" value="' + esc(u.id) + '"'
          + (picked.indexOf(u.id) >= 0 ? " checked" : "") + '><span>' + esc(nameOf(u)) + '</span></label>').join("")
          : '<span class="gcard-meta">' + esc(t("org.no_people")) + '</span>')
        + '</div>'
        + '<label class="org-inline"><span>' + esc(t("org.max_mode")) + '</span><select class="js-input" data-c-mode>'
        + ["", "suggest", "auto"].map((m) => '<option value="' + m + '"' + (m === (r.max_mode || "") ? " selected" : "") + '>' + esc(tk("org.max_mode.", (m || "none"))) + '</option>').join("")
        + '</select></label>'
        + '<button type="button" class="gcard-btn ghost" data-c-save>' + esc(t("common.save")) + '</button>'
        + '<span class="gcard-meta" data-c-st></span></div>';
    }).join("");
    return section("orgConn", t("org.connectors"), infoBody(esc(t("org.connectors_info"))),
      '<div class="gcard org-card">' + (rows || '<div class="gcard-meta">' + esc(t("org.no_connectors")) + '</div>') + '</div>');
  }

  function wireConnectors(el) {
    el.querySelectorAll(".org-conn").forEach((row) => {
      const who = row.querySelector("[data-c-who]");
      const pick = row.querySelector(".org-conn-users");
      who.onchange = () => { pick.hidden = who.value !== "users"; };
      row.querySelector("[data-c-save]").onclick = async () => {
        const st = row.querySelector("[data-c-st]");
        st.textContent = "";
        const ids = Array.from(pick.querySelectorAll("input:checked")).map((x) => x.value);
        try {
          await post("/org/connectors/" + row.dataset.cid.split("/").map(encodeURIComponent).join("/"),
            { who: who.value, users: ids.join(","), max_mode: row.querySelector("[data-c-mode]").value });
          st.textContent = t("org.saved");
        } catch (e) { st.textContent = e.message; }
      };
    });
  }

  // -- Mode --
  function modeSection(state) {
    const many = Number((state && state.users_count) || 0) > 1;
    return section("orgMode", t("org.mode"), infoBody(esc(t("org.mode_info"))),
      '<div class="gcard org-card">'
      + '<div class="org-line"><span>' + esc(t("org.mode_now")) + ' <b>' + esc(tk("org.mode.", ((state && state.mode) || "personal"))) + '</b></span></div>'
      + '<div class="js-actions"><button type="button" class="gcard-btn ghost" id="orgModeOff"' + (many ? " disabled" : "") + '>'
      + esc(t("org.mode_off")) + '</button></div>'
      + (many ? '<div class="gcard-meta">' + esc(t("org.mode_off_blocked")) + '</div>' : "")
      + '<div class="gcard-meta" id="orgModeSt"></div></div>');
  }

  function wireMode(el, state) {
    const b = el.querySelector("#orgModeOff");
    b.onclick = async () => {
      if (b.disabled || !confirmBox(t("org.mode_off_confirm"))) return;
      const st = el.querySelector("#orgModeSt");
      try { await post("/org/mode", { mode: "personal" }); location.reload(); }
      catch (e) { st.textContent = e.message; }
    };
  }

  // -- Security log --
  function logSection(list) {
    if (!_logUser || !list.some((u) => u.username === _logUser)) _logUser = (list[0] && list[0].username) || "";
    return section("orgLog", t("org.log"), infoBody(esc(t("org.log_info"))),
      '<div class="gcard org-card">'
      + '<label class="org-inline"><span>' + esc(t("org.log_user")) + '</span><select class="js-input" id="orgLogUser">'
      + list.map((u) => '<option value="' + esc(u.username) + '"' + (u.username === _logUser ? " selected" : "") + '>' + esc(nameOf(u)) + '</option>').join("")
      + '</select></label><div class="sec-list" id="orgLogList"></div></div>');
  }

  function wireLog(el) {
    const sel = el.querySelector("#orgLogUser");
    const box = el.querySelector("#orgLogList");
    const paint = async () => {
      _logUser = sel.value;
      box.innerHTML = '<div class="gcard-meta">' + esc(t("common.loading")) + '</div>';
      let d;
      try { d = await getJson("/auth/security?limit=100&user=" + encodeURIComponent(_logUser)); }
      catch (e) { box.innerHTML = '<div class="gcard-meta">' + esc(e.message) + '</div>'; return; }
      if (sel.value !== _logUser) return;
      const evs = (d && d.events) || [];
      box.innerHTML = evs.length ? evs.map((e) => {
        const key = "sec.ev." + e.event;
        const name = t(key) === key ? e.event : t(key);
        const meta = [when(e.ts), e.ip, e.detail].filter(Boolean).join(" · ");
        return '<div class="sec-row"><b>' + esc(name) + '</b><span class="org-sub">' + esc(meta) + '</span></div>';
      }).join("") : '<div class="gcard-meta">' + esc(t("org.log_empty")) + '</div>';
    };
    if (sel) { sel.onchange = paint; paint(); }
  }

  // ---- Account page card, personal mode: turn organization mode on ----
  function accountCard(host) {
    if (!host) return;
    host.innerHTML = '<div class="cview-section">'
      + '<h3>' + esc(t("org.enable_head")) + infoBtn() + '</h3>' + infoBody(esc(t("org.enable_info")))
      + '<div class="gcard" style="max-width:560px"><button type="button" class="gcard-btn" id="orgEnable">'
      + ic("building-2") + ' ' + esc(t("org.enable")) + '</button><div class="gcard-meta" id="orgEnableSt"></div></div></div>';
    const b = host.querySelector("#orgEnable");
    b.onclick = async () => {
      if (!confirmBox(t("org.enable_confirm"))) return;
      const st = host.querySelector("#orgEnableSt");
      st.textContent = "";
      b.disabled = true;
      try { await post("/org/mode", { mode: "organization" }); location.reload(); }
      catch (e) { st.textContent = e.message; b.disabled = false; }
    };
  }

  // ---- Sign-in box: "Activate account" (shown only in organization mode, app.js initAuthGate) ----
  // A new account, or one the admin reset, sets its own password with the one-use code from the admin. The server gives
  // no session, so the person signs in next with the same box.
  let _activateWired = false;
  function activateForm() {
    const row = document.getElementById("authActivateLinkRow");
    const loginPart = document.getElementById("authLoginPart"), actPart = document.getElementById("authActivatePart");
    if (!row || !loginPart || !actPart) return;
    row.hidden = false;
    if (_activateWired) return;
    _activateWired = true;
    const title = document.getElementById("authTitle");
    const $ = (id) => document.getElementById(id);
    const show = (activating) => {
      loginPart.hidden = activating;
      actPart.hidden = !activating;
      if (title) {
        const key = activating ? "org.activate" : "auth.title";
        title.setAttribute("data-i18n", key);
        title.textContent = t(key);
      }
      const first = $(activating ? "actCode" : "authUser");
      if (first) { try { first.focus(); } catch (e) { /* not focusable yet */ } }
    };
    $("authActivateLink").addEventListener("click", () => show(true));
    $("actBack").addEventListener("click", () => show(false));
    const submit = $("actSubmit");
    submit.addEventListener("click", async () => {
      const err = $("actErr");
      const code = $("actCode").value.trim(), pass = $("actPass").value;
      err.textContent = "";
      if (!code) { err.textContent = t("org.activate_need_code"); return; }
      if (pass !== $("actPass2").value) { err.textContent = t("app.pw_mismatch"); return; }
      const fd = new FormData();
      fd.append("code", code);
      fd.append("password", pass);
      submit.disabled = true;
      try {
        const d = await (await fetch("/auth/activate", { method: "POST", body: fd })).json();
        if (d.ok) {
          ["actCode", "actPass", "actPass2"].forEach((id) => { $(id).value = ""; });
          show(false);
          $("authActDone").hidden = false;
          return;
        }
        err.textContent = d.error || t("org.err.generic");
      } catch (e) { err.textContent = t("app.err_net"); }
      finally { submit.disabled = false; }
    });
    ["actCode", "actPass", "actPass2"].forEach((id) => {
      $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") submit.click(); });
    });
  }

  // ---- Account page of a staff or viewer account ----
  // Their own account only: name, role, password, 2FA, sign out. The owner's Account page reads /settings, which is
  // admin-only in organization mode, and would show the install's sign-in instead. `renderTfa` is console.js's 2FA card.
  function accountSelf(el, u, renderTfa) {
    const lbl = (key) => '<label class="js-lbl">' + esc(t(key)) + '</label>';
    el.innerHTML = '<div class="ach ac-page"><div class="cview-section">'
      + '<h3>' + esc(t("cs.ac_login_head")) + '</h3><div class="gcard" style="max-width:560px">'
      + '<div class="gcard-meta">' + ic("user") + ' <b>' + esc(nameOf(u)) + '</b> · ' + esc(u.username) + ' · '
      + esc(t("org.col.role")) + ': ' + esc(roleLabel(u.role)) + '</div>'
      + '<form class="cred-form" onsubmit="return false"><input type="text" autocomplete="username" value="' + esc(u.username) + '" hidden>'
      + lbl("cs.ac_cur_pw") + '<input class="js-input" id="acCur" type="password" autocomplete="current-password" placeholder="' + esc(t("cs.ac_cur_pw_ph")) + '">'
      + lbl("cs.ac_new_pw") + '<input class="js-input" id="acPass" type="password" autocomplete="new-password" placeholder="' + esc(t("cs.ac_new_pw_ph")) + '">'
      + lbl("cs.ac_new_pw2") + '<input class="js-input" id="acPass2" type="password" autocomplete="new-password" placeholder="' + esc(t("cs.ac_pw2_ph")) + '">' + '</form>'
      + '<div class="js-actions"><button class="gcard-btn" id="acSave">' + esc(t("cs.ac_change_pw")) + '</button>'
      + '<button class="gcard-btn ghost" id="acLogout">' + esc(t("cs.ac_logout")) + '</button></div>'
      + '<div class="gcard-meta" id="acStatus"></div></div></div>'
      + '<div class="cview-section"><h3>' + esc(t("cs.ac_2fa_head")) + ' <span style="opacity:.5">' + esc(t("cs.ac_2fa_sub")) + '</span></h3>'
      + '<div class="gcard tfa-card" style="max-width:560px" id="tfaCard"><div class="gcard-meta" id="tfaHead">' + esc(t("settings.checking")) + '</div>'
      + '<div id="tfaBody"></div><div class="gcard-meta" id="tfaStatus"></div></div></div></div>';
    const st = el.querySelector("#acStatus");
    const say = (icon, key, raw) => { st.innerHTML = ic(icon, { cls: icon === "circle-check" ? "ic-ok" : "ic-warn" }) + " " + esc(raw || t(key)); };
    el.querySelector("#acSave").onclick = async () => {
      const v = (q) => el.querySelector(q).value;
      if (!v("#acCur")) return say("triangle-alert", "cs.ac_need_cur");
      if (v("#acPass").length < 8) return say("triangle-alert", "cs.ac_pw_min_new");
      if (v("#acPass") !== v("#acPass2")) return say("triangle-alert", "cs.ac_pw_mismatch");
      st.textContent = t("settings.saving");
      const fd = new FormData();
      fd.append("current_password", v("#acCur"));
      fd.append("password", v("#acPass"));
      try {
        // Not post(): the server's own sentence (wrong current password...) is the one to show.
        const r = await (await fetch("/auth/password", { method: "POST", body: fd })).json();
        if (!r.ok) return say("triangle-alert", "cs.ac_err_dot", r.error);
        ["#acCur", "#acPass", "#acPass2"].forEach((q) => { el.querySelector(q).value = ""; });
        say("circle-check", "cs.ac_pw_changed");
      } catch (e) { say("triangle-alert", "cs.ch_net_err"); }
    };
    el.querySelector("#acLogout").onclick = async () => {
      await fetch("/auth/logout", { method: "POST" });
      try { if (window.JavisChatCache) await window.JavisChatCache.clear(); } catch (e) { /* nothing cached */ }
      location.reload();
    };
    if (typeof renderTfa === "function") renderTfa(el);
  }

  window.JavisOrg = { orgRailFilter: orgRailFilter, ROLE_PAGES: ROLE_PAGES, render: render, accountCard: accountCard,
                     activateForm: activateForm, accountSelf: accountSelf };
})();
