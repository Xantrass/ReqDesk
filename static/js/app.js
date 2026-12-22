/* ReqDesk – Anwendungszustand, Shell, Routing, Live-Aktualisierung */
"use strict";
(function (RD) {
  const esc = RD.esc;
  const S = RD.S = {
    user: null, projects: [], project: null, items: [], links: [], byId: new Map(), docs: [],
    seq: 0, locks: new Map(), route: null, pendingRefresh: false, online: true,
  };
  RD.views = {};

  // ---------------------------------------------------------------- Konfigurationshelfer
  RD.cfg = () => (S.project ? S.project.config : { types: [], statuses: [], priorities: [], link_roles: [], fields: [], coverage: [] });
  const find = (list, id) => list.find((x) => x.id === id);
  RD.typeObj = (id) => find(RD.cfg().types, id) || { id, name: id || "?", color: "#94a3b8" };
  RD.typeColor = (id) => RD.typeObj(id).color || "#94a3b8";
  RD.typeName = (id) => RD.typeObj(id).name;
  RD.statusObj = (id) => find(RD.cfg().statuses, id) || { id, name: id || "—", color: "#cbd5e1" };
  RD.prioObj = (id) => find(RD.cfg().priorities, id) || { id, name: id || "—", color: "#cbd5e1" };
  RD.roleName = (id, inverse) => { const r = find(RD.cfg().link_roles, id); return r ? (inverse ? r.inverse || r.name : r.name) : id; };
  // Eigene Felder: gilt das Feld für diesen Elementtyp? Welche zeigt das Dokument direkt an?
  RD.fieldFor = (f, type) => type !== "heading" && (!f.for || !f.for.length || f.for.includes(type));
  RD.enumFields = () => (RD.cfg().fields || []).filter((f) => f.type === "enum");
  RD.shownFields = () => (RD.cfg().fields || []).filter((f) => f.show === "1");
  RD.docName = (id) => { const d = S.docs.find((x) => x.id === id); return d ? d.name : ""; };

  RD.typeBadge = (id) => `<span class="badge"><span class="type-ic" style="background:${esc(RD.typeColor(id))}"></span>${esc(RD.typeName(id))}</span>`;
  RD.textLocked = (id) => !!RD.statusObj(id).text_locked;
  RD.statusBadge = (id) => { if (!id) return ""; const s = RD.statusObj(id); return `<span class="badge"><span class="dot" style="background:${esc(s.color || "#999")}"></span>${esc(s.name)}${s.text_locked ? ' <span title="Text in diesem Status gesperrt">🔒</span>' : ""}</span>`; };
  RD.prioBadge = (id) => { if (!id) return ""; const s = RD.prioObj(id); return `<span class="badge"><span class="dot" style="background:${esc(s.color || "#999")}"></span>${esc(s.name)}</span>`; };
  RD.optionsHtml = (list, sel, emptyLabel) =>
    (emptyLabel !== undefined ? `<option value="">${esc(emptyLabel)}</option>` : "") +
    list.map((o) => `<option value="${esc(o.id)}" ${o.id === sel ? "selected" : ""}>${esc(o.name)}</option>`).join("");

  RD.outline = (items) => {
    const c = [0, 0, 0, 0, 0, 0]; const res = {};
    for (const it of items) {
      if (it.type !== "heading") continue;
      const lv = Math.max(1, Math.min(6, it.level || 1));
      c[lv - 1]++; for (let j = lv; j < 6; j++) c[j] = 0;
      res[it.id] = c.slice(0, lv).join(".");
    }
    return res;
  };

  RD.linksOf = (id) => S.links.filter((l) => l.source_id === id || l.target_id === id);

  // ---------------------------------------------------------------- Daten laden
  function index() {
    S.byId = new Map(S.items.map((i) => [i.id, i]));
  }
  /** Bilder eines Elements (in der Reihenfolge des Hochladens). */
  RD.attsOf = (id) => (S.attachments || []).filter((a) => a.item_id === id);
  /** Bilder, die nicht im Text eingebettet sind. */
  RD.looseAtts = (it) => {
    const used = new Set([...String(it.description || "").matchAll(/\(anhang:(\d+)\)/g)].map((m) => +m[1]));
    return RD.attsOf(it.id).filter((a) => !used.has(a.id));
  };
  RD.loadProject = async function (pid) {
    const [p, data, docs, views] = await Promise.all([RD.get("/api/projects/" + pid), RD.get(`/api/projects/${pid}/items`), RD.get(`/api/projects/${pid}/documents`), RD.get(`/api/projects/${pid}/views`)]);
    S.views = views;
    S.project = p; S.items = data.items; S.links = data.links; S.seq = data.seq; S.docs = docs; S.attachments = data.attachments || [];
    index();
    localStorage.setItem("rd_last_project", pid);
  };
  RD.reloadData = async function () {
    if (!S.project) return;
    const pid = S.project.id, edits = S.edits;
    const [p, data, docs, views] = await Promise.all([RD.get("/api/projects/" + pid), RD.get(`/api/projects/${pid}/items`), RD.get(`/api/projects/${pid}/documents`), RD.get(`/api/projects/${pid}/views`)]);
    if (!S.project || S.project.id !== pid) return;
    if (S.edits !== edits) return RD.reloadData(); // inzwischen selbst gespeichert: Antwort ist womöglich älter
    S.views = views;
    S.project = p; S.items = data.items; S.links = data.links; S.seq = Math.max(S.seq, data.seq); S.docs = docs; S.attachments = data.attachments || [];
    index();
  };
  /** Nach eigenen Änderungen: Daten neu laden und aktuelle Ansicht aktualisieren. */
  RD.refresh = async function (opts) {
    try {
      await RD.reloadData();
      await redraw(opts);
    } catch (e) { RD.fail(e); }
  };
  async function redraw(opts) {
    RD.renderSidebar();
    const v = S.route && RD.views[S.route.view];
    if (v) { if (v.refresh) await v.refresh(opts || {}); else await v.render(RD.$("#main"), S.route); }
    if (RD.panel && RD.panel.itemId && !(opts && opts.skipPanel)) RD.panel.reload();
  }

  // Eigene Änderungen direkt in die geladenen Daten übernehmen, statt das ganze Projekt neu zu holen
  S.edits = 0;
  /** Vom Server bestätigtes Element übernehmen und anzeigen. */
  RD.applyItem = async function (it) {
    const old = S.byId.get(it.id);
    if (!old || old.document_id !== it.document_id) return RD.refresh(); // Reihenfolge und Zähler ändern sich mit
    S.edits++;
    S.items[S.items.indexOf(old)] = it;
    S.byId.set(it.id, it);
    // wie SUSPECT_TRIGGER in store.py
    let only = old.type === "heading" || it.type === "heading" ? null : it.id; // Überschriften ändern auch Gliederung und Nummern
    if (old.title !== it.title || old.description !== it.description) S.links.forEach((l) => { if (l.target_id === it.id && !l.suspect) { l.suspect = 1; only = null; } });
    try { await redraw({ only }); } catch (e) { RD.fail(e); }
  };
  /** Neu angelegtes Element einsortieren (wie _insert_sort in store.py). */
  RD.addItem = function (it) {
    S.edits++;
    S.items.forEach((i) => { if (i.document_id === it.document_id && i.sort >= it.sort) i.sort++; });
    S.items.push(it); S.byId.set(it.id, it);
    const d = S.docs.find((x) => x.id === it.document_id); if (d) d.item_count++;
  };
  RD.dropItem = function (id) {
    const it = S.byId.get(id); if (!it) return;
    S.edits++;
    S.items = S.items.filter((i) => i !== it); S.byId.delete(id);
    const d = S.docs.find((x) => x.id === it.document_id); if (d) d.item_count--;
  };
  /** Bilder eines Elements neu holen und das Element neu zeichnen (ohne das ganze Projekt zu laden). */
  RD.reloadAtts = async function (id) {
    try {
      const list = await RD.get(`/api/items/${id}/attachments`);
      S.edits++;
      S.attachments = (S.attachments || []).filter((a) => a.item_id !== id).concat(list);
      await redraw({ only: id, skipPanel: true });
    } catch (e) { RD.fail(e); }
  };
  RD.isEditing = () => !!document.querySelector(".inline-edit") || (RD.panel && RD.panel.dirty);

  // ---------------------------------------------------------------- Live-Aktualisierung
  let pollTimer = null;
  async function poll() {
    if (!S.project || document.hidden) return;
    try {
      const r = await RD.api("GET", `/api/projects/${S.project.id}/changes?since=${S.seq}`, undefined, { noAuthRedirect: true });
      setOnline(true);
      const me = S.user.display_name || S.user.username;
      const oldLocks = JSON.stringify([...S.locks.keys()].sort());
      S.locks = new Map(r.locks.map((l) => [l.item_id, l]));
      const lockChanged = oldLocks !== JSON.stringify([...S.locks.keys()].sort());
      const foreign = r.changes.filter((c) => c.user !== me);
      S.seq = r.seq;
      if (foreign.length || r.reset) {
        if (RD.isEditing()) { S.pendingRefresh = true; showPending(true); }
        else {
          const who = [...new Set(foreign.map((c) => c.user))].join(", ");
          await RD.refresh({ live: true });
          if (who) RD.toast("Aktualisiert – Änderungen von " + who);
        }
      } else if (lockChanged) {
        const v = S.route && RD.views[S.route.view];
        if (v && v.onLocks) v.onLocks();
        if (RD.panel) RD.panel.onLocks();
      }
      if (S.pendingRefresh && !RD.isEditing()) { S.pendingRefresh = false; showPending(false); await RD.refresh({ live: true }); }
    } catch (e) { setOnline(false); }
  }
  function setOnline(v) {
    if (S.online === v) return;
    S.online = v;
    const el = RD.$("#live"); if (el) { el.classList.toggle("off", !v); el.title = v ? "Verbunden – Live-Aktualisierung aktiv" : "Keine Verbindung zum Server"; }
  }
  function showPending(v) {
    const el = RD.$("#pending"); if (el) el.classList.toggle("hidden", !v);
  }
  RD.startPolling = () => { if (!pollTimer) pollTimer = setInterval(poll, 4000); };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });

  // ---------------------------------------------------------------- Shell
  RD.renderShell = function () {
    RD.$("#app").innerHTML = `
      <div class="shell">
        <header class="topbar">
          <button class="icon-btn" id="sideBtn" title="Projektleiste ein-/ausklappen" aria-label="Projektleiste ein-/ausklappen">☰</button>
          <a class="logo" href="#/"><img src="favicon.svg" alt="">ReqDesk</a>
          <select id="projSel" aria-label="Projekt wählen"></select>
          <div class="search"><input type="search" id="gsearch" placeholder="Suchen (ID oder Text)…  [/]" autocomplete="off"></div>
          <span id="pending" class="badge hidden" style="background:#f59e0b;color:#111;cursor:pointer" title="Neue Änderungen anderer Benutzer – nach dem Bearbeiten wird aktualisiert">● Änderungen</span>
          <div class="user">
            <span class="live" id="live" title="Verbunden – Live-Aktualisierung aktiv"></span>
            <button class="btn sm" id="themeBtn" title="Hell/Dunkel umschalten">◐</button>
            <a class="btn sm" href="#/me" id="meBtn"></a>
            <button class="btn sm" id="logoutBtn">Abmelden</button>
          </div>
        </header>
        <nav class="sidebar" id="sidebar"></nav>
        <main class="main" id="main"></main>
        <aside class="panel" id="panel"></aside>
      </div>`;
    setupBars();
    RD.$("#meBtn").textContent = S.user.display_name || S.user.username;
    RD.$("#logoutBtn").onclick = async () => { await RD.post("/api/logout"); location.hash = "#/"; location.reload(); };
    RD.$("#themeBtn").onclick = () => {
      // Schaltet immer sichtbar um; entspricht das Ziel dem Systemthema, folgt die App wieder dem System
      const sys = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      const cur = localStorage.getItem("rd_theme") || "auto";
      const next = (cur === "auto" ? sys : cur) === "dark" ? "light" : "dark";
      if (next === sys) localStorage.removeItem("rd_theme"); else localStorage.setItem("rd_theme", next);
      applyTheme();
      RD.toast("Darstellung: " + (next === "dark" ? "Dunkel" : "Hell") + (next === sys ? " (wie System)" : ""));
    };
    RD.$("#pending").onclick = () => { if (!RD.isEditing()) { S.pendingRefresh = false; showPending(false); RD.refresh(); } };
    RD.$("#projSel").onchange = (e) => { if (e.target.value) RD.go("#/p/" + e.target.value + "/docs"); else RD.go("#/"); };
    setupGlobalSearch();
    RD.panel.init(RD.$("#panel"));
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); RD.$("#gsearch").focus(); }
    });
  };

  // Leisten: breit = dauerhaft ein-/ausgeklappt (gemerkt), schmal = Überlagerung
  const narrow = () => matchMedia("(max-width: 900px)").matches;
  const shell = () => RD.$(".shell");
  function setupBars() {
    const sh = shell();
    sh.classList.toggle("side-off", localStorage.getItem("rd_side") === "0");
    sh.classList.toggle("outline-off", localStorage.getItem("rd_outline") === "0");
    RD.$("#sideBtn").onclick = () => {
      if (narrow()) { sh.classList.remove("outline-open"); sh.classList.toggle("side-open"); }
      else localStorage.setItem("rd_side", sh.classList.toggle("side-off") ? "0" : "1");
    };
    sh.addEventListener("click", (e) => {
      if (!e.target.closest("#sideBtn") && (!e.target.closest(".sidebar") || e.target.closest("a"))) sh.classList.remove("side-open");
      if (!e.target.closest("#docOl") && (!e.target.closest(".doc-outline") || e.target.closest("[data-go]"))) sh.classList.remove("outline-open");
    });
    addEventListener("resize", () => sh.classList.remove("side-open", "outline-open"));
  }
  RD.CRAMPED = 780; // Mindestbreite für Gliederung + Dokument neben offener Eigenschaftsleiste (wie app.css)
  const cramped = () => narrow() || (RD.$("#panel").classList.contains("open") && RD.$(".main").clientWidth < RD.CRAMPED);
  RD.toggleOutline = () => {
    const sh = shell();
    if (cramped()) { sh.classList.remove("side-open"); sh.classList.toggle("outline-open"); }
    else localStorage.setItem("rd_outline", sh.classList.toggle("outline-off") ? "0" : "1");
  };

  function applyTheme() {
    const t = localStorage.getItem("rd_theme") || "auto";
    if (t === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", t);
  }
  applyTheme();

  RD.renderProjectSelect = function () {
    const sel = RD.$("#projSel"); if (!sel) return;
    sel.innerHTML = `<option value="">— Projekte —</option>` +
      S.projects.map((p) => `<option value="${p.id}" ${S.project && S.project.id === p.id ? "selected" : ""}>${esc(p.key)} · ${esc(p.name)}</option>`).join("");
  };

  RD.renderSidebar = function () {
    const sb = RD.$("#sidebar"); if (!sb) return;
    const r = S.route || {};
    const a = (href, ic, label, active, cls) => `<a class="nav ${cls || ""} ${active ? "active" : ""}" href="${href}"><span class="ic">${ic}</span>${label}</a>`;
    let h = a("#/", "▦", "Alle Projekte", r.view === "projects");
    if (S.project && r.pid) {
      const p = "#/p/" + S.project.id;
      h += `<div class="sec">${esc(S.project.key)} · ${esc(S.project.name)}</div>`;
      h += a(p, "◔", "Statistiken", r.view === "stats");
      h += a(p + "/docs", "▤", "Dokumente", r.view === "docs");
      h += S.docs.map((d) => `<a class="nav doc ${r.view === "document" && +r.did === d.id ? "active" : ""}" href="${p}/doc/${d.id}" title="${esc(d.name)}">${esc(d.name)}<span class="cnt">${d.item_count}</span></a>`).join("");
      h += a(p + "/table", "☰", "Tabelle", r.view === "table");
      h += a(p + "/trace", "⇄", "Traceability", r.view === "trace");
      h += a(p + "/io", "⇅", "Import / Export", r.view === "io");
      h += a(p + "/trash", "🗑", "Papierkorb", r.view === "trash");
      h += a(p + "/settings", "⚙", "Projekteinstellungen", r.view === "settings");
    }
    h += `<div class="sec">System</div>`;
    h += a("#/me", "☺", "Mein Konto", r.view === "me");
    if (S.user.is_admin) h += a("#/admin", "⛭", "Benutzer & Sicherung", r.view === "admin");
    sb.innerHTML = h;
  };

  // ---------------------------------------------------------------- Globale Suche
  function setupGlobalSearch() {
    const inp = RD.$("#gsearch");
    inp.addEventListener("keydown", async (e) => {
      if (e.key === "Enter" && /^[A-Za-z][A-Za-z0-9_]*-\d+$/.test(inp.value.trim())) {
        try { const it = await RD.get("/api/items/by-key/" + encodeURIComponent(inp.value.trim())); inp.value = ""; inp.blur(); RD.openItemAnywhere(it); } catch (err) { /* Picker übernimmt */ }
      }
    });
    RD.itemPicker(inp, (it) => { inp.value = ""; inp.blur(); RD.openItemAnywhere(it); }, { get projectId() { return S.project && S.project.id; } });
  }

  RD.openItemAnywhere = function (it) {
    if (it.document_id) RD.go(`#/p/${it.project_id}/doc/${it.document_id}?item=${it.id}`);
    else RD.go(`#/p/${it.project_id}/table?item=${it.id}`);
  };

  // ---------------------------------------------------------------- Routing
  RD.go = (hash) => { if (location.hash === hash) route(); else location.hash = hash; };
  RD.setQuery = (key, val) => {
    const [path, qs] = location.hash.split("?");
    const p = new URLSearchParams(qs || "");
    if (val == null || val === "") p.delete(key); else p.set(key, val);
    const s = p.toString();
    history.replaceState(null, "", path + (s ? "?" + s : ""));
    S.route.query = Object.fromEntries(p.entries());
  };

  function parse() {
    const raw = location.hash.replace(/^#\/?/, "");
    const [path, qs] = raw.split("?");
    const seg = path.split("/").filter(Boolean);
    const query = Object.fromEntries(new URLSearchParams(qs || "").entries());
    const r = { path, query, view: "projects" };
    if (seg[0] === "p" && seg[1]) {
      r.pid = +seg[1];
      const sub = seg[2] || "";
      r.view = { "": "stats", docs: "docs", doc: "document", table: "table", trace: "trace", io: "io", trash: "trash", settings: "settings" }[sub] || "stats";
      if (sub === "doc") r.did = +seg[3];
    } else if (seg[0] === "admin") r.view = "admin";
    else if (seg[0] === "me") r.view = "me";
    else if (seg[0] === "item") { r.view = "itemkey"; r.key = seg[1]; }
    return r;
  }

  let routing = 0;
  async function route() {
    const r = parse();
    const token = ++routing;
    const prev = S.route;
    if (r.view === "itemkey") {
      try { const it = await RD.get("/api/items/by-key/" + encodeURIComponent(r.key)); RD.openItemAnywhere(it); }
      catch (e) { RD.fail(e); history.back(); }
      return;
    }
    if (RD.panel.dirty && !(prev && prev.path === r.path)) {
      if (!(await RD.confirm("Ungespeicherte Änderungen im Detailpanel verwerfen?", "Verwerfen", true))) {
        history.replaceState(null, "", "#/" + prev.path + (prev.query && Object.keys(prev.query).length ? "?" + new URLSearchParams(prev.query) : ""));
        return;
      }
      RD.panel.dirty = false;
    }
    // Nur Item-Parameter geändert? Dann nicht neu rendern.
    if (prev && prev.path === r.path && prev.view === r.view) {
      S.route = r;
      const v = RD.views[r.view];
      if (v && v.onQuery) v.onQuery(r);
      if (r.query.item) { RD.panel.open(+r.query.item); if (v && v.highlight) v.highlight(+r.query.item, true); }
      else RD.panel.close(true);
      return;
    }
    try {
      if (r.pid) {
        if (!S.project || S.project.id !== r.pid) await RD.loadProject(r.pid);
      } else {
        S.project = null;
      }
      if (token !== routing) return;
      S.route = r;
      RD.renderProjectSelect();
      RD.renderSidebar();
      const main = RD.$("#main");
      main.scrollTop = 0;
      const v = RD.views[r.view];
      if (RD.views.current && RD.views.current.destroy) RD.views.current.destroy();
      RD.views.current = v;
      await v.render(main, r);
      if (r.query.item) { RD.panel.open(+r.query.item); if (v.highlight) v.highlight(+r.query.item, true); }
      else RD.panel.close(true);
    } catch (e) {
      RD.fail(e);
      if (e.status === 404) RD.go("#/");
    }
  }
  RD.route = route;
  window.addEventListener("hashchange", route);
  window.addEventListener("beforeunload", (e) => { if (RD.isEditing()) { e.preventDefault(); e.returnValue = ""; } });

  RD.refreshProjects = async () => { S.projects = await RD.get("/api/projects"); RD.renderProjectSelect(); };
})(window.RD);
