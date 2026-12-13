/* Repo Library tab of the Civi Store page.
 *
 * packs.js draws the Store navbar and, when the "Repo Library" tab is open, hands this module the
 * body: `window.JavisRepoLibrary.mount(host, { brain })`. Everything here comes from
 * `/repo-library` (server/routes/repo_library.py), which reads the Store's
 * `thu-vien-repo/index.json`.
 *
 * Library text (descriptions, notes, README) is untrusted: always escaped, README shown in a <pre>.
 */
(function () {
  "use strict";

  function ic(name, opt) { return (window.ic ? window.ic(name, opt) : ""); }
  const esc = (s) => (s == null ? "" : String(s))
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

  function tw(key, vars) {
    return (typeof window !== "undefined" && window.t) ? window.t(key, vars) : key;
  }
  function infoPair(html, label) {
    const J = typeof window !== "undefined" && window.JavisInfo;
    return J && J.pair ? J.pair(html, label) : '<div class="info-body">' + html + "</div>";
  }

  async function postJson(url, obj) {
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                   body: JSON.stringify(obj || {}) });
      return await r.json();
    } catch (e) { return { ok: false, error: String(e) }; }
  }

  const PROJECT_LABEL = { fine: "FINE AI", cbcc: "CBCC OS" };
  const SORTS = { score: "rlib.sort_score", stars: "rlib.sort_stars", fresh: "rlib.sort_fresh" };
  const state = { data: null, q: "", project: "", group: "", mine: false, sort: "score" };
  let ctx = { brain: () => "" };

  function count() { return state.data && state.data.repos ? state.data.repos.length : 0; }

  function fmtStars(n) {
    n = Number(n) || 0;
    return n >= 10000 ? Math.round(n / 1000) + "k" : n.toLocaleString("vi-VN");
  }

  function scoreClass(s) { return s >= 80 ? "hi" : s >= 65 ? "mid" : "lo"; }

  function filtered() {
    const d = state.data || { repos: [] };
    const saved = d.saved || {};
    const q = state.q.trim().toLowerCase();
    const list = (d.repos || []).filter((r) =>
      (!state.project || (r.du_an || []).includes(state.project))
      && (!state.group || r.nhom === state.group)
      && (!state.mine || saved[r.id])
      && (!q || (r.id + " " + r.mo_ta + " " + r.ghi_chu + " " + (r.topics || []).join(" ")
                 + " " + ((saved[r.id] || {}).note || "")).toLowerCase().includes(q)));
    const by = state.sort === "stars" ? (a, b) => b.sao - a.sao
      : state.sort === "fresh" ? (a, b) => String(b.cap_nhat).localeCompare(String(a.cap_nhat))
      : (a, b) => b.diem - a.diem || b.sao - a.sao;
    return list.sort(by);
  }

  function card(r) {
    const d = state.data;
    const mine = (d.saved || {})[r.id];
    const group = ((d.groups || {})[r.nhom] || {}).ten || r.nhom;
    const warn = (r.canh_bao || []).length;
    const attach = r.gan
      ? '<button class="kho-btn kho-btn-phu" data-rl-attach="' + esc(r.id) + '">' + ic("plug")
        + '<span>' + esc(tw(r.gan.kieu === "mcp" ? "rlib.attach_mcp" : "rlib.attach_skill")) + '</span></button>'
      : "";
    return '<div class="cat-card rl-card">'
      + '<div class="rl-head"><a class="rl-name" href="' + esc(r.github) + '" target="_blank" rel="noopener noreferrer">'
      + esc(r.id) + '</a><span class="rl-score ' + scoreClass(r.diem) + '" title="' + esc(tw("rlib.score_title")) + '">'
      + esc(r.diem) + '</span></div>'
      + (r.mo_ta ? '<div class="rl-desc">' + esc(r.mo_ta) + '</div>' : "")
      + '<div class="rl-meta"><span class="rl-chip">' + esc(group) + '</span>'
      + (r.du_an || []).map((p) => '<span class="rl-chip rl-proj">' + esc(PROJECT_LABEL[p] || p) + '</span>').join("")
      + '<span>' + ic("star") + esc(fmtStars(r.sao)) + '</span>'
      + '<span>' + esc(r.ngon_ngu || "") + '</span>'
      + '<span class="' + (warn ? "rl-warn" : "") + '">' + esc(r.giay_phep || tw("rlib.license_unknown")) + '</span>'
      + '<span>' + esc(tw("rlib.updated", { date: r.cap_nhat || "?" })) + '</span></div>'
      + (warn ? '<div class="rl-warn rl-line">' + (r.canh_bao || []).map(esc).join("<br>") + '</div>' : "")
      + (r.ghi_chu ? '<div class="rl-note"><b>' + esc(tw("rlib.admin_note")) + '</b> ' + esc(r.ghi_chu) + '</div>' : "")
      + (mine && mine.note ? '<div class="rl-note rl-mine"><b>' + esc(tw("rlib.my_note")) + '</b> ' + esc(mine.note) + '</div>' : "")
      + '<div class="rl-actions">'
      + (r.readme ? '<button class="kho-btn kho-btn-phu" data-rl-readme="' + esc(r.id) + '">' + ic("book-open")
                    + '<span>README</span></button>' : "")
      + '<a class="kho-btn kho-btn-phu" href="' + esc(r.zip) + '" rel="noopener noreferrer">' + ic("download")
      + '<span>ZIP</span></a>'
      + '<button class="kho-btn kho-btn-phu" data-rl-clone="' + esc(r.id) + '">' + ic("copy")
      + '<span>' + esc(tw("rlib.copy_clone")) + '</span></button>'
      + '<button class="kho-btn ' + (mine ? "kho-btn-chinh" : "kho-btn-phu") + '" data-rl-save="' + esc(r.id) + '">'
      + ic(mine ? "check" : "pin") + '<span>' + esc(tw(mine ? "rlib.saved" : "rlib.save")) + '</span></button>'
      + attach
      + '</div></div>';
  }

  function modal(title, bodyHtml, footHtml) {
    const m = document.createElement("div");
    m.className = "rl-modal";
    m.innerHTML = '<div class="rl-sheet" role="dialog" aria-modal="true"><div class="rl-sheet-head"><b>' + esc(title)
      + '</b><button class="rl-x" data-rl-close aria-label="' + esc(tw("rlib.close")) + '">' + ic("x") + '</button></div>'
      + '<div class="rl-sheet-body">' + bodyHtml + '</div>' + (footHtml ? '<div class="rl-sheet-foot">' + footHtml + '</div>' : "")
      + '</div>';
    const close = () => m.remove();
    m.onclick = (e) => { if (e.target === m) close(); };
    m.querySelectorAll("[data-rl-close]").forEach((b) => { b.onclick = close; });
    document.body.appendChild(m);
    return { el: m, close: close };
  }

  function toast(text) {
    if (window.toast) { window.toast(text); return; }
    const t = document.createElement("div");
    t.className = "rl-toast"; t.textContent = text;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 2200);
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); toast(tw("rlib.copied")); }
    catch (e) { modal(tw("rlib.copy_clone"), '<pre class="rl-pre">' + esc(text) + '</pre>'); }
  }

  async function openReadme(r) {
    const m = modal(r.id, '<div class="prov-meta">' + esc(tw("rlib.loading")) + '</div>',
      '<a class="kho-btn kho-btn-phu" href="' + esc(r.github) + '" target="_blank" rel="noopener noreferrer">'
      + ic("external-link") + '<span>GitHub</span></a>');
    let d;
    try { d = await (await fetch("/repo-library/readme?id=" + encodeURIComponent(r.id))).json(); }
    catch (e) { d = { ok: false, error: String(e) }; }
    const body = m.el.querySelector(".rl-sheet-body");
    if (!body) return;
    body.innerHTML = d && d.ok ? '<pre class="rl-pre rl-readme">' + esc(d.text) + '</pre>'
      : '<div class="rl-warn">' + esc((d && d.error) || tw("rlib.error")) + '</div>';
  }

  function openSave(r, host) {
    const mine = (state.data.saved || {})[r.id];
    const m = modal(r.id,
      '<label class="rl-label" for="rlNote">' + esc(tw("rlib.my_note")) + '</label>'
      + '<textarea class="js-input rl-textarea" id="rlNote" maxlength="2000" placeholder="'
      + esc(tw("rlib.note_ph")) + '">' + esc(mine ? mine.note : "") + '</textarea>',
      (mine ? '<button class="kho-btn kho-btn-phu" data-rl-unsave>' + esc(tw("rlib.unsave")) + '</button>' : "")
      + '<button class="kho-btn kho-btn-chinh" data-rl-dosave>' + esc(tw("rlib.save")) + '</button>');
    const run = async (saved) => {
      const note = (m.el.querySelector("#rlNote") || {}).value || "";
      const res = await postJson("/repo-library/save", { id: r.id, saved: saved, note: note });
      if (!res || !res.ok) { toast((res && res.error) || tw("rlib.error")); return; }
      state.data.saved = res.saved || {};
      m.close(); draw(host);
    };
    const ok = m.el.querySelector("[data-rl-dosave]"); if (ok) ok.onclick = () => run(true);
    const un = m.el.querySelector("[data-rl-unsave]"); if (un) un.onclick = () => run(false);
    const ta = m.el.querySelector("#rlNote"); if (ta) ta.focus();
  }

  function openAttach(r) {
    const g = r.gan || {};
    const how = g.kieu === "mcp"
      ? (g.lenh ? '<pre class="rl-pre">' + esc(Object.keys(g.env || {}).map(k => k + "=" + g.env[k])
                  .concat([g.lenh], g.doi_so || []).join(" ")) + '</pre>'
                : '<pre class="rl-pre">' + esc(g.url) + '</pre>')
      : '<pre class="rl-pre">' + esc(r.id + "/" + g.duong_dan + "/SKILL.md") + '</pre>';
    const m = modal(tw(g.kieu === "mcp" ? "rlib.attach_mcp" : "rlib.attach_skill"),
      '<p>' + esc(tw(g.kieu === "mcp" ? "rlib.attach_mcp_lead" : "rlib.attach_skill_lead")) + '</p>' + how
      + ((r.canh_bao || []).length ? '<div class="rl-warn">' + (r.canh_bao || []).map(esc).join("<br>") + '</div>' : ""),
      '<button class="kho-btn kho-btn-phu" data-rl-close>' + esc(tw("rlib.cancel")) + '</button>'
      + '<button class="kho-btn kho-btn-chinh" data-rl-doattach>' + esc(tw("rlib.attach_go")) + '</button>');
    m.el.querySelectorAll("[data-rl-close]").forEach((b) => { b.onclick = m.close; });
    const go = m.el.querySelector("[data-rl-doattach]");
    if (go) go.onclick = async () => {
      go.disabled = true;
      const res = await postJson("/repo-library/attach", { id: r.id, brain: ctx.brain() || "brain" });
      m.close();
      if (!res || !res.ok) { toast((res && res.error) || tw("rlib.error")); return; }
      toast(tw(res.kind === "mcp" ? "rlib.attached_mcp" : "rlib.attached_skill", { name: res.name || res.slug }));
    };
  }

  function draw(host) {
    const d = state.data;
    if (!d) { host.innerHTML = '<div class="mp-empty">' + esc(tw("rlib.loading")) + '</div>'; return; }
    if (!d.ok && !(d.repos || []).length) {
      host.innerHTML = '<div class="mp-empty">' + esc(tw("rlib.load_failed")) + '<br><span class="prov-meta">'
        + esc(d.error || "") + '</span></div>';
      return;
    }
    const groups = d.groups || {};
    const list = filtered();
    const nSaved = Object.keys(d.saved || {}).length;
    const focusId = document.activeElement && document.activeElement.id;
    host.innerHTML =
      (d.stale ? '<div class="conn-guide rl-stale">' + esc(tw("rlib.stale")) + '</div>' : "")
      + '<div class="cat-tools kho-loc rl-tools">'
      + '<input class="js-input kho-tim" id="rlQ" placeholder="' + esc(tw("rlib.search_ph")) + '" value="' + esc(state.q) + '">'
      + '<select class="js-input" id="rlProj" aria-label="' + esc(tw("rlib.project")) + '">'
      + '<option value="">' + esc(tw("rlib.both_projects")) + '</option>'
      + Object.keys(PROJECT_LABEL).map((k) => '<option value="' + k + '"' + (state.project === k ? " selected" : "") + '>'
          + PROJECT_LABEL[k] + '</option>').join("") + '</select>'
      + '<select class="js-input" id="rlGroup" aria-label="' + esc(tw("rlib.group")) + '">'
      + '<option value="">' + esc(tw("rlib.all_groups")) + '</option>'
      + Object.keys(groups).map((k) => '<option value="' + esc(k) + '"' + (state.group === k ? " selected" : "") + '>'
          + esc(groups[k].ten) + '</option>').join("") + '</select>'
      + '<select class="js-input" id="rlSort" aria-label="' + esc(tw("store.sort_label")) + '">'
      + Object.keys(SORTS).map((k) => '<option value="' + k + '"' + (state.sort === k ? " selected" : "") + '>'
          + esc(tw(SORTS[k])) + '</option>').join("") + '</select>'
      + '<button class="kho-btn ' + (state.mine ? "kho-btn-chinh" : "kho-btn-phu") + '" id="rlMine">' + ic("pin")
      + '<span>' + esc(tw("rlib.mine", { count: nSaved })) + '</span></button>'
      + infoPair(esc(tw("rlib.info")), tw("rlib.info_label"))
      + '<span class="prov-meta kho-so-muc">' + esc(tw("rlib.count", { count: list.length, date: d.updated || "?" })) + '</span>'
      + '</div>'
      + '<div class="cat-grid rl-grid">' + list.map(card).join("") + '</div>'
      + (list.length ? "" : '<div class="mp-empty">' + esc(tw(state.mine ? "rlib.empty_mine" : "rlib.empty")) + '</div>');

    const byId = (id) => (d.repos || []).find((r) => r.id === id);
    const q = host.querySelector("#rlQ");
    if (q) {
      const apply = () => { state.q = q.value; draw(host); };
      q.oninput = (ev) => { if (!(ev && ev.isComposing)) apply(); };
      q.oncompositionend = apply;
      if (focusId === "rlQ") { q.focus(); try { q.setSelectionRange(q.value.length, q.value.length); } catch (e) {} }
    }
    const bind = (sel, key) => { const s = host.querySelector(sel); if (s) s.onchange = () => { state[key] = s.value; draw(host); }; };
    bind("#rlProj", "project"); bind("#rlGroup", "group"); bind("#rlSort", "sort");
    const mineBtn = host.querySelector("#rlMine"); if (mineBtn) mineBtn.onclick = () => { state.mine = !state.mine; draw(host); };
    host.querySelectorAll("[data-rl-readme]").forEach((b) => { b.onclick = () => openReadme(byId(b.dataset.rlReadme)); });
    host.querySelectorAll("[data-rl-clone]").forEach((b) => { b.onclick = () => copyText(byId(b.dataset.rlClone).clone); });
    host.querySelectorAll("[data-rl-save]").forEach((b) => { b.onclick = () => openSave(byId(b.dataset.rlSave), host); });
    host.querySelectorAll("[data-rl-attach]").forEach((b) => { b.onclick = () => openAttach(byId(b.dataset.rlAttach)); });
  }

  async function load(host, refresh) {
    if (!state.data || refresh) draw(host);
    let d;
    try { d = await (await fetch("/repo-library" + (refresh ? "?refresh=1" : ""))).json(); }
    catch (e) { d = { ok: false, error: String(e), repos: [] }; }
    state.data = d || { ok: false, repos: [] };
    draw(host);
    if (ctx.onCount) ctx.onCount(count());
  }

  // Reads the library once without drawing it, so the Store can show the real count on the tab
  // before anyone opens it ("Repo Library (0)" looked empty and got skipped).
  let preloading = null;
  function preload() {
    if (state.data) return Promise.resolve(count());
    if (!preloading) {
      preloading = fetch("/repo-library").then((r) => r.json()).then((d) => {
        if (!state.data && d && d.ok && Array.isArray(d.repos)) state.data = d;   // a failure stays out: the tab retries
        return count();
      }).catch(() => 0);
    }
    return preloading;
  }

  function mount(host, options) {
    ctx = Object.assign({ brain: () => "" }, options || {});
    if (state.data) draw(host);
    load(host, false);
  }

  window.JavisRepoLibrary = { mount: mount, preload: preload, refresh: (host) => load(host, true), count: count, _state: state, _filtered: filtered, _card: card };
})();
