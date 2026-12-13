// Civi Store: the Repo Library tab (curated GitHub repos to save, download, clone or attach).
//
//     node tests/js/test_store_library_tab.js
//
// Draws the real module (`repo-library.js`) against a fake host and checks what a person sees:
// cards with score, license, notes and the four pull actions, filters that narrow the list,
// text from the library escaped, and an Attach button only on repos with a recipe.
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..", "..");
let fails = 0;
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails++;
}

const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const used = new Set();
const win = {
  ic: (n) => '<svg data-ic="' + n + '"></svg>',
  t: (k, p) => { used.add(k); return String(vi[k] || k).replace(/\{(\w+)\}/g, (m, n) => (p && p[n] !== undefined ? p[n] : m)); },
};
const els = {};
const host = {
  innerHTML: "",
  querySelector: (sel) => {
    const id = sel.replace(/^#/, "");
    if (!host.innerHTML.includes('id="' + id + '"')) return null;
    return (els[id] = els[id] || { id, value: "", focus() {}, setSelectionRange() {} });
  },
  querySelectorAll: () => [],
};
const doc = { activeElement: null, createElement: () => ({ style: {}, classList: { add() {}, remove() {} } }), body: { appendChild() {} } };

const repo = (o) => Object.assign({
  id: "a/b", nhom: "mcp", du_an: ["fine", "cbcc"], ghi_chu: "", mo_ta: "", sao: 100, ngon_ngu: "TypeScript",
  giay_phep: "MIT", cap_nhat: "2026-12-01", diem: 70, canh_bao: [], readme: "readme/a__b.md",
  github: "https://github.com/a/b", zip: "https://codeload.github.com/a/b/zip/refs/heads/main",
  clone: "git clone --depth 1 https://github.com/a/b.git", gan: null, topics: [],
}, o);
const LIB = {
  ok: true, updated: "2026-12-13", stale: false,
  groups: { mcp: { ten: "MCP server", du_an: ["fine", "cbcc"] }, ocr: { ten: "OCR", du_an: ["cbcc"] } },
  saved: { "x/ocr": { note: "dùng cho phiếu thu", saved_at: 1 } },
  repos: [
    repo({ id: "a/mcp", diem: 90, sao: 500, mo_ta: "<img src=x onerror=alert(1)>",
           gan: { kieu: "mcp", ten: "a", lenh: "npx", doi_so: ["-y", "a"] } }),
    repo({ id: "x/ocr", nhom: "ocr", du_an: ["cbcc"], diem: 60, sao: 20000, cap_nhat: "2026-12-12",
           giay_phep: "", canh_bao: ["Chưa rõ giấy phép"], ghi_chu: "Đề xuất ban đầu." }),
    repo({ id: "s/skill", diem: 75, sao: 50, gan: { kieu: "skill", duong_dan: "skills/x" } }),
  ],
};
let fetched = [];
new Function("window", "document", "fetch", fs.readFileSync(path.join(ROOT, "dashboard", "repo-library.js"), "utf8"))(
  win, doc, (url) => { fetched.push(url); return Promise.resolve({ json: () => Promise.resolve(JSON.parse(JSON.stringify(LIB))) }); });
const R = win.JavisRepoLibrary;
const order = () => [...host.innerHTML.matchAll(/class="rl-name"[^>]*>([^<]+)</g)].map((m) => m[1]);

(async () => {
  let n = -1;
  R.mount(host, { brain: () => "/b", onCount: (c) => { n = c; } });
  await new Promise((r) => setTimeout(r, 0));
  const h = host.innerHTML;
  check("library read from the server route", fetched[0] === "/repo-library");
  check("count reported to the Store tab", n === 3);
  check("default sort is by score", order().join(",") === "a/mcp,s/skill,x/ocr");
  check("score badge classed by level", h.includes('rl-score hi" ') && h.includes('rl-score lo"'));
  check("library text escaped", !h.includes("<img") && h.includes("&lt;img"));
  check("ZIP link and clone button on every card",
    (h.match(/>ZIP</g) || []).length === 3 && (h.match(/data-rl-clone=/g) || []).length === 3);
  check("README button when a README exists", (h.match(/data-rl-readme=/g) || []).length === 3);
  check("Attach only on repos with a recipe", (h.match(/data-rl-attach=/g) || []).length === 2);
  check("MCP and skill attach labelled apart", h.includes(vi["rlib.attach_mcp"]) && h.includes(vi["rlib.attach_skill"]));
  check("admin note and my note shown", h.includes("Đề xuất ban đầu.") && h.includes("dùng cho phiếu thu"));
  check("missing license flagged", h.includes(vi["rlib.license_unknown"]) && h.includes("Chưa rõ giấy phép"));
  check("saved repo shows as saved", /data-rl-save="x\/ocr"/.test(h) && h.includes(vi["rlib.saved"]));

  R._state.sort = "stars";
  check("sort by stars", R._filtered().map((r) => r.id).join(",") === "x/ocr,a/mcp,s/skill");
  R._state.sort = "fresh";
  check("sort by last update", R._filtered()[0].id === "x/ocr");
  R._state.sort = "score";
  R._state.project = "fine";
  check("project filter", R._filtered().every((r) => r.du_an.includes("fine")) && R._filtered().length === 2);
  R._state.project = ""; R._state.group = "ocr";
  check("group filter", R._filtered().map((r) => r.id).join() === "x/ocr");
  R._state.group = ""; R._state.mine = true;
  check("mine filter shows saved only", R._filtered().map((r) => r.id).join() === "x/ocr");
  R._state.mine = false; R._state.q = "phiếu thu";
  check("search reaches my own note", R._filtered().map((r) => r.id).join() === "x/ocr");
  R._state.q = "";

  await R.refresh(host);
  check("Refresh asks the server to read the Store again", fetched[fetched.length - 1] === "/repo-library?refresh=1");
  check("navbar Refresh reloads the library on this tab",
    /data-kho-lammoi[^\n]*JavisRepoLibrary\.refresh/.test(fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8")));

  check("preload reuses the loaded library, no second fetch",
    await R.preload().then((c) => c === 3) && fetched.filter((u) => u === "/repo-library").length === 1);
  const packsSrc = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
  check("the Store asks for the library count once so the tab is not stuck at 0",
    /_libAsked = true;\s*window\.JavisRepoLibrary\.preload\(\)\.then\(showLibCount\)/.test(packsSrc));
  // Behaviour of the count writer: run the real function against a fake live page.
  const fnSrc = packsSrc.slice(packsSrc.indexOf("function showLibCount"), packsSrc.indexOf("// The navbar and the updates strip"));
  const badge = { textContent: "0" }, option = { textContent: "Thư viện Repo (0)" };
  const fakeDoc = { querySelectorAll: (sel) => sel.includes(".kho-dem") ? [badge] : sel.includes("#pkLoai") ? [option] : [] };
  new Function("document", fnSrc + "\nshowLibCount(20); showLibCount(0);")(fakeDoc);
  check("the count is written into the live tab and dropdown, without a redraw",
    badge.textContent === "20" && option.textContent === "Thư viện Repo (20)");
  check("a failed preload is not kept, so opening the tab loads again",
    /d && d\.ok && Array\.isArray\(d\.repos\)/.test(fs.readFileSync(path.join(ROOT, "dashboard", "repo-library.js"), "utf8")));
  const consoleSrc = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8");
  check("Connections and Skills pages open the library directly",
    /kind === "connector" \|\| kind === "skill"/.test(consoleSrc) && /moKho\("library"/.test(consoleSrc));

  check("every key used has both languages",
    [...used].filter((k) => k.startsWith("rlib.") || k.startsWith("store.")).every((k) => vi[k] && en[k]));
  check("tab name in both languages", vi["store.kind.library"] === "Thư viện Repo" && en["store.kind.library"] === "Repo Library");
  const packs = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
  check("Store lists the library tab", /library:\s*\{\s*nhan:\s*"store\.kind\.library"/.test(packs));
  check("phone gets Refresh and Install from .zip on this tab", /kho-hd kho-hd-dt rl-hd">' \+ nutHd/.test(packs));
  const index = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");
  check("page loads the module before packs.js",
    index.indexOf("/static/repo-library.js") !== -1 && index.indexOf("/static/repo-library.js") < index.indexOf("/static/packs.js"));

  console.log(fails ? "\nFAIL " + fails : "\nPASS");
  process.exit(fails ? 1 : 0);
})();
