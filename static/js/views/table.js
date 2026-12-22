/* ReqDesk – Tabellenansicht */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  const BASE_COLS = [
    { id: "key", label: "ID", def: true },
    { id: "type", label: "Typ", def: true },
    { id: "title", label: "Titel", def: true },
    { id: "status", label: "Status", def: true },
    { id: "priority", label: "Priorität", def: true },
    { id: "assignee", label: "Zuständig", def: true },
    { id: "document", label: "Dokument", def: true },
    { id: "links", label: "Links", def: true },
    { id: "tags", label: "Tags", def: false },
    { id: "updated_at", label: "Geändert", def: true },
    { id: "created_by", label: "Erstellt von", def: false },
    { id: "created_at", label: "Erstellt am", def: false },
  ];

  const T = RD.views.table = {
    f: null, sort: { key: "key", dir: 1 }, page: 0, pageSize: 100, selected: new Set(), showDesc: true, pid: null,
    view: null, viewCols: null, // aktive gespeicherte Ansicht und ihre Spalten

    cols() {
      const custom = (RD.cfg().fields || []).map((f) => ({ id: "f:" + f.id, label: f.name, def: f.show === "1" }));
      return BASE_COLS.concat(custom);
    },
    visibleCols() {
      let saved = null;
      try { saved = JSON.parse(localStorage.getItem("rd_cols_" + S.project.id)); } catch (e) { /* */ }
      if (this.viewCols) saved = this.viewCols;
      return this.cols().filter((c) => (saved ? saved.includes(c.id) : c.def) || c.id === "key" || c.id === "title");
    },

    emptyFilter: () => ({ q: "", type: "", status: "", priority: "", doc: "", assignee: "", links: "", heading: "hide", cf: {} }),

    applyView(v) {
      const d = v.data || {}, f = this.emptyFilter(), src = d.f || {}, cfg = RD.cfg();
      Object.keys(f).forEach((k) => { if (k !== "cf" && src[k] != null) f[k] = String(src[k]); });
      Object.entries(src.cf || {}).forEach(([k, x]) => { if (x) f.cf[k] = String(x); });
      // Filter auf inzwischen Gelöschtes würden eine leere Tabelle ohne erkennbaren Grund ergeben
      const known = { type: cfg.types, status: cfg.statuses, priority: cfg.priorities, doc: S.docs };
      const gone = Object.keys(known).filter((k) => f[k] && f[k][0] !== "_" && !known[k].some((x) => String(x.id) === f[k]));
      gone.forEach((k) => { f[k] = ""; });
      if (gone.length) RD.toast(`Ansicht „${v.name}“ filtert nach etwas, das es nicht mehr gibt. Dieser Filter wurde weggelassen.`, "err");
      this.f = f; this.view = v.id; this.page = 0;
      this.sort = d.sort && d.sort.key ? { key: String(d.sort.key), dir: d.sort.dir < 0 ? -1 : 1 } : { key: "key", dir: 1 };
      this.viewCols = Array.isArray(d.cols) ? d.cols.map(String) : null;
      this.showDesc = d.showDesc !== false;
    },
    viewData() { return { f: this.f, sort: this.sort, cols: this.visibleCols().map((c) => c.id), showDesc: this.showDesc }; },
    /** Adresse auf genau diese Ansicht setzen; Filter aus einem Statistik-Link würden sie sonst verdrängen. */
    viewUrl(id) {
      const h = `#/p/${S.project.id}/table?view=${id}`;
      history.replaceState(null, "", h); S.route.query = { view: String(id) };
    },
    leaveView() { this.view = null; this.viewCols = null; },

    /** Adresse geändert, Seite gleich geblieben: ggf. andere Ansicht zeigen. */
    onQuery(r) { if (r.query.view && +r.query.view !== this.view) this.render(RD.$("#main"), r); },

    renderViews() {
      const sel = RD.$("#tView"); if (!sel) return;
      if (this.view && !S.views.some((v) => v.id === this.view)) { this.leaveView(); RD.setQuery("view", null); }
      sel.innerHTML = `<option value="">Ansicht: keine</option>${S.views.map((v) => `<option value="${v.id}" ${v.id === this.view ? "selected" : ""}>${esc(v.name)}</option>`).join("")}`;
    },

    viewMenu(anchor) {
      const v = S.views.find((x) => x.id === this.view);
      const run = async (fn) => { try { await fn(); S.views = await RD.get(`/api/projects/${S.project.id}/views`); this.renderViews(); this.renderTable(); } catch (e) { RD.fail(e); } };
      const items = [{ icon: "＋", label: "Als neue Ansicht speichern…", action: async () => {
        const d = await RD.form("Ansicht speichern", [{ name: "name", label: "Name (für alle im Projekt sichtbar)", required: true, placeholder: "z. B. Offene Muss-Anforderungen" }]);
        if (d) run(async () => {
          const n = await RD.post(`/api/projects/${S.project.id}/views`, { name: d.name, data: this.viewData() });
          this.viewCols = n.data.cols; this.view = n.id; this.viewUrl(n.id); RD.toast("Ansicht gespeichert", "ok");
        });
      } }];
      if (v) items.push(
        { icon: "✓", label: `„${v.name}“ überschreiben`, action: () => run(async () => { await RD.put("/api/views/" + v.id, { data: this.viewData() }); RD.toast("Ansicht überschrieben", "ok"); }) },
        { icon: "✎", label: "Umbenennen…", action: async () => {
          const d = await RD.form("Ansicht umbenennen", [{ name: "name", label: "Name", value: v.name, required: true }]);
          if (d) run(() => RD.put("/api/views/" + v.id, { name: d.name }));
        } },
        { icon: "⧉", label: "Link kopieren", action: () => RD.copy(`${location.origin}/#/p/${S.project.id}/table?view=${v.id}`, "Link kopiert") },
        "-",
        { icon: "🗑", label: "Ansicht löschen", action: async () => {
          if (await RD.confirm(`Ansicht „${v.name}“ für alle löschen? Die Elemente bleiben erhalten.`, "Löschen", true)) run(() => RD.del("/api/views/" + v.id));
        } });
      RD.menu(anchor, items);
    },

    async render(el, r) {
      if (this.pid !== S.project.id) { this.f = null; this.leaveView(); this.selected.clear(); this.pid = S.project.id; }
      const q = r.query || {};
      if (q.view && +q.view !== this.view) {
        const v = S.views.find((x) => x.id === +q.view);
        if (v) this.applyView(v);
        else { RD.toast("Diese Ansicht gibt es nicht mehr", "err"); RD.setQuery("view", null); }
      }
      if (!this.f || q.type || q.status || q.priority || q.doc || q.links || q.assignee || Object.keys(q).some((k) => k.startsWith("f_"))) {
        this.f = { q: q.q || "", type: q.type || "", status: q.status || "", priority: q.priority || "", doc: q.doc || "", assignee: q.assignee || "", links: q.links || "", heading: "hide", cf: {} };
        this.leaveView();
        Object.keys(q).forEach((k) => { if (k.startsWith("f_")) this.f.cf[k.slice(2)] = q[k]; });
        this.page = 0;
      }
      const cfg = RD.cfg(); const f = this.f;
      const assignees = [...new Set(S.items.map((i) => i.assignee).filter(Boolean))].sort();
      el.innerHTML = `<div class="page" style="max-width:none">
        <div class="page-head"><h1>Tabelle</h1><span class="muted" id="tCount"></span>
          <span class="right"></span>
          <select id="tView" class="view-sel" aria-label="Gespeicherte Ansicht"></select>
          <button class="btn" id="tViewMenu" title="Ansicht speichern oder verwalten" aria-label="Ansicht speichern oder verwalten">⋯</button>
          <button class="btn primary" id="tNew">＋ Neues Element</button>
          <button class="btn" id="tCols">Spalten ▾</button>
          <button class="btn" id="tExport" title="Gefilterte Ansicht als CSV">⭳ CSV</button></div>
        <div class="toolbar">
          <input type="search" id="fQ" placeholder="Suche in ID, Titel, Text, Tags…" value="${esc(f.q)}">
          <select id="fType"><option value="">Alle Typen</option>${RD.optionsHtml(cfg.types, f.type)}</select>
          <select id="fStatus"><option value="">Alle Status</option>${RD.optionsHtml(cfg.statuses, f.status)}<option value="_empty" ${f.status === "_empty" ? "selected" : ""}>(leer)</option></select>
          <select id="fPrio"><option value="">Alle Prioritäten</option>${RD.optionsHtml(cfg.priorities, f.priority)}<option value="_empty" ${f.priority === "_empty" ? "selected" : ""}>(leer)</option></select>
          <select id="fDoc"><option value="">Alle Dokumente</option><option value="_none" ${f.doc === "_none" ? "selected" : ""}>(ohne Dokument)</option>${S.docs.map((d) => `<option value="${d.id}" ${String(d.id) === String(f.doc) ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>
          <select id="fAssignee"><option value="">Alle Zuständigen</option><option value="_empty" ${f.assignee === "_empty" ? "selected" : ""}>(niemand)</option>${assignees.map((a) => `<option ${a === f.assignee ? "selected" : ""}>${esc(a)}</option>`).join("")}</select>
          ${RD.enumFields().map((x) => `<select data-fcf="${esc(x.id)}" title="${esc(x.name)}"><option value="">${esc(x.name)}: alle</option>${(x.options || []).map((o) => `<option ${o === f.cf[x.id] ? "selected" : ""}>${esc(o)}</option>`).join("")}<option value="_empty" ${f.cf[x.id] === "_empty" ? "selected" : ""}>(leer)</option></select>`).join("")}
          <select id="fLinks"><option value="">Links: alle</option>
            <option value="has" ${f.links === "has" ? "selected" : ""}>mit Links</option>
            <option value="none" ${f.links === "none" ? "selected" : ""}>ohne Links</option>
            <option value="suspect" ${f.links === "suspect" ? "selected" : ""}>verdächtige Links</option></select>
          <label class="chk small"><input type="checkbox" id="fHead" ${f.heading === "hide" ? "checked" : ""}> Überschriften ausblenden</label>
          <label class="chk small"><input type="checkbox" id="fDesc" ${this.showDesc ? "checked" : ""}> Text anzeigen</label>
          <button class="btn ghost sm" id="fReset">Filter zurücksetzen</button>
        </div>
        <div id="bulk"></div>
        <div class="table-wrap" id="tWrap"></div>
        <div class="pager" id="pager"></div></div>`;
      const bindF = (id, key, ev) => { RD.$(id).addEventListener(ev || "change", (e) => { this.f[key] = e.target.type === "checkbox" ? (e.target.checked ? "hide" : "") : e.target.value; this.page = 0; this.renderTable(); }); };
      RD.$("#fQ").addEventListener("input", RD.debounce((e) => { this.f.q = e.target.value; this.page = 0; this.renderTable(); }, 150));
      bindF("#fType", "type"); bindF("#fStatus", "status"); bindF("#fPrio", "priority"); bindF("#fDoc", "doc"); bindF("#fAssignee", "assignee"); bindF("#fLinks", "links"); bindF("#fHead", "heading");
      el.querySelectorAll("[data-fcf]").forEach((s) => { s.onchange = () => { this.f.cf[s.dataset.fcf] = s.value; this.page = 0; this.renderTable(); }; });
      RD.$("#fDesc").onchange = (e) => { this.showDesc = e.target.checked; this.renderTable(); };
      const reset = () => { this.f = null; this.leaveView(); history.replaceState(null, "", `#/p/${S.project.id}/table`); S.route.query = {}; this.render(el, S.route); };
      RD.$("#fReset").onclick = reset;
      RD.$("#tView").onchange = (e) => {
        if (!e.target.value) return reset();
        this.viewUrl(e.target.value); this.view = null; this.render(el, S.route);
      };
      RD.$("#tViewMenu").onclick = (e) => this.viewMenu(e.currentTarget);
      this.renderViews();
      RD.setQuery("view", this.view);
      RD.$("#tNew").onclick = () => this.create();
      RD.$("#tCols").onclick = (e) => this.colMenu(e.currentTarget);
      RD.$("#tExport").onclick = () => this.exportCsv();
      this.renderTable();
    },

    refresh() { this.renderViews(); const w = RD.$("#tWrap"); const top = w ? w.scrollTop : 0; this.renderTable(); if (w) RD.$("#tWrap").scrollTop = top; },

    linkInfo() {
      const lc = new Map(), sus = new Map();
      for (const l of S.links) {
        lc.set(l.source_id, (lc.get(l.source_id) || 0) + 1); lc.set(l.target_id, (lc.get(l.target_id) || 0) + 1);
        if (l.suspect) sus.set(l.source_id, (sus.get(l.source_id) || 0) + 1);
      }
      return { lc, sus };
    },

    filtered() {
      const f = this.f; const { lc, sus } = this.linkInfo();
      const q = f.q.trim().toLowerCase();
      const cfs = RD.enumFields().filter((x) => f.cf[x.id]);
      let rows = S.items.filter((i) => {
        if (f.heading === "hide" && i.type === "heading") return false;
        if (f.type && i.type !== f.type) return false;
        if (f.status && (f.status === "_empty" ? i.status : i.status !== f.status)) return false;
        if (f.priority && (f.priority === "_empty" ? i.priority : i.priority !== f.priority)) return false;
        if (f.doc && (f.doc === "_none" ? i.document_id : String(i.document_id) !== String(f.doc))) return false;
        if (f.assignee && (f.assignee === "_empty" ? i.assignee : i.assignee !== f.assignee)) return false;
        for (const x of cfs) {
          const v = i.fields[x.id];
          if (f.cf[x.id] === "_empty" ? v || !RD.fieldFor(x, i.type) : v !== f.cf[x.id]) return false;
        }
        if (f.links === "has" && !lc.get(i.id)) return false;
        if (f.links === "none" && lc.get(i.id)) return false;
        if (f.links === "suspect" && !sus.get(i.id)) return false;
        if (q && !(i.key + " " + i.title + " " + i.description + " " + i.tags.join(" ") + " " + i.assignee + " " + Object.values(i.fields).join(" ")).toLowerCase().includes(q)) return false;
        return true;
      });
      const k = this.sort.key, d = this.sort.dir;
      const val = (i) => {
        if (k === "key") return i.num;
        if (k === "links") return lc.get(i.id) || 0;
        if (k === "document") return RD.docName(i.document_id);
        if (k === "status") { const idx = RD.cfg().statuses.findIndex((s) => s.id === i.status); return idx < 0 ? 999 : idx; }
        if (k === "priority") { const idx = RD.cfg().priorities.findIndex((s) => s.id === i.priority); return idx < 0 ? -1 : idx; }
        if (k === "tags") return i.tags.join(",");
        if (k.startsWith("f:")) return String(i.fields[k.slice(2)] || "");
        return String(i[k] || "").toLowerCase();
      };
      rows.sort((a, b) => { const x = val(a), y = val(b); return (x < y ? -1 : x > y ? 1 : a.num - b.num) * d; });
      return { rows, lc, sus };
    },

    renderTable() {
      const { rows, lc, sus } = this.filtered();
      const cols = this.visibleCols(); const cfg = RD.cfg();
      const pages = Math.max(1, Math.ceil(rows.length / this.pageSize));
      if (this.page >= pages) this.page = pages - 1;
      const slice = rows.slice(this.page * this.pageSize, (this.page + 1) * this.pageSize);
      RD.$("#tCount").textContent = `${rows.length} von ${S.items.length} Elementen`;
      const cell = (c, i) => {
        switch (c.id) {
          case "key": return `<td class="nowrap"><span class="key btnlike" data-open="${i.id}">${esc(i.key)}</span></td>`;
          case "type": return `<td class="nowrap">${RD.typeBadge(i.type)}</td>`;
          case "title": return `<td class="title"><a href="javascript:void 0" data-open="${i.id}"><b>${esc(i.title) || '<span class="muted">(ohne Titel)</span>'}</b></a>${this.showDesc && i.description ? `<div class="desc">${esc(RD.plain(i.description, 180))}</div>` : ""}</td>`;
          case "status": return `<td><select data-set="status" data-id="${i.id}">${RD.optionsHtml(cfg.statuses, i.status, "—")}</select></td>`;
          case "priority": return `<td><select data-set="priority" data-id="${i.id}">${RD.optionsHtml(cfg.priorities, i.priority, "—")}</select></td>`;
          case "assignee": return `<td class="nowrap">${esc(i.assignee)}</td>`;
          case "document": return `<td class="small">${i.document_id ? `<a href="#/p/${S.project.id}/doc/${i.document_id}?item=${i.id}">${esc(RD.docName(i.document_id))}</a>` : '<span class="muted">—</span>'}</td>`;
          case "links": return `<td class="nowrap">${lc.get(i.id) || ""}${sus.get(i.id) ? ` <span class="suspect" title="verdächtig">⚠${sus.get(i.id)}</span>` : ""}</td>`;
          case "tags": return `<td>${i.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("")}</td>`;
          case "updated_at": return `<td class="small muted nowrap" title="${esc(i.updated_by)}">${RD.fmtDate(i.updated_at)}</td>`;
          case "created_at": return `<td class="small muted nowrap">${RD.fmtDate(i.created_at)}</td>`;
          case "created_by": return `<td class="small">${esc(i.created_by)}</td>`;
          default: return `<td class="small">${esc(i.fields[c.id.slice(2)] || "")}</td>`;
        }
      };
      const allSel = slice.length && slice.every((i) => this.selected.has(i.id));
      RD.$("#tWrap").innerHTML = rows.length ? `<table class="grid-t"><thead><tr>
          <th style="width:30px"><input type="checkbox" id="selAll" ${allSel ? "checked" : ""} title="Alle auf dieser Seite"></th>
          ${cols.map((c) => `<th class="sortable" data-sort="${c.id}">${esc(c.label)}${this.sort.key === c.id ? (this.sort.dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead>
        <tbody>${slice.map((i) => `<tr data-id="${i.id}" class="${this.selected.has(i.id) || RD.panel.itemId === i.id ? "sel" : ""}"><td><input type="checkbox" data-sel="${i.id}" ${this.selected.has(i.id) ? "checked" : ""}></td>${cols.map((c) => cell(c, i)).join("")}</tr>`).join("")}</tbody></table>`
        : '<div class="empty">Keine Elemente entsprechen den Filtern.</div>';
      RD.$("#pager").innerHTML = pages > 1 ? `<button class="btn sm" data-pg="-1" ${this.page === 0 ? "disabled" : ""}>‹ Zurück</button>
        <span class="small muted">Seite ${this.page + 1} / ${pages}</span>
        <button class="btn sm" data-pg="1" ${this.page >= pages - 1 ? "disabled" : ""}>Weiter ›</button>
        <select id="pgSize" style="min-height:26px">${[50, 100, 250, 500].map((n) => `<option ${n === this.pageSize ? "selected" : ""}>${n}</option>`).join("")}</select>` : "";
      this.bindTable(rows);
      this.renderBulk();
    },

    bindTable(rows) {
      const w = RD.$("#tWrap");
      w.onclick = (e) => {
        const o = e.target.closest("[data-open]");
        if (o) { e.preventDefault(); const id = +o.dataset.open; RD.setQuery("item", id); RD.panel.open(id); this.highlight(id); return; }
        const th = e.target.closest("th[data-sort]");
        if (th) { const k = th.dataset.sort; this.sort = { key: k, dir: this.sort.key === k ? -this.sort.dir : 1 }; this.renderTable(); }
      };
      w.onchange = async (e) => {
        const t = e.target;
        if (t.id === "selAll") {
          const { rows: r } = this.filtered();
          r.slice(this.page * this.pageSize, (this.page + 1) * this.pageSize).forEach((i) => (t.checked ? this.selected.add(i.id) : this.selected.delete(i.id)));
          this.renderTable(); return;
        }
        if (t.dataset.sel) { const id = +t.dataset.sel; t.checked ? this.selected.add(id) : this.selected.delete(id); t.closest("tr").classList.toggle("sel", t.checked); this.renderBulk(); return; }
        if (t.dataset.set) {
          const it = S.byId.get(+t.dataset.id);
          try { RD.applyItem(await RD.put("/api/items/" + it.id, { [t.dataset.set]: t.value, version: it.version })); }
          catch (err) { RD.fail(err); RD.refresh(); }
        }
      };
      RD.$$("#pager [data-pg]").forEach((b) => { b.onclick = () => { this.page += +b.dataset.pg; this.renderTable(); RD.$("#tWrap").scrollTop = 0; }; });
      const ps = RD.$("#pgSize"); if (ps) ps.onchange = () => { this.pageSize = +ps.value; this.page = 0; this.renderTable(); };
    },

    highlight(id) {
      RD.$$("#tWrap tr.sel").forEach((tr) => { if (!this.selected.has(+tr.dataset.id)) tr.classList.remove("sel"); });
      if (id) { const tr = RD.$(`#tWrap tr[data-id="${id}"]`); if (tr) { tr.classList.add("sel"); } }
    },

    renderBulk() {
      const b = RD.$("#bulk"); if (!b) return;
      // Auswahl auf existierende Elemente beschränken
      for (const id of [...this.selected]) if (!S.byId.has(id)) this.selected.delete(id);
      const n = this.selected.size;
      if (!n) { b.innerHTML = ""; return; }
      const cfg = RD.cfg();
      b.innerHTML = `<div class="bulkbar"><b>${n} ausgewählt</b>
        <select data-b="status"><option value="">Status setzen…</option>${RD.optionsHtml(cfg.statuses)}</select>
        <select data-b="priority"><option value="">Priorität setzen…</option>${RD.optionsHtml(cfg.priorities)}</select>
        <select data-b="type"><option value="">Typ setzen…</option>${RD.optionsHtml(cfg.types)}</select>
        <select data-b="document_id"><option value="">In Dokument verschieben…</option><option value="_none">(ohne Dokument)</option>${S.docs.map((d) => `<option value="${d.id}">${esc(d.name)}</option>`).join("")}</select>
        ${RD.enumFields().map((x) => `<select data-bf="${esc(x.id)}"><option value="">${esc(x.name)} setzen…</option>${(x.options || []).map((o) => `<option>${esc(o)}</option>`).join("")}</select>`).join("")}
        <button class="btn sm" data-bb="assignee">Zuständig setzen…</button>
        <button class="btn sm danger" data-bb="delete">Löschen</button>
        <button class="btn sm ghost right" data-bb="clear">Auswahl aufheben</button></div>`;
      b.querySelectorAll("select[data-b]").forEach((s) => {
        s.onchange = async () => {
          if (!s.value) return;
          const val = s.dataset.b === "document_id" ? (s.value === "_none" ? null : +s.value) : s.value;
          await this.bulk({ [s.dataset.b]: val });
        };
      });
      b.querySelectorAll("select[data-bf]").forEach((s) => {
        s.onchange = async () => {
          const x = RD.enumFields().find((y) => y.id === s.dataset.bf);
          const ids = [...this.selected].filter((id) => RD.fieldFor(x, S.byId.get(id).type));
          if (!s.value) return;
          if (!ids.length) { s.value = ""; RD.toast(`„${x.name}“ gilt nicht für die ausgewählten Elemente`, "err"); return; }
          await this.bulk({ fields_patch: { [x.id]: s.value } }, ids);
        };
      });
      b.querySelectorAll("[data-bb]").forEach((x) => {
        x.onclick = async () => {
          const a = x.dataset.bb;
          if (a === "clear") { this.selected.clear(); this.renderTable(); }
          else if (a === "assignee") {
            await RD.loadUsers();
            const d = await RD.form("Zuständig setzen", [{ name: "assignee", label: "Zuständig (leer = entfernen)", type: "select", options: [""].concat((S.users || []).map((u) => u.display_name || u.username)) }]);
            if (d) await this.bulk({ assignee: d.assignee });
          } else if (a === "delete") {
            if (!(await RD.confirm(`${n} Elemente löschen?`, "Löschen", true))) return;
            try { const r = await RD.post("/api/items/bulk", { ids: [...this.selected], action: "delete" }); this.selected.clear(); RD.deletedToast(n + (n === 1 ? " Element" : " Elemente") + " gelöscht", r.trash_id); RD.refresh(); } catch (e) { RD.fail(e); RD.refresh(); }
          }
        };
      });
    },

    async bulk(set, ids) {
      ids = ids || [...this.selected];
      try { await RD.post("/api/items/bulk", { ids, set }); RD.toast(`${ids.length} Elemente aktualisiert`, "ok"); await RD.refresh(); }
      catch (e) { RD.fail(e); RD.refresh(); }
    },

    async create() {
      const cfg = RD.cfg();
      const d = await RD.form("Neues Element", [
        { name: "type", label: "Typ", type: "select", value: (cfg.types.find((t) => t.id !== "heading") || cfg.types[0]).id, options: cfg.types.map((t) => ({ value: t.id, label: t.name })) },
        { name: "title", label: "Titel", required: true },
        { name: "document_id", label: "Dokument", type: "select", value: this.f.doc && this.f.doc !== "_none" ? this.f.doc : "", options: [{ value: "", label: "(ohne Dokument)" }].concat(S.docs.map((x) => ({ value: x.id, label: x.name }))) },
        { name: "description", label: "Beschreibung", type: "textarea", rows: 4 },
      ], "Anlegen");
      if (!d) return;
      try {
        d.document_id = d.document_id ? +d.document_id : null;
        const it = await RD.post(`/api/projects/${S.project.id}/items`, d);
        await RD.refresh();
        RD.setQuery("item", it.id); RD.panel.open(it.id);
      } catch (e) { RD.fail(e); }
    },

    colMenu(anchor) {
      const vis = this.visibleCols().map((c) => c.id);
      const cols = this.cols().filter((c) => c.id !== "key" && c.id !== "title");
      RD.modal({
        title: "Spalten",
        body: cols.map((c) => `<label class="chk"><input type="checkbox" value="${esc(c.id)}" ${vis.includes(c.id) ? "checked" : ""}> ${esc(c.label)}</label>`).join(""),
        collect: (m) => ["key", "title"].concat(RD.$$("input:checked", m).map((i) => i.value)),
      }).then((v) => { if (!v) return; if (this.view) this.viewCols = v; else localStorage.setItem("rd_cols_" + S.project.id, JSON.stringify(v)); this.renderTable(); });
    },

    exportCsv() {
      const { rows, lc } = this.filtered();
      const cols = this.visibleCols();
      const q = (s) => { s = String(s == null ? "" : s); return /[";\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
      const val = (c, i) => ({
        key: i.key, type: RD.typeName(i.type), title: i.title, status: RD.statusObj(i.status).name, priority: i.priority ? RD.prioObj(i.priority).name : "",
        assignee: i.assignee, document: RD.docName(i.document_id), links: lc.get(i.id) || 0, tags: i.tags.join(","), updated_at: i.updated_at, created_at: i.created_at, created_by: i.created_by,
      }[c.id] ?? (c.id.startsWith("f:") ? i.fields[c.id.slice(2)] || "" : ""));
      const ti = cols.findIndex((c) => c.id === "title") + 1;
      const head = cols.map((c) => c.label); head.splice(ti, 0, "Beschreibung");
      const lines = [head.map(q).join(";")].concat(rows.map((i) => { const r = cols.map((c) => val(c, i)); r.splice(ti, 0, i.description); return r.map(q).join(";"); }));
      RD.downloadText(`${S.project.key}_tabelle.csv`, "\ufeff" + lines.join("\r\n"), "text/csv;charset=utf-8");
    },
  };
})(window.RD);
