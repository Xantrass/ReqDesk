/* ReqDesk – Projekteinstellungen */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  const SECTIONS = [
    { key: "types", title: "Elementtypen", hint: "Der Typ „heading“ wird als Überschrift (nummeriert) behandelt.", cols: [["id", "ID"], ["name", "Name"], ["color", "Farbe", "color"]], usage: "type" },
    { key: "statuses", title: "Status", hint: "Der erste Status ist der Standard für neue Elemente. Ohne Haken bei „Text änderbar“ sind Titel und Beschreibung gesperrt, solange ein Element diesen Status hat (gilt nicht für Überschriften).", cols: [["id", "ID"], ["name", "Name"], ["color", "Farbe", "color"], ["text_locked", "Text änderbar", "unlocked"]], usage: "status" },
    { key: "priorities", title: "Prioritäten", cols: [["id", "ID"], ["name", "Name"], ["color", "Farbe", "color"]], usage: "priority" },
    { key: "link_roles", title: "Linkrollen", hint: "Richtung: Quelle → Ziel, z. B. „Testfall verifiziert Anforderung“. Gegenrichtung wird beim Ziel angezeigt.", cols: [["id", "ID"], ["name", "Name (vorwärts)"], ["inverse", "Name (rückwärts)"]], usage: "role" },
    { key: "fields", title: "Eigene Felder", cols: [["id", "ID"], ["name", "Name"], ["type", "Art", "ftype"], ["options", "Optionen (bei Auswahl, kommagetrennt)", "options"], ["show", "Im Dokument zeigen", "yesno"]] },
    { key: "coverage", title: "Abdeckungsregeln", hint: "Beispiel: Typ „Anforderung“, eingehend, Rolle „verifies“, von Typ „Testfall“ = jede Anforderung braucht einen verifizierenden Test.", cols: [["name", "Name"], ["type", "Typ", "type"], ["direction", "Richtung", "dir"], ["role", "Rolle", "role"], ["other_type", "Partnertyp", "type"]] },
  ];

  RD.views.settings = {
    cfg: null,

    render(el) {
      this.cfg = JSON.parse(JSON.stringify(S.project.config));
      el.innerHTML = `<div class="page" style="max-width:1100px">
        <div class="page-head"><h1>Projekteinstellungen</h1><span class="key">${esc(S.project.key)}</span></div>
        <div class="card col">
          ${RD.fieldHtml({ name: "pname", label: "Projektname", value: S.project.name })}
          ${RD.fieldHtml({ name: "pdesc", label: "Beschreibung (Markdown)", type: "textarea", rows: 3, value: S.project.description })}
          <div class="row"><button class="btn primary" id="saveMeta">Speichern</button></div>
        </div>
        <div id="cfgSecs"></div>
        <div class="card row" style="position:sticky;bottom:0;z-index:4">
          <button class="btn primary" id="saveCfg">Konfiguration speichern</button>
          <button class="btn" id="resetCfg">Änderungen verwerfen</button>
          <button class="btn ghost" id="rawCfg">Als JSON bearbeiten</button>
          ${S.user.is_admin ? '<button class="btn danger right" id="delProj">Projekt löschen</button>' : ""}
        </div></div>`;
      this.renderSecs();
      RD.$("#saveMeta").onclick = async () => {
        try { await RD.put("/api/projects/" + S.project.id, { name: el.querySelector("[name=pname]").value, description: el.querySelector("[name=pdesc]").value }); RD.toast("Gespeichert", "ok"); await RD.refreshProjects(); RD.refresh(); } catch (e) { RD.fail(e); }
      };
      RD.$("#saveCfg").onclick = () => this.save();
      RD.$("#resetCfg").onclick = () => this.render(el);
      RD.$("#rawCfg").onclick = async () => {
        this.readInputs();
        const v = await RD.modal({ title: "Konfiguration (JSON)", wide: true, body: `<textarea id="rawJson" rows="24" class="mono" style="font-size:12px">${esc(JSON.stringify(this.cfg, null, 2))}</textarea>`, okLabel: "Übernehmen",
          validate: (m) => { try { JSON.parse(m.querySelector("#rawJson").value); } catch (e) { RD.toast("Ungültiges JSON: " + e.message, "err"); return false; } },
          collect: (m) => JSON.parse(m.querySelector("#rawJson").value) });
        if (v) { this.cfg = v; this.renderSecs(); RD.toast("Übernommen – noch speichern!"); }
      };
      const dp = RD.$("#delProj");
      if (dp) dp.onclick = async () => {
        const d = await RD.form("Projekt löschen", [{ name: "key", label: `Zum Bestätigen den Projektschlüssel „${S.project.key}“ eingeben. Alle Dokumente, Elemente, Links und die Historie werden unwiderruflich gelöscht.` }], "Endgültig löschen");
        if (!d) return;
        if (d.key.trim().toUpperCase() !== S.project.key.toUpperCase()) return RD.toast("Schlüssel stimmt nicht überein", "err");
        try { await RD.del("/api/projects/" + S.project.id); S.project = null; RD.toast("Projekt gelöscht"); RD.go("#/"); } catch (e) { RD.fail(e); }
      };
    },

    usage(kind, id) {
      if (kind === "type") return S.items.filter((i) => i.type === id).length;
      if (kind === "status") return S.items.filter((i) => i.status === id).length;
      if (kind === "priority") return S.items.filter((i) => i.priority === id).length;
      if (kind === "role") return S.links.filter((l) => l.role === id).length;
      return null;
    },

    renderSecs() {
      const cfg = this.cfg;
      const input = (sec, row, ri, [k, , kind]) => {
        const v = row[k] == null ? "" : row[k];
        const a = `data-sec="${sec.key}" data-ri="${ri}" data-k="${k}"`;
        if (kind === "color") return `<input type="color" ${a} value="${esc(v || "#94a3b8")}">`;
        if (kind === "ftype") return `<select ${a}>${[["string", "Text (einzeilig)"], ["text", "Text (mehrzeilig)"], ["enum", "Auswahl"]].map(([x, l]) => `<option value="${x}" ${x === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
        if (kind === "unlocked") return `<input type="checkbox" ${a} ${v ? "" : "checked"} aria-label="Text änderbar">`;
        if (kind === "yesno") return `<select ${a}><option value="">nein</option><option value="1" ${v === "1" ? "selected" : ""}>ja</option></select>`;
        if (kind === "options") return `<input type="text" ${a} value="${esc(Array.isArray(v) ? v.join(", ") : v)}">`;
        if (kind === "type") return `<select ${a}><option value="">(beliebig)</option>${RD.optionsHtml(cfg.types, v)}</select>`;
        if (kind === "role") return `<select ${a}><option value="">(beliebig)</option>${RD.optionsHtml(cfg.link_roles, v)}</select>`;
        if (kind === "dir") return `<select ${a}><option value="in" ${v !== "out" ? "selected" : ""}>eingehend ←</option><option value="out" ${v === "out" ? "selected" : ""}>ausgehend →</option></select>`;
        return `<input type="text" ${a} value="${esc(v)}">`;
      };
      RD.$("#cfgSecs").innerHTML = SECTIONS.map((sec) => `<div class="card">
        <div class="row"><h3 style="margin:0">${sec.title}</h3><button class="btn sm right" data-add="${sec.key}">＋ Eintrag</button></div>
        ${sec.hint ? `<div class="muted small" style="margin:4px 0 8px">${esc(sec.hint)}</div>` : ""}
        <table class="cfg"><thead><tr>${sec.cols.map((c) => `<th>${c[1]}</th>`).join("")}${sec.usage ? "<th>verwendet</th>" : ""}<th></th></tr></thead><tbody>
        ${(cfg[sec.key] || []).map((row, ri) => `<tr>${sec.cols.map((c) => `<td>${input(sec, row, ri, c)}</td>`).join("")}
          ${sec.usage ? `<td class="small muted">${this.usage(sec.usage, row.id)}</td>` : ""}
          <td class="nowrap"><button class="icon-btn" data-mv="${sec.key}:${ri}:-1" title="Nach oben">↑</button><button class="icon-btn" data-mv="${sec.key}:${ri}:1" title="Nach unten">↓</button><button class="icon-btn" data-rm="${sec.key}:${ri}" title="Entfernen">✕</button></td></tr>`).join("")}
        </tbody></table></div>`).join("");
      const box = RD.$("#cfgSecs");
      box.querySelectorAll("[data-add]").forEach((b) => { b.onclick = () => { this.readInputs(); const k = b.dataset.add; (cfg[k] = cfg[k] || []).push(k === "coverage" ? { name: "Neue Regel", direction: "in" } : { id: "neu_" + ((cfg[k] || []).length + 1), name: "Neu" }); this.renderSecs(); }; });
      box.querySelectorAll("[data-mv]").forEach((b) => { b.onclick = () => { this.readInputs(); const [k, i, d] = b.dataset.mv.split(":"); const a = cfg[k]; const j = +i + +d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; this.renderSecs(); }; });
      box.querySelectorAll("[data-rm]").forEach((b) => {
        b.onclick = async () => {
          this.readInputs();
          const [k, i] = b.dataset.rm.split(":"); const sec = SECTIONS.find((s) => s.key === k); const row = cfg[k][i];
          const used = sec.usage ? this.usage(sec.usage, row.id) : 0;
          if (used && !(await RD.confirm(`„${row.name}“ wird noch von ${used} Element(en)/Link(s) verwendet. Diese behalten den Wert, er wird aber nicht mehr in Auswahllisten angeboten. Trotzdem entfernen?`, "Entfernen", true))) return;
          cfg[k].splice(+i, 1); this.renderSecs();
        };
      });
    },

    readInputs() {
      RD.$$("#cfgSecs [data-sec]").forEach((i) => {
        const row = this.cfg[i.dataset.sec][+i.dataset.ri]; if (!row) return;
        if (i.dataset.k === "text_locked") { if (i.checked) delete row.text_locked; else row.text_locked = true; return; }
        let v = i.value;
        if (i.dataset.k === "options") v = v.split(",").map((x) => x.trim()).filter(Boolean);
        if (v === "" && ["role", "other_type", "type"].includes(i.dataset.k) && i.dataset.sec === "coverage") { delete row[i.dataset.k]; return; }
        row[i.dataset.k] = v;
      });
    },

    async save() {
      this.readInputs();
      try {
        await RD.put("/api/projects/" + S.project.id, { config: this.cfg });
        RD.toast("Konfiguration gespeichert", "ok");
        await RD.reloadData();
        this.render(RD.$("#main"));
      } catch (e) { RD.fail(e); }
    },
  };
})(window.RD);
