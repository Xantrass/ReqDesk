/* ReqDesk – Projekte, Login, Konto, Administration */
"use strict";
(function (RD) {
  const esc = RD.esc, S = RD.S;

  // ---------------------------------------------------------------- Login / Einrichtung
  RD.showLogin = function (setup) {
    RD.$("#app").innerHTML = `
      <div class="login-wrap"><form class="login" id="loginForm" autocomplete="on">
        <h1><img src="favicon.svg" width="28" alt="">ReqDesk</h1>
        <div class="muted">${setup ? "Willkommen! Lege das erste Administratorkonto an." : "Bitte anmelden."}</div>
        ${setup ? RD.fieldHtml({ name: "display_name", label: "Anzeigename", placeholder: "z. B. Alex" }) : ""}
        ${RD.fieldHtml({ name: "username", label: "Benutzername" })}
        ${RD.fieldHtml({ name: "password", label: "Passwort", type: "password", hint: setup ? "Mindestens 6 Zeichen" : "" })}
        ${setup ? RD.fieldHtml({ name: "demo", label: "Demo-Projekt mit Beispieldaten anlegen", type: "checkbox", value: true }) : ""}
        <button class="btn primary" type="submit" style="justify-content:center">${setup ? "Konto anlegen" : "Anmelden"}</button>
        <div id="loginErr" class="small" style="color:var(--danger)"></div>
      </form></div>`;
    const f = RD.$("#loginForm");
    f.querySelector("[name=username]").focus();
    f.onsubmit = async (e) => {
      e.preventDefault();
      const d = { username: f.username.value, password: f.password.value };
      if (setup) { d.display_name = f.display_name.value; d.demo = f.demo.checked; }
      try {
        const r = await RD.api("POST", setup ? "/api/setup" : "/api/login", d, { noAuthRedirect: true });
        S.user = r.user;
        RD.start();
      } catch (err) { RD.$("#loginErr").textContent = err.message; }
    };
  };

  // ---------------------------------------------------------------- Projektliste
  RD.views.projects = {
    async render(el) {
      await RD.refreshProjects();
      el.innerHTML = `<div class="page">
        <div class="page-head"><h1>Projekte</h1>
          <button class="btn primary right" id="newProj">＋ Neues Projekt</button>
          <button class="btn" id="impProj">JSON-Projekt importieren</button></div>
        ${S.projects.length ? `<div class="grid c3">${S.projects.map((p) => `
          <div class="card proj-card" data-id="${p.id}">
            <div class="row"><span class="k">${esc(p.key)}</span><h3 style="margin:0">${esc(p.name)}</h3></div>
            <div class="muted small" style="margin:6px 0 10px;min-height:20px">${esc(RD.plain(p.description, 140))}</div>
            <div class="row small muted"><span>▤ ${p.document_count} Dokumente</span><span>• ${p.item_count} Elemente</span><span class="right">${RD.relTime(p.updated_at)}</span></div>
          </div>`).join("")}</div>`
        : `<div class="card empty">Noch keine Projekte. Lege ein neues Projekt an oder importiere einen JSON-Export.</div>`}
      </div>`;
      el.querySelectorAll(".proj-card").forEach((c) => { c.onclick = () => RD.go("#/p/" + c.dataset.id + "/docs"); });
      RD.$("#newProj").onclick = async () => {
        const d = await RD.form("Neues Projekt", [
          { name: "name", label: "Name", required: true },
          { name: "key", label: "Schlüssel (Präfix der IDs)", required: true, placeholder: "z. B. SYS", maxlength: 12, hint: "Elemente erhalten IDs wie SYS-1, SYS-2 …" },
          { name: "description", label: "Beschreibung", type: "textarea", rows: 3 },
        ], "Anlegen");
        if (!d) return;
        try { const p = await RD.post("/api/projects", d); RD.go("#/p/" + p.id + "/docs"); } catch (e) { RD.fail(e); }
      };
      RD.$("#impProj").onclick = async () => {
        const file = await RD.pickFile(".json"); if (!file) return;
        const d = await RD.form("Projekt importieren", [
          { name: "key", label: "Projektschlüssel (leer = aus Datei)", maxlength: 12 },
          { name: "name", label: "Name (leer = aus Datei)" },
        ], "Importieren");
        if (!d) return;
        try {
          const buf = await file.arrayBuffer();
          const q = new URLSearchParams(); if (d.key) q.set("key", d.key); if (d.name) q.set("name", d.name);
          const r = await RD.api("POST", "/api/projects/import?" + q, undefined, { raw: buf });
          RD.toast(`Importiert: ${r.created} Elemente, ${r.links} Links`, "ok");
          RD.go("#/p/" + r.project.id + "/docs");
        } catch (e) { RD.fail(e); }
      };
    },
  };

  // ---------------------------------------------------------------- Mein Konto
  RD.views.me = {
    render(el) {
      el.innerHTML = `<div class="page" style="max-width:560px">
        <div class="page-head"><h1>Mein Konto</h1></div>
        <div class="card col">
          <div class="muted small">Benutzername: <b>${esc(S.user.username)}</b> ${S.user.is_admin ? '<span class="badge">Administrator</span>' : ""}</div>
          ${RD.fieldHtml({ name: "display_name", label: "Anzeigename", value: S.user.display_name })}
          <div class="row"><button class="btn primary" id="saveName">Speichern</button></div>
        </div>
        <div class="card col">
          <h3>Passwort ändern</h3>
          ${RD.fieldHtml({ name: "old_password", label: "Aktuelles Passwort", type: "password" })}
          ${RD.fieldHtml({ name: "password", label: "Neues Passwort", type: "password" })}
          ${RD.fieldHtml({ name: "password2", label: "Neues Passwort wiederholen", type: "password" })}
          <div class="row"><button class="btn primary" id="savePw">Passwort ändern</button></div>
        </div>
        <div class="card small muted">Tastenkürzel: <code>/</code> Suche · In der Dokumentansicht: <code>↑</code>/<code>↓</code> auswählen,
          <code>Enter</code> bearbeiten, <code>Strg+Enter</code> speichern, <code>Esc</code> abbrechen, <code>Alt+↑/↓</code> verschieben,
          <code>Tab</code>/<code>Umschalt+Tab</code> Ebene, <code>N</code> neue Anforderung, <code>H</code> neue Überschrift, <code>Entf</code> löschen.</div>
      </div>`;
      RD.$("#saveName").onclick = async () => {
        try { S.user = await RD.put("/api/me", { display_name: el.querySelector("[name=display_name]").value }); RD.$("#meBtn").textContent = S.user.display_name; RD.toast("Gespeichert", "ok"); } catch (e) { RD.fail(e); }
      };
      RD.$("#savePw").onclick = async () => {
        const v = (n) => el.querySelector(`[name=${n}]`).value;
        if (v("password") !== v("password2")) return RD.toast("Passwörter stimmen nicht überein", "err");
        try { await RD.put("/api/me", { old_password: v("old_password"), password: v("password") }); RD.toast("Passwort geändert", "ok"); el.querySelectorAll("input[type=password]").forEach((i) => (i.value = "")); } catch (e) { RD.fail(e); }
      };
    },
  };

  // ---------------------------------------------------------------- Administration
  RD.views.admin = {
    async render(el) {
      const users = await RD.get("/api/users");
      el.innerHTML = `<div class="page" style="max-width:900px">
        <div class="page-head"><h1>Benutzer & Sicherung</h1></div>
        <div class="card">
          <div class="row" style="margin-bottom:10px"><h3 style="margin:0">Benutzer</h3><button class="btn primary sm right" id="addUser">＋ Benutzer</button></div>
          <table class="grid-t"><thead><tr><th>Benutzername</th><th>Anzeigename</th><th>Rolle</th><th>Angelegt</th><th></th></tr></thead><tbody>
          ${users.map((u) => `<tr data-id="${u.id}"><td><b>${esc(u.username)}</b></td><td>${esc(u.display_name)}</td>
            <td>${u.is_admin ? "Administrator" : "Benutzer"}</td><td class="small muted">${RD.fmtDate(u.created_at, false)}</td>
            <td class="nowrap"><button class="btn sm" data-act="edit">Bearbeiten</button> ${u.id !== S.user.id ? '<button class="btn sm danger" data-act="del">Löschen</button>' : ""}</td></tr>`).join("")}
          </tbody></table>
        </div>
        <div class="card col">
          <h3>Datensicherung</h3>
          <div class="muted small">Lädt eine konsistente Kopie der kompletten SQLite-Datenbank herunter (alle Projekte, Benutzer, Historie).
          Zum Wiederherstellen den Dienst stoppen und die Datei als <code>data/reqdesk.db</code> einspielen.</div>
          <div class="row"><button class="btn" id="backup">⭳ Datenbank herunterladen</button></div>
        </div></div>`;
      RD.$("#backup").onclick = () => RD.download("/api/admin/backup");
      RD.$("#addUser").onclick = async () => {
        const d = await RD.form("Neuer Benutzer", [
          { name: "username", label: "Benutzername", required: true },
          { name: "display_name", label: "Anzeigename" },
          { name: "password", label: "Passwort", type: "password", required: true },
          { name: "is_admin", label: "Administrator", type: "checkbox" },
        ], "Anlegen");
        if (!d) return;
        try { await RD.post("/api/users", d); this.render(el); } catch (e) { RD.fail(e); }
      };
      el.querySelectorAll("button[data-act]").forEach((b) => {
        b.onclick = async () => {
          const id = +b.closest("tr").dataset.id; const u = users.find((x) => x.id === id);
          if (b.dataset.act === "del") {
            if (!(await RD.confirm(`Benutzer „${u.username}“ löschen?`, "Löschen", true))) return;
            try { await RD.del("/api/users/" + id); this.render(el); } catch (e) { RD.fail(e); }
          } else {
            const d = await RD.form("Benutzer bearbeiten: " + u.username, [
              { name: "display_name", label: "Anzeigename", value: u.display_name },
              { name: "password", label: "Neues Passwort (leer = unverändert)", type: "password" },
              { name: "is_admin", label: "Administrator", type: "checkbox", value: u.is_admin },
            ]);
            if (!d) return;
            if (!d.password) delete d.password;
            try { await RD.put("/api/users/" + id, d); this.render(el); } catch (e) { RD.fail(e); }
          }
        };
      });
    },
  };
})(window.RD);
