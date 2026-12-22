/* ReqDesk – Hilfsfunktionen */
"use strict";
window.RD = window.RD || {};

(function (RD) {
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  RD.esc = esc;

  RD.$ = (sel, root) => (root || document).querySelector(sel);
  RD.$$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  RD.debounce = (fn, ms) => {
    let t;
    return function (...a) { clearTimeout(t); t = setTimeout(() => fn.apply(this, a), ms); };
  };

  // ---------------------------------------------------------------- API
  class ApiError extends Error {
    constructor(status, data) { super((data && data.error) || ("HTTP " + status)); this.status = status; this.data = data || {}; }
  }
  RD.ApiError = ApiError;

  RD.api = async function (method, path, body, opts) {
    opts = opts || {};
    const headers = { "X-ReqDesk": "1" };
    let payload;
    if (opts.raw !== undefined) { payload = opts.raw; headers["Content-Type"] = "application/octet-stream"; }
    else if (body !== undefined) { payload = JSON.stringify(body); headers["Content-Type"] = "application/json"; }
    const res = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
    let data = null;
    const ct = res.headers.get("Content-Type") || "";
    if (ct.includes("json")) data = await res.json(); else data = await res.text();
    if (!res.ok) {
      if (res.status === 401 && !opts.noAuthRedirect && RD.onUnauthorized) RD.onUnauthorized();
      throw new ApiError(res.status, typeof data === "object" ? data : { error: data });
    }
    return data;
  };
  RD.get = (p) => RD.api("GET", p);
  RD.post = (p, b) => RD.api("POST", p, b === undefined ? {} : b);
  RD.put = (p, b) => RD.api("PUT", p, b);
  RD.del = (p) => RD.api("DELETE", p);

  RD.download = function (url) {
    const a = document.createElement("a");
    a.href = url; a.download = ""; document.body.appendChild(a); a.click(); a.remove();
  };

  // ---------------------------------------------------------------- Markdown
  function inline(s) {
    s = esc(s);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/(^|[^*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])/g, "$1<em>$2</em>");
    s = s.replace(/~~(.+?)~~/g, "<del>$1</del>");
    // Bilder des Projekts; nicht (mehr) vorhandene als Platzhalter, auch wenn der Browser sie noch zwischengespeichert hat
    s = s.replace(/!\[([^\]]*)\]\(anhang:(\d+)\)/g, (m, alt, id) => (RD.S.attachments && !RD.S.attachments.some((a) => a.id === +id))
      ? `<span class="att-missing" title="Bild nicht mehr vorhanden">🖼 Bild fehlt${alt ? ": " + alt : ""}</span>`
      : `<img class="att-img" alt="${alt}" title="${alt}" src="/api/attachments/${id}" data-att="${id}" loading="lazy">`);
    s = s.replace(/!\[([^\]]*)\]\((https?:\/\/[^)\s]+|data:image\/[a-z+]+;base64,[A-Za-z0-9+/=]+)\)/g, '<img alt="$1" src="$2">');
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/\[\[([A-Za-z][A-Za-z0-9_]*-\d+)\]\]/g, '<a href="#/item/$1" class="key">$1</a>');
    return s;
  }
  function cells(line) {
    line = line.trim();
    if (line.startsWith("|")) line = line.slice(1);
    if (line.endsWith("|")) line = line.slice(0, -1);
    return line.split("|").map((c) => c.trim());
  }
  // Flowcharts: der Server zeichnet das SVG, der Browser merkt es sich je Quelltext
  const diagrams = new Map();
  const diagramBody = (src, r) => (r && r.svg) || `<pre><code>${esc(src)}</code></pre>` + (r ? `<div class="small muted">⚠ ${esc(r.error)}</div>` : "");
  RD.diagram = function (src) {
    if (!diagrams.has(src)) {
      diagrams.set(src, null);
      RD.post("/api/diagram", { source: src }).then((r) => {
        diagrams.set(src, r);
        document.querySelectorAll(".diagram").forEach((el) => { if (el.dataset.src === src) el.innerHTML = diagramBody(src, r); });
      }).catch(() => diagrams.delete(src));
    }
    return `<div class="diagram" data-src="${esc(src)}">${diagramBody(src, diagrams.get(src))}</div>`;
  };
  RD.DIAGRAM_TEMPLATE = "```mermaid\nflowchart LR\n    A([Start]) -->|Text| B[Schritt]\n    B --> C{Entscheidung}\n    C -->|ja| D[(Datenbank)]\n    C -->|nein| E([Ende])\n```\n";
  // ---------------------------------------------------------------- Bilder
  RD.IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
  const MAX_SIDE = 2400;
  /** Sehr große Fotos vor dem Hochladen verkleinern (GIF bleibt unverändert, Bildschirmfotos bleiben PNG). */
  async function shrink(file) {
    if (file.type === "image/gif" || !window.createImageBitmap) return file;
    let bmp;
    try { bmp = await createImageBitmap(file); } catch (e) { return file; }
    const f = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
    if (f >= 1 && file.size < 3 * 1024 * 1024) { bmp.close(); return file; }
    const cv = document.createElement("canvas");
    cv.width = Math.round(bmp.width * f); cv.height = Math.round(bmp.height * f);
    cv.getContext("2d").drawImage(bmp, 0, 0, cv.width, cv.height); bmp.close();
    const type = file.type === "image/png" ? "image/png" : "image/jpeg";
    const blob = await new Promise((r) => cv.toBlob(r, type, 0.9));
    return blob && blob.size < file.size ? blob : file;
  }
  const stamp = () => { const d = new Date(), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`; };
  /** Lädt Bilder an ein Element hoch und gibt die gespeicherten Bilder zurück. */
  RD.uploadImages = async function (itemId, files) {
    const out = [];
    for (const file of files) {
      if (!RD.IMAGE_TYPES.includes(file.type)) { RD.toast(`${file.name || "Datei"}: nur PNG, JPEG, GIF und WebP`, "err"); continue; }
      const name = file.name && !/^image\.\w+$/i.test(file.name) ? file.name : `Bild-${stamp()}.${file.type.split("/")[1].replace("jpeg", "jpg")}`;
      try {
        const body = await shrink(file);
        const a = await RD.api("POST", `/api/items/${itemId}/attachments?name=${encodeURIComponent(name)}`, undefined, { raw: body });
        out.push(a);
        if (RD.S.attachments && RD.S.byId && RD.S.byId.has(itemId)) RD.S.attachments.push(a);
      } catch (e) { RD.fail(e); }
    }
    return out;
  };
  RD.imageMd = (a) => `![${String(a.name).replace(/\.\w+$/, "").replace(/[\[\]]/g, "")}](anhang:${a.id})`;
  const imageFiles = (dt) => (dt ? Array.from(dt.files || []).filter((f) => RD.IMAGE_TYPES.includes(f.type)) : []);
  /** Einfügen (Strg+V) und Hineinziehen von Bildern in ein Textfeld: hochladen und als Verweis an der Cursorstelle einsetzen. */
  RD.bindImageInput = function (ta, itemId, after) {
    const take = async (files) => {
      if (ta.readOnly) { RD.toast("Der Text ist gesperrt", "err"); return; }
      const keep = ta.selectionStart;
      const atts = await RD.uploadImages(itemId, files);
      if (!atts.length) return;
      ta.setSelectionRange(keep, keep);
      RD.insertText(ta, atts.map(RD.imageMd).join("\n") + "\n");
      if (after) after(atts);
    };
    ta.addEventListener("paste", (e) => { const f = imageFiles(e.clipboardData); if (f.length) { e.preventDefault(); take(f); } });
    ta.addEventListener("dragover", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { e.preventDefault(); e.stopPropagation(); } });
    ta.addEventListener("drop", (e) => { const f = imageFiles(e.dataTransfer); if (f.length) { e.preventDefault(); e.stopPropagation(); take(f); } });
  };
  RD.imageFiles = imageFiles;
  /** Großansicht eines Bildes; mit Liste blättern ←/→. */
  RD.lightbox = function (id, list) {
    list = list && list.length ? list : [{ id, name: "" }];
    let i = Math.max(0, list.findIndex((a) => +a.id === +id));
    const box = document.createElement("div");
    box.className = "lightbox";
    const show = () => {
      const a = list[i];
      box.innerHTML = `<img src="/api/attachments/${a.id}" alt="${esc(a.name)}">
        <div class="lb-bar"><span>${esc(a.name)}${list.length > 1 ? ` · ${i + 1}/${list.length}` : ""}</span>
          <a class="btn sm" href="/api/attachments/${a.id}?download=1">⭳ Herunterladen</a>
          <button class="btn sm" data-lb="close">Schließen</button></div>`;
    };
    const close = () => { box.remove(); document.removeEventListener("keydown", key, true); };
    const key = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === "ArrowRight" && list.length > 1) { i = (i + 1) % list.length; show(); }
      else if (e.key === "ArrowLeft" && list.length > 1) { i = (i + list.length - 1) % list.length; show(); }
    };
    box.onclick = (e) => { if (e.target === box || e.target.closest("[data-lb=close]")) close(); };
    show(); document.body.appendChild(box); document.addEventListener("keydown", key, true);
  };
  // Bilder im Text: Klick öffnet die Großansicht, fehlende Bilder werden als Platzhalter gezeigt
  document.addEventListener("click", (e) => {
    const img = e.target.closest && e.target.closest("img.att-img");
    if (!img || img.closest(".inline-edit") || e.defaultPrevented) return;
    e.preventDefault(); e.stopPropagation();
    const scope = img.closest(".wi, .panel, .modal, .md") || document;
    RD.lightbox(img.dataset.att, RD.$$("img.att-img:not(.broken)", scope).map((x) => ({ id: x.dataset.att, name: x.alt })));
  }, true);
  document.addEventListener("error", (e) => {
    const t = e.target;
    if (t && t.tagName === "IMG" && t.classList.contains("att-img")) { t.classList.add("broken"); t.title = "Bild nicht mehr vorhanden" + (t.alt ? ": " + t.alt : ""); }
  }, true);

  RD.insertText = function (ta, text) {
    const p = ta.selectionStart; const pre = p && ta.value[p - 1] !== "\n" ? "\n\n" : "";
    ta.setRangeText(pre + text, p, ta.selectionEnd, "end"); ta.dispatchEvent(new Event("input", { bubbles: true })); ta.focus();
  };

  RD.md = function (text) {
    const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
    const out = []; let para = []; let i = 0;
    const flush = () => { if (para.length) { out.push("<p>" + para.map(inline).join("<br>") + "</p>"); para = []; } };
    while (i < lines.length) {
      const ln = lines[i]; const st = ln.trim();
      if (st.startsWith("```")) {
        flush(); const code = []; i++;
        while (i < lines.length && !lines[i].trim().startsWith("```")) { code.push(lines[i]); i++; }
        out.push(/^```\s*mermaid$/i.test(st) ? RD.diagram(code.join("\n")) : "<pre><code>" + esc(code.join("\n")) + "</code></pre>"); i++; continue;
      }
      let m = st.match(/^(#{1,6})\s+(.*)$/);
      if (m) { flush(); const lv = Math.min(6, m[1].length + 2); out.push(`<h${lv}>${inline(m[2])}</h${lv}>`); i++; continue; }
      if (st.startsWith("|") && i + 1 < lines.length && /^\|?\s*:?-{2,}/.test(lines[i + 1].trim())) {
        flush(); const head = cells(st); i += 2; const rows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) { rows.push(cells(lines[i])); i++; }
        out.push("<table><thead><tr>" + head.map((c) => "<th>" + inline(c) + "</th>").join("") + "</tr></thead><tbody>" +
          rows.map((r) => "<tr>" + r.map((c) => "<td>" + inline(c) + "</td>").join("") + "</tr>").join("") + "</tbody></table>");
        continue;
      }
      if (/^([-*+]|\d+[.)])\s+/.test(st)) {
        flush(); const ordered = /^\d/.test(st); const items = [];
        while (i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*([-*+]|\d+[.)])\s+/, "")); i++; }
        const tag = ordered ? "ol" : "ul";
        out.push(`<${tag}>` + items.map((x) => "<li>" + inline(x) + "</li>").join("") + `</${tag}>`); continue;
      }
      if (st.startsWith(">")) {
        flush(); const q = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) { q.push(lines[i].trim().slice(1).trim()); i++; }
        out.push("<blockquote>" + q.map(inline).join("<br>") + "</blockquote>"); continue;
      }
      if (!st) flush(); else para.push(st);
      i++;
    }
    flush();
    return out.join("");
  };
  RD.plain = (text, n) => {
    const t = String(text || "").replace(/```\s*mermaid[\s\S]*?```/gi, " [Diagramm] ").replace(/!\[[^\]]*\]\([^)\s]*\)/g, " [Bild] ").replace(/:?-{3,}:?/g, " ").replace(/[#*`>|_~\[\]]/g, "").replace(/\s+/g, " ").trim();
    return n && t.length > n ? t.slice(0, n) + "…" : t;
  };

  // ---------------------------------------------------------------- Formatierung
  RD.fmtDate = (iso, withTime = true) => {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleDateString("de-DE") + (withTime ? " " + d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : "");
  };
  RD.relTime = (iso) => {
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return "gerade eben";
    if (s < 3600) return "vor " + Math.floor(s / 60) + " Min.";
    if (s < 86400) return "vor " + Math.floor(s / 3600) + " Std.";
    if (s < 86400 * 7) return "vor " + Math.floor(s / 86400) + " Tagen";
    return RD.fmtDate(iso, false);
  };

  // ---------------------------------------------------------------- Toasts
  /** action = { label, run }: Knopf im Hinweis, der dann länger stehen bleibt */
  RD.toast = function (msg, kind, action) {
    const el = document.createElement("div");
    el.className = "toast " + (kind || "");
    el.textContent = msg;
    RD.$("#toasts").appendChild(el);
    if (action) {
      const b = document.createElement("button");
      b.textContent = action.label;
      b.onclick = () => { el.remove(); action.run(); };
      el.appendChild(b);
    }
    setTimeout(() => el.remove(), action ? 12000 : kind === "err" ? 6000 : 3000);
  };
  /** In die Zwischenablage; ohne HTTPS gibt es navigator.clipboard nicht. */
  RD.copy = async function (text, msg) {
    try {
      if (navigator.clipboard) await navigator.clipboard.writeText(text);
      else {
        const t = document.createElement("textarea");
        t.value = text; t.style.cssText = "position:fixed;opacity:0";
        document.body.appendChild(t); t.select();
        const ok = document.execCommand("copy"); t.remove();
        if (!ok) throw new Error();
      }
      RD.toast(msg || "Kopiert");
    } catch (e) { RD.modal({ title: "Bitte von Hand kopieren", body: `<input type="text" readonly value="${esc(text)}">`, buttons: [{ label: "Schließen", value: null }] }); }
  };
  RD.fail = (e) => { console.error(e); RD.toast(e && e.message ? e.message : String(e), "err"); };

  // ---------------------------------------------------------------- Modal
  RD.modal = function (o) {
    return new Promise((resolve) => {
      const bg = document.createElement("div");
      bg.className = "modal-bg";
      const btns = o.buttons || [{ label: "Abbrechen", value: null }, { label: o.okLabel || "OK", value: "ok", primary: true }];
      bg.innerHTML = `<div class="modal ${o.wide ? "wide" : ""}" role="dialog" aria-modal="true">
        <div class="modal-h"><h2>${esc(o.title || "")}</h2><button class="icon-btn right" data-x aria-label="Schließen">✕</button></div>
        <div class="modal-b">${o.body || ""}</div>
        <div class="modal-f">${btns.map((b, i) => `<button class="btn ${b.primary ? "primary" : ""} ${b.danger ? "danger solid" : ""}" data-i="${i}">${esc(b.label)}</button>`).join("")}</div></div>`;
      document.body.appendChild(bg);
      const modal = bg.querySelector(".modal");
      let done = false;
      const close = async (val) => {
        if (done) return;
        if (val !== null && o.validate) {
          try { const ok = await o.validate(modal, val); if (ok === false) return; } catch (e) { RD.fail(e); return; }
        }
        done = true; bg.remove(); document.removeEventListener("keydown", onKey, true);
        resolve(val === null ? null : (o.collect ? o.collect(modal, val) : val));
      };
      const onKey = (e) => {
        if (e.key === "Escape") { e.stopPropagation(); close(null); }
        if (e.key === "Enter" && !e.shiftKey && e.target.tagName !== "TEXTAREA" && e.target.tagName !== "BUTTON") {
          const p = btns.find((b) => b.primary); if (p) { e.preventDefault(); close(p.value); }
        }
      };
      document.addEventListener("keydown", onKey, true);
      bg.addEventListener("mousedown", (e) => { if (e.target === bg) bg.dataset.down = "1"; });
      bg.addEventListener("mouseup", (e) => { if (e.target === bg && bg.dataset.down) close(null); bg.dataset.down = ""; });
      modal.querySelector("[data-x]").onclick = () => close(null);
      modal.querySelectorAll(".modal-f button").forEach((b) => { b.onclick = () => close(btns[+b.dataset.i].value); });
      if (o.onOpen) o.onOpen(modal, close);
      const f = modal.querySelector("input:not([type=checkbox]):not([type=file]), textarea, select");
      if (f) setTimeout(() => f.focus(), 30);
    });
  };

  RD.confirm = (msg, okLabel, danger) => RD.modal({
    title: "Bestätigen", body: `<div>${esc(msg)}</div>`,
    buttons: [{ label: "Abbrechen", value: null }, { label: okLabel || "OK", value: true, primary: !danger, danger: !!danger }],
  }).then((v) => !!v);

  /** Formular-Modal: fields = [{name,label,type,value,options,required,placeholder}] */
  RD.form = (title, fields, okLabel) => RD.modal({
    title, okLabel: okLabel || "Speichern",
    body: fields.map((f) => RD.fieldHtml(f)).join(""),
    validate: (m) => {
      for (const f of fields) {
        const el = m.querySelector(`[name="${f.name}"]`);
        if (f.required && !String(el.value).trim()) { el.focus(); RD.toast(`„${f.label}“ ist erforderlich`, "err"); return false; }
      }
    },
    collect: (m) => {
      const o = {};
      fields.forEach((f) => {
        const el = m.querySelector(`[name="${f.name}"]`);
        o[f.name] = f.type === "checkbox" ? el.checked : el.value;
      });
      return o;
    },
  });

  RD.fieldHtml = function (f) {
    const v = f.value == null ? "" : f.value;
    if (f.type === "checkbox") return `<label class="chk"><input type="checkbox" name="${f.name}" ${v ? "checked" : ""}> ${esc(f.label)}</label>`;
    let input;
    if (f.type === "select") {
      input = `<select name="${f.name}">${(f.options || []).map((o) => {
        const ov = typeof o === "object" ? o.value : o; const ol = typeof o === "object" ? o.label : o;
        return `<option value="${esc(ov)}" ${String(ov) === String(v) ? "selected" : ""}>${esc(ol)}</option>`;
      }).join("")}</select>`;
    } else if (f.type === "textarea") {
      input = `<textarea name="${f.name}" rows="${f.rows || 5}" placeholder="${esc(f.placeholder || "")}">${esc(v)}</textarea>`;
    } else {
      input = `<input type="${f.type || "text"}" name="${f.name}" value="${esc(v)}" placeholder="${esc(f.placeholder || "")}" ${f.maxlength ? `maxlength="${f.maxlength}"` : ""}>`;
    }
    return `<label class="f">${esc(f.label)}${input}${f.hint ? `<span class="muted small">${esc(f.hint)}</span>` : ""}</label>`;
  };

  // ---------------------------------------------------------------- Kontextmenü
  RD.menu = function (anchor, items) {
    RD.closeMenu();
    const m = document.createElement("div");
    m.className = "menu";
    m.innerHTML = items.map((it, i) => it === "-" ? '<div class="sep"></div>' :
      `<div class="mi" data-i="${i}">${it.icon ? `<span>${it.icon}</span>` : ""}${esc(it.label)}</div>`).join("");
    document.body.appendChild(m);
    const r = anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : { left: anchor.x, bottom: anchor.y, top: anchor.y };
    let x = r.left, y = r.bottom + 2;
    const mw = m.offsetWidth, mh = m.offsetHeight;
    if (x + mw > innerWidth - 8) x = innerWidth - mw - 8;
    if (y + mh > innerHeight - 8) y = Math.max(8, r.top - mh - 2);
    m.style.left = x + "px"; m.style.top = y + "px";
    m.addEventListener("click", (e) => {
      const el = e.target.closest(".mi"); if (!el) return;
      RD.closeMenu(); items[+el.dataset.i].action();
    });
    setTimeout(() => document.addEventListener("mousedown", RD._menuOutside, true), 0);
    RD._menu = m;
  };
  RD._menuOutside = (e) => { if (RD._menu && !RD._menu.contains(e.target)) RD.closeMenu(); };
  RD.closeMenu = () => { if (RD._menu) { RD._menu.remove(); RD._menu = null; } document.removeEventListener("mousedown", RD._menuOutside, true); };

  // ---------------------------------------------------------------- Autocomplete für Work Items
  RD.itemPicker = function (input, onPick, opts) {
    opts = opts || {};
    const wrap = input.parentElement;
    let dd = null, results = [], active = -1;
    const close = () => { if (dd) { dd.remove(); dd = null; } active = -1; };
    const render = () => {
      if (!dd) { dd = document.createElement("div"); dd.className = "dropdown"; wrap.appendChild(dd); }
      dd.innerHTML = results.length ? results.map((it, i) =>
        `<div class="opt ${i === active ? "active" : ""}" data-i="${i}"><span class="type-ic" style="background:${RD.typeColor(it.type)}"></span><span class="key">${esc(it.key)}</span><span>${esc(it.title || RD.plain(it.description, 60))}</span></div>`).join("")
        : '<div class="opt muted">Keine Treffer</div>';
    };
    const search = RD.debounce(async () => {
      const q = input.value.trim();
      if (!q) { close(); return; }
      try {
        results = await RD.get(`/api/items/search?q=${encodeURIComponent(q)}&limit=15${opts.projectId ? "&project_id=" + opts.projectId : ""}`);
        if (opts.exclude) results = results.filter((r) => !opts.exclude.includes(r.id));
        active = results.length ? 0 : -1; render();
      } catch (e) { /* ignorieren */ }
    }, 150);
    input.addEventListener("input", search);
    input.addEventListener("keydown", (e) => {
      if (!dd) return;
      if (e.key === "ArrowDown") { active = Math.min(results.length - 1, active + 1); render(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { active = Math.max(0, active - 1); render(); e.preventDefault(); }
      else if (e.key === "Enter" && active >= 0) { e.preventDefault(); e.stopPropagation(); const it = results[active]; close(); onPick(it); }
      else if (e.key === "Escape") { e.stopPropagation(); close(); }
    });
    input.addEventListener("blur", () => setTimeout(close, 180));
    wrap.addEventListener("mousedown", (e) => {
      const o = e.target.closest(".opt[data-i]"); if (!o) return;
      e.preventDefault(); const it = results[+o.dataset.i]; close(); onPick(it);
    });
  };

  // ---------------------------------------------------------------- Datei lesen
  /** Dateiauswahl; mit multiple eine Liste. */
  RD.pickFile = (accept, multiple) => new Promise((resolve) => {
    const inp = document.createElement("input");
    inp.type = "file"; inp.accept = accept || ""; inp.multiple = !!multiple;
    inp.onchange = () => resolve(multiple ? Array.from(inp.files) : inp.files[0] || null);
    inp.click();
  });
  RD.fmtSize = (n) => (n < 1024 ? n + " B" : n < 1048576 ? Math.round(n / 1024) + " KB" : (n / 1048576).toFixed(1).replace(".", ",") + " MB");

  RD.downloadText = (name, text, type) => {
    const blob = new Blob([text], { type: type || "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
})(window.RD);
