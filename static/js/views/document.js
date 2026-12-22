/* ReqDesk – Dokumentliste und Dokumentansicht */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  RD.exportDocMenu = (anchor, did) => RD.menu(anchor, [
    { icon: "🖨", label: "Drucken / als PDF speichern", action: () => window.open(`/api/documents/${did}/export?format=print`, "_blank") },
    { icon: "⭳", label: "HTML (auch für Word)", action: () => RD.download(`/api/documents/${did}/export?format=html`) },
    { icon: "⭳", label: "Markdown", action: () => RD.download(`/api/documents/${did}/export?format=md`) },
    { icon: "⭳", label: "CSV (Excel)", action: () => RD.download(`/api/documents/${did}/export?format=csv`) },
    { icon: "⭳", label: "ReqIF", action: () => RD.download(`/api/documents/${did}/export?format=reqif`) },
  ]);

  async function editDocMeta(doc) {
    const d = await RD.form("Dokument bearbeiten", [
      { name: "name", label: "Name", value: doc.name, required: true },
      { name: "status", label: "Status", type: "select", value: doc.status, options: [{ value: "draft", label: "Entwurf" }, { value: "in_review", label: "In Review" }, { value: "approved", label: "Freigegeben" }, { value: "obsolete", label: "Obsolet" }] },
      { name: "description", label: "Beschreibung (Markdown)", type: "textarea", value: doc.description, rows: 4 },
    ]);
    if (!d) return false;
    await RD.put("/api/documents/" + doc.id, d);
    return true;
  }
  const DOC_STATUS = { draft: "Entwurf", in_review: "In Review", approved: "Freigegeben", obsolete: "Obsolet" };

  async function deleteDoc(doc) {
    const v = await RD.modal({
      title: "Dokument löschen",
      body: `<div>Dokument „${esc(doc.name)}“ löschen?</div><label class="chk"><input type="checkbox" id="keepItems"> Elemente behalten (werden zu „ohne Dokument“)</label>`,
      buttons: [{ label: "Abbrechen", value: null }, { label: "Löschen", value: "ok", danger: true }],
      collect: (m) => m.querySelector("#keepItems").checked,
    });
    if (v === null) return false;
    const r = await RD.del(`/api/documents/${doc.id}${v ? "?keep_items=1" : ""}`);
    RD.deletedToast(`Dokument „${doc.name}“ gelöscht`, r.trash_id);
    return true;
  }

  // ---------------------------------------------------------------- Dokumentliste
  RD.views.docs = {
    render(el) {
      const pid = S.project.id;
      el.innerHTML = `<div class="page">
        <div class="page-head"><h1>Dokumente</h1><span class="muted">${esc(S.project.name)}</span>
          <button class="btn primary right" id="newDoc">＋ Neues Dokument</button></div>
        ${S.docs.length ? `<div class="table-wrap"><table class="grid-t"><thead><tr><th>Name</th><th>Beschreibung</th><th>Status</th><th>Elemente</th><th>Geändert</th><th></th></tr></thead><tbody>
          ${S.docs.map((d) => `<tr data-id="${d.id}"><td><a href="#/p/${pid}/doc/${d.id}"><b>${esc(d.name)}</b></a></td>
            <td class="desc">${esc(RD.plain(d.description, 120))}</td><td>${esc(DOC_STATUS[d.status] || d.status)}</td>
            <td>${d.item_count}</td><td class="small muted nowrap">${RD.fmtDate(d.updated_at)}<br>${esc(d.updated_by)}</td>
            <td class="nowrap"><button class="icon-btn" data-a="edit" title="Bearbeiten">✎</button><button class="icon-btn" data-a="exp" title="Exportieren">⭳</button><button class="icon-btn" data-a="del" title="Löschen">🗑</button></td></tr>`).join("")}
          </tbody></table></div>`
        : `<div class="card empty">Noch keine Dokumente. Lege ein Dokument an oder importiere eines (CSV/ReqIF) unter „Import / Export“.</div>`}
        <div class="muted small" style="margin-top:14px">${S.items.filter((i) => !i.document_id).length} Elemente ohne Dokument – sichtbar in der <a href="#/p/${pid}/table">Tabelle</a>.</div>
      </div>`;
      RD.$("#newDoc").onclick = async () => {
        const d = await RD.form("Neues Dokument", [
          { name: "name", label: "Name", required: true, placeholder: "z. B. Lastenheft" },
          { name: "description", label: "Beschreibung", type: "textarea", rows: 3 },
        ], "Anlegen");
        if (!d) return;
        try { const doc = await RD.post(`/api/projects/${pid}/documents`, d); await RD.reloadData(); RD.go(`#/p/${pid}/doc/${doc.id}`); } catch (e) { RD.fail(e); }
      };
      el.querySelectorAll("[data-a]").forEach((b) => {
        b.onclick = async () => {
          const doc = S.docs.find((d) => d.id === +b.closest("tr").dataset.id);
          try {
            if (b.dataset.a === "edit" && (await editDocMeta(doc))) RD.refresh();
            if (b.dataset.a === "del" && (await deleteDoc(doc))) RD.refresh();
            if (b.dataset.a === "exp") RD.exportDocMenu(b, doc.id);
          } catch (e) { RD.fail(e); }
        };
      });
    },
  };

  // ---------------------------------------------------------------- Dokumentansicht
  // Ablegen auf einem Dokument in der Projektleiste: ans Ende dieses Dokuments
  const sideDoc = (e) => {
    const a = V.drag && e.target.closest && e.target.closest(".sidebar a[href*='/doc/']");
    const m = a && a.getAttribute("href").match(/\/doc\/(\d+)$/);
    return m ? { a, did: +m[1] } : null;
  };
  document.addEventListener("dragover", (e) => {
    // beim Ziehen an den Rand: Dokument scrollen (oben zählt die feste Kopfzeile mit)
    const sc = V.drag && RD.$("#docScroll");
    if (sc) {
      const r = sc.getBoundingClientRect(), head = RD.$(".doc-head"), hb = head ? head.getBoundingClientRect().bottom : r.top;
      const top = Math.max(r.top, hb);
      if (e.clientX > r.left && e.clientX < r.right) {
        if (e.clientY < top + 50 && e.clientY > r.top - 20) sc.scrollTop -= 24;
        else if (e.clientY > r.bottom - 50) sc.scrollTop += 24;
      }
    }
    const t = sideDoc(e);
    RD.$$(".sidebar .drop-doc").forEach((x) => { if (!t || x !== t.a) x.classList.remove("drop-doc"); });
    if (t) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; t.a.classList.add("drop-doc"); }
  });
  document.addEventListener("drop", (e) => {
    const t = sideDoc(e); if (!t) return;
    e.preventDefault(); t.a.classList.remove("drop-doc");
    const drag = V.drag; V.endDrag();
    V.moveTo(drag, t.did, "end");
  });
  document.addEventListener("dragend", () => RD.$$(".sidebar .drop-doc").forEach((x) => x.classList.remove("drop-doc")));

  const V = RD.views.document = {
    did: null, sel: null, filter: "", typeFilter: "", editingId: null, newId: null, editVersion: null,

    doc() { return S.docs.find((d) => d.id === this.did); },
    items() { return S.items.filter((i) => i.document_id === this.did).sort((a, b) => a.sort - b.sort || a.id - b.id); },

    async render(el, r) {
      if (this.did !== r.did) { this.sel = null; this.filter = ""; this.typeFilter = ""; }
      this.did = r.did; this.editingId = null;
      const doc = this.doc();
      if (!doc) { el.innerHTML = '<div class="page"><div class="card empty">Dokument nicht gefunden.</div></div>'; return; }
      el.innerHTML = `<div class="doc-layout">
        <div class="doc-outline" id="docOutline"></div>
        <div class="doc-scroll" id="docScroll">
          <div class="doc-head">
            <button class="icon-btn" id="docOl" title="Gliederung ein-/ausklappen" aria-label="Gliederung ein-/ausklappen">☷</button>
            <h1 id="docTitle" title="Klicken zum Bearbeiten">${esc(doc.name)}</h1>
            <span class="badge">${esc(DOC_STATUS[doc.status] || doc.status)}</span>
            <input type="search" id="docGoto" placeholder="Gehe zu ID  [G]" title="ID eingeben, z. B. ${esc(S.project.key)}-42 oder nur 42, dann Enter" aria-label="Gehe zu ID" autocomplete="off" spellcheck="false">
            <input type="search" id="docFilter" placeholder="Im Dokument filtern…" value="${esc(this.filter)}" style="width:190px">
            <select id="docType"><option value="">Alle Typen</option>${RD.optionsHtml(RD.cfg().types.filter((t) => t.id !== "heading"), this.typeFilter)}</select>
            <span class="right"></span>
            <button class="btn primary" id="docNew">＋ Neu ▾</button>
            <button class="btn" id="docBase" title="Baselines (eingefrorene Stände)">⚑ Baselines</button>
            <button class="btn" id="docExp">⭳ Export ▾</button>
            <button class="icon-btn" id="docMore" title="Weitere">⋯</button>
          </div>
          <div class="doc-paper" id="docPaper"></div>
        </div></div>`;
      RD.$("#docOl").onclick = () => RD.toggleOutline();
      RD.$("#docTitle").onclick = async () => { try { if (await editDocMeta(this.doc())) RD.refresh(); } catch (e) { RD.fail(e); } };
      RD.$("#docFilter").oninput = RD.debounce((e) => { this.filter = e.target.value; this.renderPaper(); }, 150);
      RD.$("#docGoto").onkeydown = (e) => {
        // nicht weiterreichen: sonst öffnet Enter das angesprungene Element zum Bearbeiten
        if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); this.goto(e.target.value); }
        else if (e.key === "Escape") { e.stopPropagation(); e.target.value = ""; e.target.blur(); }
      };
      RD.$("#docType").onchange = (e) => { this.typeFilter = e.target.value; this.renderPaper(); };
      RD.$("#docNew").onclick = (e) => this.newMenu(e.currentTarget, this.sel);
      RD.$("#docExp").onclick = (e) => RD.exportDocMenu(e.currentTarget, this.did);
      RD.$("#docBase").onclick = () => this.baselines();
      RD.$("#docMore").onclick = (e) => RD.menu(e.currentTarget, [
        { icon: "✎", label: "Name / Beschreibung bearbeiten", action: async () => { try { if (await editDocMeta(this.doc())) RD.refresh(); } catch (er) { RD.fail(er); } } },
        { icon: "⇆", label: "ReqIF abgleichen (Änderungen prüfen)…", action: async () => { const f = await RD.pickFile(".reqif,.reqifz,.xml"); if (f) RD.reqifReview(S.project.id, this.did, f); } },
        { icon: "⇅", label: "CSV / ReqIF importieren…", action: () => RD.go(`#/p/${S.project.id}/io?doc=${this.did}`) },
        { icon: "⇄", label: "Traceability-Matrix dieses Dokuments", action: () => RD.go(`#/p/${S.project.id}/trace?rows=${this.did}`) },
        "-",
        { icon: "🗑", label: "Dokument löschen", action: async () => { try { if (await deleteDoc(this.doc())) { await RD.reloadData(); RD.go(`#/p/${S.project.id}/docs`); } } catch (er) { RD.fail(er); } } },
      ]);
      this.renderPaper();
      this.bindKeys();
      if (this.pendingGoto) { const id = this.pendingGoto; this.pendingGoto = null; requestAnimationFrame(() => this.highlight(id, true)); }
    },

    /** „Gehe zu“: springt zum Element mit dieser ID, auch in einem anderen Dokument. */
    async goto(raw) {
      const inp = RD.$("#docGoto");
      let key = String(raw || "").trim().toUpperCase();
      if (!key) return;
      if (/^\d+$/.test(key)) key = S.project.key.toUpperCase() + "-" + key;
      let it = S.items.find((i) => i.key.toUpperCase() === key);
      if (!it) { // anderes Projekt?
        try { it = await RD.get("/api/items/by-key/" + encodeURIComponent(key)); } catch (e) { it = null; }
        if (!it) { RD.toast(`${key} gibt es nicht`, "err"); if (inp) inp.select(); return; }
      }
      if (inp) { inp.value = ""; inp.blur(); }
      if (it.project_id !== S.project.id || !it.document_id) { RD.toast(it.document_id ? `${it.key} steht in einem anderen Projekt` : `${it.key} steht in keinem Dokument`); RD.openItemAnywhere(it); return; }
      if (it.document_id !== this.did) { this.pendingGoto = it.id; RD.go(`#/p/${S.project.id}/doc/${it.document_id}`); return; }
      if (!this.matches(it)) { // vom Filter ausgeblendet: Filter aufheben
        this.filter = ""; this.typeFilter = "";
        RD.$("#docFilter").value = ""; RD.$("#docType").value = "";
        this.renderPaper();
        RD.toast("Filter aufgehoben, damit " + it.key + " sichtbar ist");
      }
      this.highlight(it.id, true);
      if (RD.panel.itemId && !RD.panel.dirty) { RD.setQuery("item", it.id); RD.panel.open(it.id); }
    },

    destroy() { document.removeEventListener("keydown", V._keyHandler); },

    /** opts.only: nur dieses Element neu zeichnen (bei großen Dokumenten deutlich schneller) */
    async refresh(opts) {
      if (this.editingId) return;
      if (opts && opts.only && this.redrawItem(opts.only)) return;
      const sc = RD.$("#docScroll"); const top = sc ? sc.scrollTop : 0;
      if (!this.doc()) { RD.go(`#/p/${S.project.id}/docs`); return; }
      const t = RD.$("#docTitle"); if (t) t.textContent = this.doc().name;
      this.renderPaper();
      if (sc) sc.scrollTop = top;
    },

    redrawItem(id) {
      const it = S.byId.get(id), el = RD.$("#wi-" + id);
      if (!it || !el || it.type === "heading" || !this.matches(it)) return false;
      const mine = S.links.filter((l) => l.source_id === id || l.target_id === id);
      const t = document.createElement("template");
      t.innerHTML = this.itemHtml(it, {}, mine.length, mine.filter((l) => l.source_id === id && l.suspect).length).trim();
      el.replaceWith(t.content.firstChild);
      return true;
    },

    onLocks() { if (!this.editingId) this.refresh(); },

    matches(it) {
      if (it.type === "heading") return true;
      if (this.typeFilter && it.type !== this.typeFilter) return false;
      if (this.filter) {
        const q = this.filter.toLowerCase();
        return (it.key + " " + it.title + " " + it.description + " " + it.tags.join(" ")).toLowerCase().includes(q);
      }
      return true;
    },

    /** Bilder, die nicht im Text stehen, als Vorschauleiste unter dem Element. */
    looseHtml(it) {
      const loose = RD.looseAtts(it);
      return loose.length ? `<div class="att-strip">${loose.map((a) => `<img class="att-img" src="/api/attachments/${a.id}" data-att="${a.id}" alt="${esc(a.name)}" title="${esc(a.name)}" loading="lazy">`).join("")}</div>` : "";
    },

    itemHtml(it, nums, linkCount, suspect) {
      const lk = S.locks.get(it.id);
      const foreign = lk && lk.user_id !== S.user.id;
      const tools = `<div class="tools">
        <button class="icon-btn" data-t="edit" title="Bearbeiten (Enter)">✎</button>
        <button class="icon-btn" data-t="add" title="Danach einfügen">＋</button>
        <button class="icon-btn" data-t="up" title="Nach oben (Alt+↑)">↑</button>
        <button class="icon-btn" data-t="down" title="Nach unten (Alt+↓)">↓</button>
        ${it.type === "heading" ? `<button class="icon-btn" data-t="out" title="Ebene höher (Umschalt+Tab)">⇤</button><button class="icon-btn" data-t="in" title="Ebene tiefer (Tab)">⇥</button>` : ""}
        <button class="icon-btn" data-t="info" title="Details, Links, Historie">ⓘ</button>
        <button class="icon-btn" data-t="del" title="Löschen (Entf)">🗑</button></div>`;
      const cls = `wi ${it.id === this.sel ? "sel" : ""} ${foreign ? "locked" : ""}`;
      const grip = `<span class="grip" draggable="true" title="Ziehen zum Verschieben${it.type === "heading" ? " (mit Kapitel)" : ""}">⠿</span>`;
      const lockHtml = foreign ? `<span class="badge" style="color:var(--warn)">🔒 ${esc(lk.user)}</span>` : "";
      if (it.type === "heading") {
        return `<div class="${cls} heading l${it.level}" data-id="${it.id}" id="wi-${it.id}">
          ${grip}<div class="h"><span class="num">${nums[it.id]}</span><span class="ttl">${esc(it.title) || '<span class="muted">(ohne Titel)</span>'}</span>${lockHtml}</div>
          ${it.description ? `<div class="md muted">${RD.md(it.description)}</div>` : ""}${tools}</div>`;
      }
      return `<div class="${cls} req" data-id="${it.id}" id="wi-${it.id}" style="border-left-color:${esc(RD.typeColor(it.type))}">
        ${grip}<div class="line1"><span class="key">${esc(it.key)}</span><span class="ttl">${esc(it.title) || '<span class="muted">(ohne Titel)</span>'}</span></div>
        ${it.description ? `<div class="body md">${RD.md(it.description)}</div>` : ""}
        ${this.looseHtml(it)}
        <div class="meta">${RD.typeBadge(it.type)}${RD.shownFields().filter((f) => it.fields[f.id]).map((f) => `<span class="badge" title="${esc(f.name)}">${esc(it.fields[f.id])}</span>`).join("")}${RD.statusBadge(it.status)}${RD.prioBadge(it.priority)}
          ${linkCount ? `<span class="badge" title="Links">⇄ ${linkCount}</span>` : ""}
          ${suspect ? `<span class="badge suspect" title="Verdächtige Links – verlinktes Element wurde geändert">⚠ ${suspect}</span>` : ""}
          ${it.assignee ? `<span class="badge">👤 ${esc(it.assignee)}</span>` : ""}
          ${it.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("")}${lockHtml}</div>${tools}</div>`;
    },

    renderPaper() {
      const paper = RD.$("#docPaper"); if (!paper) return;
      const doc = this.doc(); const items = this.items(); const nums = RD.outline(items);
      const lc = new Map(), sus = new Map();
      for (const l of S.links) {
        lc.set(l.source_id, (lc.get(l.source_id) || 0) + 1); lc.set(l.target_id, (lc.get(l.target_id) || 0) + 1);
        if (l.suspect) sus.set(l.source_id, (sus.get(l.source_id) || 0) + 1);
      }
      const vis = items.filter((i) => this.matches(i));
      paper.innerHTML = (doc.description ? `<div class="doc-desc md">${RD.md(doc.description)}</div>` : "") +
        (items.length ? vis.map((it) => this.itemHtml(it, nums, lc.get(it.id), sus.get(it.id))).join("")
          : `<div class="empty">Das Dokument ist leer. Beginne mit einer Überschrift oder Anforderung.</div>`) +
        `<div class="doc-end"><button class="btn sm" data-end="heading">＋ Überschrift</button>
          ${RD.cfg().types.filter((t) => t.id !== "heading").map((t) => `<button class="btn sm" data-end="${esc(t.id)}"><span class="type-ic" style="background:${esc(t.color)}"></span>${esc(t.name)}</button>`).join("")}</div>`;
      // Gliederung
      const ol = RD.$("#docOutline");
      const heads = items.filter((i) => i.type === "heading");
      ol.innerHTML = `<div class="small muted" style="padding:0 8px 8px;font-weight:600">GLIEDERUNG</div>` +
        (heads.length ? heads.map((h) => `<div class="ol" data-go="${h.id}" style="padding-left:${8 + (h.level - 1) * 14}px" title="${esc(h.title)}"><span class="n">${nums[h.id]}</span>${esc(h.title)}</div>`).join("")
          : '<div class="muted small" style="padding:0 8px">Keine Überschriften</div>') +
        `<div class="small muted" style="padding:14px 8px 0">${items.filter((i) => i.type !== "heading").length} Elemente${this.filter || this.typeFilter ? ` · ${vis.filter((i) => i.type !== "heading").length} sichtbar` : ""}</div>`;
      ol.querySelectorAll("[data-go]").forEach((o) => { o.onclick = () => this.highlight(+o.dataset.go, true); });
      this.bindPaper(paper);
    },

    bindPaper(paper) {
      paper.onclick = (e) => {
        const end = e.target.closest("[data-end]");
        if (end) { const items = this.items(); this.insert(end.dataset.end, items.length ? items[items.length - 1].id : null); return; }
        if (e.target.closest("a")) return;
        const wi = e.target.closest(".wi"); if (!wi) return;
        const id = +wi.dataset.id;
        const t = e.target.closest("[data-t]");
        this.select(id);
        if (!t) { if (RD.panel.itemId && RD.panel.itemId !== id && !RD.panel.dirty) { RD.setQuery("item", id); RD.panel.open(id); } return; }
        const a = t.dataset.t;
        if (a === "edit") this.edit(id);
        else if (a === "add") this.newMenu(t, id);
        else if (a === "up" || a === "down") this.move(id, a);
        else if (a === "in" || a === "out") this.indent(id, a === "in" ? 1 : -1);
        else if (a === "info") { RD.setQuery("item", id); RD.panel.open(id); }
        else if (a === "del") this.remove(id);
      };
      this.bindDrag(paper);
      paper.ondblclick = (e) => {
        if (e.target.closest(".inline-edit, [data-t], a")) return;
        const wi = e.target.closest(".wi"); if (wi) this.edit(+wi.dataset.id);
      };
    },

    // ---------------------------------------------------------------- Drag and Drop
    /** Ziehen am Griff ⠿; Überschriften nehmen ihr Kapitel mit. Ablegen im Dokument oder auf einem Dokument in der Projektleiste. */
    bindDrag(paper) {
      const clear = () => RD.$$(".drop-before, .drop-after").forEach((x) => x.classList.remove("drop-before", "drop-after"));
      paper.ondragstart = (e) => {
        const g = e.target.closest && e.target.closest(".grip");
        const wi = g && g.closest(".wi");
        if (!wi || this.editingId) { if (g) e.preventDefault(); return; }
        const items = this.items(), id = +wi.dataset.id, i = items.findIndex((x) => x.id === id);
        if (i < 0) { e.preventDefault(); return; }
        const [s, end] = this.section(items, i);
        this.drag = { id, ids: items.slice(s, end).map((x) => x.id) };
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", S.byId.get(id).key);
        e.dataTransfer.setDragImage(wi, 12, 12);
        requestAnimationFrame(() => this.drag && this.drag.ids.forEach((x) => { const el = RD.$("#wi-" + x); if (el) el.classList.add("dragging"); }));
      };
      const isFiles = (e) => !this.drag && e.dataTransfer && [...e.dataTransfer.types].includes("Files");
      const fileTarget = (e) => { const wi = e.target.closest && e.target.closest(".wi.req"); return wi && !e.target.closest(".inline-edit") ? wi : null; };
      paper.ondragover = (e) => {
        if (isFiles(e)) {
          const wi = fileTarget(e);
          RD.$$(".wi.file-over").forEach((x) => { if (x !== wi) x.classList.remove("file-over"); });
          if (wi) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; wi.classList.add("file-over"); }
          return;
        }
        if (!this.drag) return;
        const t = this.dropTarget(e);
        clear();
        if (!t) { e.dataTransfer.dropEffect = "none"; return; }
        e.preventDefault(); e.dataTransfer.dropEffect = "move";
        t.el.classList.add(t.before ? "drop-before" : "drop-after");
      };
      paper.ondragleave = (e) => { if (!paper.contains(e.relatedTarget)) { clear(); RD.$$(".wi.file-over").forEach((x) => x.classList.remove("file-over")); } };
      paper.ondrop = (e) => {
        if (isFiles(e)) {
          RD.$$(".wi.file-over").forEach((x) => x.classList.remove("file-over"));
          const wi = fileTarget(e), files = RD.imageFiles(e.dataTransfer);
          if (!wi || !files.length) return;
          e.preventDefault();
          const id = +wi.dataset.id;
          RD.uploadImages(id, files).then((atts) => {
            if (!atts.length) return;
            RD.toast(`${S.byId.get(id).key}: ${atts.length === 1 ? "Bild angehängt" : atts.length + " Bilder angehängt"}`, "ok");
            RD.reloadAtts(id);
            if (RD.panel.itemId === id) RD.panel.refreshAfterLink(true);
          });
          return;
        }
        if (!this.drag) return;
        e.preventDefault();
        const t = this.dropTarget(e), drag = this.drag;
        clear(); this.endDrag();
        if (!t) return;
        const rest = this.items().filter((x) => !drag.ids.includes(x.id));
        let after = t.id;
        if (t.before) { const k = rest.findIndex((x) => x.id === t.id); after = k > 0 ? rest[k - 1].id : "top"; }
        const all = this.items(), start = all.findIndex((x) => x.id === drag.ids[0]);
        if ((start > 0 ? all[start - 1].id : "top") === after) return; // steht schon dort
        this.moveTo(drag, this.did, after);
      };
      paper.ondragend = () => { clear(); this.endDrag(); };
    },
    dropTarget(e) {
      const wi = e.target.closest(".wi");
      if (!wi) {
        if (!e.target.closest(".doc-end")) return null;
        const vis = RD.$$("#docPaper .wi:not(.dragging)"); const last = vis[vis.length - 1];
        return last ? { el: last, id: +last.dataset.id, before: false } : null;
      }
      const id = +wi.dataset.id;
      if (this.drag.ids.includes(id)) return null;
      const r = wi.getBoundingClientRect();
      return { el: wi, id, before: e.clientY < r.top + r.height / 2 };
    },
    endDrag() { RD.$$(".wi.dragging").forEach((x) => x.classList.remove("dragging")); this.drag = null; },
    async moveTo(drag, did, after) {
      if (!drag) return;
      try {
        await RD.post("/api/items/move", { ids: drag.ids, document_id: did, after });
        await RD.refresh();
        if (did === this.did) this.highlight(drag.id, true);
        else RD.toast(`${S.byId.get(drag.id).key}${drag.ids.length > 1 ? ` und ${drag.ids.length - 1} weitere` : ""} nach „${RD.docName(did)}“ verschoben`, "ok");
      } catch (err) { RD.fail(err); RD.refresh(); }
    },

    select(id) {
      this.sel = id;
      RD.$$(".wi.sel").forEach((x) => x.classList.remove("sel"));
      const el = RD.$("#wi-" + id); if (el) el.classList.add("sel");
    },

    highlight(id, scroll) {
      if (id == null) return;
      this.select(id);
      const el = RD.$("#wi-" + id);
      if (el && scroll) {
        el.scrollIntoView({ block: "center", behavior: "smooth" });
        el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
      }
    },

    newMenu(anchor, afterId) {
      const types = RD.cfg().types;
      RD.menu(anchor, types.map((t) => ({ icon: `<span class="type-ic" style="background:${esc(t.color)}"></span>`, label: t.name + (afterId ? " einfügen" : " am Ende"), action: () => this.insert(t.id, afterId || (this.items().slice(-1)[0] || {}).id || null) })));
    },

    async insert(type, afterId) {
      const items = this.items();
      let level = 1;
      if (type === "heading") {
        const idx = afterId ? items.findIndex((i) => i.id === afterId) : -1;
        for (let k = idx; k >= 0; k--) if (items[k].type === "heading") { level = items[k].level; break; }
      }
      try {
        const it = await RD.post(`/api/projects/${S.project.id}/items`, { document_id: this.did, after: afterId || "top", type, level, title: "" });
        this.newId = it.id; this.sel = it.id;
        RD.addItem(it); RD.renderSidebar();
        this.renderPaper();
        this.edit(it.id);
      } catch (e) { RD.fail(e); }
    },

    async edit(id) {
      if (this.editingId) {
        if (this.editingId === id) return;
        const ok = await this.saveInline(); if (!ok) return;
      }
      const it = S.byId.get(id); if (!it) return;
      const known = S.locks.get(id);
      if (known && known.user_id !== S.user.id) { RD.toast(`${known.user} bearbeitet dieses Element gerade`, "err"); return; }
      const cfg = RD.cfg();
      const el = RD.$("#wi-" + id);
      if (!el) return;
      this.editingId = id; this.editVersion = it.version;
      const isH = it.type === "heading";
      const box = document.createElement("div");
      box.className = "inline-edit"; box.dataset.id = id; box.id = "wi-" + id;
      box.innerHTML = `
        <div class="r"><span class="key" style="align-self:center">${esc(it.key)}</span>
          <select data-e="type">${RD.optionsHtml(cfg.types, it.type)}</select>
          <select data-e="level" class="${isH ? "" : "hidden"}" title="Ebene">${[1, 2, 3, 4, 5, 6].map((l) => `<option value="${l}" ${l === it.level ? "selected" : ""}>Ebene ${l}</option>`).join("")}</select>
          <input type="text" class="t" data-e="title" value="${esc(it.title)}" placeholder="${isH ? "Überschrift" : "Titel"}"></div>
        <textarea data-e="description" rows="${isH ? 2 : 5}" placeholder="Beschreibung (Markdown: **fett**, *kursiv*, - Liste, | Tabelle |, [[ID]] verweist)">${esc(it.description)}</textarea>
        <div class="r" style="margin:8px 0 0;align-items:center">
          <select data-e="status" class="${isH ? "hidden" : ""}">${RD.optionsHtml(cfg.statuses, it.status, "Status —")}</select>
          <select data-e="priority" class="${isH ? "hidden" : ""}">${RD.optionsHtml(cfg.priorities, it.priority, "Priorität —")}</select>
          ${RD.shownFields().filter((f) => f.type === "enum").map((f) => `<select data-ef="${esc(f.id)}" title="${esc(f.name)}" class="${RD.fieldFor(f, it.type) ? "" : "hidden"}"><option value="">${esc(f.name)} —</option>${(f.options || []).map((o) => `<option ${o === it.fields[f.id] ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`).join("")}
          <button class="btn sm ghost" data-e-a="flow" title="Flowchart-Vorlage (Mermaid) in die Beschreibung einfügen">＋ Flowchart</button>
          <button class="btn sm ghost" data-e-a="img" title="Bild hochladen und in die Beschreibung einfügen (auch per Strg+V oder Hineinziehen)">＋ Bild</button>
          <span class="small muted hidden" data-textlock>🔒 Text gesperrt – zum Ändern zuerst den Status wechseln</span>
          <span class="small muted">Strg+Enter speichern · Esc abbrechen</span>
          <span class="right"></span>
          <button class="btn sm" data-e-a="cancel">Abbrechen</button>
          <button class="btn sm primary" data-e-a="save">Speichern</button></div>`;
      el.replaceWith(box);
      const typeSel = box.querySelector("[data-e=type]");
      typeSel.onchange = () => {
        const h = typeSel.value === "heading";
        box.querySelector("[data-e=level]").classList.toggle("hidden", !h);
        box.querySelector("[data-e=status]").classList.toggle("hidden", h);
        box.querySelector("[data-e=priority]").classList.toggle("hidden", h);
        box.querySelectorAll("[data-ef]").forEach((s) => s.classList.toggle("hidden", !RD.fieldFor(RD.cfg().fields.find((f) => f.id === s.dataset.ef), typeSel.value)));
      };
      const applyTextLock = () => {
        const locked = !isH && !!(it.title || it.description) && RD.textLocked(it.status) && RD.textLocked(box.querySelector("[data-e=status]").value);
        box.querySelector("[data-textlock]").classList.toggle("hidden", !locked);
        box.querySelectorAll("[data-e=title],[data-e=description]").forEach((i) => { i.readOnly = locked; });
        box.querySelector("[data-e-a=flow]").classList.toggle("hidden", locked);
        box.querySelector("[data-e-a=img]").classList.toggle("hidden", locked);
      };
      box.querySelector("[data-e=status]").onchange = applyTextLock;
      applyTextLock();
      box.querySelector("[data-e-a=flow]").onclick = () => RD.insertText(box.querySelector("[data-e=description]"), RD.DIAGRAM_TEMPLATE);
      const descTa = box.querySelector("[data-e=description]");
      RD.bindImageInput(descTa, id);
      box.querySelector("[data-e-a=img]").onclick = async () => {
        const files = await RD.pickFile("image/png,image/jpeg,image/gif,image/webp", true);
        if (!files || !files.length) return;
        const atts = await RD.uploadImages(id, files);
        if (atts.length) RD.insertText(descTa, atts.map(RD.imageMd).join("\n") + "\n");
      };
      box.querySelector("[data-e-a=save]").onclick = () => this.saveInline();
      box.querySelector("[data-e-a=cancel]").onclick = () => this.cancelInline();
      box.onkeydown = (e) => {
        if ((e.ctrlKey || e.metaKey) && (e.key === "Enter" || e.key === "s")) { e.preventDefault(); this.saveInline(); }
        else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); this.cancelInline(); }
        else if (e.key === "Enter" && e.target.dataset.e === "title") { e.preventDefault(); box.querySelector("[data-e=description]").focus(); }
      };
      const t = box.querySelector("[data-e=title]"); t.focus(); t.setSelectionRange(t.value.length, t.value.length);
      this.lockInline(id, box); // nicht abwarten: der Editor soll sofort da sein
    },

    /** Sperranfragen laufen nacheinander, damit ein Freigeben nie vor dem zugehörigen Sperren ankommt. */
    lockQueue: Promise.resolve(),
    queueLock(fn) { this.lockQueue = this.lockQueue.then(fn).catch(() => {}); },
    unlockInline(id) { clearInterval(this.lockTimer); this.queueLock(() => RD.del(`/api/items/${id}/lock`)); },
    lockInline(id, box) {
      const state = () => JSON.stringify([...box.querySelectorAll("[data-e],[data-ef]")].map((i) => i.value));
      const before = state();
      // Sperre läuft nach 90 s ab: solange der Editor offen ist, verlängern
      clearInterval(this.lockTimer);
      const timer = this.lockTimer = setInterval(() => {
        if (box.isConnected) this.queueLock(() => RD.post(`/api/items/${id}/lock`)); else clearInterval(timer);
      }, 40000);
      this.queueLock(async () => {
        try {
          const r = await RD.post(`/api/items/${id}/lock`);
          if (r.ok) return;
          S.locks.set(id, r.lock);
          if (this.editingId !== id || !box.isConnected) return;
          if (state() === before) {
            this.editingId = null;
            this.refresh();
            RD.toast(`${r.lock.user} bearbeitet dieses Element gerade`, "err");
          } else RD.toast(`${r.lock.user} bearbeitet dieses Element gerade. Deine Eingabe bleibt offen, speichern geht erst danach.`, "err");
        } catch (e) { if (this.editingId === id) RD.fail(e); }
      });
    },

    /** Mehrfaches Auslösen (z. B. zweimal Strg+Enter) wartet auf denselben Speichervorgang. */
    saveInline() {
      if (!this.saving) this.saving = this.doSaveInline().finally(() => { this.saving = null; });
      return this.saving;
    },
    async doSaveInline() {
      const id = this.editingId; if (!id) return true;
      const box = RD.$(`.inline-edit[data-id="${id}"]`);
      if (!box) { this.editingId = null; return true; }
      const v = (n) => box.querySelector(`[data-e=${n}]`).value;
      const body = { type: v("type"), title: v("title"), description: v("description"), version: this.editVersion };
      if (body.type === "heading") body.level = +v("level"); else { body.status = v("status"); body.priority = v("priority"); }
      const patch = {};
      box.querySelectorAll("[data-ef]:not(.hidden)").forEach((s) => { patch[s.dataset.ef] = s.value; });
      if (Object.keys(patch).length) body.fields_patch = patch;
      let saved = null;
      try {
        saved = await RD.put("/api/items/" + id, body);
      } catch (e) {
        if (e.status === 409) {
          const r = await RD.confirm(e.message + ". Trotzdem überschreiben?", "Überschreiben", true);
          if (!r) return false;
          delete body.version;
          try { await RD.put("/api/items/" + id, body); } catch (e2) { RD.fail(e2); return false; }
        } else { RD.fail(e); return false; }
      }
      this.unlockInline(id);
      this.editingId = null; this.newId = null;
      await (saved ? RD.applyItem(saved) : RD.refresh());
      this.highlight(id);
      return true;
    },

    cancelInline() {
      const id = this.editingId; if (!id || this.saving) return;
      const box = RD.$(`.inline-edit[data-id="${id}"]`);
      let only = id;
      const empty = box && !box.querySelector("[data-e=title]").value.trim() && !box.querySelector("[data-e=description]").value.trim();
      this.unlockInline(id);
      this.editingId = null;
      if (this.newId === id && empty) {
        RD.dropItem(id); RD.renderSidebar(); only = null;
        RD.del("/api/items/" + id).catch(() => RD.refresh());
        this.sel = null;
      }
      this.newId = null;
      this.refresh({ only });
      if (this.sel) this.highlight(this.sel);
    },

    section(items, i) {
      const it = items[i];
      if (it.type !== "heading") return [i, i + 1];
      let j = i + 1;
      while (j < items.length && !(items[j].type === "heading" && items[j].level <= it.level)) j++;
      return [i, j];
    },

    async move(id, dir) {
      const items = this.items();
      const i = items.findIndex((x) => x.id === id); if (i < 0) return;
      const [s, e] = this.section(items, i);
      const ids = items.slice(s, e).map((x) => x.id);
      let after;
      if (dir === "up") {
        if (s === 0) return;
        let k = s - 1;
        if (items[s].type === "heading") {
          // vorherige Sektion gleicher Ebene suchen
          let p = s - 1;
          while (p >= 0 && items[p].type !== "heading") p--;
          if (p >= 0 && items[p].level === items[s].level) k = p;
          else if (p >= 0 && items[p].level > items[s].level) {
            while (p >= 0 && !(items[p].type === "heading" && items[p].level <= items[s].level)) p--;
            k = p >= 0 && items[p].level === items[s].level ? p : s - 1;
          }
        }
        after = k > 0 ? items[k - 1].id : "top";
      } else {
        if (e >= items.length) return;
        const nx = items[e];
        if (items[s].type === "heading" && nx.type === "heading" && nx.level >= items[s].level) after = items[this.section(items, e)[1] - 1].id;
        else after = nx.id;
      }
      try {
        await RD.post("/api/items/move", { ids, document_id: this.did, after });
        await RD.refresh();
        this.highlight(id, true);
      } catch (err) { RD.fail(err); }
    },

    async indent(id, delta) {
      const items = this.items();
      const i = items.findIndex((x) => x.id === id);
      if (i < 0 || items[i].type !== "heading") return;
      const [s, e] = this.section(items, i);
      const heads = items.slice(s, e).filter((x) => x.type === "heading");
      if (heads.some((h) => h.level + delta < 1 || h.level + delta > 6)) return RD.toast("Ebene außerhalb 1–6", "err");
      try {
        for (const h of heads) await RD.put("/api/items/" + h.id, { level: h.level + delta, version: h.version });
        await RD.refresh();
        this.highlight(id);
      } catch (err) { RD.fail(err); RD.refresh(); }
    },

    async remove(id) {
      const it = S.byId.get(id); if (!it) return;
      const items = this.items();
      const i = items.findIndex((x) => x.id === id);
      if (!(await RD.confirm(`${it.key} „${it.title || "(ohne Titel)"}“ löschen?${it.type === "heading" ? " (Nur die Überschrift – Inhalte bleiben erhalten.)" : ""}`, "Löschen", true))) return;
      try {
        const r = await RD.del("/api/items/" + id);
        RD.deletedToast(it.key + " gelöscht", r.trash_id);
        if (RD.panel.itemId === id) { RD.panel.dirty = false; RD.panel.close(); }
        const next = items[i + 1] || items[i - 1];
        this.sel = next ? next.id : null;
        await RD.refresh();
        if (this.sel) this.highlight(this.sel);
      } catch (e) { RD.fail(e); }
    },

    bindKeys() {
      document.removeEventListener("keydown", V._keyHandler);
      V._keyHandler = (e) => {
        if (!S.route || S.route.view !== "document" || this.editingId) return;
        if (document.querySelector(".modal-bg, .menu")) return;
        const tag = document.activeElement.tagName;
        if (/INPUT|TEXTAREA|SELECT/.test(tag) || document.activeElement.closest(".panel")) return;
        const vis = this.items().filter((x) => this.matches(x));
        const i = vis.findIndex((x) => x.id === this.sel);
        const k = e.key;
        if ((k === "g" || k === "G") && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); RD.$("#docGoto").focus(); return; }
        if (k === "ArrowDown" && !e.altKey) { e.preventDefault(); const n = vis[Math.min(vis.length - 1, i + 1)]; if (n) this.highlight(n.id, true); }
        else if (k === "ArrowUp" && !e.altKey) { e.preventDefault(); const n = vis[Math.max(0, i - 1)]; if (n) this.highlight(n.id, true); }
        else if (!this.sel) return;
        else if (k === "Enter") { e.preventDefault(); this.edit(this.sel); }
        else if (e.altKey && k === "ArrowUp") { e.preventDefault(); this.move(this.sel, "up"); }
        else if (e.altKey && k === "ArrowDown") { e.preventDefault(); this.move(this.sel, "down"); }
        else if (k === "Tab") { e.preventDefault(); this.indent(this.sel, e.shiftKey ? -1 : 1); }
        else if (k === "Delete") { e.preventDefault(); this.remove(this.sel); }
        else if (k === "n" || k === "N") { e.preventDefault(); const cur = S.byId.get(this.sel); const t = (cur && cur.type !== "heading" && RD.typeObj(cur.type)) || RD.cfg().types.find((x) => x.id === "requirement") || RD.cfg().types.find((x) => x.id !== "heading"); this.insert(t.id, this.sel); }
        else if (k === "h" || k === "H") { e.preventDefault(); this.insert("heading", this.sel); }
        else if (k === "i" || k === "I") { e.preventDefault(); RD.setQuery("item", this.sel); RD.panel.open(this.sel); }
      };
      document.addEventListener("keydown", V._keyHandler);
    },

    // ------------------------------------------------------------ Baselines
    async baselines() {
      const list = await RD.get(`/api/documents/${this.did}/baselines`);
      const v = await RD.modal({
        title: "Baselines: " + this.doc().name, wide: true,
        body: `<div class="muted small">Eine Baseline friert den aktuellen Stand des Dokuments (inkl. Links) ein. Sie kann später angesehen und mit dem aktuellen Stand verglichen werden.</div>
          <div class="row"><input type="text" id="blName" placeholder="Name, z. B. v1.0 Freigabe" class="grow"><button class="btn primary" id="blNew">Baseline erstellen</button></div>
          ${list.length ? `<table class="grid-t"><thead><tr><th>Name</th><th>Erstellt</th><th>von</th><th></th></tr></thead><tbody>${list.map((b) => `<tr data-id="${b.id}"><td><b>${esc(b.name)}</b></td><td>${RD.fmtDate(b.created_at)}</td><td>${esc(b.created_by)}</td>
            <td class="nowrap"><button class="btn sm" data-b="view">Ansehen</button> <button class="btn sm" data-b="cmp">Mit aktuell vergleichen</button> <button class="icon-btn" data-b="del">🗑</button></td></tr>`).join("")}</tbody></table>` : '<div class="muted">Noch keine Baselines.</div>'}`,
        buttons: [{ label: "Schließen", value: null }],
        onOpen: (m, close) => {
          m.querySelector("#blNew").onclick = async () => {
            try { await RD.post(`/api/documents/${this.did}/baselines`, { name: m.querySelector("#blName").value }); RD.toast("Baseline erstellt", "ok"); close(null); this.baselines(); } catch (e) { RD.fail(e); }
          };
          m.querySelectorAll("[data-b]").forEach((b) => {
            b.onclick = async () => {
              const id = +b.closest("tr").dataset.id;
              if (b.dataset.b === "del") { if (await RD.confirm("Baseline löschen?", "Löschen", true)) { await RD.del("/api/baselines/" + id); close(null); this.baselines(); } return; }
              const bl = await RD.get("/api/baselines/" + id);
              close(null);
              if (b.dataset.b === "view") this.showBaseline(bl); else this.compareBaseline(bl);
            };
          });
        },
      });
      return v;
    },

    showBaseline(bl) {
      const items = bl.snapshot.items; const nums = RD.outline(items);
      RD.modal({
        title: `Baseline „${bl.name}“ – ${RD.fmtDate(bl.created_at)}`, wide: true,
        body: `<div class="md">${items.map((it) => it.type === "heading"
          ? `<h${Math.min(6, it.level + 2)}>${nums[it.id]} ${esc(it.title)}</h${Math.min(6, it.level + 2)}>`
          : `<div style="border-left:3px solid ${esc(RD.typeColor(it.type))};padding:4px 10px;margin:6px 0"><span class="key">${esc(it.key)}</span> <b>${esc(it.title)}</b> ${RD.statusBadge(it.status)}<div>${RD.md(it.description)}</div></div>`).join("")}</div>`,
        buttons: [{ label: "Schließen", value: null }],
      });
    },

    compareBaseline(bl) {
      const old = new Map(bl.snapshot.items.map((i) => [i.id, i]));
      const cur = this.items(); const curMap = new Map(cur.map((i) => [i.id, i]));
      const added = cur.filter((i) => !old.has(i.id));
      const removed = bl.snapshot.items.filter((i) => !curMap.has(i.id));
      const changed = [];
      for (const i of cur) {
        const o = old.get(i.id); if (!o) continue;
        const f = ["title", "description", "status", "priority", "type", "level"].filter((k) => String(o[k]) !== String(i[k]));
        if (f.length) changed.push({ it: i, o, f });
      }
      const fl = { title: "Titel", description: "Beschreibung", status: "Status", priority: "Priorität", type: "Typ", level: "Ebene" };
      const row = (it, label) => `<div class="link-row"><span class="key">${esc(it.key)}</span><span class="t">${esc(it.title)}</span>${label || ""}</div>`;
      RD.modal({
        title: `Vergleich: Baseline „${bl.name}“ ↔ aktuell`, wide: true,
        body: `<div class="kpis"><div class="kpi"><div class="v">${added.length}</div><div class="l">neu</div></div><div class="kpi"><div class="v">${changed.length}</div><div class="l">geändert</div></div><div class="kpi"><div class="v">${removed.length}</div><div class="l">entfernt</div></div></div>
          ${added.length ? `<h3>Neu</h3>${added.map((i) => row(i)).join("")}` : ""}
          ${changed.length ? `<h3>Geändert</h3>${changed.map((c) => `<div class="card" style="box-shadow:none;padding:8px 12px;margin-bottom:6px">${row(c.it, `<span class="small muted">${c.f.map((k) => fl[k]).join(", ")}</span>`)}
            ${c.f.map((k) => `<div class="hist" style="margin-top:4px"><div class="chg"><b>${fl[k]}:</b> <del>${esc(RD.plain(String(c.o[k]), 300))}</del> → <ins>${esc(RD.plain(String(c.it[k]), 300))}</ins></div></div>`).join("")}</div>`).join("")}` : ""}
          ${removed.length ? `<h3>Entfernt</h3>${removed.map((i) => row(i)).join("")}` : ""}
          ${!added.length && !changed.length && !removed.length ? '<div class="empty">Keine Unterschiede.</div>' : ""}`,
        buttons: [{ label: "Schließen", value: null }],
      });
    },
  };
})(window.RD);
