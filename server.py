#!/usr/bin/env python3
"""ReqDesk - schlankes Requirements-Management für den privaten Einsatz.

Start:  python3 server.py --host 0.0.0.0 --port 8080 --data ./data
Benötigt nur die Python-Standardbibliothek (>= 3.9).
"""
import argparse
import getpass
import gzip
import json
import mimetypes
import os
import re
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import diagram
import exchange
import store
from store import ApiError, BadRequest, Forbidden, NotFound, Unauthorized

VERSION = "1.0.0"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
# Debian kennt diese Endungen je nach Version nicht
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/x-icon", ".ico")
COOKIE = "rd_session"
MAX_BODY = 64 * 1024 * 1024
VERBOSE = False
SECURE_COOKIE = False

# --------------------------------------------------------------------------
# Routing
# --------------------------------------------------------------------------

ROUTES = []


def route(method, pattern, auth=True, admin=False):
    rx = re.compile("^" + pattern + "$")

    def deco(fn):
        ROUTES.append((method, rx, fn, auth, admin))
        return fn

    return deco


class Response:
    def __init__(self, body, content_type="application/json", status=200, headers=None, filename=None):
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")
        self.content_type = content_type
        self.status = status
        self.headers = headers or {}
        if filename:
            self.headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(filename)


class Request:
    def __init__(self, handler, method, path, query, body, user, token):
        self.handler = handler
        self.method = method
        self.path = path
        self.query = {k: v[0] for k, v in query.items()}
        self.body = body
        self.user = user
        self.token = token
        self._json = None

    @property
    def json(self):
        if self._json is None:
            if not self.body:
                self._json = {}
            else:
                try:
                    self._json = json.loads(self.body.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    raise BadRequest("Ungültiges JSON")
                if not isinstance(self._json, dict):
                    raise BadRequest("JSON-Objekt erwartet")
        return self._json

    def qint(self, name, default=None):
        v = self.query.get(name)
        if v in (None, "", "null"):
            return default
        try:
            return int(v)
        except ValueError:
            raise BadRequest("Parameter %s muss eine Zahl sein" % name)


def safe_name(s):
    s = re.sub(r"[^\w\-. ]+", "_", s or "export", flags=re.UNICODE).strip() or "export"
    return s[:80]


# --------------------------------------------------------------------------
# API: Setup, Auth, Benutzer
# --------------------------------------------------------------------------


@route("GET", "/api/status", auth=False)
def api_status(req):
    return {"version": VERSION, "needs_setup": store.user_count() == 0,
            "user": req.user}


@route("POST", "/api/setup", auth=False)
def api_setup(req):
    if store.user_count() > 0:
        raise Forbidden("Einrichtung bereits abgeschlossen")
    d = req.json
    store.create_user(d.get("username"), d.get("password"), d.get("display_name") or "", True)
    token, user = store.login(d.get("username"), d.get("password"))
    if d.get("demo"):
        exchange.create_demo_project(user)
    return session_response(token, user)


def session_response(token, user):
    cookie = "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d" % (COOKIE, token, 30 * 86400)
    if SECURE_COOKIE:
        cookie += "; Secure"
    return Response(json.dumps({"user": user}), headers={"Set-Cookie": cookie})


@route("POST", "/api/login", auth=False)
def api_login(req):
    d = req.json
    token, user = store.login(d.get("username"), d.get("password"))
    return session_response(token, user)


@route("POST", "/api/logout", auth=False)
def api_logout(req):
    if req.token:
        store.logout(req.token)
    return Response(json.dumps({"ok": True}),
                    headers={"Set-Cookie": "%s=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0" % COOKIE})


@route("POST", "/api/diagram")
def api_diagram(req):
    try:
        return {"svg": diagram.render(str(req.json.get("source") or ""))}
    except diagram.DiagramError as e:
        return {"error": str(e)}


@route("GET", "/api/me")
def api_me(req):
    return req.user


@route("PUT", "/api/me")
def api_me_update(req):
    d = req.json
    data = {}
    if "display_name" in d:
        data["display_name"] = d["display_name"]
    if d.get("password"):
        r = store.q1("SELECT pw_hash FROM users WHERE id=?", (req.user["id"],))
        if not store.verify_password(d.get("old_password") or "", r["pw_hash"]):
            raise BadRequest("Aktuelles Passwort ist falsch")
        data["password"] = d["password"]
    return store.update_user(req.user["id"], data, req.user)


@route("GET", "/api/users")
def api_users(req):
    return store.list_users()


@route("POST", "/api/users", admin=True)
def api_user_create(req):
    d = req.json
    return store.create_user(d.get("username"), d.get("password"), d.get("display_name") or "", bool(d.get("is_admin")))


@route("PUT", r"/api/users/(\d+)", admin=True)
def api_user_update(req, uid):
    return store.update_user(int(uid), req.json, req.user)


@route("DELETE", r"/api/users/(\d+)", admin=True)
def api_user_delete(req, uid):
    store.delete_user(int(uid), req.user)
    return {"ok": True}


@route("GET", "/api/admin/backup", admin=True)
def api_backup(req):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        store.backup_to(path)
        with open(path, "rb") as f:
            data = f.read()
    finally:
        os.unlink(path)
    return Response(data, "application/octet-stream",
                    filename="reqdesk-backup-%s.db" % time.strftime("%Y%m%d-%H%M%S"))


# --------------------------------------------------------------------------
# API: Projekte
# --------------------------------------------------------------------------


@route("GET", "/api/projects")
def api_projects(req):
    return store.list_projects()


@route("POST", "/api/projects")
def api_project_create(req):
    return store.create_project(req.json, req.user)


@route("POST", "/api/projects/import")
def api_project_import(req):
    """Importiert einen JSON-Export als neues Projekt."""
    return exchange.import_project_json(req.body, req.user, req.query.get("key"), req.query.get("name"))


@route("GET", r"/api/projects/(\d+)")
def api_project(req, pid):
    return store.get_project(int(pid))


@route("PUT", r"/api/projects/(\d+)")
def api_project_update(req, pid):
    return store.update_project(int(pid), req.json, req.user)


@route("DELETE", r"/api/projects/(\d+)", admin=True)
def api_project_delete(req, pid):
    store.delete_project(int(pid))
    return {"ok": True}


@route("GET", r"/api/projects/(\d+)/items")
def api_project_items(req, pid):
    pid = int(pid)
    store.get_project(pid)
    return {"items": store.list_items(pid), "links": store.project_links(pid),
            "attachments": store.list_attachments(pid), "seq": store.current_seq()}


@route("POST", r"/api/projects/(\d+)/items")
def api_item_create(req, pid):
    return store.create_item(int(pid), req.json, req.user)


@route("GET", r"/api/projects/(\d+)/stats")
def api_stats(req, pid):
    return store.stats(int(pid))


@route("GET", r"/api/projects/(\d+)/changes")
def api_changes(req, pid):
    seq, changes, reset = store.changes_since(int(pid), req.qint("since", 0))
    return {"seq": seq, "changes": changes, "reset": reset, "locks": store.active_locks()}


@route("GET", r"/api/projects/(\d+)/export")
def api_project_export(req, pid):
    pid = int(pid)
    p = store.get_project(pid)
    fmt = req.query.get("format", "json")
    base = safe_name("%s_%s" % (p["key"], time.strftime("%Y%m%d")))
    if fmt == "json":
        return Response(exchange.export_project_json(pid), "application/json", filename=base + ".json")
    if fmt == "csv":
        return Response(exchange.export_csv(pid, None, req.query.get("sep", ";")), "text/csv; charset=utf-8",
                        filename=base + ".csv")
    if fmt == "reqif":
        data, ext, mime = exchange.export_reqif_package(pid, None)
        return Response(data, mime, filename=base + "." + ext)
    raise BadRequest("Unbekanntes Format")


@route("POST", r"/api/projects/(\d+)/import")
def api_project_import_into(req, pid):
    pid = int(pid)
    store.get_project(pid)
    fmt = req.query.get("format", "")
    doc_id = req.qint("document_id")
    if fmt == "csv":
        return exchange.import_csv(pid, doc_id, req.body, req.user, req.query.get("new_document"))
    if fmt == "reqif" and doc_id:
        return exchange.reqif_preview(pid, doc_id, req.body, req.user, req.query.get("spec"))
    if fmt == "reqif":
        return exchange.import_reqif(pid, req.body, req.user)
    if fmt == "json":
        return exchange.import_json_into(pid, req.body, req.user)
    raise BadRequest("Unbekanntes Format")


@route("POST", r"/api/reqif/([0-9a-f]{32})/apply")
def api_reqif_apply(req, token):
    return exchange.reqif_apply(token, req.json, req.user)


@route("GET", r"/api/projects/(\d+)/history")
def api_project_history(req, pid):
    rows = store.q("SELECT * FROM history WHERE project_id=? ORDER BY id DESC LIMIT ?",
                   (int(pid), min(req.qint("limit", 100), 1000)))
    out = []
    for r in rows:
        d = dict(r)
        d["changes"] = json.loads(d["changes"])
        out.append(d)
    return out


# --------------------------------------------------------------------------
# API: Dokumente
# --------------------------------------------------------------------------


@route("GET", r"/api/projects/(\d+)/documents")
def api_documents(req, pid):
    return store.list_documents(int(pid))


@route("POST", r"/api/projects/(\d+)/documents")
def api_document_create(req, pid):
    return store.create_document(int(pid), req.json, req.user)


@route("GET", r"/api/documents/(\d+)")
def api_document(req, did):
    d = store.get_document(int(did))
    d["items"] = store.list_items(d["project_id"], d["id"])
    return d


@route("PUT", r"/api/documents/(\d+)")
def api_document_update(req, did):
    return store.update_document(int(did), req.json, req.user)


@route("DELETE", r"/api/documents/(\d+)")
def api_document_delete(req, did):
    return {"ok": True, "trash_id": store.delete_document(int(did), req.user, req.query.get("keep_items") != "1")}


@route("GET", r"/api/documents/(\d+)/export")
def api_document_export(req, did):
    d = store.get_document(int(did))
    p = store.get_project(d["project_id"])
    fmt = req.query.get("format", "html")
    base = safe_name("%s_%s" % (p["key"], d["name"]))
    if fmt == "html":
        return Response(exchange.export_document_html(d["id"]), "text/html; charset=utf-8", filename=base + ".html")
    if fmt == "md":
        return Response(exchange.export_document_md(d["id"]), "text/markdown; charset=utf-8", filename=base + ".md")
    if fmt == "csv":
        return Response(exchange.export_csv(p["id"], d["id"], req.query.get("sep", ";")),
                        "text/csv; charset=utf-8", filename=base + ".csv")
    if fmt == "reqif":
        data, ext, mime = exchange.export_reqif_package(p["id"], d["id"])
        return Response(data, mime, filename=base + "." + ext)
    if fmt == "print":
        return Response(exchange.export_document_html(d["id"], auto_print=True), "text/html; charset=utf-8")
    raise BadRequest("Unbekanntes Format")


@route("GET", r"/api/documents/(\d+)/baselines")
def api_baselines(req, did):
    return store.list_baselines(int(did))


@route("POST", r"/api/documents/(\d+)/baselines")
def api_baseline_create(req, did):
    return store.create_baseline(int(did), req.json, req.user)


@route("GET", r"/api/baselines/(\d+)")
def api_baseline(req, bid):
    return store.get_baseline(int(bid))


@route("DELETE", r"/api/baselines/(\d+)")
def api_baseline_delete(req, bid):
    store.delete_baseline(int(bid))
    return {"ok": True}


# --------------------------------------------------------------------------
# API: Work Items
# --------------------------------------------------------------------------


@route("GET", r"/api/items/search")
def api_item_search(req):
    return store.search_items(req.query.get("q", ""), min(req.qint("limit", 20), 100), req.qint("project_id"))


@route("GET", r"/api/items/by-key/([\w\-]+)")
def api_item_by_key(req, key):
    it = store.find_item_by_key(key)
    if not it:
        raise NotFound("Element %s nicht gefunden" % key)
    return it


@route("GET", r"/api/items/(\d+)")
def api_item(req, iid):
    return store.item_detail(int(iid))


@route("PUT", r"/api/items/(\d+)")
def api_item_update(req, iid):
    return store.update_item(int(iid), req.json, req.user)


@route("DELETE", r"/api/items/(\d+)")
def api_item_delete(req, iid):
    return {"ok": True, "trash_id": store.delete_items([iid], req.user)}


@route("GET", r"/api/items/(\d+)/versions/(\d+)")
def api_item_version(req, iid, hid):
    return store.item_version(int(iid), int(hid))


@route("POST", r"/api/items/(\d+)/versions/(\d+)/restore")
def api_item_version_restore(req, iid, hid):
    return store.restore_version(int(iid), int(hid), req.user, req.json.get("version"))


@route("GET", r"/api/items/(\d+)/attachments")
def api_attachments(req, iid):
    store.get_item_row(int(iid))
    return store.list_attachments(item_id=int(iid))


@route("POST", r"/api/items/(\d+)/attachments")
def api_attachment_add(req, iid):
    """Rohdaten im Body, Dateiname als Parameter ?name=…"""
    return store.add_attachment(int(iid), req.query.get("name", ""), req.body, req.user)


@route("POST", r"/api/items/(\d+)/attachments/copy")
def api_attachment_copy(req, iid):
    return store.copy_attachments(int(req.json.get("from") or 0), int(iid), req.user)


@route("GET", r"/api/attachments/(\d+)")
def api_attachment(req, aid):
    a = store.get_attachment(int(aid))
    # Bild-IDs werden nie wiederverwendet: der Browser darf es dauerhaft zwischenspeichern
    h = {"Cache-Control": "private, max-age=31536000, immutable",
         "Content-Security-Policy": "default-src 'none'; sandbox"}
    if req.query.get("download"):
        h["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(a["name"])
    return Response(bytes(a["data"]), a["mime"], headers=h)


@route("DELETE", r"/api/attachments/(\d+)")
def api_attachment_delete(req, aid):
    store.delete_attachment(int(aid), req.user)
    return {"ok": True}


@route("GET", r"/api/projects/(\d+)/trash")
def api_trash(req, pid):
    return store.list_trash(int(pid))


@route("DELETE", r"/api/projects/(\d+)/trash", admin=True)
def api_trash_empty(req, pid):
    return {"ok": True, "count": store.purge_trash(pid=int(pid))}


@route("POST", r"/api/trash/(\d+)/restore")
def api_trash_restore(req, tid):
    return store.restore_trash(int(tid), req.user)


@route("DELETE", r"/api/trash/(\d+)", admin=True)
def api_trash_purge(req, tid):
    return {"ok": True, "count": store.purge_trash(tid=int(tid))}


@route("GET", r"/api/projects/(\d+)/views")
def api_views(req, pid):
    return store.list_views(int(pid))


@route("POST", r"/api/projects/(\d+)/views")
def api_view_create(req, pid):
    return store.save_view(req.json, req.user, pid=int(pid))


@route("PUT", r"/api/views/(\d+)")
def api_view_update(req, vid):
    return store.save_view(req.json, req.user, vid=int(vid))


@route("DELETE", r"/api/views/(\d+)")
def api_view_delete(req, vid):
    store.delete_view(int(vid), req.user)
    return {"ok": True}


@route("POST", r"/api/items/move")
def api_items_move(req):
    d = req.json
    store.move_items(d.get("ids") or [], d.get("document_id"), d.get("after"), req.user)
    return {"ok": True}


@route("POST", r"/api/items/bulk")
def api_items_bulk(req):
    d = req.json
    ids = d.get("ids") or []
    if d.get("action") == "delete":
        return {"ok": True, "trash_id": store.delete_items(ids, req.user), "count": len(ids)}
    return store.bulk_update(ids, d.get("set") or {}, req.user)


@route("POST", r"/api/items/(\d+)/lock")
def api_item_lock(req, iid):
    store.get_item_row(int(iid))
    ok, lk = store.lock_acquire(int(iid), req.user)
    return {"ok": ok, "lock": lk}


@route("DELETE", r"/api/items/(\d+)/lock")
def api_item_unlock(req, iid):
    store.lock_release(int(iid), req.user)
    return {"ok": True}


@route("POST", r"/api/items/(\d+)/comments")
def api_comment_create(req, iid):
    return store.add_comment(int(iid), req.json.get("text"), req.user)


@route("DELETE", r"/api/comments/(\d+)")
def api_comment_delete(req, cid):
    store.delete_comment(int(cid), req.user)
    return {"ok": True}


@route("POST", r"/api/links")
def api_link_create(req):
    d = req.json
    target = d.get("target_id")
    if not target and d.get("target_key"):
        it = store.find_item_by_key(d["target_key"])
        if not it:
            raise NotFound("Element %s nicht gefunden" % d["target_key"])
        target = it["id"]
    res = store.create_link(d.get("source_id"), target, d.get("role"), req.user)
    res.pop("_pid", None)
    res.pop("_tpid", None)
    return res


@route("DELETE", r"/api/links/(\d+)")
def api_link_delete(req, lid):
    store.delete_link(int(lid), req.user)
    return {"ok": True}


@route("POST", r"/api/links/(\d+)/clear-suspect")
def api_link_clear(req, lid):
    store.clear_suspect(int(lid), req.user)
    return {"ok": True}


# --------------------------------------------------------------------------
# HTTP-Handler
# --------------------------------------------------------------------------

_static_cache = {}
_static_lock = threading.Lock()
COMPRESSIBLE = ("text/", "application/javascript", "application/json", "image/svg+xml", "application/xml")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # Kopfzeilen und Inhalt gehen getrennt raus; ohne TCP_NODELAY wartet der Inhalt im Netz
    # auf die Empfangsbestätigung der Kopfzeilen (40-200 ms je Anfrage, lokal nicht sichtbar)
    disable_nagle_algorithm = True
    server_version = "ReqDesk/" + VERSION
    sys_version = ""

    def log_message(self, fmt, *args):
        if VERBOSE:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET", head=True)

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")

    # -- Hilfsfunktionen ---------------------------------------------------

    def _accepts_gzip(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "")

    def send(self, status, body, content_type, headers=None, head=False, compress=True):
        if compress and len(body) > 1024 and self._accepts_gzip() and content_type.startswith(COMPRESSIBLE):
            body = gzip.compress(body, 5)
            headers = dict(headers or {})
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def send_json(self, status, obj, headers=None):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        h = {"Cache-Control": "no-store"}
        h.update(headers or {})
        self.send(status, body, "application/json; charset=utf-8", h)

    def cookie_token(self):
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    # -- Verteilung -------------------------------------------------------

    def dispatch(self, method, head=False):
        try:
            url = urlparse(self.path)
            path = url.path
            if path.startswith("/api/"):
                self.handle_api(method, path, parse_qs(url.query))
            elif method == "GET":
                self.handle_static(path, head)
            else:
                self.send_json(405, {"error": "Methode nicht erlaubt"})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def handle_api(self, method, path, query):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise BadRequest("Anfrage zu groß")
            body = self.rfile.read(length) if length else b""
            token = self.cookie_token()
            user = store.session_user(token)
            for m, rx, fn, auth, admin in ROUTES:
                if m != method:
                    continue
                mt = rx.match(path)
                if not mt:
                    continue
                if method != "GET" and self.headers.get("X-ReqDesk") != "1":
                    raise Forbidden("Fehlender X-ReqDesk-Header (CSRF-Schutz)")
                if auth and not user:
                    raise Unauthorized("Bitte anmelden")
                if admin and not user["is_admin"]:
                    raise Forbidden("Nur für Administratoren")
                res = fn(Request(self, method, path, query, body, user, token), *mt.groups())
                if isinstance(res, Response):
                    h = {"Cache-Control": "no-store"}
                    h.update(res.headers)
                    self.send(res.status, res.body, res.content_type, h)
                else:
                    self.send_json(200, res)
                return
            raise NotFound("Unbekannter Endpunkt")
        except ApiError as e:
            payload = {"error": e.message}
            if e.payload:
                payload.update(e.payload)
            self.send_json(e.status, payload)
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception as e:  # noqa
            traceback.print_exc()
            self.send_json(500, {"error": "Interner Fehler: %s" % e})

    def handle_static(self, path, head):
        if path in ("", "/") or not os.path.splitext(path)[1]:
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC_DIR, path.lstrip("/")))
        if not full.startswith(STATIC_DIR + os.sep) or not os.path.isfile(full):
            self.send(404, b"Not found", "text/plain")
            return
        st = os.stat(full)
        etag = '"%x-%x"' % (int(st.st_mtime), st.st_size)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        gz = self._accepts_gzip() and ctype.startswith(COMPRESSIBLE)
        key = (full, etag, gz)
        with _static_lock:
            body = _static_cache.get(key)
        if body is None:
            with open(full, "rb") as f:
                body = f.read()
            if gz:
                body = gzip.compress(body, 9)
            with _static_lock:
                _static_cache[key] = body
        headers = {"ETag": etag, "Cache-Control": "no-cache"}
        if gz:
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
        if path == "/index.html":
            headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; frame-ancestors 'self'")
        self.send(200, body, ctype, headers, head=head, compress=False)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


# --------------------------------------------------------------------------
# Kommandozeile
# --------------------------------------------------------------------------


def main():
    global VERBOSE, SECURE_COOKIE
    ap = argparse.ArgumentParser(description="ReqDesk Requirements-Management")
    ap.add_argument("--host", default=os.environ.get("REQDESK_HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("REQDESK_PORT", "8080")))
    ap.add_argument("--data", default=os.environ.get("REQDESK_DATA", os.path.join(BASE_DIR, "data")),
                    help="Verzeichnis für die Datenbank")
    ap.add_argument("--verbose", action="store_true", help="Zugriffe protokollieren")
    ap.add_argument("--secure-cookie", action="store_true", help="Cookie nur über HTTPS (hinter Reverse-Proxy)")
    ap.add_argument("--set-password", metavar="BENUTZER", help="Passwort setzen bzw. Admin anlegen und beenden")
    ap.add_argument("--backup", metavar="DATEI", help="Datenbanksicherung schreiben und beenden")
    args = ap.parse_args()
    VERBOSE = args.verbose
    SECURE_COOKIE = args.secure_cookie or os.environ.get("REQDESK_SECURE_COOKIE") == "1"

    os.makedirs(args.data, exist_ok=True)
    store.init(os.path.join(args.data, "reqdesk.db"))

    if args.backup:
        store.backup_to(args.backup)
        print("Sicherung geschrieben:", args.backup)
        return
    if args.set_password:
        pw = getpass.getpass("Neues Passwort für %s: " % args.set_password)
        r = store.q1("SELECT * FROM users WHERE username=?", (args.set_password,))
        if r:
            store.update_user(r["id"], {"password": pw}, store.user_public(r))
            print("Passwort geändert.")
        else:
            store.create_user(args.set_password, pw, args.set_password, True)
            print("Administrator angelegt.")
        return

    srv = Server((args.host, args.port), Handler)
    print("ReqDesk %s läuft auf http://%s:%d  (Daten: %s)" % (VERSION, args.host, args.port, args.data))
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nBeendet.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
