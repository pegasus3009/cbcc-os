// Organization mode, Phase 1 (Task 8): the rail shows each role only its pages.
//
//     python tests/run.py org_rail
//
// orgRailFilter(items, me) lives in dashboard/org.js on window.JavisOrg. Hiding is UX only: the server policy
// (server/org_policy.py) is the real gate, so this pins the lists the brief names and nothing more.
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");

let fails = 0;
const check = (name, ok, extra = "") => {
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : "  " + extra}`);
  if (!ok) fails++;
};

const win = {};
const ctx = { window: win, document: undefined, console };
vm.createContext(ctx);
vm.runInContext(read("dashboard/org.js"), ctx, { filename: "org.js" });
const O = win.JavisOrg;
check("org.js exposes window.JavisOrg.orgRailFilter", !!(O && typeof O.orgRailFilter === "function"));
if (!O || typeof O.orgRailFilter !== "function") process.exit(1);

const ALL = ["home", "chat", "settings", "workspace", "teams", "skills", "chatbots", "conversations", "files",
  "terminal", "coding", "browser", "tasks", "webhooks", "learn", "models", "channels", "mcp", "plugins",
  "packs", "logs", "account", "usage", "logins", "pet", "share", "org"];
const items = ALL.map((id) => ({ id }));
const ids = (list) => list.map((i) => i.id);
const same = (a, b) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());

const staff = ids(O.orgRailFilter(items, { mode: "organization", user: { id: "u1", role: "staff" } }));
check("staff sees exactly home, chat, files, tasks, conversations, account, packs",
  same(staff, ["home", "chat", "files", "tasks", "conversations", "account", "packs"]), staff.join(","));

const viewer = ids(O.orgRailFilter(items, { mode: "organization", user: { id: "u2", role: "viewer" } }));
check("viewer sees exactly home, files, account", same(viewer, ["home", "files", "account"]), viewer.join(","));

const personal = O.orgRailFilter(items, { mode: "personal", user: null });
check("personal mode (me.user == null) returns the items unchanged", personal === items || same(ids(personal), ALL));

const admin = ids(O.orgRailFilter(items, { mode: "organization", user: { id: "u0", role: "admin" } }));
check("admin keeps every page", same(admin, ALL), admin.join(","));

const odd = ids(O.orgRailFilter(items, { mode: "organization", user: { id: "u3", role: "guest" } }));
check("an unknown role sees nothing but its account", same(odd, ["account"]), odd.join(","));

check("order is kept", JSON.stringify(staff) === JSON.stringify(ALL.filter((id) => staff.includes(id))));
check("no me at all (not fetched yet) returns the items unchanged", O.orgRailFilter(items, null) === items);

// The wiring the brief asks for: page id `org` in console.js and its lazy group in index.html.
const con = read("dashboard/console.js");
const railItems = (con.match(/const RAIL_ITEMS = \[([\s\S]*?)\]\.map/) || [])[1] || "";
check("console.js lists page org in RAIL_ITEMS", /"org"/.test(railItems));
check("console.js puts page org in the he_thong group", /id: "he_thong"[^\n]*ids: \[[^\]]*"org"/.test(con));
check("console.js has VIEW_META for org", /const VIEW_META = Object\.fromEntries\(\[[^\]]*"org"/.test(con));
check("console.js maps page org to lazy group org", /org: \["org"\]/.test(con));
const html = read("dashboard/index.html");
const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
check("index.html has the lazy group org with org.js", Array.isArray(lazy.org) && lazy.org.some((u) => /\/static\/org\.js\?v=/.test(u)));

// Activation codes: shown once, never kept on the device.
const src = read("dashboard/org.js");
check("org.js never writes to localStorage or sessionStorage", !/(localStorage|sessionStorage)\s*\.\s*setItem/.test(src));

if (fails) { console.log(`\n${fails} FAIL`); process.exit(1); }
console.log("\nall ok");
