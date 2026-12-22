/* ReqDesk – Statistiken */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  // Gemeinsamer Tooltip für alle Diagramme (data-tip)
  let tip = null;
  document.addEventListener("mousemove", (e) => {
    const t = e.target.closest && e.target.closest("[data-tip]");
    if (!t) { if (tip) tip.style.display = "none"; return; }
    if (!tip) { tip = document.createElement("div"); tip.className = "chart-tip"; document.body.appendChild(tip); }
    tip.innerHTML = t.dataset.tip; tip.style.display = "block";
    const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + "px"; tip.style.top = (e.clientY + 14) + "px";
  });

  function bars(entries, opts) {
    opts = opts || {};
    const max = Math.max(1, ...entries.map((e) => e.value));
    const total = entries.reduce((s, e) => s + e.value, 0) || 1;
    if (!entries.length) return '<div class="muted small">Keine Daten</div>';
    return `<div class="bars">${entries.map((e) => `<div class="bar-row ${e.href ? "btnlike" : ""}" ${e.href ? `data-href="${esc(e.href)}" style="cursor:pointer"` : ""}
        data-tip="<b>${esc(e.label)}</b><br>${e.value} (${Math.round(100 * e.value / total)} %)">
      <div class="lbl">${e.color ? `<span class="type-ic" style="background:${esc(e.color)}"></span>` : ""}${esc(e.label)}</div>
      <div class="track"><div class="fill" style="width:${(100 * e.value / max).toFixed(1)}%;${e.color && opts.colored ? `background:${esc(e.color)}` : ""}"></div></div>
      <div class="num">${e.value}</div></div>`).join("")}</div>`;
  }

  function trendChart(trend) {
    const W = 640, H = 200, L = 34, R = 12, T = 12, B = 28;
    const max = Math.max(4, ...trend.map((t) => Math.max(t.created, t.changed)));
    const nice = Math.ceil(max / 4) * 4;
    const x = (i) => L + (i * (W - L - R)) / Math.max(1, trend.length - 1);
    const y = (v) => T + (H - T - B) * (1 - v / nice);
    const path = (k) => trend.map((t, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(t[k]).toFixed(1)}`).join(" ");
    const grid = [0, 1, 2, 3, 4].map((g) => { const v = (nice / 4) * g; return `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--border)" stroke-width="1"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" font-size="10" fill="var(--text-3)">${v}</text>`; }).join("");
    const labels = trend.map((t, i) => (i % 2 === 0 || i === trend.length - 1) ? `<text x="${x(i)}" y="${H - 8}" text-anchor="middle" font-size="10" fill="var(--text-3)">${new Date(t.week).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })}</text>` : "").join("");
    const step = (W - L - R) / Math.max(1, trend.length - 1);
    const hits = trend.map((t, i) => `<rect x="${x(i) - step / 2}" y="${T}" width="${step}" height="${H - T - B}" fill="transparent" class="hit" data-i="${i}"
      data-tip="<b>Woche ab ${new Date(t.week).toLocaleDateString("de-DE")}</b><br><span class='sw' style='display:inline-block;width:8px;height:8px;background:var(--series-1);margin-right:4px'></span>Angelegt: ${t.created}<br><span style='display:inline-block;width:8px;height:8px;background:var(--series-2);margin-right:4px'></span>Geändert: ${t.changed}"/>`).join("");
    const dots = (k, c) => trend.map((t, i) => `<circle cx="${x(i)}" cy="${y(t[k])}" r="4" fill="${c}" stroke="var(--surface)" stroke-width="2" class="dot d${i}" opacity="0"/>`).join("");
    return `<div class="legend"><span><span class="sw" style="background:var(--series-1)"></span>Angelegt</span><span><span class="sw" style="background:var(--series-2)"></span>Geändert (Elemente)</span></div>
      <svg viewBox="0 0 ${W} ${H}" width="100%" style="max-height:230px" id="trendSvg" role="img" aria-label="Aktivität der letzten 12 Wochen">
        ${grid}${labels}<line id="xh" y1="${T}" y2="${H - B}" stroke="var(--text-3)" stroke-dasharray="3 3" opacity="0"/>
        <path d="${path("created")}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linejoin="round"/>
        <path d="${path("changed")}" fill="none" stroke="var(--series-2)" stroke-width="2" stroke-linejoin="round"/>
        ${dots("created", "var(--series-1)")}${dots("changed", "var(--series-2)")}${hits}</svg>
      <details class="small"><summary class="muted">Als Tabelle</summary><table class="grid-t"><thead><tr><th>Woche ab</th><th>Angelegt</th><th>Geändert</th></tr></thead><tbody>
        ${trend.map((t) => `<tr><td>${new Date(t.week).toLocaleDateString("de-DE")}</td><td>${t.created}</td><td>${t.changed}</td></tr>`).join("")}</tbody></table></details>`;
  }

  RD.views.stats = {
    async render(el) {
      const st = await RD.get(`/api/projects/${S.project.id}/stats`);
      const cfg = RD.cfg(); const base = `#/p/${S.project.id}/table`;
      const covAll = st.coverage.reduce((a, c) => [a[0] + c.covered, a[1] + c.total], [0, 0]);
      const covPct = covAll[1] ? Math.round(100 * covAll[0] / covAll[1]) : null;
      const byList = (list, counts, key) => list.map((x) => ({ label: x.name, value: counts[x.id] || 0, color: x.color, href: `${base}?${key}=${encodeURIComponent(x.id)}` })).filter((e) => e.value);
      const statusE = byList(cfg.statuses, st.by_status, "status");
      if (st.by_status["(leer)"]) statusE.push({ label: "(leer)", value: st.by_status["(leer)"], href: base + "?status=_empty" });
      const prioE = byList(cfg.priorities, st.by_priority, "priority");
      if (st.by_priority["(leer)"]) prioE.push({ label: "(leer)", value: st.by_priority["(leer)"], href: base + "?priority=_empty" });
      const typeE = byList(cfg.types, st.by_type, "type");
      const docE = Object.entries(st.by_document).sort((a, b) => b[1] - a[1]).map(([k, v]) => { const d = S.docs.find((x) => x.name === k); return { label: k, value: v, href: d ? `#/p/${S.project.id}/doc/${d.id}` : base + "?doc=_none" }; });
      const asgE = Object.entries(st.by_assignee).sort((a, b) => b[1] - a[1]).slice(0, 10).map(([k, v]) => ({ label: k, value: v, href: base + "?assignee=" + encodeURIComponent(k === "(niemand)" ? "_empty" : k) }));
      const roleE = Object.entries(st.by_link_role).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: RD.roleName(k), value: v }));
      const actName = { create: "angelegt", update: "geändert", delete: "gelöscht", link: "verlinkt", unlink: "Link entfernt" };
      el.innerHTML = `<div class="page">
        <div class="page-head"><h1>${esc(S.project.name)}</h1><span class="key">${esc(S.project.key)}</span><span class="muted">Statistiken</span></div>
        ${S.project.description ? `<div class="muted md" style="margin:-8px 0 14px">${RD.md(S.project.description)}</div>` : ""}
        <div class="kpis">
          <div class="kpi"><div class="v">${st.total_non_heading}</div><div class="l">Elemente (ohne Überschriften)</div></div>
          <div class="kpi"><div class="v">${st.documents}</div><div class="l">Dokumente</div></div>
          <div class="kpi"><div class="v">${st.links}</div><div class="l">Links</div></div>
          <div class="kpi"><div class="v">${covPct == null ? "–" : covPct + " %"}</div><div class="l">Abdeckung (alle Regeln)</div></div>
          <a class="kpi ${st.suspect_links ? "warn" : ""}" href="#/p/${S.project.id}/trace?tab=suspect" style="text-decoration:none;color:inherit"><div class="v">${st.suspect_links}</div><div class="l">⚠ Verdächtige Links</div></a>
          <a class="kpi ${st.unlinked ? "warn" : ""}" href="${base}?links=none" style="text-decoration:none;color:inherit"><div class="v">${st.unlinked}</div><div class="l">Elemente ohne Links</div></a>
        </div>
        <div class="grid c2">
          <div class="card"><h3>Status</h3>${bars(statusE, { colored: true })}</div>
          <div class="card"><h3>Typen</h3>${bars(typeE, { colored: true })}</div>
          <div class="card"><h3>Abdeckung</h3>${st.coverage.length ? st.coverage.map((c) => { const p = c.total ? Math.round(100 * c.covered / c.total) : 0; return `
            <div style="margin-bottom:12px"><div class="row small"><span>${esc(c.name)}</span><span class="right"><b>${c.covered}/${c.total}</b> (${p} %)</span></div>
            <div class="progress" data-tip="${esc(c.name)}: ${c.covered} von ${c.total} abgedeckt"><div style="width:${p}%;background:${p === 100 ? "var(--ok)" : p >= 60 ? "var(--series-1)" : "var(--warn)"}"></div></div></div>`; }).join("") +
            `<a class="small" href="#/p/${S.project.id}/trace?tab=coverage">Details & Lückenanalyse →</a>` : '<div class="muted small">Keine Regeln konfiguriert.</div>'}</div>
          ${RD.enumFields().map((f) => { const c = st.by_field[f.id] || {}; return `<div class="card"><h3>${esc(f.name)}</h3>${bars(Object.keys(c).sort((a, b) => (a === "(leer)") - (b === "(leer)") || (f.options || []).indexOf(a) - (f.options || []).indexOf(b)).map((k) => ({ label: k, value: c[k], href: `${base}?f_${encodeURIComponent(f.id)}=${encodeURIComponent(k === "(leer)" ? "_empty" : k)}` })))}</div>`; }).join("")}
          <div class="card"><h3>Priorität</h3>${bars(prioE, { colored: true })}</div>
          <div class="card"><h3>Aktivität (12 Wochen)</h3>${trendChart(st.trend)}</div>
          <div class="card"><h3>Dokumente</h3>${bars(docE)}</div>
          <div class="card"><h3>Zuständige</h3>${bars(asgE)}</div>
          <div class="card"><h3>Links nach Rolle</h3>${bars(roleE)}</div>
        </div>
        <div class="card" style="margin-top:16px"><h3>Letzte Aktivitäten</h3>
          ${st.recent.length ? `<table class="grid-t"><tbody>${st.recent.map((h) => `<tr><td class="small muted nowrap">${RD.relTime(h.ts)}</td><td><b>${esc(h.user)}</b></td>
            <td>${S.byId.get(h.item_id) ? `<span class="key btnlike" data-open="${h.item_id}">${esc(h.item_key)}</span> ${esc(S.byId.get(h.item_id).title)}` : `<span class="key">${esc(h.item_key)}</span>`}</td>
            <td class="small">${actName[h.action] || h.action}${h.changes.length && h.action === "update" ? ": " + esc(h.changes.join(", ")) : ""}</td></tr>`).join("")}</tbody></table>` : '<div class="muted">Noch keine Aktivitäten.</div>'}
        </div></div>`;
      el.querySelectorAll("[data-href]").forEach((r) => { r.onclick = () => RD.go(r.dataset.href); });
      el.querySelectorAll("[data-open]").forEach((o) => { o.onclick = () => { RD.setQuery("item", +o.dataset.open); RD.panel.open(+o.dataset.open); }; });
      const svg = RD.$("#trendSvg");
      if (svg) {
        svg.addEventListener("mousemove", (e) => {
          const h = e.target.closest(".hit"); const xh = svg.querySelector("#xh");
          svg.querySelectorAll(".dot").forEach((d) => d.setAttribute("opacity", "0"));
          if (!h) { xh.setAttribute("opacity", "0"); return; }
          const i = h.dataset.i; const cx = svg.querySelector(".d" + i).getAttribute("cx");
          xh.setAttribute("x1", cx); xh.setAttribute("x2", cx); xh.setAttribute("opacity", "1");
          svg.querySelectorAll(".d" + i).forEach((d) => d.setAttribute("opacity", "1"));
        });
        svg.addEventListener("mouseleave", () => { svg.querySelectorAll(".dot").forEach((d) => d.setAttribute("opacity", "0")); svg.querySelector("#xh").setAttribute("opacity", "0"); });
      }
    },
  };
})(window.RD);
