/* ReqDesk – Traceability */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  RD.coverage = function (rule) {
    const t = rule.type, role = rule.role, other = rule.other_type, dir = rule.direction || "in";
    const subjects = S.items.filter((i) => i.type === t);
    const covered = new Set();
    for (const l of S.links) {
      if (role && l.role !== role) continue;
      const subj = dir === "in" ? l.target_id : l.source_id;
      const oth = dir === "in" ? l.source_id : l.target_id;
      const si = S.byId.get(subj); if (!si || si.type !== t) continue;
      if (other) { const oi = S.byId.get(oth); if (!oi || oi.type !== other) continue; }
      covered.add(subj);
    }
    return { total: subjects.length, covered: covered.size, uncovered: subjects.filter((i) => !covered.has(i.id)) };
  };

  const V = RD.views.trace = {
    tab: "matrix", m: null, treeItem: null, cov: null,

    async render(el, r) {
      const cfg = RD.cfg();
      const q = r.query || {};
      if (!this.m || this.m.pid !== S.project.id || q.rows) {
        const hasT = (id) => cfg.types.some((t) => t.id === id);
        this.m = {
          pid: S.project.id,
          rowType: hasT("requirement") ? "requirement" : (cfg.types[1] || cfg.types[0]).id, rowDoc: q.rows || "",
          colType: hasT("test_case") ? "test_case" : (cfg.types[2] || cfg.types[0]).id, colDoc: "",
          role: "", newRole: cfg.link_roles.some((x) => x.id === "verifies") ? "verifies" : cfg.link_roles[0].id, dir: "c2r",
        };
        if (q.rows) this.m.colType = "";
      }
      if (q.tab) this.tab = q.tab;
      el.innerHTML = `<div class="page" style="max-width:none">
        <div class="page-head"><h1>Traceability</h1></div>
        <div class="tabs" style="margin-top:0">
          ${[["matrix", "Matrix"], ["coverage", "Abdeckung"], ["tree", "Trace-Baum"], ["suspect", `Verdächtige Links (${S.links.filter((l) => l.suspect).length})`]]
            .map(([id, l]) => `<div class="tab ${this.tab === id ? "active" : ""}" data-tab="${id}">${l}</div>`).join("")}
        </div><div id="trBody"></div></div>`;
      el.querySelectorAll(".tab").forEach((t) => { t.onclick = () => { this.tab = t.dataset.tab; RD.setQuery("rows", null); RD.setQuery("tab", this.tab); this.render(el, S.route); }; });
      this.renderTab();
    },

    refresh() { const w = RD.$(".matrix-wrap"); const st = w ? [w.scrollTop, w.scrollLeft] : null; this.renderTab(); const w2 = RD.$(".matrix-wrap"); if (st && w2) { w2.scrollTop = st[0]; w2.scrollLeft = st[1]; } },

    renderTab() {
      const b = RD.$("#trBody"); if (!b) return;
      if (this.tab === "matrix") this.matrix(b);
      else if (this.tab === "coverage") this.coverageTab(b);
      else if (this.tab === "tree") this.tree(b);
      else this.suspect(b);
    },

    // ------------------------------------------------------------ Matrix
    pick(type, doc) {
      const docs = this.docOrder(doc);
      return S.items.filter((i) => i.type !== "heading" && (!type || i.type === type) && (!doc || String(i.document_id) === String(doc)))
        .sort((a, b) => (docs.get(a.id) ?? 1e9 + a.num) - (docs.get(b.id) ?? 1e9 + b.num));
    },
    docOrder(doc) {
      // Reihenfolge: Dokumentreihenfolge, sonst Nummer
      const m = new Map(); let n = 0;
      for (const d of S.docs) {
        if (doc && String(d.id) !== String(doc)) continue;
        S.items.filter((i) => i.document_id === d.id).sort((a, b) => a.sort - b.sort).forEach((i) => m.set(i.id, n++));
      }
      return m;
    },

    matrix(b) {
      const cfg = RD.cfg(); const m = this.m;
      const typeOpts = (sel) => `<option value="">Alle Typen</option>` + RD.optionsHtml(cfg.types.filter((t) => t.id !== "heading"), sel);
      const docOpts = (sel) => `<option value="">Alle Dokumente</option>` + S.docs.map((d) => `<option value="${d.id}" ${String(d.id) === String(sel) ? "selected" : ""}>${esc(d.name)}</option>`).join("");
      let rows = this.pick(m.rowType, m.rowDoc), cols = this.pick(m.colType, m.colDoc);
      let warn = "";
      if (rows.length > 500) { warn += `Nur die ersten 500 von ${rows.length} Zeilen. `; rows = rows.slice(0, 500); }
      if (cols.length > 200) { warn += `Nur die ersten 200 von ${cols.length} Spalten. `; cols = cols.slice(0, 200); }
      const map = new Map();
      for (const l of S.links) {
        if (m.role && l.role !== m.role) continue;
        const k1 = l.source_id + ":" + l.target_id;
        (map.get(k1) || map.set(k1, []).get(k1)).push(l);
      }
      const colSet = new Set(cols.map((c) => c.id));
      let coveredRows = 0;
      const body = rows.map((r) => {
        let any = false;
        const cells = cols.map((c) => {
          const fw = map.get(r.id + ":" + c.id) || [], bw = map.get(c.id + ":" + r.id) || [];
          if (!fw.length && !bw.length) return `<td data-r="${r.id}" data-c="${c.id}"></td>`;
          any = true;
          const sus = fw.concat(bw).some((l) => l.suspect);
          const sym = fw.length && bw.length ? "↔" : fw.length ? "→" : "←";
          const tip = fw.map((l) => `${r.key} ${RD.roleName(l.role)} ${c.key}`).concat(bw.map((l) => `${c.key} ${RD.roleName(l.role)} ${r.key}`)).join("\n") + (sus ? "\n⚠ verdächtig" : "");
          return `<td class="on ${sus ? "sus" : ""}" data-r="${r.id}" data-c="${c.id}" title="${esc(tip)}">${sus ? "⚠" : sym}</td>`;
        }).join("");
        if (!any) {
          // Abdeckung auch durch Links außerhalb der Spaltenauswahl? Nur Matrix zählt.
        } else coveredRows++;
        return `<tr class="${any ? "" : "uncov"}"><th title="${esc(r.key + " " + r.title)}"><span class="key btnlike" data-open="${r.id}">${esc(r.key)}</span> ${esc(r.title)}</th>${cells}</tr>`;
      }).join("");
      const coveredCols = cols.filter((c) => rows.some((r) => map.has(r.id + ":" + c.id) || map.has(c.id + ":" + r.id))).length;
      b.innerHTML = `
        <div class="toolbar">
          <b class="small">Zeilen:</b><select id="mRT">${typeOpts(m.rowType)}</select><select id="mRD">${docOpts(m.rowDoc)}</select>
          <b class="small" style="margin-left:10px">Spalten:</b><select id="mCT">${typeOpts(m.colType)}</select><select id="mCD">${docOpts(m.colDoc)}</select>
          <b class="small" style="margin-left:10px">Linkrolle:</b><select id="mRole"><option value="">alle</option>${RD.optionsHtml(cfg.link_roles, m.role)}</select>
          <button class="btn sm" id="mSwap" title="Zeilen und Spalten tauschen">⇆</button>
        </div>
        <div class="toolbar small">
          <span class="muted">Klick auf leere Zelle legt Link an:</span>
          <select id="mNewRole">${RD.optionsHtml(cfg.link_roles, m.newRole)}</select>
          <select id="mDir"><option value="c2r" ${m.dir === "c2r" ? "selected" : ""}>Spalte → Zeile</option><option value="r2c" ${m.dir === "r2c" ? "selected" : ""}>Zeile → Spalte</option></select>
          <span class="right muted">${rows.length} × ${cols.length} · Zeilen mit Link: <b>${coveredRows}/${rows.length}</b> (${rows.length ? Math.round(100 * coveredRows / rows.length) : 0} %) · Spalten mit Link: <b>${coveredCols}/${cols.length}</b> · <span style="color:var(--danger)">rot</span> = ohne Link</span>
        </div>
        ${warn ? `<div class="warnbox" style="margin-bottom:8px">${esc(warn)}Bitte Filter eingrenzen.</div>` : ""}
        ${rows.length && cols.length ? `<div class="matrix-wrap"><table class="matrix"><thead><tr><th class="corner"><span class="muted small">Zeilen ↓ / Spalten →</span></th>
          ${cols.map((c) => `<th title="${esc(c.key + " " + c.title)}"><div class="vt" data-open="${c.id}"><span class="key">${esc(c.key)}</span> ${esc(c.title)}</div></th>`).join("")}</tr></thead>
          <tbody>${body}</tbody></table></div>` : '<div class="card empty">Keine Elemente für diese Auswahl.</div>'}
        <div class="muted small" style="margin-top:8px">→ Link von Zeile zu Spalte · ← Link von Spalte zu Zeile · ↔ beide · ⚠ verdächtig (verlinktes Element wurde geändert)</div>`;
      const set = (id, k) => { RD.$(id).onchange = (e) => { m[k] = e.target.value; this.renderTab(); }; };
      set("#mRT", "rowType"); set("#mRD", "rowDoc"); set("#mCT", "colType"); set("#mCD", "colDoc"); set("#mRole", "role");
      RD.$("#mNewRole").onchange = (e) => { m.newRole = e.target.value; };
      RD.$("#mDir").onchange = (e) => { m.dir = e.target.value; };
      RD.$("#mSwap").onclick = () => { [m.rowType, m.colType] = [m.colType, m.rowType]; [m.rowDoc, m.colDoc] = [m.colDoc, m.rowDoc]; m.dir = m.dir === "c2r" ? "r2c" : "c2r"; this.renderTab(); };
      const wrap = b.querySelector(".matrix-wrap");
      if (!wrap) return;
      wrap.addEventListener("mouseover", (e) => {
        const td = e.target.closest("td[data-c]");
        wrap.querySelectorAll(".hl").forEach((x) => x.classList.remove("hl"));
        if (!td) return;
        const ci = td.cellIndex;
        td.parentElement.querySelectorAll("td").forEach((x) => x.classList.add("hl"));
        wrap.querySelectorAll(`tbody tr td:nth-child(${ci + 1})`).forEach((x) => x.classList.add("hl"));
      });
      wrap.onclick = async (e) => {
        const o = e.target.closest("[data-open]");
        if (o) { RD.setQuery("item", +o.dataset.open); RD.panel.open(+o.dataset.open); return; }
        const td = e.target.closest("td[data-c]"); if (!td) return;
        const r = +td.dataset.r, c = +td.dataset.c;
        const ls = S.links.filter((l) => (l.source_id === r && l.target_id === c) || (l.source_id === c && l.target_id === r));
        const ri = S.byId.get(r), ci = S.byId.get(c);
        if (!ls.length) {
          const [src, tgt] = m.dir === "c2r" ? [c, r] : [r, c];
          try { await RD.post("/api/links", { source_id: src, target_id: tgt, role: m.newRole }); RD.toast(`Link: ${S.byId.get(src).key} ${RD.roleName(m.newRole)} ${S.byId.get(tgt).key}`, "ok"); RD.refresh(); } catch (err) { RD.fail(err); }
          return;
        }
        RD.menu(td, ls.map((l) => ({ icon: "✕", label: `Entfernen: ${S.byId.get(l.source_id).key} ${RD.roleName(l.role)} ${S.byId.get(l.target_id).key}`, action: async () => { try { await RD.del("/api/links/" + l.id); RD.refresh(); } catch (err) { RD.fail(err); } } }))
          .concat(ls.filter((l) => l.suspect).map((l) => ({ icon: "✓", label: "Verdacht bestätigen/aufheben", action: async () => { await RD.post(`/api/links/${l.id}/clear-suspect`); RD.refresh(); } })))
          .concat(["-", { icon: "ⓘ", label: "Öffnen: " + ri.key, action: () => { RD.setQuery("item", r); RD.panel.open(r); } }, { icon: "ⓘ", label: "Öffnen: " + ci.key, action: () => { RD.setQuery("item", c); RD.panel.open(c); } }]));
      };
    },

    // ------------------------------------------------------------ Abdeckung
    coverageTab(b) {
      const cfg = RD.cfg();
      const rules = (cfg.coverage || []).slice();
      if (!this.cov) this.cov = { type: rules[0] ? rules[0].type : cfg.types[1].id, role: "", direction: "in", other_type: "" };
      const card = (rule, adhoc) => {
        const res = RD.coverage(rule);
        const pct = res.total ? Math.round(100 * res.covered / res.total) : 0;
        const desc = `${RD.typeName(rule.type)} ${(rule.direction || "in") === "in" ? "← eingehend" : "→ ausgehend"} ${rule.role ? "„" + RD.roleName(rule.role, (rule.direction || "in") === "in") + "“" : "beliebiger Link"}${rule.other_type ? " von/zu " + RD.typeName(rule.other_type) : ""}`;
        return `<div class="card"><div class="row"><h3 style="margin:0">${esc(rule.name || (adhoc ? "Ad-hoc-Analyse" : desc))}</h3><span class="right"><b>${res.covered}/${res.total}</b> · ${pct} %</span></div>
          <div class="muted small" style="margin:2px 0 8px">${esc(desc)}</div>
          <div class="progress"><div style="width:${pct}%;background:${pct === 100 ? "var(--ok)" : pct >= 60 ? "var(--series-1)" : "var(--warn)"}"></div></div>
          ${res.uncovered.length ? `<details style="margin-top:8px" ${adhoc ? "open" : ""}><summary class="small">${res.uncovered.length} nicht abgedeckt</summary>
            ${res.uncovered.slice(0, 300).map((i) => `<div class="link-row"><span class="key btnlike" data-open="${i.id}">${esc(i.key)}</span><span class="t">${esc(i.title)}</span>${RD.statusBadge(i.status)}</div>`).join("")}</details>`
            : `<div class="small" style="margin-top:8px;color:var(--ok)">✓ Vollständig abgedeckt</div>`}</div>`;
      };
      const c = this.cov;
      b.innerHTML = `<div class="grid c2">${rules.map((r) => card(r)).join("") || '<div class="card muted">Keine Abdeckungsregeln konfiguriert (Projekteinstellungen).</div>'}</div>
        <div class="card" style="margin-top:16px"><h3>Ad-hoc-Lückenanalyse</h3>
          <div class="toolbar">Elemente vom Typ <select id="cT">${RD.optionsHtml(cfg.types.filter((t) => t.id !== "heading"), c.type)}</select>
          mit <select id="cD"><option value="in" ${c.direction === "in" ? "selected" : ""}>eingehendem</option><option value="out" ${c.direction === "out" ? "selected" : ""}>ausgehendem</option></select>
          Link <select id="cR"><option value="">(beliebig)</option>${RD.optionsHtml(cfg.link_roles, c.role)}</select>
          von/zu <select id="cO"><option value="">(beliebigem Typ)</option>${RD.optionsHtml(cfg.types.filter((t) => t.id !== "heading"), c.other_type)}</select></div>
          <div id="cRes"></div></div>`;
      const upd = () => { RD.$("#cRes").innerHTML = card(this.cov, true); };
      [["#cT", "type"], ["#cD", "direction"], ["#cR", "role"], ["#cO", "other_type"]].forEach(([id, k]) => { RD.$(id).onchange = (e) => { this.cov[k] = e.target.value; upd(); }; });
      upd();
      b.onclick = (e) => { const o = e.target.closest("[data-open]"); if (o) { RD.setQuery("item", +o.dataset.open); RD.panel.open(+o.dataset.open); } };
    },

    // ------------------------------------------------------------ Trace-Baum
    tree(b) {
      b.innerHTML = `<div class="card"><div class="row"><div class="ac grow" style="max-width:500px"><input type="text" id="tPick" placeholder="Element suchen (ID oder Text)…" style="width:100%" autocomplete="off"></div>
        <label class="small">Tiefe <select id="tDepth">${[1, 2, 3, 4, 5, 6].map((d) => `<option ${d === (this.depth || 3) ? "selected" : ""}>${d}</option>`).join("")}</select></label></div>
        <div id="tOut" style="margin-top:14px"></div></div>`;
      RD.itemPicker(RD.$("#tPick"), (it) => { this.treeItem = it.id; RD.$("#tPick").value = it.key + " " + it.title; draw(); }, { projectId: S.project.id });
      RD.$("#tDepth").onchange = (e) => { this.depth = +e.target.value; draw(); };
      const out = new Map(), inn = new Map();
      for (const l of S.links) { (out.get(l.source_id) || out.set(l.source_id, []).get(l.source_id)).push(l); (inn.get(l.target_id) || inn.set(l.target_id, []).get(l.target_id)).push(l); }
      const node = (id, role, inverse, l) => {
        const it = S.byId.get(id);
        if (!it) return `<div class="node muted">#${id} (anderes Projekt)</div>`;
        return `<div class="node">${role ? `<span class="role">${esc(RD.roleName(role, inverse))}</span>` : ""}<span class="type-ic" style="background:${esc(RD.typeColor(it.type))}"></span><span class="key btnlike" data-open="${it.id}">${esc(it.key)}</span> ${esc(it.title)} ${RD.statusBadge(it.status)}${l && l.suspect ? ' <span class="suspect">⚠</span>' : ""}</div>`;
      };
      const walk = (id, depth, map, key, inverse, seen) => {
        if (depth <= 0) return "";
        const ls = map.get(id) || [];
        return ls.map((l) => {
          const nid = l[key];
          if (seen.has(nid)) return `<div>${node(nid, l.role, inverse, l)}<div class="kids muted small">(Zyklus)</div></div>`;
          const s2 = new Set(seen); s2.add(nid);
          const kids = walk(nid, depth - 1, map, key, inverse, s2);
          return `<div>${node(nid, l.role, inverse, l)}${kids ? `<div class="kids">${kids}</div>` : ""}</div>`;
        }).join("");
      };
      const draw = () => {
        const id = this.treeItem; const o = RD.$("#tOut");
        if (!id || !S.byId.get(id)) { o.innerHTML = '<div class="muted">Wähle ein Element, um seine Trace-Kette anzuzeigen.</div>'; return; }
        const d = this.depth || 3;
        const up = walk(id, d, out, "target_id", false, new Set([id]));
        const down = walk(id, d, inn, "source_id", true, new Set([id]));
        o.innerHTML = `<div class="grid c2"><div><h3>→ Ausgehend (worauf es sich bezieht)</h3><div class="tree">${node(id)}<div class="kids">${up || '<span class="muted small">keine</span>'}</div></div></div>
          <div><h3>← Eingehend (was sich darauf bezieht)</h3><div class="tree">${node(id)}<div class="kids">${down || '<span class="muted small">keine</span>'}</div></div></div></div>`;
      };
      if (this.treeItem && S.byId.get(this.treeItem)) RD.$("#tPick").value = S.byId.get(this.treeItem).key + " " + S.byId.get(this.treeItem).title;
      draw();
      b.onclick = (e) => {
        const o = e.target.closest("[data-open]"); if (!o) return;
        if (e.altKey || e.ctrlKey) { this.treeItem = +o.dataset.open; draw(); return; }
        RD.setQuery("item", +o.dataset.open); RD.panel.open(+o.dataset.open);
      };
    },

    // ------------------------------------------------------------ Verdächtige Links
    suspect(b) {
      const ls = S.links.filter((l) => l.suspect);
      b.innerHTML = `<div class="card"><div class="muted small" style="margin-bottom:10px">Ein Link wird <b>verdächtig</b>, wenn sich Titel oder Beschreibung des Ziel-Elements ändern. Prüfe, ob das verlinkte Element (z. B. der Testfall) noch passt, und bestätige dann den Link.</div>
        ${ls.length ? `<div class="row" style="margin-bottom:8px"><button class="btn sm" id="clearAll">Alle bestätigen</button></div>
        <table class="grid-t"><thead><tr><th>Quelle</th><th>Rolle</th><th>Ziel (geändert)</th><th>Geändert</th><th></th></tr></thead><tbody>
        ${ls.map((l) => { const s = S.byId.get(l.source_id), t = S.byId.get(l.target_id); return `<tr>
          <td>${s ? `<span class="key btnlike" data-open="${s.id}">${esc(s.key)}</span> ${esc(s.title)}` : "?"}</td><td class="nowrap">${esc(RD.roleName(l.role))}</td>
          <td>${t ? `<span class="key btnlike" data-open="${t.id}">${esc(t.key)}</span> ${esc(t.title)}` : "(anderes Projekt)"}</td>
          <td class="small muted nowrap">${t ? RD.fmtDate(t.updated_at) + "<br>" + esc(t.updated_by) : ""}</td>
          <td><button class="btn sm" data-clear="${l.id}">✓ Bestätigen</button></td></tr>`; }).join("")}</tbody></table>`
        : '<div class="empty">✓ Keine verdächtigen Links.</div>'}</div>`;
      b.onclick = async (e) => {
        const o = e.target.closest("[data-open]"); if (o) { RD.setQuery("item", +o.dataset.open); RD.panel.open(+o.dataset.open); return; }
        const c = e.target.closest("[data-clear]");
        if (c) { try { await RD.post(`/api/links/${c.dataset.clear}/clear-suspect`); RD.refresh(); } catch (err) { RD.fail(err); } }
        if (e.target.id === "clearAll") {
          if (!(await RD.confirm(`${ls.length} verdächtige Links als geprüft markieren?`))) return;
          for (const l of ls) await RD.post(`/api/links/${l.id}/clear-suspect`).catch(() => {});
          RD.refresh();
        }
      };
    },
  };
})(window.RD);
