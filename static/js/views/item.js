/* ReqDesk – Detailpanel für Work Items */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;
  const FIELD_LABELS = { type: "Typ", title: "Titel", description: "Beschreibung", status: "Status", priority: "Priorität",
    assignee: "Zuständig", tags: "Tags", fields: "Felder", level: "Ebene", document_id: "Dokument", link: "Link", snapshot: "Inhalt", attachments: "Bild" };

  const VERSION_FIELDS = ["title", "description", "priority", "tags", "fields"];

  RD.loadUsers = async () => { if (!S.users) { try { S.users = await RD.get("/api/users"); } catch (e) { S.users = []; } } return S.users; };

  const P = RD.panel = {
    el: null, itemId: null, data: null, dirty: false, tab: "links", preview: false, lockOk: false, lockTimer: null,

    init(el) { this.el = el; },

    async open(id) {
      if (this.itemId === id && this.data) { this.el.classList.add("open"); return; }
      if (this.dirty && this.itemId !== id) {
        if (!(await RD.confirm("Ungespeicherte Änderungen verwerfen?", "Verwerfen", true))) return;
      }
      this.releaseLock();
      this.itemId = id; this.dirty = false; this.preview = false; this.data = null;
      this.el.classList.add("open");
      this.el.innerHTML = '<div class="panel-body muted">Lädt…</div>';
      await this.reload();
    },

    close(fromRoute) {
      if (!this.itemId) return;
      this.releaseLock();
      this.itemId = null; this.data = null; this.dirty = false;
      this.el.classList.remove("open");
      this.el.innerHTML = "";
      if (!fromRoute) RD.setQuery("item", null);
      const v = RD.views.current; if (v && v.highlight) v.highlight(null);
    },

    async reload() {
      const id = this.itemId; if (!id) return;
      if (this.dirty) return; // eigene Eingaben nicht überschreiben
      this._pending = null;
      try {
        const d = await RD.get("/api/items/" + id);
        if (this.itemId !== id) return;
        this.data = d;
        await RD.loadUsers();
        this.render();
      } catch (e) {
        if (e.status === 404) { RD.toast("Element wurde gelöscht"); this.close(); } else RD.fail(e);
      }
    },

    onLocks() {
      if (!this.data || this.dirty) return;
      const lk = S.locks.get(this.itemId);
      const bar = this.el.querySelector(".lockbar");
      const foreign = lk && lk.user_id !== S.user.id;
      if (!!bar !== !!foreign) this.render();
    },

    foreignLock() {
      const lk = S.locks.get(this.itemId) || (this.data && this.data.lock);
      return lk && lk.user_id !== S.user.id ? lk : null;
    },

    render() {
      const d = this.data; if (!d) return;
      const cfg = RD.cfg();
      const lk = this.foreignLock();
      const ro = !!lk;
      const fieldsHtml = (cfg.fields || []).filter((f) => RD.fieldFor(f, d.type) || d.fields[f.id]).map((f) => {
        const v = d.fields[f.id] == null ? "" : d.fields[f.id];
        let inp;
        if (f.type === "enum") inp = `<select data-cf="${esc(f.id)}" ${ro ? "disabled" : ""}><option value=""></option>${(f.options || []).map((o) => `<option ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
        else if (f.type === "text") inp = `<textarea data-cf="${esc(f.id)}" rows="2" ${ro ? "readonly" : ""}>${esc(v)}</textarea>`;
        else inp = `<input type="text" data-cf="${esc(f.id)}" value="${esc(v)}" ${ro ? "readonly" : ""}>`;
        return `<label class="f ${f.type === "text" ? "full" : ""}">${esc(f.name)}${inp}</label>`;
      }).join("");
      const extra = Object.keys(d.fields).filter((k) => !(cfg.fields || []).some((f) => f.id === k));
      const extraHtml = extra.length ? `<div class="full small muted">${extra.map((k) => `<div><b>${esc(k)}:</b> ${esc(d.fields[k])}</div>`).join("")}</div>` : "";
      const inDocView = S.route && S.route.view === "document" && +S.route.did === d.document_id;
      this.el.innerHTML = `
        <div class="panel-head">
          <span class="type-ic" style="background:${esc(RD.typeColor(d.type))};width:12px;height:12px"></span>
          <span class="key" style="font-size:14px">${esc(d.key)}</span>
          <span class="muted small">v${d.version}</span>
          ${d.document_id && !inDocView ? `<a class="btn sm ghost" href="#/p/${d.project_id}/doc/${d.document_id}?item=${d.id}" title="Im Dokument anzeigen">▤ ${esc(RD.docName(d.document_id) || "Dokument")}</a>` : ""}
          <span class="right"></span>
          <button class="icon-btn" data-a="menu" title="Weitere Aktionen">⋯</button>
          <button class="icon-btn" data-a="close" title="Schließen (Esc)">✕</button>
        </div>
        ${lk ? `<div class="lockbar">🔒 Wird gerade von <b>${esc(lk.user)}</b> bearbeitet – schreibgeschützt.</div>` : ""}
        <div class="panel-body">
          <div class="fgrid">
            <label class="f full">Titel<input type="text" data-f="title" value="${esc(d.title)}" ${ro ? "readonly" : ""}></label>
            <label class="f">Typ<select data-f="type" ${ro ? "disabled" : ""}>${RD.optionsHtml(cfg.types, d.type)}</select></label>
            <label class="f">Status<select data-f="status" ${ro ? "disabled" : ""}>${RD.optionsHtml(cfg.statuses, d.status, "—")}</select></label>
            <label class="f">Priorität<select data-f="priority" ${ro ? "disabled" : ""}>${RD.optionsHtml(cfg.priorities, d.priority, "—")}</select></label>
            <label class="f">Zuständig<input type="text" data-f="assignee" list="userList" value="${esc(d.assignee)}" ${ro ? "readonly" : ""}>
              <datalist id="userList">${(S.users || []).map((u) => `<option value="${esc(u.display_name || u.username)}">`).join("")}</datalist></label>
            <label class="f">Tags (kommagetrennt)<input type="text" data-f="tags" value="${esc(d.tags.join(", "))}" ${ro ? "readonly" : ""}></label>
            ${d.type === "heading" ? `<label class="f">Ebene<select data-f="level" ${ro ? "disabled" : ""}>${[1, 2, 3, 4, 5, 6].map((l) => `<option ${l === d.level ? "selected" : ""}>${l}</option>`).join("")}</select></label>` : ""}
            <label class="f">Dokument<select data-f="document_id" ${ro ? "disabled" : ""}><option value="">(kein Dokument)</option>${S.docs.map((x) => `<option value="${x.id}" ${x.id === d.document_id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
            <div class="full small muted hidden" data-textlock>🔒 In diesem Status ist der Text gesperrt. Zum Ändern zuerst den Status wechseln.</div>
            <div class="full">
              <div class="row" style="margin-bottom:4px"><span class="small muted" style="font-weight:500">Beschreibung <span class="muted">(Markdown, <code>[[ID]]</code> verlinkt)</span></span>
                <button class="btn sm ghost right" data-a="preview">${this.preview ? "Bearbeiten" : "Vorschau"}</button></div>
              ${this.preview ? `<div class="md card" style="box-shadow:none;min-height:90px">${RD.md(this.val("description", d.description))}</div>`
                : `<textarea data-f="description" rows="7" ${ro ? "readonly" : ""}>${esc(this.val("description", d.description))}</textarea>`}
            </div>
            ${fieldsHtml}${extraHtml}
          </div>
          <div class="row" style="margin-top:12px">
            <button class="btn primary" data-a="save" ${this.dirty ? "" : "disabled"}>Speichern</button>
            <button class="btn" data-a="discard" ${this.dirty ? "" : "disabled"}>Verwerfen</button>
            <span class="small muted right">Erstellt ${esc(d.created_by)} · ${RD.fmtDate(d.created_at)}<br>Geändert ${esc(d.updated_by)} · ${RD.fmtDate(d.updated_at)}</span>
          </div>
          <div class="tabs">
            <div class="tab ${this.tab === "links" ? "active" : ""}" data-tab="links">Links (${d.links_out.length + d.links_in.length})</div>
            <div class="tab ${this.tab === "comments" ? "active" : ""}" data-tab="comments">Kommentare (${d.comments.length})</div>
            <div class="tab ${this.tab === "images" ? "active" : ""}" data-tab="images">Bilder (${d.attachments.length})</div>
            <div class="tab ${this.tab === "history" ? "active" : ""}" data-tab="history">Historie (${d.history.length})</div>
          </div>
          <div id="ptab">${this.tabHtml()}</div>
        </div>`;
      this.bind();
    },

    val(f, dflt) {
      if (this._pending && f in this._pending) return this._pending[f];
      return dflt;
    },

    tabHtml() {
      const d = this.data; const cfg = RD.cfg();
      if (this.tab === "links") {
        const groups = (list, inverse) => {
          const by = {};
          list.forEach((l) => { (by[l.role] = by[l.role] || []).push(l); });
          return Object.keys(by).map((role) => `<div class="link-group"><div class="lg-h">${esc(RD.roleName(role, inverse))}</div>
            ${by[role].map((l) => `<div class="link-row">
              <span class="type-ic" style="background:${esc(RD.typeColor(l.type))}"></span>
              <a class="key" href="#/item/${esc(l.key)}">${esc(l.key)}</a>
              <span class="t" title="${esc(l.title)}">${esc(l.title)}</span>${RD.statusBadge(l.status)}
              ${l.suspect ? `<button class="btn sm" data-clear="${l.id}" title="Das verlinkte Element wurde geändert. Prüfen und bestätigen."><span class="suspect">⚠ verdächtig</span></button>` : ""}
              <button class="icon-btn" data-unlink="${l.id}" title="Link entfernen">✕</button></div>`).join("")}</div>`).join("");
        };
        const roleOpts = cfg.link_roles.map((r) => `<option value="out:${esc(r.id)}">${esc(r.name)} →</option>`).join("") +
          cfg.link_roles.filter((r) => r.inverse && r.inverse !== r.name).map((r) => `<option value="in:${esc(r.id)}">${esc(r.inverse)} ←</option>`).join("");
        return `<div class="row" style="margin-bottom:12px">
            <select id="linkRole" style="max-width:200px">${roleOpts}</select>
            <div class="ac grow"><input type="text" id="linkTarget" placeholder="Ziel-ID oder Text suchen…" style="width:100%" autocomplete="off"></div>
          </div>
          ${d.links_out.length ? groups(d.links_out, false) : ""}
          ${d.links_in.length ? groups(d.links_in, true) : ""}
          ${!d.links_out.length && !d.links_in.length ? '<div class="muted small">Keine Links.</div>' : ""}`;
      }
      if (this.tab === "images") {
        const used = new Set([...String(this.val("description", d.description)).matchAll(/\(anhang:(\d+)\)/g)].map((m) => +m[1]));
        const ro = !!this.foreignLock() || this.contentLocked();
        return `<div class="att-drop ${ro ? "ro" : ""}" data-drop>
            ${d.attachments.length ? `<div class="gallery">${d.attachments.map((a) => `<figure class="att" data-aid="${a.id}">
              <img class="att-img" src="/api/attachments/${a.id}" alt="${esc(a.name)}" data-att="${a.id}" loading="lazy">
              <figcaption><span class="nm" title="${esc(a.name)}">${esc(a.name)}</span>
                <span class="small muted">${a.width ? `${a.width}×${a.height} · ` : ""}${RD.fmtSize(a.size)}${used.has(a.id) ? " · im Text" : ""}</span>
                <span class="row">${ro ? "" : `<button class="btn sm ghost" data-ins="${a.id}" title="Verweis an der Cursorstelle in die Beschreibung einfügen">In Text</button>`}
                  <a class="btn sm ghost" href="/api/attachments/${a.id}?download=1" title="Herunterladen">⭳</a>
                  ${ro ? "" : `<button class="icon-btn right" data-delatt="${a.id}" title="Bild entfernen">✕</button>`}</span></figcaption></figure>`).join("")}</div>` : ""}
            ${ro ? (d.attachments.length ? "" : '<div class="muted small">Keine Bilder.</div>')
              : `<div class="small muted att-hint"><button class="btn sm" data-a2="addimg">＋ Bild hinzufügen</button> oder Bilder hierher ziehen · in der Beschreibung mit Strg+V einfügen</div>`}
          </div>`;
      }
      if (this.tab === "comments") {
        return d.comments.map((c) => `<div class="comment"><div class="row small"><b>${esc(c.user)}</b><span class="muted">${RD.fmtDate(c.ts)}</span>
            ${c.user === (S.user.display_name || S.user.username) || S.user.is_admin ? `<button class="icon-btn right" data-delc="${c.id}" title="Löschen">✕</button>` : ""}</div>
            <div class="md">${RD.md(c.text)}</div></div>`).join("") +
          `<textarea id="newComment" rows="3" placeholder="Kommentar schreiben… (Strg+Enter senden)"></textarea>
           <div class="row" style="margin-top:6px"><button class="btn primary sm" data-a="comment">Kommentieren</button></div>`;
      }
      // Historie
      const show = (f, v) => {
        if (v == null || v === "") return "∅";
        if (f === "status") return RD.statusObj(v).name;
        if (f === "priority") return RD.prioObj(v).name;
        if (f === "type") return RD.typeName(v);
        if (f === "document_id") return RD.docName(v) || "#" + v;
        if (typeof v === "object") return JSON.stringify(v);
        const s = String(v); return s.length > 140 ? s.slice(0, 140) + "…" : s;
      };
      const showAtt = (f, c) => (c.old !== undefined ? `<del>${esc(c.old)}</del> entfernt` : `<ins>${esc(c.new)}</ins> hinzugefügt`);
      const actName = { create: "angelegt", update: "geändert", delete: "gelöscht", link: "Link hinzugefügt", unlink: "Link entfernt", restore: "aus dem Papierkorb geholt" };
      const states = this.versionEntries();
      return d.history.map((h) => `<div class="hist"><div><b>${esc(h.user)}</b> ${actName[h.action] || h.action} <span class="muted small">${RD.fmtDate(h.ts)}</span>${states.has(h.id) ? `<button class="lnk" data-ver="${h.id}">Stand ansehen</button>` : ""}</div>
        ${Object.entries(h.changes).filter(([f]) => f !== "snapshot").map(([f, c]) => `<div class="chg">${esc(FIELD_LABELS[f] || f)}:
          ${f === "attachments" ? showAtt(f, c) : `${c.old !== undefined ? `<del>${esc(show(f, c.old))}</del> ` : ""}${c.new !== undefined ? `→ <ins>${esc(show(f, c.new))}</ins>` : ""}`}</div>`).join("")}
      </div>`).join("") || '<div class="muted small">Keine Einträge.</div>';
    },

    /** Verlaufseinträge, deren Stand vom aktuellen abweichen kann (alle vor der letzten Inhaltsänderung). */
    versionEntries() {
      const content = (h) => h.action === "create" || VERSION_FIELDS.some((f) => f in h.changes);
      const list = this.data.history.filter(content);
      return new Set(list.slice(1).map((h) => h.id));
    },

    async showVersion(hid) {
      const d = this.data, h = d.history.find((x) => x.id === hid);
      if (this.dirty) return RD.toast("Bitte die Änderungen im Detailpanel zuerst speichern oder verwerfen", "err");
      let v;
      try { v = await RD.get(`/api/items/${d.id}/versions/${hid}`); } catch (e) { return RD.fail(e); }
      const fields = RD.cfg().fields || [];
      const fieldIds = [...new Set(fields.map((f) => f.id).concat(Object.keys(v.fields), Object.keys(d.fields)))];
      const txt = (s) => (s == null || s === "" ? '<span class="muted">(leer)</span>' : esc(String(s)));
      const rows = [
        ["Titel", txt(v.title), v.title !== d.title],
        ["Beschreibung", v.description ? `<div class="md">${RD.md(v.description)}</div>` : txt(""), v.description !== d.description],
        ["Priorität", txt(v.priority && RD.prioObj(v.priority).name), v.priority !== d.priority],
        ["Tags", txt(v.tags.join(", ")), v.tags.join() !== d.tags.join()],
      ].concat(fieldIds.map((id) => {
        const f = fields.find((x) => x.id === id);
        return [f ? f.name : id, txt(v.fields[id]), String(v.fields[id] ?? "") !== String(d.fields[id] ?? "")];
      }).filter((r, i) => r[2] || v.fields[fieldIds[i]]));
      const changed = rows.some((r) => r[2]);
      const lk = this.foreignLock();
      const ok = await RD.modal({
        title: `${d.key}: Stand vom ${RD.fmtDate(h.ts)}`, wide: true,
        body: `<div class="small muted">${changed ? "Markierte Angaben weichen vom aktuellen Stand ab. Status, Typ und Position bleiben beim Wiederherstellen unverändert." : "Dieser Stand entspricht dem aktuellen Inhalt."}</div>
          ${rows.map((r) => `<div class="ver-row"><div class="vl">${esc(r[0])}${r[2] ? '<span class="badge" style="background:var(--accent-soft);color:var(--accent)">weicht ab</span>' : ""}</div>${r[1]}</div>`).join("")}`,
        buttons: [{ label: "Schließen", value: null }].concat(changed && !lk ? [{ label: "Diesen Stand wiederherstellen", value: "ok", primary: true }] : []),
      });
      if (!ok) return;
      try {
        await RD.post(`/api/items/${d.id}/versions/${hid}/restore`, { version: d.version });
        RD.toast("Stand wiederhergestellt", "ok");
      } catch (e) { RD.fail(e); }
      await RD.refresh();
    },

    collect() {
      const o = {}; const el = this.el;
      el.querySelectorAll("[data-f]").forEach((i) => { o[i.dataset.f] = i.value; });
      if (this._pending && this.preview) o.description = this._pending.description;
      if (o.description === undefined) o.description = this.data.description;
      o.tags = (o.tags || "").split(",").map((t) => t.trim()).filter(Boolean);
      if (o.level !== undefined) o.level = +o.level;
      o.document_id = o.document_id ? +o.document_id : null;
      const fields = Object.assign({}, this.data.fields);
      el.querySelectorAll("[data-cf]").forEach((i) => { fields[i.dataset.cf] = i.value; });
      o.fields = fields;
      return o;
    },

    async markDirty() {
      if (!this.dirty) {
        this.dirty = true;
        this.el.querySelectorAll("[data-a=save],[data-a=discard]").forEach((b) => (b.disabled = false));
        await this.acquireLock();
      }
    },

    async acquireLock() {
      try {
        const r = await RD.post(`/api/items/${this.itemId}/lock`);
        if (!r.ok) {
          RD.toast(`Gesperrt: ${r.lock.user} bearbeitet dieses Element gerade`, "err");
          this.dirty = false; S.locks.set(this.itemId, r.lock); this.render(); return;
        }
        this.lockOk = true;
        clearInterval(this.lockTimer);
        this.lockTimer = setInterval(() => { if (this.dirty) RD.post(`/api/items/${this.itemId}/lock`).catch(() => {}); }, 40000);
      } catch (e) { /* offline – Versionsprüfung beim Speichern schützt trotzdem */ }
    },

    releaseLock() {
      clearInterval(this.lockTimer);
      if (this.lockOk && this.itemId) RD.del(`/api/items/${this.itemId}/lock`).catch(() => {});
      this.lockOk = false; this._pending = null;
    },

    async save(force) {
      const body = this.collect();
      if (!force) body.version = this.data.version;
      try {
        const saved = await RD.put("/api/items/" + this.itemId, body);
        this.dirty = false; this.releaseLock();
        RD.toast("Gespeichert", "ok");
        await (force ? RD.refresh() : RD.applyItem(saved));
      } catch (e) {
        if (e.status === 409) {
          const v = await RD.modal({
            title: "Bearbeitungskonflikt",
            body: `<div>${esc(e.message)}. Deine Änderungen überschreiben oder die aktuelle Version laden?</div>`,
            buttons: [{ label: "Abbrechen", value: null }, { label: "Aktuelle Version laden", value: "reload" }, { label: "Überschreiben", value: "force", danger: true }],
          });
          if (v === "force") return this.save(true);
          if (v === "reload") { this.dirty = false; this.releaseLock(); this.data = null; await this.reload(); }
        } else RD.fail(e);
      }
    },

    /** Gespeicherter Status sperrt den Inhalt (Text und Bilder). */
    contentLocked() {
      const d = this.data;
      return d.type !== "heading" && !!(d.title || d.description) && RD.textLocked(d.status);
    },

    async addImages(files) {
      if (this.foreignLock()) return RD.toast("Das Element wird gerade von jemand anderem bearbeitet", "err");
      const atts = await RD.uploadImages(this.itemId, files);
      if (atts.length) { RD.toast(atts.length === 1 ? "Bild hinzugefügt" : `${atts.length} Bilder hinzugefügt`, "ok"); await this.afterImages(); }
      return atts;
    },

    async afterImages(showTab = true) {
      if (showTab && this.tab !== "history") this.tab = "images";
      await this.refreshAfterLink(true);
      RD.reloadAtts(this.itemId);
    },

    // Titel/Beschreibung sperren, wenn alter und gewählter Status keine Textänderung erlauben
    applyTextLock() {
      const d = this.data; const st = this.el.querySelector("[data-f=status]");
      const locked = d.type !== "heading" && !!(d.title || d.description) && RD.textLocked(d.status) && RD.textLocked(st.value);
      this.el.querySelector("[data-textlock]").classList.toggle("hidden", !locked);
      this.el.querySelectorAll("[data-f=title],[data-f=description]").forEach((i) => { i.readOnly = locked || !!this.foreignLock(); });
    },

    bind() {
      const el = this.el;
      el.querySelector("[data-f=status]").addEventListener("change", () => this.applyTextLock());
      this.applyTextLock();
      el.querySelectorAll("[data-f],[data-cf]").forEach((i) => {
        i.addEventListener("input", () => this.markDirty());
        i.addEventListener("change", () => this.markDirty());
      });
      const desc = el.querySelector("textarea[data-f=description]");
      if (desc && !this.foreignLock()) RD.bindImageInput(desc, this.itemId, () => this.afterImages(false));
      el.onkeydown = (e) => {
        if ((e.ctrlKey || e.metaKey) && (e.key === "s" || e.key === "Enter") && this.dirty) { e.preventDefault(); this.save(); }
        if (e.key === "Escape" && !this.dirty && !e.target.closest(".ac")) this.close();
      };
      el.querySelectorAll("[data-a]").forEach((b) => {
        b.onclick = async (e) => {
          const a = b.dataset.a;
          if (a === "close") {
            if (this.dirty && !(await RD.confirm("Ungespeicherte Änderungen verwerfen?", "Verwerfen", true))) return;
            this.dirty = false; this.close();
          } else if (a === "save") this.save();
          else if (a === "discard") { this.dirty = false; this.releaseLock(); this.render(); }
          else if (a === "preview") {
            const ta = el.querySelector("[data-f=description]");
            this._pending = this._pending || {};
            if (ta) this._pending.description = ta.value;
            this.preview = !this.preview;
            const keep = this.collect(); this.render(); this.restore(keep);
          } else if (a === "comment") this.comment();
          else if (a === "menu") this.menu(e.currentTarget);
        };
      });
      el.querySelectorAll(".tab").forEach((t) => { t.onclick = () => { this.tab = t.dataset.tab; el.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t)); RD.$("#ptab", el).innerHTML = this.tabHtml(); this.bindTab(); }; });
      this.bindTab();
    },

    restore(vals) {
      Object.entries(vals).forEach(([k, v]) => {
        const i = this.el.querySelector(`[data-f="${k}"]`);
        if (i && k !== "description") i.value = Array.isArray(v) ? v.join(", ") : (v == null ? "" : v);
      });
      Object.entries(vals.fields || {}).forEach(([k, v]) => { const i = this.el.querySelector(`[data-cf="${k}"]`); if (i) i.value = v; });
      if (this.dirty) this.el.querySelectorAll("[data-a=save],[data-a=discard]").forEach((b) => (b.disabled = false));
      this.applyTextLock();
    },

    bindTab() {
      const el = this.el;
      const inp = el.querySelector("#linkTarget");
      if (inp) {
        RD.itemPicker(inp, async (it) => {
          const [dir, role] = el.querySelector("#linkRole").value.split(":");
          const body = dir === "out" ? { source_id: this.itemId, target_id: it.id, role } : { source_id: it.id, target_id: this.itemId, role };
          try { await RD.post("/api/links", body); inp.value = ""; RD.toast("Link angelegt", "ok"); await this.refreshAfterLink(); } catch (e) { RD.fail(e); }
        }, { projectId: S.project && S.project.id, exclude: [this.itemId] });
      }
      el.querySelectorAll("[data-ver]").forEach((b) => { b.onclick = () => this.showVersion(+b.dataset.ver); });
      el.querySelectorAll("[data-unlink]").forEach((b) => { b.onclick = async () => { try { await RD.del("/api/links/" + b.dataset.unlink); await this.refreshAfterLink(); } catch (e) { RD.fail(e); } }; });
      el.querySelectorAll("[data-clear]").forEach((b) => { b.onclick = async () => { try { await RD.post(`/api/links/${b.dataset.clear}/clear-suspect`); await this.refreshAfterLink(); } catch (e) { RD.fail(e); } }; });
      el.querySelectorAll("[data-delc]").forEach((b) => { b.onclick = async () => { try { await RD.del("/api/comments/" + b.dataset.delc); await this.refreshAfterLink(); } catch (e) { RD.fail(e); } }; });
      const drop = el.querySelector("[data-drop]");
      if (drop && !drop.classList.contains("ro")) {
        drop.ondragover = (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); drop.classList.add("over"); } };
        drop.ondragleave = (e) => { if (!drop.contains(e.relatedTarget)) drop.classList.remove("over"); };
        drop.ondrop = (e) => { drop.classList.remove("over"); const f = RD.imageFiles(e.dataTransfer); if (f.length) { e.preventDefault(); this.addImages(f); } };
      }
      const add = el.querySelector("[data-a2=addimg]");
      if (add) add.onclick = async () => { const f = await RD.pickFile("image/png,image/jpeg,image/gif,image/webp", true); if (f && f.length) this.addImages(f); };
      el.querySelectorAll("[data-ins]").forEach((b) => {
        b.onclick = () => {
          const a = this.data.attachments.find((x) => x.id === +b.dataset.ins);
          let ta = el.querySelector("textarea[data-f=description]");
          if (!ta && this.preview) { el.querySelector("[data-a=preview]").click(); ta = el.querySelector("textarea[data-f=description]"); }
          if (!ta || ta.readOnly) return RD.toast("Der Text ist gesperrt", "err");
          RD.insertText(ta, RD.imageMd(a) + "\n");
          this.markDirty();
        };
      });
      el.querySelectorAll("[data-delatt]").forEach((b) => {
        b.onclick = async () => {
          const a = this.data.attachments.find((x) => x.id === +b.dataset.delatt);
          const inText = String(this.val("description", this.data.description)).includes(`(anhang:${a.id})`);
          if (!(await RD.confirm(`Bild „${a.name}“ entfernen?${inText ? " Es wird in der Beschreibung verwendet und dort dann als fehlend angezeigt." : ""}`, "Entfernen", true))) return;
          try { await RD.del("/api/attachments/" + a.id); await this.afterImages(); } catch (e) { RD.fail(e); }
        };
      });
      const nc = el.querySelector("#newComment");
      if (nc) nc.onkeydown = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); e.stopPropagation(); this.comment(); } };
    },

    async refreshAfterLink(noProject) {
      const keep = this.dirty ? this.collect() : null;
      const ta = this.el.querySelector("textarea[data-f=description]");
      if (keep && ta) { this._pending = Object.assign(this._pending || {}, { description: ta.value }); }
      const wasDirty = this.dirty;
      const d = await RD.get("/api/items/" + this.itemId);
      this.data = Object.assign(d, wasDirty ? {} : {});
      if (wasDirty) { this.data.version = d.version; }
      this.render();
      if (keep) this.restore(keep);
      if (!noProject) RD.refresh({ skipPanel: true });
    },

    async comment() {
      const ta = this.el.querySelector("#newComment");
      if (!ta.value.trim()) return;
      try { await RD.post(`/api/items/${this.itemId}/comments`, { text: ta.value }); await this.refreshAfterLink(); } catch (e) { RD.fail(e); }
    },

    menu(anchor) {
      const d = this.data;
      RD.menu(anchor, [
        { icon: "⧉", label: "Link zu diesem Element kopieren", action: () => { RD.copy(location.origin + "/#/item/" + d.key, "Link kopiert"); } },
        { icon: "⎘", label: "Duplizieren", action: async () => {
          try {
            const n = await RD.post(`/api/projects/${d.project_id}/items`, { document_id: d.document_id, after: d.document_id ? d.id : undefined, type: d.type, title: d.title + " (Kopie)", description: d.description, status: d.status, priority: d.priority, assignee: d.assignee, tags: d.tags, fields: d.fields, level: d.level });
            if (d.attachments.length) await RD.post(`/api/items/${n.id}/attachments/copy`, { from: d.id });
            await RD.refresh({ skipPanel: true }); RD.setQuery("item", n.id); this.open(n.id);
          } catch (e) { RD.fail(e); }
        } },
        "-",
        { icon: "🗑", label: "Löschen", action: async () => {
          if (!(await RD.confirm(`${d.key} „${d.title}“ löschen?`, "Löschen", true))) return;
          try { const r = await RD.del("/api/items/" + d.id); this.dirty = false; this.close(); await RD.refresh(); RD.deletedToast(d.key + " gelöscht", r.trash_id); } catch (e) { RD.fail(e); }
        } },
      ]);
    },
  };
})(window.RD);
