/* ReqDesk – Import & Export */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  // ---------------------------------------------------------------- ReqIF abgleichen
  const KINDS = {
    changed: { label: "Geändert", cls: "k-changed", on: true },
    new: { label: "Neu", cls: "k-new", on: true },
    removed: { label: "Nur im Dokument", cls: "k-removed", on: false },
    blocked: { label: "Gesperrt", cls: "k-blocked" },
    same: { label: "Unverändert", cls: "k-same" },
  };

  /** Wortweiser Vergleich zweier Texte als HTML mit <del>/<ins>. */
  RD.wordDiff = function (a, b) {
    const x = String(a || "").split(/(\s+)/), y = String(b || "").split(/(\s+)/);
    if (x.length * y.length > 4e6) return `<del>${esc(a)}</del><ins>${esc(b)}</ins>`;
    const m = x.length, n = y.length, L = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
    for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    let i = 0, j = 0, out = "";
    while (i < m || j < n) {
      if (i < m && j < n && x[i] === y[j]) { out += esc(x[i]); i++; j++; }
      else if (j < n && (i >= m || L[i][j + 1] >= L[i + 1][j])) { out += `<ins>${esc(y[j])}</ins>`; j++; }
      else { out += `<del>${esc(x[i])}</del>`; i++; }
    }
    return out.replace(/<\/del><del>/g, "").replace(/<\/ins><ins>/g, "");
  };

  /** Prüft eine ReqIF-Datei gegen ein Dokument und übernimmt die ausgewählten Änderungen. */
  RD.reqifReview = async function (pid, did, file, spec) {
    let pv;
    RD.toast(`${file.name} wird mit dem Dokument verglichen…`);
    try {
      const q = new URLSearchParams({ format: "reqif", document_id: did });
      if (spec != null) q.set("spec", spec);
      pv = await RD.api("POST", `/api/projects/${pid}/import?${q}`, undefined, { raw: await file.arrayBuffer() });
    } catch (e) { return RD.fail(e); }
    const all = pv.entries.concat(pv.removed);
    const count = (k) => all.filter((e) => e.kind === k).length;
    const sel = new Set(all.filter((e) => KINDS[e.kind].on).map((e) => e.id));
    let filter = count("changed") + count("new") + count("removed") + count("blocked") ? "todo" : "same";
    const shown = () => all.filter((e) => filter === "todo" ? e.kind !== "same" : e.kind === filter);
    const summary = (e) => e.kind === "blocked" ? e.reason : e.kind === "removed" ? "fehlt in der Datei, angehakt: in den Papierkorb"
      : e.kind === "new" ? "wird angelegt" : e.kind === "changed" ? e.changes.map((c) => c.label).join(", ") : "";
    const details = (e) => {
      if (e.kind === "new") return e.description ? `<div class="md">${RD.md(e.description)}</div>` : '<div class="muted small">Keine Beschreibung.</div>';
      if (!e.changes || !e.changes.length) return "";
      return `<table class="rv-tab"><tbody>${e.changes.map((c) => c.text
        ? `<tr><th>${esc(c.label)}</th><td colspan="2" class="rv-text">${RD.wordDiff(c.old, c.new)}</td></tr>`
        : `<tr><th>${esc(c.label)}</th><td><del>${esc(String(c.old ?? "")) || "<i>leer</i>"}</del></td><td><ins>${esc(String(c.new ?? "")) || "<i>leer</i>"}</ins></td></tr>`).join("")}</tbody></table>`;
    };
    const row = (e) => {
      const k = KINDS[e.kind], can = k.on !== undefined, open = e.kind !== "same" && e.kind !== "removed";
      return `<div class="rv-row ${k.cls}" data-id="${esc(e.id)}">
        <div class="rv-h">${can ? `<input type="checkbox" data-sel aria-label="Übernehmen" ${sel.has(e.id) ? "checked" : ""}>` : '<span class="rv-nochk"></span>'}
          <span class="rv-badge">${k.label}</span><span class="key">${esc(e.key || "")}</span>${RD.typeBadge(e.type)}
          <span class="rv-t">${esc(e.title) || '<span class="muted">(ohne Titel)</span>'}</span>
          <span class="rv-sum">${esc(summary(e))}</span>
          ${open ? '<button class="icon-btn" data-more aria-label="Einzelheiten" aria-expanded="false">▸</button>' : ""}</div>
        <div class="rv-d hidden"></div></div>`;
    };
    const chip = (k, label, n) => `<button class="rv-chip ${filter === k ? "on" : ""}" data-f="${k}" ${n ? "" : "disabled"}>${label} <b>${n}</b></button>`;
    const body = `<div class="rv-head">
        <div class="small muted">Datei <b>${esc(file.name)}</b>${pv.specs.length > 1 ? ` · Spezifikation <select id="rvSpec">${pv.specs.map((s) => `<option value="${esc(s.id)}" ${s.id === pv.spec.id ? "selected" : ""}>${esc(s.name)} (${s.count})</option>`).join("")}</select>` : ""} → Dokument <b>${esc(pv.document.name)}</b></div>
        <div class="rv-chips" id="rvChips"></div>
        <div class="rv-opts">
          <label class="chk"><input type="checkbox" id="rvOrder" ${pv.moved ? "checked" : "disabled"}> Reihenfolge aus der Datei übernehmen${pv.moved ? ` (${pv.moved} ${pv.moved === 1 ? "Element steht" : "Elemente stehen"} anders)` : " (keine Abweichung)"}</label>
          ${pv.links.length ? `<label class="chk" title="${esc(pv.links.slice(0, 30).map((l) => l.label).join("\n"))}"><input type="checkbox" id="rvLinks" checked> ${pv.links.length} neue ${pv.links.length === 1 ? "Link" : "Links"} ergänzen</label>` : ""}
          <label class="chk"><input type="checkbox" id="rvBase" checked> Vorher eine Baseline anlegen (zum Vergleichen und als Rückfallpunkt)</label>
        </div>
        <div class="row small"><button class="btn ghost sm" data-all="1">Alle sichtbaren auswählen</button><button class="btn ghost sm" data-all="0">Keine</button></div>
      </div>
      <div class="rv-list" id="rvList"></div>`;
    const res = await RD.modal({
      title: "ReqIF abgleichen: Änderungen prüfen", wide: true, body,
      buttons: [{ label: "Abbrechen", value: null }, { label: "Übernehmen", value: "ok", primary: true }],
      onOpen: (m) => {
        const ok = m.querySelector('.modal-f [data-i="1"]');
        const upd = () => {
          const n = sel.size, order = m.querySelector("#rvOrder").checked && pv.moved, links = m.querySelector("#rvLinks")?.checked && pv.links.length;
          ok.textContent = n ? `${n} ${n === 1 ? "Änderung" : "Änderungen"} übernehmen` : order || links ? "Übernehmen" : "Nichts ausgewählt";
          ok.disabled = !n && !order && !links;
        };
        const paint = () => {
          m.querySelector("#rvChips").innerHTML = chip("todo", "Zu prüfen", all.length - count("same")) + chip("changed", "Geändert", count("changed")) + chip("new", "Neu", count("new"))
            + chip("removed", "Nur im Dokument", count("removed")) + chip("blocked", "Gesperrt", count("blocked")) + chip("same", "Unverändert", count("same"));
          const list = shown();
          m.querySelector("#rvList").innerHTML = list.length ? list.map(row).join("") : '<div class="empty">Die Datei stimmt mit dem Dokument überein.</div>';
          upd();
        };
        m.querySelector("#rvChips").onclick = (e) => { const b = e.target.closest("[data-f]"); if (b) { filter = b.dataset.f; paint(); } };
        m.querySelectorAll("[data-all]").forEach((b) => { b.onclick = () => { shown().forEach((e) => { if (KINDS[e.kind].on !== undefined) (b.dataset.all === "1" ? sel.add(e.id) : sel.delete(e.id)); }); paint(); }; });
        m.querySelector("#rvList").onclick = (e) => {
          const r = e.target.closest(".rv-row"); if (!r) return;
          const cb = e.target.closest("[data-sel]");
          if (cb) { cb.checked ? sel.add(r.dataset.id) : sel.delete(r.dataset.id); upd(); return; }
          const btn = r.querySelector("[data-more]"); if (!btn || e.target.closest("a")) return;
          const d = r.querySelector(".rv-d"), open = d.classList.toggle("hidden") === false;
          if (open && !d.innerHTML) d.innerHTML = details(all.find((x) => x.id === r.dataset.id));
          btn.textContent = open ? "▾" : "▸"; btn.setAttribute("aria-expanded", open);
        };
        m.querySelectorAll("#rvOrder, #rvLinks").forEach((c) => { c.onchange = upd; });
        const sp = m.querySelector("#rvSpec");
        if (sp) sp.onchange = () => { m.querySelector("[data-x]").click(); RD.reqifReview(pid, did, file, sp.value); };
        paint();
      },
      collect: (m) => ({ order: m.querySelector("#rvOrder").checked, links: !!m.querySelector("#rvLinks")?.checked, baseline: m.querySelector("#rvBase").checked }),
    });
    if (!res) return;
    try {
      const r = await RD.post(`/api/reqif/${pv.token}/apply`, Object.assign({ selected: [...sel] }, res));
      const parts = [r.updated && `${r.updated} geändert`, r.created && `${r.created} neu`, r.removed && `${r.removed} in den Papierkorb`, r.moved && `${r.moved} umsortiert`, r.links && `${r.links} Links`].filter(Boolean);
      RD.toast(`Abgleich übernommen: ${parts.join(", ") || "nichts geändert"}${r.baseline ? `. Vorheriger Stand als Baseline „${r.baseline}“` : ""}`, "ok");
      await RD.refresh();
      if (!(S.route && S.route.view === "document" && +S.route.did === did)) RD.go(`#/p/${pid}/doc/${did}`);
    } catch (e) {
      RD.fail(e);
      if (e.status === 409 || e.status === 400) RD.reqifReview(pid, did, file, pv.spec.id); // neu prüfen
    }
  };

  RD.views.io = {
    file: null,

    render(el, r) {
      const pid = S.project.id;
      const preDoc = (r.query || {}).doc || "";
      el.innerHTML = `<div class="page" style="max-width:1100px">
        <div class="page-head"><h1>Import / Export</h1><span class="muted">${esc(S.project.name)}</span></div>
        <div class="grid c2">
          <div class="card col">
            <h3>Projekt exportieren</h3>
            <div class="muted small">Exportiert alle Dokumente und Elemente des Projekts.</div>
            <div class="row wrap">
              <button class="btn" data-pexp="json" title="Verlustfrei inkl. Konfiguration, Links und Kommentaren – ideal als Sicherung oder zum Umziehen">⭳ JSON (vollständig)</button>
              <button class="btn" data-pexp="reqif" title="Austauschformat für DOORS, Polarion, Jama, codebeamer, ReqIF Studio …">⭳ ReqIF</button>
              <button class="btn" data-pexp="csv" title="Tabellarisch für Excel/LibreOffice">⭳ CSV (Excel)</button>
            </div>
            <label class="small muted row">CSV-Trennzeichen <select id="csvSep" style="min-height:26px"><option value=";">Semikolon (Excel DE)</option><option value=",">Komma</option><option value="tab">Tabulator</option></select></label>
            <h3 style="margin-top:12px">Dokument exportieren</h3>
            ${S.docs.length ? `<div class="row"><select id="expDoc" class="grow">${S.docs.map((d) => `<option value="${d.id}" ${String(d.id) === String(preDoc) ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>
              <button class="btn" id="expDocBtn">⭳ Format wählen ▾</button></div>` : '<div class="muted small">Keine Dokumente.</div>'}
          </div>
          <div class="card col">
            <h3>Importieren</h3>
            <div class="row"><button class="btn primary" id="pickFile">Datei wählen…</button><span id="fileName" class="muted small">CSV, ReqIF/ReqIFz oder ReqDesk-JSON</span></div>
            <div id="impOpts"></div>
            <div id="impRes"></div>
          </div>
        </div>
        <div class="card" style="margin-top:16px">
          <h3>Hinweise zum CSV-Import</h3>
          <div class="small muted">Erste Zeile = Spaltenüberschriften. Trennzeichen (<code>;</code> <code>,</code> Tab) und Kodierung (UTF-8 / Windows-1252) werden erkannt. Erkannte Spalten:
          <b>ID</b>, <b>Typ</b>, <b>Titel</b>, <b>Beschreibung</b>, <b>Status</b>, <b>Priorität</b>, <b>Zuständig</b>, <b>Tags</b>, <b>Ebene</b>, <b>Dokument</b>, <b>Links</b>
          (Format <code>rolle:ID, rolle:ID</code>, z. B. <code>verifies:SYS-12</code>) sowie die Namen eigener Felder. Unbekannte Spalten werden als zusätzliche Felder übernommen.
          Typ/Status/Priorität dürfen als ID oder Anzeigename angegeben werden. Existiert eine ID bereits in diesem Projekt, wird das Element <b>aktualisiert</b>, sonst neu angelegt.
          Die Reihenfolge der Zeilen bestimmt die Reihenfolge im Dokument.</div>
          <div class="row" style="margin-top:8px"><button class="btn sm" id="csvTpl">⭳ CSV-Vorlage</button></div>
        </div></div>`;
      el.querySelectorAll("[data-pexp]").forEach((b) => { b.onclick = () => RD.download(`/api/projects/${pid}/export?format=${b.dataset.pexp}&sep=${encodeURIComponent(RD.$("#csvSep").value)}`); });
      const eb = RD.$("#expDocBtn"); if (eb) eb.onclick = () => RD.exportDocMenu(eb, +RD.$("#expDoc").value);
      RD.$("#csvTpl").onclick = () => RD.downloadText("vorlage.csv", "\ufeffID;Typ;Titel;Beschreibung;Status;Priorität;Ebene;Links\r\n;Überschrift;Einleitung;;;;1;\r\nA-1;Anforderung;Beispiel;Das System muss …;Entwurf;Hoch;;\r\nT-1;Testfall;Beispieltest;Schritte …;Entwurf;;;verifies:A-1\r\n", "text/csv;charset=utf-8");
      RD.$("#pickFile").onclick = async () => {
        const f = await RD.pickFile(".csv,.txt,.reqif,.reqifz,.xml,.json"); if (!f) return;
        this.file = f;
        RD.$("#fileName").textContent = `${f.name} (${Math.round(f.size / 1024)} KB)`;
        this.options(preDoc);
      };
    },

    format(name) {
      const n = name.toLowerCase();
      if (n.endsWith(".json")) return "json";
      if (n.endsWith(".reqif") || n.endsWith(".reqifz") || n.endsWith(".xml")) return "reqif";
      return "csv";
    },

    options(preDoc) {
      const fmt = this.format(this.file.name);
      const base = this.file.name.replace(/\.[^.]+$/, "");
      let h = `<label class="f">Format<select id="impFmt"><option value="csv" ${fmt === "csv" ? "selected" : ""}>CSV</option><option value="reqif" ${fmt === "reqif" ? "selected" : ""}>ReqIF / ReqIFz</option><option value="json" ${fmt === "json" ? "selected" : ""}>ReqDesk-JSON</option></select></label>
        <div id="impTarget"></div><div class="row"><button class="btn primary" id="doImp">Importieren</button></div>`;
      RD.$("#impOpts").innerHTML = h;
      const target = () => {
        const f = RD.$("#impFmt").value;
        RD.$("#impTarget").innerHTML = f === "csv" ? `<label class="f">Ziel<select id="impDocMode">
            <option value="new">Neues Dokument</option>
            ${S.docs.map((d) => `<option value="${d.id}" ${String(d.id) === String(preDoc) ? "selected" : ""}>An Dokument anhängen: ${esc(d.name)}</option>`).join("")}
            <option value="none">Kein Dokument (oder laut Spalte „Dokument“)</option></select></label>
            <label class="f" id="newDocWrap">Name des neuen Dokuments<input type="text" id="impDocName" value="${esc(base)}"></label>`
          : f === "reqif" ? `<label class="f">Ziel<select id="impReqifMode">
              <option value="new">Neue Dokumente (je Spezifikation eines)</option>
              ${S.docs.map((d) => `<option value="${d.id}" ${String(d.id) === String(preDoc) ? "selected" : ""}>Mit Dokument abgleichen: ${esc(d.name)}</option>`).join("")}</select></label>
            <div class="muted small" id="reqifHint"></div>`
            : '<div class="muted small">Dokumente und Elemente werden mit neuen IDs in dieses Projekt übernommen. (Als eigenes Projekt importieren: Projektliste → „JSON-Projekt importieren“.)</div>';
        const rm = RD.$("#impReqifMode");
        if (rm) {
          const upd = () => {
            const sync = rm.value !== "new";
            RD.$("#reqifHint").textContent = sync ? "Du siehst zuerst alle Änderungen und wählst aus, was übernommen wird. Erkannt wird über die ID (ReqIF.ForeignID)." : "Hierarchie → Überschriften, Relationen → Links.";
            RD.$("#doImp").textContent = sync ? "Änderungen prüfen…" : "Importieren";
          };
          rm.onchange = upd; setTimeout(upd);
        }
        const m = RD.$("#impDocMode");
        if (m) { const upd = () => RD.$("#newDocWrap").classList.toggle("hidden", m.value !== "new"); m.onchange = upd; upd(); }
      };
      RD.$("#impFmt").onchange = target; target();
      RD.$("#doImp").onclick = () => this.run();
    },

    async run() {
      const f = RD.$("#impFmt").value; const q = new URLSearchParams({ format: f });
      const rm = RD.$("#impReqifMode");
      if (f === "reqif" && rm && rm.value !== "new") return RD.reqifReview(S.project.id, +rm.value, this.file);
      if (f === "csv") {
        const m = RD.$("#impDocMode").value;
        if (m === "new") q.set("new_document", RD.$("#impDocName").value || "CSV-Import");
        else if (m !== "none") q.set("document_id", m);
      }
      const btn = RD.$("#doImp"); btn.disabled = true; btn.textContent = "Importiere…";
      try {
        const buf = await this.file.arrayBuffer();
        const r = await RD.api("POST", `/api/projects/${S.project.id}/import?${q}`, undefined, { raw: buf });
        await RD.refresh();
        RD.$("#impRes").innerHTML = `<div class="card" style="box-shadow:none;background:var(--surface-2)"><b style="color:var(--ok)">✓ Import abgeschlossen</b><br>
          ${r.created} neu${r.updated != null ? `, ${r.updated} aktualisiert` : ""}, ${r.links} Links${r.documents != null ? `, ${r.documents} Dokument(e)` : ""}
          ${r.document_id ? `<br><a href="#/p/${S.project.id}/doc/${r.document_id}">→ Dokument öffnen</a>` : ""}
          ${r.warnings && r.warnings.length ? `<div class="warnbox small" style="margin-top:8px">${r.warnings.map(esc).join("<br>")}</div>` : ""}</div>`;
        RD.toast("Import abgeschlossen", "ok");
      } catch (e) { RD.fail(e); }
      finally { btn.disabled = false; btn.textContent = "Importieren"; }
    },
  };
})(window.RD);
