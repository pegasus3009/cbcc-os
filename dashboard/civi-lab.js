(function () {
  "use strict";
  const open = document.getElementById("civiLabOpen");
  if (!open) return;
  const lab = document.createElement("aside");
  lab.id = "civiLab";
  lab.hidden = true;
  lab.setAttribute("aria-label", "Civi Lab");
  document.body.append(lab);
  const node = (parent, tag, text, cls) => {
    const e = document.createElement(tag);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    parent.append(e);
    return e;
  };
  const button = (parent, label, action, cls) => {
    const e = node(parent, "button", label, cls);
    e.type = "button";
    e.onclick = action;
    return e;
  };
  async function api(action, value = "", provider) {
    const r = await fetch("/civi-lab", {method:"POST", headers:{"Content-Type":"application/json","X-Civi-Lab":"1"},
      body:JSON.stringify({action,value,provider})});
    const data = await r.json();
    if (!r.ok) throw Error(r.status === 403 ? window.t("lab.owner") :
      typeof data.detail === "string" ? data.detail : window.t("lab.error"));
    return data;
  }
  const head = node(lab, "header");
  node(head, "strong", "Civi Lab");
  const dock = button(head, window.t("lab.collapse"), () => {
    dock.textContent = lab.classList.toggle("dock") ? window.t("lab.expand") : window.t("lab.collapse");
  });
  button(head, window.t("lab.close"), () => {lab.hidden = true; open.focus();});
  const nav = node(lab,"nav");
  const names = ["Research","Compare","Browser","Models"];
  const tabs = names.map(name => button(nav, "Civi " + name, () => show(name)));
  const panels = names.map(() => node(lab,"section"));
  const [research,compare,browser,models] = panels;
  let current = "Research", watching = false;
  function show(name) {
    current = name;
    lab.hidden = false;
    panels.forEach((p,i) => {
      p.hidden = names[i] !== name;
      tabs[i].classList.toggle("active", !p.hidden);
    });
    if (name === "Browser") poll();
    if (name === "Models" && !modelList.childElementCount) detect();
  }
  window.openCiviLab = () => show(current);
  lab.onkeydown = e => {if (e.key === "Escape") lab.hidden = true;};
  const choices = [["anthropic-cli","Claude Code"],["anthropic-api","Claude API"],
    ["openai-oauth","ChatGPT · Codex"],["openai","OpenAI API"],["gemini","Gemini API"]];
  function select(parent, list) {
    const s = node(parent,"select");
    list.forEach(([v,t]) => {node(s,"option",t).value = v;});
    s.setAttribute("aria-label",window.t("lab.answer_model"));
    return s;
  }
  function question(panel, title) {
    node(panel,"p",title + " " + window.t("lab.public"));
    const q = node(panel,"textarea");
    q.placeholder = window.t("lab.placeholder");
    q.setAttribute("aria-label",window.t("lab.question"));
    q.maxLength = panel === research ? 350 : 8000;
    return q;
  }
  const cq = question(compare,window.t("lab.compare"));
  const cols = node(compare,"div","","grid");
  const cards = [choices.slice(0,2),choices.slice(2,4),choices.slice(4)].map(group => {
    const c = node(cols,"article"), label = node(c,"label"), enabled = node(label,"input");
    enabled.type = "checkbox";
    enabled.checked = true;
    enabled.setAttribute("aria-label",window.t("lab.select", {model:group[0][1]}));
    const s = select(label,group);
    const out = node(c,"output");
    s.onchange = () => {out.textContent = ""; compareStatus.textContent = "";};
    return {enabled,s,out};
  });
  const compareStatus = node(compare,"p");
  const run = button(compare,window.t("lab.run"),async () => {
    const q = cq.value.trim(), selected = cards.filter(c => c.enabled.checked);
    if (!q || selected.length < 2) { compareStatus.textContent = window.t("lab.minimum"); return; }
    run.disabled = cq.disabled = true;
    cards.forEach(c => {c.s.disabled = c.enabled.disabled = true; c.out.textContent = "";});
    let done = 0, good = 0;
    const status = () => {compareStatus.textContent = window.t("lab.status", {done,total:selected.length,good});};
    status();
    await Promise.all(selected.map(async c => {
      c.out.textContent = window.t("lab.waiting");
      try {
        const r = await api("ask",q,c.s.value);
        c.out.textContent = r.model + "\n\n" + r.text;
        good++;
      } catch (e) {c.out.textContent = e.message;}
      done++; status();
    }));
    cards.forEach(c => {c.s.disabled = c.enabled.disabled = false;});
    run.disabled = cq.disabled = false;
  },"run");
  const rq = question(research,window.t("lab.research"));
  const urls = node(research,"textarea");
  urls.placeholder = window.t("lab.optional");
  urls.setAttribute("aria-label",window.t("lab.links"));
  const bar = node(research,"footer"), author = select(bar,choices);
  const start = button(bar,window.t("lab.start"),investigate,"run");
  const progress = node(research,"progress");
  progress.value = 0;
  const msg = node(research,"p");
  msg.setAttribute("role","status");
  const results = node(research,"div","","grid"), report = node(research,"output");
  async function investigate() {
    const q = rq.value.trim();
    if (!q) {msg.textContent = window.t("lab.topic");return;}
    start.disabled = urls.disabled = rq.disabled = author.disabled = true;
    results.replaceChildren(); report.textContent = "";
    progress.max = 8; progress.value = 0;
    msg.textContent = window.t("lab.searching");
    try {
      const lines = [...new Set(urls.value.split("\n").map(x => x.trim()).filter(Boolean))];
      if (lines.length > 6) throw Error(window.t("lab.limit"));
      const sources = lines.length ? lines.map(url => {
        let u;
        try { u = new URL(url); } catch (e) { throw Error(window.t("lab.invalid")); }
        if (!["https:", "http:"].includes(u.protocol) || u.username || u.password)
          throw Error(window.t("lab.http"));
        return {url:u.href,title:u.hostname};
      }) : (await api("search",q)).sources;
      if (!sources.length) throw Error(window.t("lab.empty"));
      progress.max = sources.length + 2; progress.value = 1;
      const docs = [], rows = sources.map(({title,url},i) => {
        const box = node(results,"article"), link = node(box,"a","["+(i+1)+"] "+title);
        link.href = url; link.target = "_blank"; link.rel = "noopener noreferrer";
        return node(box,"p",window.t("lab.pending"));
      });
      for (const [i,item] of sources.entries()) {
        msg.textContent = window.t("lab.reading", {n:i+1,total:sources.length});
        try {
          const {text} = await api("read",item.url);
          docs.push("["+(i+1)+"] "+text);
          rows[i].textContent = window.t("lab.read");
          node(node(rows[i].parentElement,"details"),"summary",window.t("lab.excerpt")).after(document.createTextNode(text));
        } catch (e) {rows[i].textContent = e.message;}
        progress.value++;
      }
      if (!docs.length) throw Error(window.t("lab.unreadable"));
      msg.textContent = window.t("lab.summary", {n:docs.length});
      const r = await api("ask",window.t("lab.prompt")+" "+window.t("lab.evidence")+"\n"+q+"\n\n"+docs.join("\n\n"),author.value);
      report.textContent = r.text;
      progress.value++;
      msg.textContent = window.t("lab.complete", {model:r.model,n:docs.length,total:sources.length});
    } catch (e) {msg.textContent = e.message;}
    finally {start.disabled = urls.disabled = rq.disabled = author.disabled = false;}
  }
  function infoPair(panel, text) {
    const box = node(panel,"div",text);
    if (window.JavisInfo) box.innerHTML = window.JavisInfo.pair(box.innerHTML, window.t("info.more"));
  }
  infoPair(browser,window.t("lab.browser"));
  const actions = node(browser,"footer");
  button(actions,window.t("lab.personal"),() => {lab.hidden = true;window.JavisNav.go("browser");});
  button(actions,window.t("lab.draft"),() => {
    const input = document.getElementById("chatInput");
    input.value += window.t("lab.request");
    input.dispatchEvent(new Event("input",{bubbles:true}));
    if (!lab.classList.contains("dock")) dock.click();
    input.focus();
  });
  const note = node(browser,"p"), img = node(browser,"img"), log = node(browser,"output");
  img.hidden = true; img.alt = window.t("lab.latest");
  const phase = {start:window.t("lab.began"),end:window.t("lab.ended"),frame:window.t("lab.captured"),error:window.t("lab.failed")};
  const brain = () => window.currentBrainPath?.() || "brain";
  async function poll() {
    if (watching || lab.hidden || current !== "Browser") return;
    watching = true;
    const id = brain();
    if (img.dataset.brain !== id) {
      img.hidden = true; img.removeAttribute("src"); log.textContent = ""; img.dataset.brain = id;
    }
    try {
      const {events} = await api("watch",id);
      if (id !== brain()) {img.hidden = true; log.textContent = ""; return;}
      note.textContent = events.length ? window.t("lab.recent", {brain:id}) : window.t("lab.idle");
      const frame = events.slice().reverse().find(x => x.image);
      img.hidden = !frame;
      if (frame) {
        const src = "/files/raw?brain="+encodeURIComponent(id)+"&path="+encodeURIComponent(frame.image);
        if (src !== img.getAttribute("src")) img.src = src;
      }
      log.textContent = events.reverse().map(x => new Date(x.time*1000).toLocaleTimeString()+" · "+phase[x.state]+" · "+x.tool).join("\n");
    } catch (e) {note.textContent=e.message;img.hidden=true;log.textContent="";}
    finally {watching=false;setTimeout(poll,1800);}
  }
  infoPair(models,window.t("lab.hardware"));
  const refresh = button(models,window.t("lab.refresh"),detect), spec = node(models,"output"), modelList = node(models,"div","","grid");
  async function detect() {
    if (refresh.disabled) return;
    refresh.disabled = true;
    modelList.replaceChildren();
    spec.textContent = window.t("lab.detect");
    try {
      const v = await api("hardware");
      spec.textContent = v.cpu+" · "+v.cores+" CPU · RAM "+v.ram_gb+" GB\n"+(v.gpu_name||window.t("lab.gpu"))+(v.vram_gb?" · VRAM "+v.vram_gb+" GB":"")+"\n\n";
      for (const m of v.models) {
        const c = node(modelList,"article");
        node(c,"strong",m.name); node(c,"p",m.size_gb+" GB · "+m.note);
      }
      if (!v.models.length) spec.textContent += window.t("lab.none");
    } catch (e) {spec.textContent = e.message;}
    finally {refresh.disabled=false;}
  }
})();
