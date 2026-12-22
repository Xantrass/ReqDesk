"""ReqDesk - Import & Export (CSV, JSON, ReqIF, HTML, Markdown)."""
import base64
import csv
import hashlib
import html
import io
import json
import re
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xesc
from xml.sax.saxutils import quoteattr
from urllib.parse import unquote

import diagram
import store
from store import BadRequest, NotFound

# --------------------------------------------------------------------------
# Mini-Markdown (identisch zum Frontend-Renderer gehalten)
# --------------------------------------------------------------------------


def md_inline(s):
    s = html.escape(s, quote=True)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\*\w])\*(?!\s)(.+?)(?<!\s)\*(?![\*\w])", r"<em>\1</em>", s)
    s = re.sub(r"~~(.+?)~~", r"<del>\1</del>", s)
    s = IMG_MD.sub(r'<img alt="\1" src="\2"/>', s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


IMG_MD = re.compile(r"!\[([^\]]*)\]\((anhang:\d+|bild:[0-9a-f]{40}|https?://[^)\s]+|data:image/[a-z+]+;base64,[A-Za-z0-9+/=]+)\)")
IMG_SRC = re.compile(r'src="anhang:(\d+)"')
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}


def _data_uri(aid, cache):
    if aid not in cache:
        try:
            a = store.get_attachment(aid)
            cache[aid] = "data:%s;base64,%s" % (a["mime"], base64.b64encode(bytes(a["data"])).decode("ascii"))
        except store.NotFound:
            cache[aid] = None
    return cache[aid]


def _embed_images(h, cache):
    """Eigene Bilder für eigenständige Exporte (HTML, Druck) als data-URL einbetten."""
    return IMG_SRC.sub(lambda m: 'src="%s"' % (_data_uri(int(m.group(1)), cache) or "anhang:" + m.group(1)), h)


def _unreferenced(item, atts):
    """Bilder eines Elements, die nicht im Text stehen (werden als Anhang-Liste ausgegeben)."""
    used = {int(x) for x in store.ATT_REF.findall(item.get("description") or "")}
    return [a for a in atts.get(item["id"], []) if a["id"] not in used]


def _atts_by_item(pid):
    out = {}
    for a in store.list_attachments(pid):
        out.setdefault(a["item_id"], []).append(a)
    return out


def _table_cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def md_to_html(text, diagrams=False):
    """diagrams=True: ```mermaid-Blöcke als SVG zeichnen (nicht für ReqIF, dort bleibt der Quelltext erhalten)."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append("<p>" + "<br/>".join(md_inline(x) for x in para) + "</p>")
            para.clear()

    while i < len(lines):
        ln = lines[i]
        st = ln.strip()
        if st.startswith("```"):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            if diagrams and st[3:].strip().lower() == "mermaid":
                try:
                    out.append('<div class="diagram">%s</div>' % diagram.render("\n".join(code)))
                    i += 1
                    continue
                except diagram.DiagramError:
                    pass  # als Quelltext ausgeben
            lang = re.sub(r"[^\w+-]", "", st[3:].strip())
            cls = ' class="language-%s"' % lang if lang else ""
            out.append("<pre><code%s>" % cls + html.escape("\n".join(code)) + "</code></pre>")
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", st)
        if m:
            flush()
            lv = min(6, len(m.group(1)) + 2)
            out.append("<h%d>%s</h%d>" % (lv, md_inline(m.group(2)), lv))
            i += 1
            continue
        if st.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip()):
            flush()
            head = _table_cells(st)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_table_cells(lines[i]))
                i += 1
            t = "<table><thead><tr>" + "".join("<th>%s</th>" % md_inline(c) for c in head) + "</tr></thead><tbody>"
            for r in rows:
                t += "<tr>" + "".join("<td>%s</td>" % md_inline(c) for c in r) + "</tr>"
            out.append(t + "</tbody></table>")
            continue
        if re.match(r"^([-*+]|\d+[.)])\s+", st):
            flush()
            ordered = bool(re.match(r"^\d", st))
            tag = "ol" if ordered else "ul"
            items = []
            while i < len(lines) and re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[i]):
                items.append(re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", lines[i]))
                i += 1
            out.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % md_inline(x) for x in items), tag))
            continue
        if st.startswith(">"):
            flush()
            q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>%s</blockquote>" % "<br/>".join(md_inline(x) for x in q))
            continue
        if not st:
            flush()
        else:
            para.append(st)
        i += 1
    flush()
    return "".join(out)


# --------------------------------------------------------------------------
# Hilfen
# --------------------------------------------------------------------------


def outline_numbers(items):
    """Gibt {item_id: '1.2'} für Überschriften zurück."""
    counters = [0] * 6
    res = {}
    for it in items:
        if it["type"] == "heading":
            lv = max(1, min(6, it["level"]))
            counters[lv - 1] += 1
            for j in range(lv, 6):
                counters[j] = 0
            res[it["id"]] = ".".join(str(c) for c in counters[:lv])
    return res


def name_of(lst, ident):
    for e in lst:
        if e["id"] == ident:
            return e.get("name") or ident
    return ident or ""


def resolve(lst, value):
    """Findet eine Konfigurations-ID über ID oder Anzeigenamen (unabhängig von Groß-/Kleinschreibung)."""
    v = (value or "").strip().lower()
    if not v:
        return None
    for e in lst:
        if e["id"].lower() == v or (e.get("name") or "").lower() == v:
            return e["id"]
    return None


def decode_text(data):
    if isinstance(data, str):
        return data
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise BadRequest("Datei konnte nicht dekodiert werden")


def _unique_doc_name(c, pid, name):
    base, n = name, 2
    while c.execute("SELECT 1 FROM documents WHERE project_id=? AND name=?", (pid, name)).fetchone():
        name = "%s (%d)" % (base, n)
        n += 1
    return name


def _new_document(c, pid, name, user, description=""):
    ts = store.now_iso()
    name = _unique_doc_name(c, pid, name.strip() or "Import")
    cur = c.execute(
        "INSERT INTO documents(id, project_id, name, description, status, created_at, updated_at, updated_by) VALUES(?,?,?,?,?,?,?,?)",
        (store.new_document_id(c), pid, name, description, "draft", ts, ts, store.uname(user)))
    return cur.lastrowid


# --------------------------------------------------------------------------
# CSV
# --------------------------------------------------------------------------

CSV_ALIASES = {
    "key": ["id", "key", "schlüssel", "schluessel", "kennung", "nr", "nummer"],
    "type": ["typ", "type", "art"],
    "title": ["titel", "title", "name", "überschrift", "kurztext", "summary"],
    "description": ["beschreibung", "description", "text", "inhalt", "anforderungstext"],
    "status": ["status", "zustand"],
    "priority": ["priorität", "prioritaet", "priority", "prio"],
    "assignee": ["zuständig", "zustaendig", "verantwortlich", "assignee", "bearbeiter", "owner"],
    "tags": ["tags", "schlagworte", "labels"],
    "level": ["ebene", "level", "gliederungsebene"],
    "document": ["dokument", "document"],
    "links": ["links", "verknüpfungen", "verknuepfungen", "traces"],
}


def export_csv(pid, doc_id=None, sep=";"):
    p = store.get_project(pid)
    cfg = p["config"]
    items = store.list_items(pid, doc_id)
    docs = {d["id"]: d["name"] for d in store.list_documents(pid)}
    by_id = {i["id"]: i for i in store.list_items(pid)}
    links = store.project_links(pid)
    out_links = {}
    for l in links:
        tgt = by_id.get(l["target_id"])
        tkey = tgt["key"] if tgt else (store.q1("SELECT key FROM items WHERE id=?", (l["target_id"],)) or [""])[0]
        out_links.setdefault(l["source_id"], []).append("%s:%s" % (l["role"], tkey))
    nums = outline_numbers(items) if doc_id else {}
    fields = cfg.get("fields", [])
    buf = io.StringIO()
    sep = {"tab": "\t", "\\t": "\t"}.get(sep, sep)
    if sep not in (";", ",", "\t"):
        sep = ";"
    w = csv.writer(buf, delimiter=sep, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    head = ["ID", "Typ", "Titel", "Beschreibung", "Status", "Priorität", "Zuständig", "Tags", "Ebene", "Dokument",
            "Links"]
    if doc_id:
        head.insert(1, "Nummer")
    head += [f.get("name") or f["id"] for f in fields]
    head += ["Erstellt von", "Erstellt am", "Geändert von", "Geändert am"]
    w.writerow(head)
    for it in items:
        row = [it["key"], name_of(cfg["types"], it["type"]), it["title"], it["description"],
               name_of(cfg["statuses"], it["status"]), name_of(cfg["priorities"], it["priority"]),
               it["assignee"], ",".join(it["tags"]), it["level"], docs.get(it["document_id"], ""),
               ", ".join(out_links.get(it["id"], []))]
        if doc_id:
            row.insert(1, nums.get(it["id"], ""))
        for f in fields:
            v = it["fields"].get(f["id"], "")
            row.append(", ".join(v) if isinstance(v, list) else v)
        row += [it["created_by"], it["created_at"], it["updated_by"], it["updated_at"]]
        w.writerow(row)
    return "\ufeff" + buf.getvalue()


def import_csv(pid, doc_id, data, user, new_document=None):
    text = decode_text(data)
    if not text.strip():
        raise BadRequest("Datei ist leer")
    first = text.splitlines()[0]
    sep = max([";", ",", "\t"], key=lambda s: first.count(s))
    reader = csv.reader(io.StringIO(text), delimiter=sep)
    rows = list(reader)
    header = [h.strip().lower() for h in rows[0]]
    p = store.get_project(pid)
    cfg = p["config"]
    field_by_name = {}
    for f in cfg.get("fields", []):
        field_by_name[f["id"].lower()] = f["id"]
        field_by_name[(f.get("name") or "").lower()] = f["id"]
    colmap = {}
    for idx, h in enumerate(header):
        for k, aliases in CSV_ALIASES.items():
            if h in aliases and k not in colmap.values():
                colmap[idx] = k
                break
        else:
            if h in field_by_name:
                colmap[idx] = "field:" + field_by_name[h]
            elif h in ("nummer", "erstellt von", "erstellt am", "geändert von", "geändert am", ""):
                continue
            elif h:
                colmap[idx] = "field:" + rows[0][idx].strip()
    if "title" not in colmap.values() and "description" not in colmap.values():
        raise BadRequest("Keine Spalte 'Titel' oder 'Beschreibung' gefunden")
    result = {"created": 0, "updated": 0, "links": 0, "warnings": [], "document_id": doc_id}
    keymap = {}
    pending_links = []
    enums = {f["id"]: f.get("options") or [] for f in cfg.get("fields", []) if f.get("type") == "enum"}
    default_type = next((t["id"] for t in cfg["types"] if t["id"] != "heading"), cfg["types"][0]["id"])
    with store.tx() as c:
        if new_document:
            doc_id = _new_document(c, pid, new_document, user)
            result["document_id"] = doc_id
        doc_by_name = {r["name"].lower(): r["id"] for r in c.execute("SELECT id, name FROM documents WHERE project_id=?", (pid,))}
        for ln, row in enumerate(rows[1:], start=2):
            if not any(x.strip() for x in row):
                continue
            rec = {"fields": {}}
            for idx, k in colmap.items():
                v = row[idx].strip() if idx < len(row) else ""
                if k.startswith("field:"):
                    if v:
                        opts = enums.get(k[6:])
                        if opts:
                            hit = next((o for o in opts if o.lower() == v.lower()), None)
                            if hit is None:
                                result["warnings"].append("Zeile %d: '%s' ist keine Option von %s" % (ln, v, k[6:]))
                            v = hit or v
                        rec["fields"][k[6:]] = v
                else:
                    rec[k] = v
            data = {"title": rec.get("title", ""), "description": rec.get("description", "").replace("\r\n", "\n")}
            if rec.get("type"):
                t = resolve(cfg["types"], rec["type"])
                if not t:
                    result["warnings"].append("Zeile %d: unbekannter Typ '%s'" % (ln, rec["type"]))
                data["type"] = t or default_type
            for k, lst in (("status", "statuses"), ("priority", "priorities")):
                if rec.get(k):
                    v = resolve(cfg[lst], rec[k])
                    if v:
                        data[k] = v
                    else:
                        result["warnings"].append("Zeile %d: unbekannter Wert '%s' für %s" % (ln, rec[k], k))
            for k in ("assignee", "tags"):
                if k in rec:
                    data[k] = rec[k]
            if rec.get("level"):
                try:
                    data["level"] = int(float(rec["level"]))
                except ValueError:
                    pass
            if rec["fields"]:
                data["fields"] = rec["fields"]
            target_doc = doc_id
            if not target_doc and rec.get("document"):
                dn = rec["document"].lower()
                if dn not in doc_by_name:
                    doc_by_name[dn] = _new_document(c, pid, rec["document"], user)
                target_doc = doc_by_name[dn]
            existing = None
            if rec.get("key"):
                existing = c.execute("SELECT * FROM items WHERE key=? AND project_id=?", (rec["key"], pid)).fetchone()
            try:
                if existing:
                    if rec["fields"]:
                        merged = json.loads(existing["fields"] or "{}")
                        merged.update(rec["fields"])
                        data["fields"] = merged
                    it = store.update_item(existing["id"], data, user, c, check_lock=False)
                    it.pop("_changed", None)
                    result["updated"] += 1
                else:
                    data["document_id"] = target_doc
                    it = store.create_item(pid, data, user, c, notify=False)
                    result["created"] += 1
            except store.ApiError as e:
                result["warnings"].append("Zeile %d: %s" % (ln, e.message))
                continue
            if rec.get("key"):
                keymap[rec["key"].lower()] = it["id"]
            keymap[it["key"].lower()] = it["id"]
            if rec.get("links"):
                pending_links.append((ln, it["id"], rec["links"]))
        for ln, src, spec in pending_links:
            for part in re.split(r"[,;\n]+", spec):
                part = part.strip()
                if not part:
                    continue
                role_s, _, key = part.rpartition(":")
                role = resolve(cfg["link_roles"], role_s) if role_s else "relates_to"
                if not role:
                    result["warnings"].append("Zeile %d: unbekannte Linkrolle '%s'" % (ln, role_s))
                    continue
                tid = keymap.get(key.strip().lower())
                if not tid:
                    r = c.execute("SELECT id FROM items WHERE key=?", (key.strip(),)).fetchone()
                    tid = r[0] if r else None
                if not tid:
                    result["warnings"].append("Zeile %d: Linkziel '%s' nicht gefunden" % (ln, key))
                    continue
                if c.execute("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?", (src, tid, role)).fetchone():
                    continue
                try:
                    store.create_link(src, tid, role, user, c)
                    result["links"] += 1
                except store.ApiError as e:
                    result["warnings"].append("Zeile %d: %s" % (ln, e.message))
    store.note_change(pid, "import", 0, store.uname(user))
    result["warnings"] = result["warnings"][:100]
    return result


# --------------------------------------------------------------------------
# JSON (verlustfrei)
# --------------------------------------------------------------------------


def export_project_json(pid):
    p = store.get_project(pid)
    pr = store.q1("SELECT next_num FROM projects WHERE id=?", (pid,))
    docs = store.list_documents(pid)
    items = store.list_items(pid)
    by_id = {i["id"]: i for i in items}
    doc_out = []
    for d in docs:
        doc_items = store.list_items(pid, d["id"])
        doc_out.append({"id": d["id"], "name": d["name"], "description": d["description"], "status": d["status"],
                        "items": [i["key"] for i in doc_items]})
    links = []
    for l in store.project_links(pid):
        s, t = by_id.get(l["source_id"]), by_id.get(l["target_id"])
        if s and t:
            links.append({"source": s["key"], "target": t["key"], "role": l["role"], "suspect": l["suspect"],
                          "created_by": l["created_by"], "created_at": l["created_at"]})
    comments = [{"item": r["key"], "user": r["user"], "ts": r["ts"], "text": r["text"]} for r in store.q(
        "SELECT c.*, i.key FROM comments c JOIN items i ON i.id=c.item_id WHERE i.project_id=? ORDER BY c.id", (pid,))]
    keep = ("key", "num", "type", "title", "description", "status", "priority", "assignee", "tags", "fields",
            "level", "document_id", "created_by", "created_at", "updated_by", "updated_at")
    out = {
        "format": "reqdesk", "version": 1, "exported_at": store.now_iso(),
        "project": {"key": p["key"], "name": p["name"], "description": p["description"], "config": p["config"],
                    "next_num": pr["next_num"]},
        "documents": doc_out,
        "items": [{k: i[k] for k in keep} for i in items],
        "links": links,
        "comments": comments,
        "views": [{"name": v["name"], "data": v["data"]} for v in store.list_views(pid)],
        "attachments": [{"id": r["id"], "item": r["key"], "name": r["name"], "created_by": r["created_by"],
                         "created_at": r["created_at"], "data": base64.b64encode(bytes(r["data"])).decode("ascii")}
                        for r in store.q("""SELECT a.*, i.key FROM attachments a JOIN items i ON i.id=a.item_id
                                            WHERE i.project_id=? ORDER BY a.id""", (pid,))],
    }
    return json.dumps(out, ensure_ascii=False, indent=1)


def _load_json(data):
    try:
        d = json.loads(decode_text(data))
    except ValueError:
        raise BadRequest("Ungültige JSON-Datei")
    if not isinstance(d, dict) or d.get("format") != "reqdesk":
        raise BadRequest("Keine ReqDesk-JSON-Datei")
    return d


def _import_json_data(c, pid, d, user, keep_num):
    keymap = {}
    docmap = {}
    for doc in d.get("documents", []):
        docmap[doc.get("id")] = _new_document(c, pid, doc.get("name") or "Dokument", user, doc.get("description") or "")
    item_by_key = {i["key"]: i for i in d.get("items", [])}
    order = []
    seen = set()
    for doc in d.get("documents", []):
        for k in doc.get("items", []):
            if k in item_by_key and k not in seen:
                order.append((k, docmap[doc.get("id")]))
                seen.add(k)
    for k, it in item_by_key.items():
        if k not in seen:
            order.append((k, docmap.get(it.get("document_id"))))
    cfg = json.loads(c.execute("SELECT config FROM projects WHERE id=?", (pid,)).fetchone()[0])
    type_ids = {t["id"] for t in cfg["types"]}
    count = 0
    for k, doc_id in order:
        it = dict(item_by_key[k])
        if it.get("type") not in type_ids:
            it["type"] = None
        for f, lst in (("status", "statuses"), ("priority", "priorities")):
            if it.get(f) and it[f] not in {x["id"] for x in cfg[lst]}:
                it.setdefault("fields", {})["import_" + f] = it[f]
                it[f] = ""
        it["document_id"] = doc_id
        it.pop("after", None)
        num = it.get("num") if keep_num else None
        new = store.create_item(pid, it, user, c, num=num, notify=False)
        c.execute("UPDATE items SET created_by=?, created_at=?, updated_by=?, updated_at=? WHERE id=?",
                  (it.get("created_by") or new["created_by"], it.get("created_at") or new["created_at"],
                   it.get("updated_by") or new["updated_by"], it.get("updated_at") or new["updated_at"], new["id"]))
        keymap[k] = new["id"]
        count += 1
    role_ids = {r["id"] for r in cfg["link_roles"]}
    nlinks = 0
    for l in d.get("links", []):
        s, t = keymap.get(l.get("source")), keymap.get(l.get("target"))
        if s and t and l.get("role") in role_ids:
            if not c.execute("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?", (s, t, l["role"])).fetchone():
                c.execute("INSERT INTO links(source_id, target_id, role, suspect, created_by, created_at) VALUES(?,?,?,?,?,?)",
                          (s, t, l["role"], 1 if l.get("suspect") else 0, l.get("created_by") or store.uname(user),
                           l.get("created_at") or store.now_iso()))
                nlinks += 1
    for cm in d.get("comments", []):
        iid = keymap.get(cm.get("item"))
        if iid and cm.get("text"):
            c.execute("INSERT INTO comments(item_id, user, ts, text) VALUES(?,?,?,?)",
                      (iid, cm.get("user") or "", cm.get("ts") or store.now_iso(), cm["text"]))
    idmap = {}
    for a in d.get("attachments", []):
        iid = keymap.get(a.get("item")) if isinstance(a, dict) else None
        if not iid:
            continue
        try:
            raw = base64.b64decode(a.get("data") or "", validate=True)
        except (ValueError, TypeError):
            continue
        try:
            new = store.add_attachment(iid, a.get("name"), raw, user, c, history=False, created=a)
        except BadRequest:
            continue
        if a.get("id") is not None:
            idmap[int(a["id"])] = new["id"]
    if idmap:  # Verweise im Text auf die neuen Bild-IDs umstellen
        for iid in keymap.values():
            r = c.execute("SELECT description FROM items WHERE id=?", (iid,)).fetchone()
            desc = store.rewrite_refs(r[0], idmap)
            if desc != r[0]:
                c.execute("UPDATE items SET description=? WHERE id=?", (desc, iid))
    for v in d.get("views", []):
        if not isinstance(v, dict) or not isinstance(v.get("data"), dict):
            continue
        name, f = str(v.get("name") or "").strip()[:80], v["data"].get("f")
        if isinstance(f, dict) and str(f.get("doc") or "").isdigit():  # Dokumentfilter auf neue IDs umsetzen
            f["doc"] = str(docmap.get(int(f["doc"]), ""))
        if name and not c.execute("SELECT 1 FROM views WHERE project_id=? AND name=?", (pid, name)).fetchone():
            c.execute("INSERT INTO views(project_id, name, data, created_by, created_at) VALUES(?,?,?,?,?)",
                      (pid, name, json.dumps(v["data"], ensure_ascii=False), store.uname(user), store.now_iso()))
    return {"created": count, "links": nlinks, "documents": len(docmap), "attachments": len(idmap)}


def import_project_json(data, user, key=None, name=None):
    d = _load_json(data)
    pj = d.get("project") or {}
    p = store.create_project({"key": key or pj.get("key"), "name": name or pj.get("name") or "Import",
                              "description": pj.get("description") or "", "config": pj.get("config")}, user)
    try:
        with store.tx() as c:
            res = _import_json_data(c, p["id"], d, user, keep_num=True)
            nn = max(int(pj.get("next_num") or 1),
                     c.execute("SELECT COALESCE(MAX(num), 0) + 1 FROM items WHERE project_id=?", (p["id"],)).fetchone()[0])
            c.execute("UPDATE projects SET next_num=? WHERE id=?", (nn, p["id"]))
    except Exception:
        store.delete_project(p["id"])
        raise
    res["project"] = store.get_project(p["id"])
    return res


def import_json_into(pid, data, user):
    d = _load_json(data)
    with store.tx() as c:
        res = _import_json_data(c, pid, d, user, keep_num=False)
    store.note_change(pid, "import", 0, store.uname(user))
    return res


# --------------------------------------------------------------------------
# ReqIF 1.2
# --------------------------------------------------------------------------

REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
XHTML_NS = "http://www.w3.org/1999/xhtml"


def _rid(prefix, v):
    return prefix + "-" + re.sub(r"[^A-Za-z0-9_\-]", "_", str(v))


def _xhtml(text, files=None, listed=()):
    """Markdown als XHTML für ReqIF. Eigene Bilder werden zu <object> mit Pfad im Archiv (files: Pfad -> Bytes)."""
    h = md_to_html(text) if (text or "").strip() else ""
    if files is not None:
        h = re.sub(r'<img alt="([^"]*)" src="anhang:(\d+)"/>', lambda m: _object(int(m.group(2)), m.group(1), files), h)
        if listed:
            h += '<div class="%s">%s</div>' % (ATT_LIST_CLASS, "".join(_object(a["id"], a["name"], files) for a in listed))
    h = re.sub(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)", r"<\1xhtml:\2", h or "<p></p>")
    return '<xhtml:div>%s</xhtml:div>' % h


ATT_LIST_CLASS = "reqdesk-anhaenge"


def _object(aid, alt, files):
    try:
        a = store.get_attachment(aid)
    except store.NotFound:
        return html.escape(alt or "")
    path = "bilder/%d_%s" % (aid, re.sub(r"[^\w.\-]+", "_", a["name"]))
    files[path] = bytes(a["data"])
    return '<object data=%s type="%s">%s</object>' % (quoteattr(path), a["mime"], html.escape(alt or a["name"], quote=False))


def export_reqif_package(pid, doc_id=None):
    """ReqIF-Datei; mit Bildern als ReqIFz-Archiv (ZIP mit .reqif und Bilddateien). Gibt (Bytes, Endung, MIME) zurück."""
    files = {}
    xml = export_reqif(pid, doc_id, files)
    if not files:
        return xml.encode("utf-8"), "reqif", "application/xml"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("export.reqif", xml)
        for path, data in files.items():
            z.writestr(path, data, compress_type=zipfile.ZIP_STORED)  # Bilder sind schon komprimiert
    return buf.getvalue(), "reqifz", "application/zip"


def _build_tree(items):
    root = {"level": 0, "item": None, "children": []}
    stack = [root]
    for it in items:
        node = {"item": it, "children": []}
        if it["type"] == "heading":
            lv = max(1, it["level"])
            while len(stack) > 1 and stack[-1]["level"] >= lv:
                stack.pop()
            node["level"] = lv
            stack[-1]["children"].append(node)
            stack.append(node)
        else:
            stack[-1]["children"].append(node)
    return root["children"]


def export_reqif(pid, doc_id=None, files=None):
    p = store.get_project(pid)
    cfg = p["config"]
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    if doc_id:
        docs = [store.get_document(doc_id)]
    else:
        docs = store.list_documents(pid)
    specs = []
    exported = []
    for d in docs:
        its = store.list_items(pid, d["id"])
        specs.append((d, its))
        exported.extend(its)
    if not doc_id:
        free = [i for i in store.list_items(pid) if not i["document_id"]]
        if free:
            specs.append(({"id": "free", "name": "Ohne Dokument"}, free))
            exported.extend(free)
    ids = {i["id"] for i in exported}
    links = [l for l in store.project_links(pid) if l["source_id"] in ids and l["target_id"] in ids]
    fields = cfg.get("fields", [])
    atts = _atts_by_item(pid) if files is not None else {}
    attrs = [("AD-ForeignID", "ReqIF.ForeignID", "S"), ("AD-Name", "ReqIF.Name", "S"),
             ("AD-Chapter", "ReqIF.ChapterName", "S"), ("AD-Text", "ReqIF.Text", "X"),
             ("AD-Type", "Type", "S"), ("AD-Status", "Status", "S"), ("AD-Priority", "Priority", "S"),
             ("AD-Assignee", "Assignee", "S"), ("AD-Tags", "Tags", "S")]
    attrs += [(_rid("AD-F", f["id"]), f.get("name") or f["id"], "S") for f in fields]

    o = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<REQ-IF xmlns="%s" xmlns:xhtml="%s">' % (REQIF_NS, XHTML_NS),
         "<THE-HEADER><REQ-IF-HEADER IDENTIFIER=%s>" % quoteattr("H-" + uuid.uuid4().hex),
         "<CREATION-TIME>%s</CREATION-TIME>" % ts,
         "<REQ-IF-TOOL-ID>ReqDesk</REQ-IF-TOOL-ID><REQ-IF-VERSION>1.0</REQ-IF-VERSION>",
         "<SOURCE-TOOL-ID>ReqDesk</SOURCE-TOOL-ID><TITLE>%s</TITLE>" % xesc(p["name"]),
         "</REQ-IF-HEADER></THE-HEADER><CORE-CONTENT><REQ-IF-CONTENT>",
         "<DATATYPES>",
         '<DATATYPE-DEFINITION-STRING IDENTIFIER="DT-String" LONG-NAME="String" MAX-LENGTH="1000000" LAST-CHANGE="%s"/>' % ts,
         '<DATATYPE-DEFINITION-XHTML IDENTIFIER="DT-XHTML" LONG-NAME="XHTML" LAST-CHANGE="%s"/>' % ts,
         "</DATATYPES><SPEC-TYPES>",
         '<SPEC-OBJECT-TYPE IDENTIFIER="SOT-Item" LONG-NAME="Work Item" LAST-CHANGE="%s"><SPEC-ATTRIBUTES>' % ts]
    for aid, name, kind in attrs:
        if kind == "X":
            o.append('<ATTRIBUTE-DEFINITION-XHTML IDENTIFIER="%s" LONG-NAME=%s LAST-CHANGE="%s"><TYPE>'
                     '<DATATYPE-DEFINITION-XHTML-REF>DT-XHTML</DATATYPE-DEFINITION-XHTML-REF></TYPE>'
                     '</ATTRIBUTE-DEFINITION-XHTML>' % (aid, quoteattr(name), ts))
        else:
            o.append('<ATTRIBUTE-DEFINITION-STRING IDENTIFIER="%s" LONG-NAME=%s LAST-CHANGE="%s"><TYPE>'
                     '<DATATYPE-DEFINITION-STRING-REF>DT-String</DATATYPE-DEFINITION-STRING-REF></TYPE>'
                     '</ATTRIBUTE-DEFINITION-STRING>' % (aid, quoteattr(name), ts))
    o.append("</SPEC-ATTRIBUTES></SPEC-OBJECT-TYPE>")
    o.append('<SPECIFICATION-TYPE IDENTIFIER="ST-Doc" LONG-NAME="Document" LAST-CHANGE="%s"/>' % ts)
    for r in cfg["link_roles"]:
        o.append('<SPEC-RELATION-TYPE IDENTIFIER=%s LONG-NAME=%s LAST-CHANGE="%s"/>'
                 % (quoteattr(_rid("SRT", r["id"])), quoteattr(r["id"]), ts))
    o.append("</SPEC-TYPES><SPEC-OBJECTS>")

    def sval(aid, v):
        return ('<ATTRIBUTE-VALUE-STRING THE-VALUE=%s><DEFINITION><ATTRIBUTE-DEFINITION-STRING-REF>%s'
                '</ATTRIBUTE-DEFINITION-STRING-REF></DEFINITION></ATTRIBUTE-VALUE-STRING>' % (quoteattr(str(v)), aid))

    for it in exported:
        o.append('<SPEC-OBJECT IDENTIFIER=%s LAST-CHANGE=%s><TYPE><SPEC-OBJECT-TYPE-REF>SOT-Item</SPEC-OBJECT-TYPE-REF></TYPE><VALUES>'
                 % (quoteattr(_rid("SO", it["key"])), quoteattr(it["updated_at"].replace("Z", "+00:00"))))
        o.append(sval("AD-ForeignID", it["key"]))
        o.append(sval("AD-Chapter" if it["type"] == "heading" else "AD-Name", it["title"]))
        listed = _unreferenced(it, atts)
        if it["description"] or listed:
            o.append('<ATTRIBUTE-VALUE-XHTML><DEFINITION><ATTRIBUTE-DEFINITION-XHTML-REF>AD-Text'
                     '</ATTRIBUTE-DEFINITION-XHTML-REF></DEFINITION><THE-VALUE>%s</THE-VALUE></ATTRIBUTE-VALUE-XHTML>'
                     % _xhtml(it["description"], files, listed))
        o.append(sval("AD-Type", it["type"]))
        for aid, k in (("AD-Status", "status"), ("AD-Priority", "priority"), ("AD-Assignee", "assignee")):
            if it[k]:
                o.append(sval(aid, it[k]))
        if it["tags"]:
            o.append(sval("AD-Tags", ",".join(it["tags"])))
        for f in fields:
            v = it["fields"].get(f["id"])
            if v not in (None, ""):
                o.append(sval(_rid("AD-F", f["id"]), ", ".join(v) if isinstance(v, list) else v))
        o.append("</VALUES></SPEC-OBJECT>")
    o.append("</SPEC-OBJECTS><SPEC-RELATIONS>")
    by_id = {i["id"]: i for i in exported}
    for l in links:
        o.append('<SPEC-RELATION IDENTIFIER="SR-%d" LAST-CHANGE=%s><TYPE><SPEC-RELATION-TYPE-REF>%s</SPEC-RELATION-TYPE-REF></TYPE>'
                 '<SOURCE><SPEC-OBJECT-REF>%s</SPEC-OBJECT-REF></SOURCE><TARGET><SPEC-OBJECT-REF>%s</SPEC-OBJECT-REF></TARGET></SPEC-RELATION>'
                 % (l["id"], quoteattr(l["created_at"].replace("Z", "+00:00")), xesc(_rid("SRT", l["role"])),
                    xesc(_rid("SO", by_id[l["source_id"]]["key"])), xesc(_rid("SO", by_id[l["target_id"]]["key"]))))
    o.append("</SPEC-RELATIONS><SPECIFICATIONS>")
    counter = [0]

    def hier(nodes):
        for n in nodes:
            counter[0] += 1
            o.append('<SPEC-HIERARCHY IDENTIFIER="SH-%d" LAST-CHANGE="%s"><OBJECT><SPEC-OBJECT-REF>%s</SPEC-OBJECT-REF></OBJECT>'
                     % (counter[0], ts, xesc(_rid("SO", n["item"]["key"]))))
            if n["children"]:
                o.append("<CHILDREN>")
                hier(n["children"])
                o.append("</CHILDREN>")
            o.append("</SPEC-HIERARCHY>")

    for d, its in specs:
        o.append('<SPECIFICATION IDENTIFIER=%s LONG-NAME=%s LAST-CHANGE="%s"><TYPE><SPECIFICATION-TYPE-REF>ST-Doc</SPECIFICATION-TYPE-REF></TYPE>'
                 % (quoteattr(_rid("SPEC", d["id"])), quoteattr(d["name"]), ts))
        tree = _build_tree(its)
        if tree:
            o.append("<CHILDREN>")
            hier(tree)
            o.append("</CHILDREN>")
        o.append("</SPECIFICATION>")
    o.append("</SPECIFICATIONS><SPEC-RELATION-GROUPS/></REQ-IF-CONTENT></CORE-CONTENT></REQ-IF>")
    return "\n".join(o)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _xhtml_to_md(el):
    """Wandelt XHTML (ElementTree) in einfachen Markdown-Text."""
    parts = []

    def walk(e, list_prefix=None):
        tag = _local(e.tag).lower() if isinstance(e.tag, str) else ""
        pre, post = "", ""
        if tag in ("p", "div"):
            post = "\n\n"
        elif tag == "br":
            parts.append("\n")
        elif tag in ("b", "strong"):
            pre = post = "**"
        elif tag in ("i", "em"):
            pre = post = "*"
        elif tag == "li":
            pre, post = "- ", "\n"
        elif tag in ("ul", "ol"):
            post = "\n"
        elif re.match(r"h[1-6]$", tag or ""):
            pre, post = "### ", "\n\n"
        elif tag == "tr":
            pre, post = "| ", "\n"
        elif tag in ("td", "th"):
            post = " | "
        elif tag in ("object", "img"):
            img = _image_ref(e)
            if img:
                parts.append("![%s](%s)" % img)
                return
            parts.append("[Objekt]")
        elif tag == "pre":  # Codeblock samt Sprache (z. B. mermaid) erhalten
            code = next((c for c in e if _local(c.tag).lower() == "code"), None)
            m = re.search(r"language-([\w+-]+)", (code.get("class") or "") if code is not None else "")
            parts.append("```%s\n%s\n```\n\n" % (m.group(1) if m else "", "".join(e.itertext()).strip("\n")))
            return
        parts.append(pre)
        if e.text:
            parts.append(re.sub(r"\s+", " ", e.text) if tag not in ("pre", "code") else e.text)
        for ch in e:
            walk(ch)
            if ch.tail:
                parts.append(re.sub(r"\s+", " ", ch.tail))
        parts.append(post)

    for ch in el:
        walk(ch)
    if el.text and el.text.strip():
        parts.insert(0, el.text.strip())
    txt = "".join(parts)
    txt = re.sub(r"[ \t]+\n", "\n", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def _image_ref(e):
    """(Alternativtext, Pfad) eines Bildes; bei verschachtelten <object> (z. B. OLE mit PNG-Vorschau) das Bild."""
    for x in e.iter():
        t = _local(x.tag).lower() if isinstance(x.tag, str) else ""
        src = x.get("src") if t == "img" else x.get("data") if t == "object" else None
        if src and ((x.get("type") or "").lower().startswith("image/") or t == "img"
                    or re.search(r"\.(png|jpe?g|gif|webp)$", src, re.I)):
            alt = x.get("alt") if t == "img" else "".join(x.itertext())
            alt = re.sub(r"[\[\]\s]+", " ", alt or "").strip()
            return alt, src.strip().replace(" ", "%20")
    return None


TITLE_NAMES = {"reqif.name", "name", "title", "titel", "object heading", "heading", "überschrift", "summary", "kurztext"}
CHAPTER_NAMES = {"reqif.chaptername", "chaptername", "chapter name"}
TEXT_NAMES = {"reqif.text", "text", "description", "beschreibung", "object text", "anforderungstext", "content"}
ID_NAMES = {"reqif.foreignid", "foreignid", "foreign id", "id", "identifier", "key", "absolute number"}


def parse_reqif(data):
    """Liest eine ReqIF/ReqIFz-Datei: Objekte, Spezifikationen (Hierarchie) und Relationen."""
    files = {}
    if isinstance(data, (bytes, bytearray)) and data[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            names = [n for n in z.namelist() if n.lower().endswith(".reqif")]
            if not names:
                raise BadRequest("Kein .reqif im Archiv gefunden")
            data = z.read(names[0])
            base = names[0].rsplit("/", 1)[0] + "/" if "/" in names[0] else ""
            total = 0
            for info in z.infolist():
                n = info.filename
                if info.is_dir() or not re.search(r"\.(png|jpe?g|gif|webp)$", n, re.I) or info.file_size > store.MAX_ATTACHMENT:
                    continue
                total += info.file_size
                if total > 256 * 1024 * 1024:
                    raise BadRequest("Zu viele Bilddaten im Archiv")
                raw = z.read(n)
                files[n] = raw
                if base and n.startswith(base):
                    files[n[len(base):]] = raw  # Pfade im ReqIF sind relativ zur .reqif-Datei
        except zipfile.BadZipFile:
            raise BadRequest("Ungültiges ReqIFz-Archiv")
    raw = data if isinstance(data, (bytes, bytearray)) else data.encode("utf-8")
    if re.search(rb"<!(DOCTYPE|ENTITY)", raw[:5000], re.I):
        raise BadRequest("DOCTYPE/ENTITY-Deklarationen werden aus Sicherheitsgründen nicht unterstützt")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise BadRequest("Ungültiges XML: %s" % e)

    def find_all(el, name):
        return [e for e in el.iter() if _local(e.tag) == name]

    def child(el, name):
        for e in el:
            if _local(e.tag) == name:
                return e
        return None

    def ref_text(el, *path):
        cur = el
        for n in path:
            if cur is None:
                return None
            cur = child(cur, n)
        if cur is None:
            return None
        for e in cur:
            return (e.text or "").strip()
        return (cur.text or "").strip()

    attr_defs = {}
    for e in root.iter():
        t = _local(e.tag)
        if t.startswith("ATTRIBUTE-DEFINITION-") and not t.endswith("-REF") and e.get("IDENTIFIER"):
            attr_defs[e.get("IDENTIFIER")] = (e.get("LONG-NAME") or e.get("IDENTIFIER"), t[len("ATTRIBUTE-DEFINITION-"):])
    enum_vals = {e.get("IDENTIFIER"): e.get("LONG-NAME") or e.get("IDENTIFIER") for e in find_all(root, "ENUM-VALUE")}
    type_names = {e.get("IDENTIFIER"): e.get("LONG-NAME") or "" for e in find_all(root, "SPEC-OBJECT-TYPE")}
    rel_type_names = {e.get("IDENTIFIER"): e.get("LONG-NAME") or e.get("IDENTIFIER") for e in find_all(root, "SPEC-RELATION-TYPE")}

    objects = {}
    for so in find_all(root, "SPEC-OBJECT"):
        oid = so.get("IDENTIFIER")
        vals, images = {}, []
        values = child(so, "VALUES")
        for av in (values if values is not None else []):
            kind = _local(av.tag)
            defn = child(av, "DEFINITION")
            aref = None
            if defn is not None and len(defn):
                aref = (defn[0].text or "").strip()
            name = attr_defs.get(aref, (aref or "?", ""))[0]
            if kind == "ATTRIBUTE-VALUE-XHTML":
                tv = child(av, "THE-VALUE")
                if tv is not None:
                    for parent in list(tv.iter()):  # Anhang-Liste von ReqDesk: Bilder ohne Platz im Text
                        for box in [x for x in parent if (x.get("class") or "") == ATT_LIST_CLASS]:
                            images += [ref for ref in (_image_ref(ob) for ob in box) if ref]
                            parent.remove(box)
                vals[name] = _xhtml_to_md(tv) if tv is not None else ""
            elif kind == "ATTRIBUTE-VALUE-ENUMERATION":
                v = child(av, "VALUES")
                vals[name] = ", ".join(enum_vals.get((x.text or "").strip(), (x.text or "").strip()) for x in (v if v is not None else []))
            else:
                vals[name] = av.get("THE-VALUE", "")
        objects[oid] = {"vals": vals, "type_name": type_names.get(ref_text(so, "TYPE"), ""),
                        "long_name": so.get("LONG-NAME") or "", "images": images}

    specs = []
    for n, spec in enumerate(find_all(root, "SPECIFICATION")):
        entries = []

        def walk(el, depth):
            ch = child(el, "CHILDREN")
            if ch is None:
                return
            for sh in ch:
                if _local(sh.tag) != "SPEC-HIERARCHY":
                    continue
                sub = child(sh, "CHILDREN")
                entries.append({"oid": ref_text(sh, "OBJECT"), "depth": depth,
                                "has_children": sub is not None and len(sub) > 0})
                walk(sh, depth + 1)
        walk(spec, 1)
        specs.append({"id": str(n), "name": spec.get("LONG-NAME") or spec.get("IDENTIFIER") or "ReqIF-Import",
                      "entries": entries})
    relations = [(ref_text(sr, "SOURCE"), ref_text(sr, "TARGET"), rel_type_names.get(ref_text(sr, "TYPE"), ""))
                 for sr in find_all(root, "SPEC-RELATION")]
    return {"objects": objects, "specs": specs, "relations": relations, "files": files,
            "attr_names": {v[0].lower().strip() for v in attr_defs.values()}}


def map_reqif_object(o, oid, cfg, depth, has_children, attr_names=()):
    """Übersetzt ein ReqIF-Objekt in Elementdaten. Attribute, die die Datei kennt, aber leer lässt, werden leer gesetzt."""
    default_type = next((t["id"] for t in cfg["types"] if t["id"] != "heading"), cfg["types"][0]["id"])
    has_heading = any(t["id"] == "heading" for t in cfg["types"])
    title, desc, chapter = "", "", ""
    fields = {"reqif_oid": oid} if oid else {}
    data = {}
    defined = set(attr_names)
    if defined & TEXT_NAMES:
        data["description"] = ""
    for key, names in (("status", {"status"}), ("priority", {"priority", "priorität"}),
                       ("assignee", {"assignee", "zuständig"}), ("tags", {"tags"})):
        if defined & names:
            data[key] = ""
    for name, v in o["vals"].items():
        ln = name.lower().strip()
        v = v if isinstance(v, str) else str(v)
        if ln in CHAPTER_NAMES:
            chapter = v
        elif ln in TITLE_NAMES and not title:
            title = v
        elif ln in TEXT_NAMES and not desc:
            desc = v
        elif ln in ID_NAMES:
            if v:
                fields["reqif_id"] = v
        elif ln == "type":
            tid = resolve(cfg["types"], v)
            if tid:
                data["type"] = tid
            elif v:
                fields["reqif_type"] = v
        elif ln in ("status",):
            sid = resolve(cfg["statuses"], v)
            if sid or not v:
                data["status"] = sid or ""
            else:
                data.pop("status", None)
                fields["reqif_status"] = v
        elif ln in ("priority", "priorität"):
            pid2 = resolve(cfg["priorities"], v)
            if pid2 or not v:
                data["priority"] = pid2 or ""
            else:
                data.pop("priority", None)
                fields["reqif_priority"] = v
        elif ln in ("assignee", "zuständig"):
            data["assignee"] = v
        elif ln == "tags":
            data["tags"] = v
        else:
            fid = resolve(cfg.get("fields", []), name) or name
            if v:
                fields[fid] = v
    if not data.get("type"):
        tn = resolve(cfg["types"], o["type_name"])
        is_heading = bool(chapter) or (has_children and not desc and has_heading)
        if is_heading and has_heading:
            data["type"] = "heading"
        elif tn:
            data["type"] = tn
        else:
            data["type"] = default_type
    if data["type"] == "heading":
        title = chapter or title or desc[:120]
        if desc and desc == title:
            desc = ""
        data["level"] = max(1, min(6, depth))
    else:
        title = title or chapter or o["long_name"]
        if not title and desc:
            first = desc.split("\n", 1)[0]
            title = first[:100] + ("…" if len(first) > 100 else "")
    data["title"] = title
    if desc or "description" in data:
        data["description"] = desc
    data["fields"] = fields
    data["images"] = [p for _, p in o.get("images", [])]
    return data


def _file_of(files, path):
    path = unquote(path or "").replace("\\", "/")
    for p in (path, path.lstrip("./"), path.lstrip("/")):
        if p in files:
            return files[p]
    base = path.rsplit("/", 1)[-1]
    return next((v for k, v in files.items() if k.rsplit("/", 1)[-1] == base), None) if base else None


def _store_images(c, iid, desc, listed, files, user, prune):
    """Bilder aus der Datei am Element ablegen (gleiche Bilder werden wiederverwendet) und den Text auf
    anhang:-Verweise umstellen. prune: Bilder des Elements entfernen, die weder im Text noch in der Liste stehen."""
    have = {r["sha1"]: r["id"] for r in c.execute("SELECT id, sha1 FROM attachments WHERE item_id=? ORDER BY id", (iid,))}
    keep = set()

    def put(path):
        raw = _file_of(files, path)
        if raw is None:
            return None
        sha = hashlib.sha1(raw).hexdigest()
        if sha not in have:
            name = re.sub(r"^\d+_", "", unquote(path).replace("\\", "/").rsplit("/", 1)[-1])
            try:
                have[sha] = store.add_attachment(iid, name, raw, user, c)["id"]
            except BadRequest:
                return None
        keep.add(have[sha])
        return have[sha]

    def repl(m):
        if m.group(2).startswith(("anhang:", "http:", "https:", "data:")):
            return m.group(0)
        aid = put(m.group(2))
        return "![%s](anhang:%d)" % (m.group(1), aid) if aid else m.group(0)
    desc = IMG_FILE.sub(repl, desc or "")
    for path in listed:
        put(path)
    keep |= {int(x) for x in store.ATT_REF.findall(desc)}
    if prune:
        for r in c.execute("SELECT id, name FROM attachments WHERE item_id=?", (iid,)).fetchall():
            if r["id"] not in keep:
                c.execute("DELETE FROM attachments WHERE id=?", (r["id"],))
                row = c.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
                store._history(c, row, user, "update", {"attachments": {"old": r["name"]}})
    return desc


IMG_FILE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


def _reqif_role(cfg, rname):
    role_ids = [r["id"] for r in cfg["link_roles"]]
    role = resolve(cfg["link_roles"], rname)
    if not role:
        low = (rname or "").lower()
        role = next((r for r in role_ids if r.replace("_", "") in low.replace(" ", "").replace("_", "")), None)
    return role or ("relates_to" if "relates_to" in role_ids else role_ids[0])


def import_reqif(pid, data, user):
    """Legt für jede Spezifikation ein neues Dokument an."""
    parsed = parse_reqif(data)
    objects = parsed["objects"]
    cfg = store.get_project(pid)["config"]
    result = {"created": 0, "links": 0, "documents": 0, "warnings": []}
    created = {}

    def make_item(c, oid, doc_id, depth, has_children):
        o = objects.get(oid)
        if o is None:
            result["warnings"].append("Objekt %s nicht gefunden" % oid)
            return
        if oid in created:
            return
        d = map_reqif_object(o, oid, cfg, depth, has_children)
        d["document_id"] = doc_id
        iid = created[oid] = store.create_item(pid, d, user, c, notify=False)["id"]
        if parsed["files"] and (d["images"] or IMG_FILE.search(d.get("description") or "")):
            desc = _store_images(c, iid, d.get("description"), d["images"], parsed["files"], user, False)
            if desc != (d.get("description") or ""):
                c.execute("UPDATE items SET description=? WHERE id=?", (desc, iid))
        result["created"] += 1

    with store.tx() as c:
        for spec in parsed["specs"]:
            doc_id = _new_document(c, pid, spec["name"], user)
            result["documents"] += 1
            for e in spec["entries"]:
                make_item(c, e["oid"], doc_id, e["depth"], e["has_children"])
        for oid in objects:
            if oid not in created:
                make_item(c, oid, None, 1, False)
        for s_oid, t_oid, rname in parsed["relations"]:
            src, tgt = created.get(s_oid), created.get(t_oid)
            if not src or not tgt or src == tgt:
                continue
            role = _reqif_role(cfg, rname)
            if c.execute("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?", (src, tgt, role)).fetchone():
                continue
            store.create_link(src, tgt, role, user, c)
            result["links"] += 1
    store.note_change(pid, "import", 0, store.uname(user))
    return result


# --------------------------------------------------------------------------
# ReqIF in ein bestehendes Dokument abgleichen (Vorschau, dann Übernahme)
# --------------------------------------------------------------------------

_pending = {}  # Token -> geprüfter Import; nur im Speicher, nach einem Neustart neu prüfen
PENDING_TTL = 3600
FIELD_LABELS = {"title": "Titel", "description": "Beschreibung", "type": "Typ", "status": "Status",
                "priority": "Priorität", "assignee": "Zuständig", "tags": "Tags", "level": "Ebene"}


def _norm_desc(text):
    """Text so, wie er nach Export und erneutem Import aussähe: Formatierungsverluste gelten nicht als Änderung."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return ""
    try:
        return _xhtml_to_md(ET.fromstring('<div>%s</div>' % md_to_html(text))).strip()
    except ET.ParseError:
        return text


def _tags(v):
    if isinstance(v, str):
        v = v.split(",")
    return sorted({str(t).strip() for t in (v or []) if str(t).strip()})


def _reqif_diff(pid, did, parsed, spec_id):
    p = store.get_project(pid)
    cfg = p["config"]
    doc = store.get_document(did)
    if doc["project_id"] != pid:
        raise BadRequest("Dokument gehört nicht zum Projekt")
    specs = parsed["specs"]
    spec = next((s for s in specs if s["id"] == str(spec_id)), None) if spec_id not in (None, "") else None
    # ohne Auswahl: gleichnamige Spezifikation, sonst die größte
    spec = spec or next((s for s in specs if s["name"].strip().lower() == doc["name"].strip().lower()), None) \
        or max(specs, key=lambda s: len(s["entries"]), default=None)
    if spec is None:
        raise BadRequest("Die Datei enthält keine Spezifikation")
    items = store.list_items(pid, did)
    here = _id_maps(items)
    away = _id_maps([i for i in store.list_items(pid) if i["document_id"] != did])
    doc_names = {d["id"]: d["name"] for d in store.list_documents(pid)}
    locks = {l["item_id"]: l for l in store.active_locks()}
    status_name = {s["id"]: s["name"] for s in cfg["statuses"]}
    prio_name = {s["id"]: s["name"] for s in cfg["priorities"]}
    type_name = {t["id"]: t["name"] for t in cfg["types"]}
    field_name = {f["id"]: f.get("name") or f["id"] for f in cfg.get("fields", [])}
    files = parsed.get("files") or {}
    sha_of = {}
    atts = {}
    for r in store.q("SELECT id, item_id, name, sha1 FROM attachments WHERE project_id=?", (pid,)):
        sha_of[r["id"]] = r["sha1"]
        atts.setdefault(r["item_id"], []).append(r)

    def db_norm(t):  # anhang:ID -> bild:Prüfsumme
        return store.ATT_REF.sub(lambda m: "(bild:%s)" % sha_of[int(m.group(1))] if int(m.group(1)) in sha_of else m.group(0), t or "")

    def file_sha(path):
        raw = _file_of(files, path)
        return hashlib.sha1(raw).hexdigest() if raw is not None else None

    def file_norm(t):  # Pfad im Archiv -> bild:Prüfsumme
        def repl(m):
            sha = None if m.group(2).startswith(("anhang:", "http:", "https:", "data:")) else file_sha(m.group(2))
            return "![%s](bild:%s)" % (m.group(1), sha) if sha else m.group(0)
        return IMG_FILE.sub(repl, t or "")

    def show(f, v):
        if f == "status":
            return status_name.get(v, v)
        if f == "priority":
            return prio_name.get(v, v)
        if f == "type":
            return type_name.get(v, v)
        if f == "tags":
            return ", ".join(v)
        return v

    todo, seen_oids = [], set()
    for e in spec["entries"]:
        o = parsed["objects"].get(e["oid"])
        if o is None or e["oid"] in seen_oids:
            continue
        seen_oids.add(e["oid"])
        data = map_reqif_object(o, e["oid"], cfg, e["depth"], e["has_children"], parsed["attr_names"])
        todo.append((e, data, str(data["fields"].get("reqif_id") or "")))
    # für die ganze Datei und das ganze Projekt entscheiden, damit auch Links in andere Dokumente stimmen
    every = [({"oid": oid}, map_reqif_object(o, oid, cfg, 1, False, parsed["attr_names"]), "") for oid, o in parsed["objects"].items()]
    every = [(e, d, str(d["fields"].get("reqif_id") or "")) for e, d, _ in every]
    mode = _match_mode(every, _id_maps(store.list_items(pid)))
    entries, used, mapped = [], {}, {}
    for e, data, rid in todo:
        it = _find(here, rid, e["oid"], mode)
        ent = {"id": "o:" + e["oid"], "oid": e["oid"], "title": data["title"], "type": data["type"],
               "key": it["key"] if it else (rid or ""), "data": data}
        if it and it["id"] in used:
            ent.update(kind="blocked", reason="Mehrfach in der Datei, nur das erste Vorkommen zählt")
        elif it:
            used[it["id"]] = True
            mapped[e["oid"]] = it["id"]
            ent.update(item_id=it["id"], version=it["version"], changes=[])
            for f in ("title", "description", "type", "status", "priority", "assignee", "tags"):
                if f not in data:
                    continue
                old, new = it[f], data[f]
                if f == "tags":
                    old, new = _tags(old), _tags(new)
                elif f == "description":
                    nn, oo = file_norm(new).strip(), db_norm(old)
                    if nn in (oo.strip(), _norm_desc(oo)):
                        continue
                else:
                    old, new = (old or "").strip(), (new or "").strip()
                if old != new:
                    ent["changes"].append({"field": f, "label": FIELD_LABELS[f], "old": show(f, old), "new": show(f, new),
                                           "text": f == "description"})
            in_text = {int(x) for x in store.ATT_REF.findall(it["description"] or "")}
            old_imgs = sorted((a["sha1"], a["name"]) for a in atts.get(it["id"], []) if a["id"] not in in_text)
            new_imgs = sorted((s, re.sub(r"^\d+_", "", unquote(p).rsplit("/", 1)[-1])) for p in data["images"]
                              for s in [file_sha(p)] if s)
            if [s for s, _ in old_imgs] != [s for s, _ in new_imgs]:
                ent["changes"].append({"field": "images", "label": "Bilder (nicht im Text)",
                                       "old": ", ".join(n for _, n in old_imgs), "new": ", ".join(n for _, n in new_imgs)})
            if data["type"] == "heading" and it["type"] == "heading" and data.get("level") != it["level"]:
                ent["changes"].append({"field": "level", "label": "Ebene", "old": it["level"], "new": data["level"]})
            for k, v in data["fields"].items():
                if k.startswith("reqif_") or str(it["fields"].get(k, "")) == str(v):
                    continue
                ent["changes"].append({"field": "f:" + k, "label": field_name.get(k, k), "old": it["fields"].get(k, ""), "new": v})
            reason = None
            lk = locks.get(it["id"])
            if ent["changes"] and lk:
                reason = "Wird gerade von %s bearbeitet" % lk["user"]
            elif ent["changes"]:
                try:
                    row = store.get_item_row(it["id"])
                    store._check_text_lock(row, _change_data(ent), cfg)
                    if any(ch["field"] in ("images", "description") for ch in ent["changes"]) and (
                            atts.get(it["id"]) or data["images"] or IMG_FILE.search(data.get("description") or "")):
                        store._check_attach_lock(row, cfg)
                except store.Forbidden as err:
                    reason = str(err).split(": ", 1)[-1]
            ent["kind"] = "blocked" if reason else ("changed" if ent["changes"] else "same")
            if reason:
                ent["reason"] = reason
        elif _find(away, rid, e["oid"], mode):
            other = _find(away, rid, e["oid"], mode)
            ent.update(kind="blocked", key=other["key"],
                       reason="Steht in „%s“ und wird hier nicht doppelt angelegt" % (doc_names.get(other["document_id"]) or "ohne Dokument"))
        else:
            ent["kind"] = "new"
        entries.append(ent)

    removed = [{"id": "d:%d" % i["id"], "kind": "removed", "item_id": i["id"], "version": i["version"], "key": i["key"],
                "title": i["title"], "type": i["type"]} for i in items if i["id"] not in used]
    # Reihenfolge: wie viele vorhandene Elemente stünden laut Datei an anderer Stelle
    pos = {i["id"]: n for n, i in enumerate(items)}
    seq = [pos[mapped[e["oid"]]] for e in entries if e.get("item_id") and e["oid"] in mapped]
    moved = len(seq) - _lis(seq)
    # neue Links dieses Abgleichs; das andere Ende darf auch in einem anderen Dokument des Projekts stehen
    key_of = {e["oid"]: (e["key"] or e["title"]) for e in entries}

    def outside(oid):
        o = parsed["objects"].get(oid)
        rid = next((str(v) for k, v in (o["vals"].items() if o else []) if k.lower().strip() in ID_NAMES and v), "")
        return _find(away, rid, oid, mode)

    links = []
    for s_oid, t_oid, rname in parsed["relations"]:
        if s_oid == t_oid or (s_oid not in key_of and t_oid not in key_of):
            continue
        s_out = None if s_oid in key_of else outside(s_oid)
        t_out = None if t_oid in key_of else outside(t_oid)
        if (s_oid not in key_of and not s_out) or (t_oid not in key_of and not t_out):
            continue
        role = _reqif_role(cfg, rname)
        s_id = s_out["id"] if s_out else mapped.get(s_oid)
        t_id = t_out["id"] if t_out else mapped.get(t_oid)
        if s_id and t_id and store.q1("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?", (s_id, t_id, role)):
            continue
        links.append({"source": s_oid, "target": t_oid, "role": role,
                      "source_id": s_out["id"] if s_out else None, "target_id": t_out["id"] if t_out else None,
                      "label": "%s %s %s" % (s_out["key"] if s_out else key_of[s_oid],
                                             next((r["name"] for r in cfg["link_roles"] if r["id"] == role), role),
                                             t_out["key"] if t_out else key_of[t_oid])})
    return {"document": {"id": did, "name": doc["name"]}, "spec": {"id": spec["id"], "name": spec["name"]},
            "specs": [{"id": s["id"], "name": s["name"], "count": len(s["entries"])} for s in parsed["specs"]],
            "entries": entries, "removed": removed, "moved": moved, "links": links}


def _id_maps(items):
    return ({i["key"].upper(): i for i in items},
            {str(i["fields"]["reqif_id"]): i for i in items if i["fields"].get("reqif_id")},
            {str(i["fields"]["reqif_oid"]): i for i in items if i["fields"].get("reqif_oid")})


def _find(maps, rid, oid, mode):
    """Element zu einem Objekt der Datei. mode "key": zuerst über die Element-ID (eigener Export),
    mode "reqif": zuerst über die beim früheren Import gespeicherte Kennung der Datei."""
    by_key, by_rid, by_oid = maps
    order = (("o", oid), ("r", rid), ("k", rid)) if mode == "reqif" else (("k", rid), ("r", rid), ("o", oid))
    for kind, v in order:
        if v:
            hit = by_key.get(v.upper()) if kind == "k" else by_rid.get(v) if kind == "r" else by_oid.get(v)
            if hit:
                return hit
    return None


def _match_mode(todo, maps):
    """Element-IDs und gespeicherte Datei-Kennungen können sich überschneiden (z. B. gleiches Präfix, beim Import neu
    nummeriert). Gewählt wird die Zuordnung, bei der mehr Titel übereinstimmen."""
    def score(mode):
        return sum(1 for e, data, rid in todo for it in [_find(maps, rid, e["oid"], mode)]
                   if it and it["title"].strip() == (data.get("title") or "").strip())
    return "reqif" if score("reqif") > score("key") else "key"


def _lis(seq):
    """Länge der längsten aufsteigenden Teilfolge (Elemente, die nicht verschoben werden müssen)."""
    import bisect
    tails = []
    for x in seq:
        k = bisect.bisect_left(tails, x)
        tails[k:k + 1] = [x]
    return len(tails)


def _change_data(ent):
    """Nur die geänderten Werte, im Format von update_item."""
    d, data = {}, ent["data"]
    for ch in ent["changes"]:
        f = ch["field"]
        if f == "images":
            continue
        if f.startswith("f:"):
            d.setdefault("fields_patch", {})[f[2:]] = data["fields"][f[2:]]
        else:
            d[f] = data[f]
    return d


def reqif_preview(pid, did, data, user, spec_id=None):
    parsed = parse_reqif(data)
    now = time.time()
    for k in [k for k, v in _pending.items() if v["exp"] < now]:
        del _pending[k]
    res = _reqif_diff(pid, did, parsed, spec_id)
    token = uuid.uuid4().hex
    _pending[token] = {"exp": now + PENDING_TTL, "user_id": user["id"], "pid": pid, "did": did, "parsed": parsed,
                       "spec": res["spec"]["id"], "seen": {e["id"]: (e["kind"], e.get("version"))
                                                           for e in res["entries"] + res["removed"]}}
    while len(_pending) > 20:
        del _pending[min(_pending, key=lambda k: _pending[k]["exp"])]
    res["token"] = token
    for e in res["entries"]:
        data = e.pop("data", None)
        if e["kind"] == "new":
            e["description"] = data.get("description", "")
    return res


def reqif_apply(token, d, user):
    """Übernimmt die ausgewählten Einträge einer Vorschau in einer Transaktion."""
    pend = _pending.get(token)
    if not pend or pend["user_id"] != user["id"]:
        raise BadRequest("Die Vorschau ist abgelaufen. Bitte die Datei erneut prüfen.")
    pid, did = pend["pid"], pend["did"]
    res = _reqif_diff(pid, did, pend["parsed"], pend["spec"])
    selected = set(d.get("selected") or [])
    by_id = {e["id"]: e for e in res["entries"] + res["removed"]}
    for sid in selected:
        e = by_id.get(sid)
        if not e or (e["kind"], e.get("version")) != pend["seen"].get(sid) or e["kind"] in ("same", "blocked"):
            raise store.Conflict("Das Dokument wurde seit der Prüfung geändert. Bitte die Datei erneut prüfen.")
    out = {"updated": 0, "created": 0, "removed": 0, "links": 0, "moved": 0, "trash_id": None, "baseline": None}
    with store.tx() as c:
        if d.get("baseline"):
            out["baseline"] = store.create_baseline(did, {"name": "Vor ReqIF-Import " + store.now_iso()[:16].replace("T", " ")}, user, c)["name"]
        mapped = {e["oid"]: e["item_id"] for e in res["entries"] if e.get("item_id")}
        for e in res["entries"]:
            if e["id"] not in selected:
                continue
            files = pend["parsed"].get("files") or {}
            if e["kind"] == "changed":
                ch = _change_data(e)
                if any(x["field"] in ("images", "description") for x in e["changes"]):
                    desc = _store_images(c, e["item_id"], e["data"].get("description"), e["data"]["images"], files, user, True)
                    if "description" in ch:
                        ch["description"] = desc
                store.update_item(e["item_id"], dict(ch, version=e["version"]), user, c)
                out["updated"] += 1
            elif e["kind"] == "new":
                data = dict(e["data"], document_id=did, after="end")
                iid = mapped[e["oid"]] = store.create_item(pid, data, user, c, notify=False)["id"]
                if files:
                    desc = _store_images(c, iid, data.get("description"), data["images"], files, user, False)
                    if desc != (data.get("description") or ""):
                        c.execute("UPDATE items SET description=? WHERE id=?", (desc, iid))
                out["created"] += 1
        gone = [e["item_id"] for e in res["removed"] if e["id"] in selected]
        if gone:
            out["trash_id"], _ = store.delete_rows(c, gone, user)
            out["removed"] = len(gone)
        # Reihenfolge
        current = [r[0] for r in c.execute("SELECT id FROM items WHERE document_id=? ORDER BY sort, id", (did,))]
        file_ids = [mapped[e["oid"]] for e in res["entries"] if e["oid"] in mapped and mapped[e["oid"]] in current]
        new_ids = {mapped[e["oid"]] for e in res["entries"] if e["kind"] == "new" and e["oid"] in mapped}
        if d.get("order"):
            order, placed = list(file_ids), set(file_ids)
            last = None
            for iid in current:  # nicht in der Datei: hinter den bisherigen Vorgänger
                if iid in placed:
                    last = iid
                    continue
                at = order.index(last) + 1 if last is not None else 0
                order.insert(at, iid)
                placed.add(iid)
                last = iid
        else:
            order = [i for i in current if i not in new_ids]
            prev = None
            for iid in file_ids:  # neue hinter ihren Vorgänger aus der Datei
                if iid in new_ids:
                    order.insert(order.index(prev) + 1 if prev in order else 0, iid)
                prev = iid
        if order != current:
            before = {iid: n for n, iid in enumerate(current)}
            known = [before[iid] for iid in order if iid not in new_ids]
            out["moved"] = len(known) - _lis(known)  # tatsächlich verschobene, nicht nur neu nummerierte
            c.executemany("UPDATE items SET sort=? WHERE id=?", [(n, iid) for n, iid in enumerate(order)])
        if d.get("links"):
            for l in res["links"]:
                s_id, t_id = l.get("source_id") or mapped.get(l["source"]), l.get("target_id") or mapped.get(l["target"])
                if s_id and t_id and not c.execute("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?",
                                                   (s_id, t_id, l["role"])).fetchone():
                    store.create_link(s_id, t_id, l["role"], user, c)
                    out["links"] += 1
    _pending.pop(token, None)
    store.note_change(pid, "import", 0, store.uname(user), did)
    return out


# --------------------------------------------------------------------------
# HTML & Markdown (Dokumentexport)
# --------------------------------------------------------------------------

EXPORT_CSS = """
body{font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#1e293b;max-width:900px;margin:40px auto;padding:0 24px;line-height:1.5}
h1.doc{font-size:28px;margin-bottom:4px}.sub{color:#64748b;margin-bottom:30px}
.toc{border:1px solid #e2e8f0;padding:12px 20px;border-radius:6px;margin-bottom:30px;page-break-after:always}
.toc a{color:#1e293b;text-decoration:none}.toc div{padding:2px 0}
.item{border-left:3px solid #2563eb;padding:6px 14px;margin:12px 0;page-break-inside:avoid}
.item .hd{font-weight:600}.key{font-family:Consolas,monospace;font-size:12px;color:#2563eb;margin-right:6px}
.meta{font-size:12px;color:#64748b;margin:2px 0 6px}.meta span{margin-right:12px}
.links{font-size:12px;color:#475569;margin-top:6px}
table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #cbd5e1;padding:4px 8px;font-size:13px}
pre{background:#f1f5f9;padding:8px;border-radius:4px;overflow:auto}
img{max-width:100%;height:auto}.atts img{max-height:220px;margin:6px 8px 0 0;border:1px solid #e2e8f0;border-radius:4px}
code{background:#f1f5f9;padding:1px 4px;border-radius:3px}
blockquote{border-left:3px solid #cbd5e1;margin:6px 0;padding-left:10px;color:#475569}
.fields{font-size:12px;margin-top:6px}.fields b{color:#475569}
@media print{body{margin:0;max-width:none}.item{border-left-width:2px}}
"""


def _doc_context(did):
    d = store.get_document(did)
    p = store.get_project(d["project_id"])
    items = store.list_items(p["id"], did)
    ids = [i["id"] for i in items]
    links = {}
    if ids:
        rows = store.q(
            """SELECT l.source_id, l.role, t.key, t.title FROM links l JOIN items t ON t.id=l.target_id
               WHERE l.source_id IN (SELECT id FROM items WHERE document_id=?) ORDER BY l.role, t.num""", (did,))
        for r in rows:
            links.setdefault(r["source_id"], []).append(r)
    return d, p, items, links


def export_document_html(did, auto_print=False):
    d, p, items, links = _doc_context(did)
    cfg = p["config"]
    atts, cache = _atts_by_item(p["id"]), {}
    nums = outline_numbers(items)
    colors = {t["id"]: t.get("color") or "#2563eb" for t in cfg["types"]}
    e = html.escape
    o = ['<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>'
         % (e(d["name"]), EXPORT_CSS)]
    o.append('<h1 class="doc">%s</h1><div class="sub">%s · %s · Stand %s · Status: %s</div>'
             % (e(d["name"]), e(p["name"]), e(p["key"]), e(time.strftime("%d.%m.%Y %H:%M")), e(d["status"])))
    if d["description"]:
        o.append("<div>%s</div>" % md_to_html(d["description"], True))
    heads = [i for i in items if i["type"] == "heading"]
    if heads:
        o.append('<div class="toc"><b>Inhalt</b>')
        for h in heads:
            o.append('<div style="padding-left:%dpx"><a href="#%s">%s %s</a></div>'
                     % ((h["level"] - 1) * 18, e(h["key"]), nums[h["id"]], e(h["title"])))
        o.append("</div>")
    for it in items:
        if it["type"] == "heading":
            lv = min(6, it["level"] + 1)
            o.append('<h%d id="%s">%s %s</h%d>' % (lv, e(it["key"]), nums[it["id"]], e(it["title"]), lv))
            if it["description"]:
                o.append(md_to_html(it["description"], True))
            continue
        o.append('<div class="item" id="%s" style="border-left-color:%s">' % (e(it["key"]), e(colors.get(it["type"], "#2563eb"))))
        o.append('<div class="hd"><span class="key">%s</span>%s</div>' % (e(it["key"]), e(it["title"])))
        meta = [name_of(cfg["types"], it["type"])]
        if it["status"]:
            meta.append("Status: " + name_of(cfg["statuses"], it["status"]))
        if it["priority"]:
            meta.append("Priorität: " + name_of(cfg["priorities"], it["priority"]))
        if it["assignee"]:
            meta.append("Zuständig: " + it["assignee"])
        o.append('<div class="meta">%s</div>' % "".join("<span>%s</span>" % e(m) for m in meta))
        o.append(md_to_html(it["description"], True))
        extra = _unreferenced(it, atts)
        if extra:
            o.append('<div class="atts">%s</div>' % "".join('<img alt=%s src="anhang:%d"/>' % (quoteattr(a["name"]), a["id"]) for a in extra))
        fl = [(f.get("name") or f["id"], it["fields"].get(f["id"])) for f in cfg.get("fields", []) if it["fields"].get(f["id"])]
        if fl:
            o.append('<div class="fields">%s</div>' % "<br/>".join("<b>%s:</b> %s" % (e(k), e(str(v))) for k, v in fl))
        if links.get(it["id"]):
            o.append('<div class="links">%s</div>' % " · ".join(
                "%s <b>%s</b> %s" % (e(name_of(cfg["link_roles"], l["role"])), e(l["key"]), e(l["title"]))
                for l in links[it["id"]]))
        o.append("</div>")
    if auto_print:
        o.append("<script>window.onload=function(){window.print()}</script>")
    o.append("</body></html>")
    return _embed_images("".join(o), cache)


def export_document_md(did):
    d, p, items, links = _doc_context(did)
    cfg = p["config"]
    atts, cache = _atts_by_item(p["id"]), {}

    def img(t):  # eigene Bilder einbetten, damit die Datei für sich allein lesbar ist
        return store.ATT_REF.sub(lambda m: "(%s)" % (_data_uri(int(m.group(1)), cache) or m.group(0)[1:-1]), t)
    nums = outline_numbers(items)
    o = ["# %s" % d["name"], "", "*%s (%s) – Stand %s*" % (p["name"], p["key"], time.strftime("%d.%m.%Y")), ""]
    if d["description"]:
        o += [d["description"], ""]
    for it in items:
        if it["type"] == "heading":
            o += ["%s %s %s" % ("#" * min(6, it["level"] + 1), nums[it["id"]], it["title"]), ""]
            if it["description"]:
                o += [it["description"], ""]
            continue
        o.append("**%s** – %s" % (it["key"], it["title"]))
        meta = [name_of(cfg["types"], it["type"])]
        if it["status"]:
            meta.append("Status: " + name_of(cfg["statuses"], it["status"]))
        if it["priority"]:
            meta.append("Priorität: " + name_of(cfg["priorities"], it["priority"]))
        o += ["", "_%s_" % " · ".join(meta), ""]
        if it["description"]:
            o += [img(it["description"]), ""]
        for a in _unreferenced(it, atts):
            o += ["![%s](%s)" % (a["name"], _data_uri(a["id"], cache) or "anhang:%d" % a["id"]), ""]
        if links.get(it["id"]):
            o += ["> " + "; ".join("%s %s" % (name_of(cfg["link_roles"], l["role"]), l["key"]) for l in links[it["id"]]), ""]
    return "\n".join(o)


# --------------------------------------------------------------------------
# Demo-Projekt
# --------------------------------------------------------------------------


def create_demo_project(user):
    p = store.create_project({"key": "DEMO", "name": "Demo: Smart-Home-Zentrale",
                              "description": "Beispielprojekt mit Anforderungen, Testfällen und Traceability."}, user)
    pid = p["id"]
    with store.tx() as c:
        sys_doc = _new_document(c, pid, "Systemanforderungen", user, "Anforderungen an die Smart-Home-Zentrale.")
        test_doc = _new_document(c, pid, "Testspezifikation", user, "Systemtests.")
        ids = {}

        def add(tag, doc, typ, title, desc="", level=1, status="draft", prio="", fields=None):
            it = store.create_item(pid, {"document_id": doc, "type": typ, "title": title, "description": desc,
                                         "level": level, "status": status, "priority": prio,
                                         "fields": fields or {}}, user, c, notify=False)
            ids[tag] = it["id"]

        add("h1", sys_doc, "heading", "Einleitung")
        add("i1", sys_doc, "info", "Zweck des Dokuments",
            "Dieses Dokument beschreibt die **Systemanforderungen** der Smart-Home-Zentrale.")
        add("h2", sys_doc, "heading", "Funktionale Anforderungen")
        add("h21", sys_doc, "heading", "Gerätesteuerung", level=2)
        add("r1", sys_doc, "requirement", "Geräte einschalten",
            "Das System **muss** es dem Benutzer ermöglichen, angebundene Geräte über die Web-Oberfläche ein- und auszuschalten.",
            status="approved", prio="high", fields={"req_kind": "Funktional", "verification": "Test", "rationale": "Kernfunktion"})
        add("r2", sys_doc, "requirement", "Reaktionszeit",
            "Ein Schaltbefehl muss innerhalb von **500 ms** am Gerät ausgeführt werden.\n\n| Last | max. Zeit |\n|---|---|\n| normal | 500 ms |\n| hoch | 1000 ms |",
            status="approved", prio="critical", fields={"req_kind": "Qualität", "verification": "Test"})
        add("r3", sys_doc, "requirement", "Zeitpläne",
            "Der Benutzer soll Zeitpläne für Geräte anlegen können:\n- täglich\n- wöchentlich\n- einmalig",
            status="in_review", prio="medium", fields={"req_kind": "Funktional", "verification": "Demonstration"})
        add("h22", sys_doc, "heading", "Benutzerverwaltung", level=2)
        add("r4", sys_doc, "requirement", "Anmeldung",
            "Der Zugriff auf die Oberfläche muss durch Benutzername und Passwort geschützt sein.",
            status="implemented", prio="high", fields={"req_kind": "Funktional", "verification": "Inspektion"})
        add("r5", sys_doc, "requirement", "Rollen", "Es soll die Rollen *Administrator* und *Bewohner* geben.",
            status="draft", prio="low")
        add("h3", sys_doc, "heading", "Nicht-funktionale Anforderungen")
        add("r6", sys_doc, "requirement", "Verfügbarkeit", "Die Zentrale muss eine Verfügbarkeit von 99,5 % erreichen.",
            status="approved", prio="medium", fields={"req_kind": "Qualität", "verification": "Analyse"})
        add("s1", sys_doc, "specification", "Schaltbefehl über MQTT",
            "Schaltbefehle werden als MQTT-Nachricht auf `home/<geraet>/set` publiziert.", status="draft")
        add("k1", sys_doc, "risk", "Ausfall der Funkverbindung",
            "Bei Ausfall der Funkverbindung können Geräte nicht geschaltet werden.", status="in_review", prio="high")
        add("th1", test_doc, "heading", "Systemtests")
        add("t1", test_doc, "test_case", "Gerät ein-/ausschalten",
            "1. Gerät in der Oberfläche auswählen\n2. Einschalten klicken\n3. Zustand am Gerät prüfen", status="verified")
        add("t2", test_doc, "test_case", "Reaktionszeit messen",
            "Zeit zwischen Klick und Schaltvorgang 100x messen; Maximum < 500 ms.", status="approved")
        add("t3", test_doc, "test_case", "Login mit falschem Passwort",
            "Anmeldung mit falschem Passwort muss abgelehnt werden.", status="draft")
        for s, t, r in (("t1", "r1", "verifies"), ("t2", "r2", "verifies"), ("t3", "r4", "verifies"),
                        ("s1", "r1", "refines"), ("r2", "r1", "depends_on"), ("r6", "k1", "mitigates"),
                        ("r5", "r4", "parent")):
            store.create_link(ids[s], ids[t], r, user, c)
    return p
