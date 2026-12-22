/* ReqDesk – Papierkorb */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;
  const KIND = { item: "Element", items: "Elemente", document: "Dokument" };
  const labelOf = (t) => t.kind === "items" ? `${t.label} und ${t.count - 1} weitere` : t.label;

  RD.restoreTrash = async function (id) {
    try {
      const r = await RD.post(`/api/trash/${id}/restore`);
      RD.toast(`Wiederhergestellt: ${labelOf(r)}`, "ok");
      if (r.without_document) RD.toast(`${r.without_document === 1 ? "Ein Element steht" : r.without_document + " Elemente stehen"} jetzt ohne Dokument, weil das Dokument fehlt.`);
      if (r.skipped_links) RD.toast(`${r.skipped_links === 1 ? "Ein Link wurde" : r.skipped_links + " Links wurden"} nicht wiederhergestellt, weil das andere Element fehlt.`);
      if (RD.isEditing()) S.pendingRefresh = true; // laufende Eingabe nicht stören
      else if (S.project) await RD.refresh();
      return r;
    } catch (e) { RD.fail(e); return null; }
  };
  /** Hinweis nach dem Löschen; trashId fehlt bei leeren Elementen. */
  RD.deletedToast = (msg, trashId) => RD.toast(msg, "", trashId ? { label: "Rückgängig", run: () => RD.restoreTrash(trashId) } : null);

  RD.views.trash = {
    async render(el) {
      const pid = S.project.id, admin = S.user.is_admin;
      const list = await RD.get(`/api/projects/${pid}/trash`);
      if (!S.route || S.route.view !== "trash" || !S.project || S.project.id !== pid) return;
      el.innerHTML = `<div class="page">
        <div class="page-head"><h1>Papierkorb</h1><span class="muted">${esc(S.project.name)}</span>
          ${admin && list.length ? '<button class="btn right" id="trEmpty">Papierkorb leeren</button>' : ""}</div>
        ${list.length ? `<div class="table-wrap"><table class="grid-t"><thead><tr><th>Gelöscht</th><th>Art</th><th>Bezeichnung</th><th>Elemente</th><th></th></tr></thead><tbody>
          ${list.map((t) => `<tr data-id="${t.id}"><td class="small muted nowrap">${RD.fmtDate(t.ts)}<br>${esc(t.user)}</td><td>${esc(KIND[t.kind] || t.kind)}</td>
            <td><b>${esc(labelOf(t))}</b></td><td>${t.count}</td>
            <td class="nowrap"><button class="btn sm" data-a="restore">Wiederherstellen</button>
              ${admin ? '<button class="icon-btn" data-a="purge" title="Endgültig löschen" aria-label="Endgültig löschen">✕</button>' : ""}</td></tr>`).join("")}
          </tbody></table></div>`
        : '<div class="card empty">Der Papierkorb ist leer.</div>'}
        <div class="muted small" style="margin-top:14px">Gelöschte Elemente und Dokumente bleiben hier samt Links, Kommentaren und Baselines, bis ein Administrator sie endgültig löscht. Ganze Projekte landen nicht im Papierkorb.</div>
      </div>`;
      const empty = RD.$("#trEmpty");
      if (empty) empty.onclick = async () => {
        if (!(await RD.confirm(`Alle ${list.length} Einträge endgültig löschen? Das lässt sich nicht rückgängig machen.`, "Endgültig löschen", true))) return;
        try { await RD.del(`/api/projects/${pid}/trash`); this.render(el); } catch (e) { RD.fail(e); }
      };
      el.querySelectorAll("[data-a]").forEach((b) => {
        b.onclick = async () => {
          const t = list.find((x) => x.id === +b.closest("tr").dataset.id);
          if (b.dataset.a === "restore") {
            b.disabled = true;
            if (!(await RD.restoreTrash(t.id))) this.render(el);
          } else if (await RD.confirm(`„${labelOf(t)}“ endgültig löschen? Das lässt sich nicht rückgängig machen.`, "Endgültig löschen", true)) {
            try { await RD.del("/api/trash/" + t.id); this.render(el); } catch (e) { RD.fail(e); }
          }
        };
      });
    },
  };
})(window.RD);
