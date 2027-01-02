"use strict";
const byId = id => document.getElementById(id);
const releases = byId("releases");
const base = releases.href;
const pick = byId("pick");
const statusLine = byId("status");
const rows = [...document.querySelectorAll("[data-file]")];
const ua = navigator.userAgent;
const device = /iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)
  ? "ios" : /Android/.test(ua) ? "android" : /Windows/.test(ua) ? "windows" : /Macintosh/.test(ua) ? "mac" : "";
if (device) {
  const row = byId(device);
  byId("list").prepend(row);
  row.querySelector("details").open = true;
  pick.href = "#" + device;
  pick.textContent = row.dataset.guide;
}
if (location.protocol === "https:") {
  const box = byId("address");
  box.hidden = false;
  const code = box.querySelector("code");
  code.textContent = location.origin;
  box.querySelector("button").onclick = async function () {
    try {
      await navigator.clipboard.writeText(location.origin);
      this.textContent = box.dataset.copied;
    } catch {
      window.getSelection().selectAllChildren(code);
      this.textContent = box.dataset.manual;
    }
  };
}

async function loadClients() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 9000);
  try {
    const res = await fetch("https://api.github.com/repos/pegasus3009/cbcc-os/releases?per_page=100",
      {credentials:"omit", signal:controller.signal});
    if (!res.ok) throw Error();
    const list = await res.json();
    const release = list.filter(r => !r.draft && /^clients-\d+-\d+$/.test(r.tag_name) &&
      rows.every(row => r.assets?.some(a => a.name === row.dataset.file && a.state === "uploaded" && a.size > 0)))
      .sort((a,b) => b.published_at.localeCompare(a.published_at))[0];
    if (!release) {
      statusLine.textContent = statusLine.dataset.empty;
      return;
    }
    const tag = release.tag_name;
    releases.href = base + "/tag/" + tag;
    statusLine.textContent = statusLine.dataset.label + " " + tag.slice(8).replace("-", ".") +
      " · " + new Date(release.published_at).toLocaleDateString("vi-VN");
    for (const row of rows) {
      if (row.id === "mac" && release.body?.includes("macOS Universal (Intel + Apple Silicon)")) {
        const info = row.querySelector("small");
        info.textContent = release.body.includes("macOS Universal (Intel + Apple Silicon), Developer ID.")
          ? info.dataset.signed : info.dataset.preview;
      }
      const link = row.querySelector("a[hidden]");
      link.href = base + "/download/" + tag + "/" + row.dataset.file;
      link.hidden = false;
      if (device === row.id && device !== "ios") {
        pick.href = link.href;
        pick.textContent = row.dataset.cta;
      }
    }
  } catch {
    statusLine.textContent = statusLine.dataset.error;
  } finally {
    clearTimeout(timer);
  }
}
loadClients();
