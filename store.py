"""ReqDesk - Datenhaltung (SQLite, nur Python-Standardbibliothek)."""
import bisect
import copy
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import struct
import threading
import time

# --------------------------------------------------------------------------
# Fehlerklassen (werden im Server auf HTTP-Statuscodes abgebildet)
# --------------------------------------------------------------------------


class ApiError(Exception):
    status = 400

    def __init__(self, message, payload=None):
        super().__init__(message)
        self.message = message
        self.payload = payload


class BadRequest(ApiError):
    status = 400


class Unauthorized(ApiError):
    status = 401


class Forbidden(ApiError):
    status = 403


class NotFound(ApiError):
    status = 404


class Conflict(ApiError):
    status = 409


class Locked(ApiError):
    status = 423


# --------------------------------------------------------------------------
# Schema & Standardkonfiguration
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  display_name TEXT NOT NULL DEFAULT '',
  pw_hash TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY,
  key TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  config TEXT NOT NULL,
  next_num INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents(
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'draft',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  updated_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS documents_project ON documents(project_id);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
  num INTEGER NOT NULL,
  key TEXT NOT NULL UNIQUE COLLATE NOCASE,
  type TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT '',
  priority TEXT NOT NULL DEFAULT '',
  assignee TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '',
  fields TEXT NOT NULL DEFAULT '{}',
  level INTEGER NOT NULL DEFAULT 1,
  sort INTEGER NOT NULL DEFAULT 0,
  version INTEGER NOT NULL DEFAULT 1,
  created_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_by TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  UNIQUE(project_id, num)
);
CREATE INDEX IF NOT EXISTS items_project ON items(project_id);
CREATE INDEX IF NOT EXISTS items_document ON items(document_id, sort);
CREATE TABLE IF NOT EXISTS links(
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  target_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  suspect INTEGER NOT NULL DEFAULT 0,
  created_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  UNIQUE(source_id, target_id, role)
);
CREATE INDEX IF NOT EXISTS links_target ON links(target_id);
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL,
  project_id INTEGER NOT NULL,
  item_key TEXT NOT NULL DEFAULT '',
  user TEXT NOT NULL DEFAULT '',
  ts TEXT NOT NULL,
  action TEXT NOT NULL,
  changes TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS history_item ON history(item_id);
CREATE INDEX IF NOT EXISTS history_project ON history(project_id, id);
CREATE TABLE IF NOT EXISTS comments(
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  user TEXT NOT NULL DEFAULT '',
  ts TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS comments_item ON comments(item_id);
CREATE TABLE IF NOT EXISTS baselines(
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trash(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  count INTEGER NOT NULL DEFAULT 0,
  user TEXT NOT NULL DEFAULT '',
  ts TEXT NOT NULL,
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS trash_project ON trash(project_id, id);
CREATE TABLE IF NOT EXISTS views(
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL COLLATE NOCASE,
  data TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  UNIQUE(project_id, name)
);
CREATE TABLE IF NOT EXISTS attachments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  size INTEGER NOT NULL,
  width INTEGER NOT NULL DEFAULT 0,
  height INTEGER NOT NULL DEFAULT 0,
  sha1 TEXT NOT NULL,
  data BLOB NOT NULL,
  created_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS attachments_item ON attachments(item_id);
CREATE INDEX IF NOT EXISTS attachments_project ON attachments(project_id);
"""

# Anforderungsart nach IREB. "for": nur bei diesen Typen; "show": Badge/Schnellauswahl im Dokument
REQ_KIND_FIELD = {"id": "req_kind", "name": "Anforderungsart", "type": "enum",
                  "options": ["Funktional", "Qualität", "Randbedingung"],
                  "for": ["requirement"], "show": "1"}
OBLIGATION_FIELD = {"id": "obligation", "name": "Verbindlichkeit", "type": "enum",
                    "options": ["Muss", "Soll", "Kann"], "for": ["requirement"], "show": "1"}
ACCEPTANCE_FIELD = {"id": "acceptance", "name": "Abnahmekriterium", "type": "text",
                    "for": ["requirement", "user_story"]}
IREB_TYPES = [
    {"id": "goal", "name": "Ziel", "color": "#ca8a04"},
    {"id": "stakeholder", "name": "Stakeholder", "color": "#db2777"},
    {"id": "term", "name": "Glossarbegriff", "color": "#0f766e"},
]

DEFAULT_CONFIG = {
    "types": [
        {"id": "heading", "name": "Überschrift", "color": "#475569"},
        {"id": "requirement", "name": "Anforderung", "color": "#2563eb"},
        {"id": "user_story", "name": "User Story", "color": "#7c3aed"},
        {"id": "specification", "name": "Spezifikation", "color": "#0891b2"},
        {"id": "test_case", "name": "Testfall", "color": "#16a34a"},
        {"id": "risk", "name": "Risiko", "color": "#dc2626"},
        *IREB_TYPES,
        {"id": "info", "name": "Information", "color": "#94a3b8"},
    ],
    "statuses": [
        {"id": "draft", "name": "Entwurf", "color": "#94a3b8"},
        {"id": "in_review", "name": "In Review", "color": "#f59e0b"},
        {"id": "approved", "name": "Freigegeben", "color": "#10b981"},
        {"id": "implemented", "name": "Umgesetzt", "color": "#6366f1"},
        {"id": "verified", "name": "Verifiziert", "color": "#047857"},
        {"id": "rejected", "name": "Abgelehnt", "color": "#ef4444"},
        {"id": "obsolete", "name": "Obsolet", "color": "#6b7280"},
    ],
    "priorities": [
        {"id": "low", "name": "Niedrig", "color": "#94a3b8"},
        {"id": "medium", "name": "Mittel", "color": "#3b82f6"},
        {"id": "high", "name": "Hoch", "color": "#f59e0b"},
        {"id": "critical", "name": "Kritisch", "color": "#dc2626"},
    ],
    "link_roles": [
        {"id": "parent", "name": "ist Kind von", "inverse": "ist übergeordnet zu"},
        {"id": "refines", "name": "verfeinert", "inverse": "wird verfeinert durch"},
        {"id": "verifies", "name": "verifiziert", "inverse": "wird verifiziert durch"},
        {"id": "implements", "name": "implementiert", "inverse": "wird implementiert durch"},
        {"id": "depends_on", "name": "hängt ab von", "inverse": "ist Voraussetzung für"},
        {"id": "mitigates", "name": "mindert", "inverse": "wird gemindert durch"},
        {"id": "relates_to", "name": "bezieht sich auf", "inverse": "bezieht sich auf"},
    ],
    "fields": [
        REQ_KIND_FIELD,
        OBLIGATION_FIELD,
        ACCEPTANCE_FIELD,
        {"id": "rationale", "name": "Begründung", "type": "text"},
        {"id": "verification", "name": "Verifikationsmethode", "type": "enum",
         "options": ["Test", "Analyse", "Inspektion", "Demonstration"]},
        {"id": "source", "name": "Quelle", "type": "string"},
    ],
    "coverage": [
        {"name": "Anforderungen durch Tests verifiziert", "type": "requirement",
         "role": "verifies", "other_type": "test_case"},
        {"name": "Spezifikationen verfeinern Anforderungen", "type": "specification",
         "role": "refines", "other_type": "requirement", "direction": "out"},
    ],
}

ITEM_EDITABLE = ["type", "title", "description", "status", "priority",
                 "assignee", "tags", "fields", "level"]
SUSPECT_TRIGGER = {"title", "description"}


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------
# Verbindung & Transaktionen
# --------------------------------------------------------------------------

_local = threading.local()
_write_lock = threading.RLock()
DB_PATH = None


def init(path):
    global DB_PATH
    DB_PATH = path
    c = conn()
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    c.execute("INSERT OR IGNORE INTO meta(k, v) VALUES('schema_version', '1')")
    _migrate()


def _migrate():
    """Hebt bestehende Datenbanken auf den aktuellen Stand (läuft je Schritt genau einmal)."""
    with tx() as c:
        v = int(c.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()[0])
        if v < 2:  # Anforderungsart in vorhandenen Projekten ergänzen
            for r in c.execute("SELECT id, config FROM projects").fetchall():
                cfg = json.loads(r["config"])
                fields = cfg.setdefault("fields", [])
                if not any(f["id"] == "req_kind" or f.get("name") == "Anforderungsart" for f in fields):
                    fields.insert(0, copy.deepcopy(REQ_KIND_FIELD))
                    c.execute("UPDATE projects SET config=? WHERE id=?",
                              (json.dumps(cfg, ensure_ascii=False), r["id"]))
            c.execute("UPDATE meta SET v='2' WHERE k='schema_version'")
        if v < 3:  # Verbindlichkeit, Abnahmekriterium sowie Ziel, Stakeholder, Glossarbegriff
            for r in c.execute("SELECT id, config FROM projects").fetchall():
                cfg = json.loads(r["config"])
                _add_missing(cfg.setdefault("fields", []), [OBLIGATION_FIELD, ACCEPTANCE_FIELD], after="req_kind")
                _add_missing(cfg["types"], IREB_TYPES, before="info")
                c.execute("UPDATE projects SET config=? WHERE id=?",
                          (json.dumps(cfg, ensure_ascii=False), r["id"]))
            c.execute("UPDATE meta SET v='3' WHERE k='schema_version'")


def _add_missing(lst, new, after=None, before=None):
    """Fügt Einträge ein, deren ID und Name noch nicht vergeben sind."""
    ids = [x["id"] for x in lst]
    pos = ids.index(after) + 1 if after in ids else ids.index(before) if before in ids else len(lst)
    names = {(x.get("name") or "").lower() for x in lst}
    for x in new:
        if x["id"] not in ids and x["name"].lower() not in names:
            lst.insert(pos, copy.deepcopy(x))
            pos += 1


def conn():
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA busy_timeout=15000")
        c.execute("PRAGMA cache_size=-8000")
        _local.c = c
    return c


class tx:
    """Schreibtransaktion; serialisiert Schreibzugriffe prozessweit."""

    def __enter__(self):
        _write_lock.acquire()
        self.c = conn()
        self.c.execute("BEGIN IMMEDIATE")
        return self.c

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.c.execute("COMMIT")
            else:
                self.c.execute("ROLLBACK")
        finally:
            _write_lock.release()
        return False


def q(sql, args=()):
    return conn().execute(sql, args).fetchall()


def q1(sql, args=()):
    return conn().execute(sql, args).fetchone()


# --------------------------------------------------------------------------
# Änderungsprotokoll (für Live-Aktualisierung) & Bearbeitungssperren
# --------------------------------------------------------------------------

_changes = []
_seq = 0
_ch_lock = threading.Lock()
MAX_CHANGES = 5000


def note_change(project_id, kind, obj_id, user, document_id=None):
    global _seq
    with _ch_lock:
        _seq += 1
        _changes.append({"seq": _seq, "project_id": project_id, "kind": kind, "id": obj_id,
                         "document_id": document_id, "user": user, "t": time.time()})
        if len(_changes) > MAX_CHANGES:
            del _changes[: len(_changes) - MAX_CHANGES]


def changes_since(project_id, since):
    with _ch_lock:
        oldest = _changes[0]["seq"] if _changes else _seq + 1
        reset = since < oldest - 1 and since != 0 and since < _seq
        out = [c for c in _changes if c["seq"] > since and c["project_id"] == project_id]
        return _seq, out, reset


def current_seq():
    with _ch_lock:
        return _seq


_locks = {}
_lk = threading.Lock()
LOCK_TTL = 90


def lock_acquire(item_id, user):
    with _lk:
        now = time.time()
        cur = _locks.get(item_id)
        if cur and cur["exp"] > now and cur["user_id"] != user["id"]:
            return False, cur
        _locks[item_id] = {"item_id": item_id, "user_id": user["id"],
                           "user": user["display_name"] or user["username"], "exp": now + LOCK_TTL}
        return True, _locks[item_id]


def lock_release(item_id, user):
    with _lk:
        cur = _locks.get(item_id)
        if cur and cur["user_id"] == user["id"]:
            del _locks[item_id]


def lock_check(item_id, user):
    with _lk:
        cur = _locks.get(item_id)
        if cur and cur["exp"] > time.time() and cur["user_id"] != user["id"]:
            raise Locked("Wird gerade von %s bearbeitet" % cur["user"], {"lock": cur})


def active_locks():
    with _lk:
        now = time.time()
        for k in [k for k, v in _locks.items() if v["exp"] <= now]:
            del _locks[k]
        return list(_locks.values())


# --------------------------------------------------------------------------
# Benutzer & Sitzungen
# --------------------------------------------------------------------------

PBKDF2_ITER = 240000


def hash_password(pw):
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), PBKDF2_ITER).hex()
    return "pbkdf2$%d$%s$%s" % (PBKDF2_ITER, salt, h)


def verify_password(pw, stored):
    try:
        _, it, salt, h = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it)).hex()
        return hmac.compare_digest(calc, h)
    except Exception:
        return False


def user_public(r):
    return {"id": r["id"], "username": r["username"], "display_name": r["display_name"],
            "is_admin": bool(r["is_admin"]), "created_at": r["created_at"]}


def user_count():
    return q1("SELECT COUNT(*) FROM users")[0]


def create_user(username, password, display_name="", is_admin=False):
    username = (username or "").strip()
    if not username or len(username) > 64:
        raise BadRequest("Ungültiger Benutzername")
    if len(password or "") < 6:
        raise BadRequest("Passwort muss mindestens 6 Zeichen haben")
    with tx() as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise Conflict("Benutzername existiert bereits")
        cur = c.execute(
            "INSERT INTO users(username, display_name, pw_hash, is_admin, created_at) VALUES(?,?,?,?,?)",
            (username, display_name.strip() or username, hash_password(password), 1 if is_admin else 0, now_iso()))
        return user_public(c.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone())


def update_user(uid, data, acting):
    r = q1("SELECT * FROM users WHERE id=?", (uid,))
    if not r:
        raise NotFound("Benutzer nicht gefunden")
    with tx() as c:
        if "display_name" in data:
            c.execute("UPDATE users SET display_name=? WHERE id=?", (str(data["display_name"]).strip(), uid))
        if "is_admin" in data and acting["is_admin"]:
            if not data["is_admin"] and r["is_admin"]:
                n = c.execute("SELECT COUNT(*) FROM users WHERE is_admin=1").fetchone()[0]
                if n <= 1:
                    raise BadRequest("Der letzte Administrator kann nicht herabgestuft werden")
            c.execute("UPDATE users SET is_admin=? WHERE id=?", (1 if data["is_admin"] else 0, uid))
        if data.get("password"):
            if len(data["password"]) < 6:
                raise BadRequest("Passwort muss mindestens 6 Zeichen haben")
            c.execute("UPDATE users SET pw_hash=? WHERE id=?", (hash_password(data["password"]), uid))
            c.execute("DELETE FROM sessions WHERE user_id=? AND user_id<>?", (uid, acting["id"]))
        return user_public(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())


def delete_user(uid, acting):
    if uid == acting["id"]:
        raise BadRequest("Eigenes Konto kann nicht gelöscht werden")
    with tx() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not r:
            raise NotFound("Benutzer nicht gefunden")
        if r["is_admin"] and c.execute("SELECT COUNT(*) FROM users WHERE is_admin=1").fetchone()[0] <= 1:
            raise BadRequest("Der letzte Administrator kann nicht gelöscht werden")
        c.execute("DELETE FROM users WHERE id=?", (uid,))


def list_users():
    return [user_public(r) for r in q("SELECT * FROM users ORDER BY username")]


def login(username, password):
    r = q1("SELECT * FROM users WHERE username=?", ((username or "").strip(),))
    if not r or not verify_password(password or "", r["pw_hash"]):
        time.sleep(0.6)
        raise Unauthorized("Benutzername oder Passwort falsch")
    token = secrets.token_urlsafe(32)
    with tx() as c:
        c.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
        c.execute("INSERT INTO sessions(token, user_id, expires) VALUES(?,?,?)",
                  (token, r["id"], time.time() + 30 * 86400))
    return token, user_public(r)


def session_user(token):
    if not token:
        return None
    r = q1("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
           (token, time.time()))
    return user_public(r) if r else None


def logout(token):
    with tx() as c:
        c.execute("DELETE FROM sessions WHERE token=?", (token,))


def uname(user):
    return user["display_name"] or user["username"]


# --------------------------------------------------------------------------
# Projekte
# --------------------------------------------------------------------------


def project_dict(r, with_counts=False):
    d = {"id": r["id"], "key": r["key"], "name": r["name"], "description": r["description"],
         "config": json.loads(r["config"]), "created_at": r["created_at"], "updated_at": r["updated_at"]}
    if with_counts:
        d["item_count"] = q1("SELECT COUNT(*) FROM items WHERE project_id=?", (r["id"],))[0]
        d["document_count"] = q1("SELECT COUNT(*) FROM documents WHERE project_id=?", (r["id"],))[0]
    return d


def get_project(pid):
    r = q1("SELECT * FROM projects WHERE id=?", (pid,))
    if not r:
        raise NotFound("Projekt nicht gefunden")
    return project_dict(r)


def list_projects():
    return [project_dict(r, True) for r in q("SELECT * FROM projects ORDER BY name COLLATE NOCASE")]


def _check_key(key):
    key = (key or "").strip().upper()
    if not key or len(key) > 12 or not key.replace("_", "").isalnum() or not key[0].isalpha():
        raise BadRequest("Projektschlüssel: 1-12 Zeichen, Buchstaben/Ziffern, beginnt mit Buchstabe")
    return key


def validate_config(cfg):
    if not isinstance(cfg, dict):
        raise BadRequest("Konfiguration muss ein Objekt sein")
    out = copy.deepcopy(DEFAULT_CONFIG)
    for k in ("types", "statuses", "priorities", "link_roles", "fields"):
        if k in cfg:
            v = cfg[k]
            if not isinstance(v, list) or any(not isinstance(e, dict) or not str(e.get("id", "")).strip() for e in v):
                raise BadRequest("Ungültige Liste: %s" % k)
            ids = [str(e["id"]).strip() for e in v]
            if len(set(ids)) != len(ids):
                raise BadRequest("Doppelte IDs in %s" % k)
            for e in v:
                e["id"] = str(e["id"]).strip()
                e["name"] = str(e.get("name") or e["id"])
            out[k] = v
    if "coverage" in cfg:
        if not isinstance(cfg["coverage"], list):
            raise BadRequest("coverage muss eine Liste sein")
        out["coverage"] = cfg["coverage"]
    if not out["types"] or not out["statuses"] or not out["link_roles"]:
        raise BadRequest("Typen, Status und Linkrollen dürfen nicht leer sein")
    return out


def create_project(data, user, keep_next_num=None):
    key = _check_key(data.get("key"))
    name = (data.get("name") or "").strip()
    if not name:
        raise BadRequest("Name fehlt")
    cfg = validate_config(data["config"]) if data.get("config") else copy.deepcopy(DEFAULT_CONFIG)
    ts = now_iso()
    with tx() as c:
        if c.execute("SELECT 1 FROM projects WHERE key=?", (key,)).fetchone():
            raise Conflict("Projektschlüssel existiert bereits")
        cur = c.execute(
            "INSERT INTO projects(key, name, description, config, next_num, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
            (key, name, data.get("description") or "", json.dumps(cfg, ensure_ascii=False), keep_next_num or 1, ts, ts))
        pid = cur.lastrowid
    note_change(pid, "project", pid, uname(user))
    return get_project(pid)


def update_project(pid, data, user):
    p = get_project(pid)
    with tx() as c:
        if "name" in data:
            if not str(data["name"]).strip():
                raise BadRequest("Name fehlt")
            c.execute("UPDATE projects SET name=? WHERE id=?", (str(data["name"]).strip(), pid))
        if "description" in data:
            c.execute("UPDATE projects SET description=? WHERE id=?", (str(data["description"]), pid))
        if "config" in data:
            cfg = validate_config(data["config"])
            c.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg, ensure_ascii=False), pid))
        c.execute("UPDATE projects SET updated_at=? WHERE id=?", (now_iso(), pid))
    note_change(pid, "project", pid, uname(user))
    return get_project(p["id"])


def delete_project(pid):
    get_project(pid)
    with tx() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM items WHERE project_id=?", (pid,))]
        c.execute("DELETE FROM history WHERE project_id=?", (pid,))
        c.execute("DELETE FROM projects WHERE id=?", (pid,))
    return len(ids)


# --------------------------------------------------------------------------
# Dokumente
# --------------------------------------------------------------------------


def doc_dict(r):
    d = dict(r)
    d["item_count"] = q1("SELECT COUNT(*) FROM items WHERE document_id=?", (r["id"],))[0]
    return d


def get_document(did):
    r = q1("SELECT * FROM documents WHERE id=?", (did,))
    if not r:
        raise NotFound("Dokument nicht gefunden")
    return doc_dict(r)


def list_documents(pid):
    rows = q("""SELECT d.*, (SELECT COUNT(*) FROM items i WHERE i.document_id=d.id) AS item_count
                FROM documents d WHERE project_id=? ORDER BY name COLLATE NOCASE""", (pid,))
    return [dict(r) for r in rows]


def create_document(pid, data, user):
    get_project(pid)
    name = (data.get("name") or "").strip()
    if not name:
        raise BadRequest("Name fehlt")
    ts = now_iso()
    with tx() as c:
        cur = c.execute(
            "INSERT INTO documents(id, project_id, name, description, status, created_at, updated_at, updated_by) VALUES(?,?,?,?,?,?,?,?)",
            (new_document_id(c), pid, name, data.get("description") or "", data.get("status") or "draft", ts, ts, uname(user)))
        did = cur.lastrowid
    note_change(pid, "document", did, uname(user), did)
    return get_document(did)


def update_document(did, data, user):
    d = get_document(did)
    with tx() as c:
        for f in ("name", "description", "status"):
            if f in data:
                v = str(data[f])
                if f == "name" and not v.strip():
                    raise BadRequest("Name fehlt")
                c.execute("UPDATE documents SET %s=? WHERE id=?" % f, (v.strip() if f == "name" else v, did))
        c.execute("UPDATE documents SET updated_at=?, updated_by=? WHERE id=?", (now_iso(), uname(user), did))
    note_change(d["project_id"], "document", did, uname(user), did)
    return get_document(did)


def new_document_id(c):
    """Dokument-IDs werden nie wiederverwendet, damit der Papierkorb eindeutig zuordnen kann."""
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM documents").fetchone()[0]
    r = c.execute("SELECT v FROM meta WHERE k='last_document_id'").fetchone()
    return max(top, int(r[0]) if r else 0) + 1


def delete_document(did, user, delete_items=True):
    d = get_document(did)
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('last_document_id', ?)", (str(new_document_id(c) - 1),))
        rows = c.execute("SELECT * FROM items WHERE document_id=? ORDER BY sort, id", (did,)).fetchall()
        trash_id = _trash(c, d["project_id"], rows if delete_items else [], user, document=d,
                          members=[] if delete_items else [[r["id"], r["sort"]] for r in rows])
        if delete_items:
            for r in rows:
                _history(c, r, user, "delete", {"snapshot": _snapshot(r)})
            c.execute("DELETE FROM items WHERE document_id=?", (did,))
        c.execute("DELETE FROM documents WHERE id=?", (did,))
    note_change(d["project_id"], "document", did, uname(user), did)
    return trash_id


# --------------------------------------------------------------------------
# Work Items
# --------------------------------------------------------------------------


def item_dict(r):
    d = dict(r)
    try:
        d["fields"] = json.loads(d.get("fields") or "{}")
    except ValueError:
        d["fields"] = {}
    d["tags"] = [t for t in (d.get("tags") or "").split(",") if t]
    return d


def _snapshot(r):
    d = item_dict(r)
    return {k: d[k] for k in ("key", "type", "title", "description", "status", "priority",
                              "assignee", "tags", "fields", "level", "document_id")}


def _history(c, r, user, action, changes):
    c.execute("INSERT INTO history(item_id, project_id, item_key, user, ts, action, changes) VALUES(?,?,?,?,?,?,?)",
              (r["id"], r["project_id"], r["key"], uname(user), now_iso(), action,
               json.dumps(changes, ensure_ascii=False)))


def get_item_row(iid):
    r = q1("SELECT * FROM items WHERE id=?", (iid,))
    if not r:
        raise NotFound("Element nicht gefunden")
    return r


def _norm_value(field, v, cfg):
    if field == "tags":
        if isinstance(v, str):
            v = v.split(",")
        return ",".join(sorted({str(t).strip() for t in (v or []) if str(t).strip()}))
    if field == "fields":
        if not isinstance(v, dict):
            raise BadRequest("fields muss ein Objekt sein")
        return json.dumps({str(k): v2 for k, v2 in v.items() if v2 not in (None, "")}, ensure_ascii=False, sort_keys=True)
    if field == "level":
        try:
            return max(1, min(6, int(v)))
        except (TypeError, ValueError):
            raise BadRequest("Ungültige Ebene")
    if field == "type":
        ids = [t["id"] for t in cfg["types"]]
        if v not in ids:
            raise BadRequest("Unbekannter Typ: %s" % v)
        return v
    if field == "status":
        if v and v not in [s["id"] for s in cfg["statuses"]]:
            raise BadRequest("Unbekannter Status: %s" % v)
        return v or ""
    if field == "priority":
        if v and v not in [s["id"] for s in cfg["priorities"]]:
            raise BadRequest("Unbekannte Priorität: %s" % v)
        return v or ""
    if v is None:
        return ""
    return str(v)


def _insert_sort(c, doc_id, after):
    """after: None = ans Ende, 'top' = an den Anfang, sonst Item-ID."""
    if doc_id is None:
        return 0
    if after is None or after == "end":
        return c.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM items WHERE document_id=?", (doc_id,)).fetchone()[0]
    if after == "top":
        c.execute("UPDATE items SET sort=sort+1 WHERE document_id=?", (doc_id,))
        return 0
    r = c.execute("SELECT sort FROM items WHERE id=? AND document_id=?", (int(after), doc_id)).fetchone()
    if not r:
        return c.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM items WHERE document_id=?", (doc_id,)).fetchone()[0]
    c.execute("UPDATE items SET sort=sort+1 WHERE document_id=? AND sort>?", (doc_id, r[0]))
    return r[0] + 1


def create_item(pid, data, user, c=None, num=None, notify=True):
    """Legt ein Element an. Mit c=<conn> innerhalb einer bestehenden Transaktion."""
    if c is None:
        with tx() as c2:
            r = create_item(pid, data, user, c2, num, notify=False)
        note_change(pid, "item", r["id"], uname(user), r["document_id"])
        return r
    p = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not p:
        raise NotFound("Projekt nicht gefunden")
    cfg = json.loads(p["config"])
    doc_id = data.get("document_id") or None
    if doc_id is not None:
        doc_id = int(doc_id)
        if not c.execute("SELECT 1 FROM documents WHERE id=? AND project_id=?", (doc_id, pid)).fetchone():
            raise BadRequest("Dokument gehört nicht zum Projekt")
    default_type = next((t["id"] for t in cfg["types"] if t["id"] != "heading"), cfg["types"][0]["id"])
    vals = {
        "type": data.get("type") or default_type,
        "title": data.get("title") or "",
        "description": data.get("description") or "",
        "status": data.get("status") if data.get("status") is not None else cfg["statuses"][0]["id"],
        "priority": data.get("priority") or "",
        "assignee": data.get("assignee") or "",
        "tags": data.get("tags") or [],
        "fields": data.get("fields") or {},
        "level": data.get("level") or 1,
    }
    vals = {k: _norm_value(k, v, cfg) for k, v in vals.items()}
    if num is None:
        num = p["next_num"]
        c.execute("UPDATE projects SET next_num=? WHERE id=?", (num + 1, pid))
    elif num >= p["next_num"]:
        c.execute("UPDATE projects SET next_num=? WHERE id=?", (num + 1, pid))
    key = "%s-%d" % (p["key"], num)
    sort = _insert_sort(c, doc_id, data.get("after"))
    ts = now_iso()
    # IDs gelöschter Elemente nicht wiederverwenden, sonst erbt das neue Element deren Verlauf
    iid = max(c.execute("SELECT COALESCE(MAX(id), 0) FROM items").fetchone()[0],
              c.execute("SELECT COALESCE(MAX(item_id), 0) FROM history").fetchone()[0]) + 1
    cur = c.execute(
        """INSERT INTO items(id, project_id, document_id, num, key, type, title, description, status, priority,
           assignee, tags, fields, level, sort, version, created_by, created_at, updated_by, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?)""",
        (iid, pid, doc_id, num, key, vals["type"], vals["title"], vals["description"], vals["status"],
         vals["priority"], vals["assignee"], vals["tags"], vals["fields"], vals["level"], sort,
         uname(user), ts, uname(user), ts))
    r = c.execute("SELECT * FROM items WHERE id=?", (cur.lastrowid,)).fetchone()
    _history(c, r, user, "create", {})
    if notify:
        note_change(pid, "item", r["id"], uname(user), doc_id)
    return item_dict(r)


def _check_text_lock(r, data, cfg):
    """Status mit text_locked: Titel und Beschreibung sind gesperrt, bis der Status gewechselt wird."""
    if r["type"] == "heading" or not (r["title"] or r["description"]):  # leere, gerade angelegte Elemente
        return
    locked = {s["id"]: s["name"] for s in cfg["statuses"] if s.get("text_locked")}
    if r["status"] not in locked or data.get("status", r["status"]) not in locked:
        return

    def norm(v):
        return str(v or "").replace("\r\n", "\n").strip()
    if any(f in data and norm(data[f]) != norm(r[f]) for f in ("title", "description")):
        raise Forbidden("%s: Im Status „%s“ darf der Text nicht geändert werden. Bitte zuerst den Status wechseln."
                        % (r["key"], locked[r["status"]]))


def update_item(iid, data, user, c=None, check_lock=True):
    if c is None:
        with tx() as c2:
            res = update_item(iid, data, user, c2, check_lock)
        if res.pop("_changed", False):
            note_change(res["project_id"], "item", iid, uname(user), res["document_id"])
        return res
    r = c.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not r:
        raise NotFound("Element nicht gefunden")
    if check_lock:
        lock_check(iid, user)
    if "version" in data and data["version"] is not None and int(data["version"]) != r["version"]:
        raise Conflict("Das Element wurde zwischenzeitlich von %s geändert" % r["updated_by"],
                       {"item": item_dict(r)})
    cfg = json.loads(c.execute("SELECT config FROM projects WHERE id=?", (r["project_id"],)).fetchone()[0])
    if isinstance(data.get("fields_patch"), dict):  # einzelne Felder ändern, übrige behalten
        data = dict(data, fields=dict(json.loads(r["fields"] or "{}"), **data["fields_patch"]))
    _check_text_lock(r, data, cfg)
    changes = {}
    for f in ITEM_EDITABLE:
        if f in data:
            nv = _norm_value(f, data[f], cfg)
            if nv != r[f]:
                old = r[f]
                if f == "fields":
                    old, nv_show = json.loads(old or "{}"), json.loads(nv)
                elif f == "tags":
                    nv_show = nv
                else:
                    nv_show = nv
                changes[f] = {"old": old, "new": nv_show}
                c.execute("UPDATE items SET %s=? WHERE id=?" % f, (nv, iid))
    if "document_id" in data:
        nd = data["document_id"] or None
        if nd is not None:
            nd = int(nd)
            if not c.execute("SELECT 1 FROM documents WHERE id=? AND project_id=?", (nd, r["project_id"])).fetchone():
                raise BadRequest("Dokument gehört nicht zum Projekt")
        if nd != r["document_id"]:
            changes["document_id"] = {"old": r["document_id"], "new": nd}
            c.execute("UPDATE items SET document_id=?, sort=? WHERE id=?", (nd, _insert_sort(c, nd, None), iid))
    if not changes:
        return item_dict(r)
    c.execute("UPDATE items SET version=version+1, updated_by=?, updated_at=? WHERE id=?",
              (uname(user), now_iso(), iid))
    if SUSPECT_TRIGGER & set(changes):
        c.execute("UPDATE links SET suspect=1 WHERE target_id=?", (iid,))
    _history(c, r, user, "update", changes)
    res = item_dict(c.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone())
    res["_changed"] = True
    return res


def delete_items(ids, user):
    """Löscht Elemente in einem Schritt; sie landen als ein Eintrag im Papierkorb. Gibt dessen ID zurück."""
    ids = list(dict.fromkeys(int(i) for i in ids))
    for i in ids:
        lock_check(i, user)
    with tx() as c:
        trash_id, by_project = delete_rows(c, ids, user)
    for pid, rows in by_project.items():
        for r in rows:
            note_change(pid, "item", r["id"], uname(user), r["document_id"])
    return trash_id


def delete_rows(c, ids, user):
    """Löschen innerhalb einer laufenden Transaktion (mit Papierkorb). Gibt (trash_id, {projekt: zeilen}) zurück."""
    by_project = {}
    for i in ids:
        r = c.execute("SELECT * FROM items WHERE id=?", (i,)).fetchone()
        if not r:
            raise NotFound("Element nicht gefunden")
        by_project.setdefault(r["project_id"], []).append(r)
    trash_id = None
    for pid, rows in by_project.items():
        trash_id = _trash(c, pid, rows, user) or trash_id
        for r in rows:
            _history(c, r, user, "delete", {"snapshot": _snapshot(r)})
            c.execute("DELETE FROM items WHERE id=?", (r["id"],))
    return trash_id, by_project


def move_items(ids, doc_id, after, user):
    """Verschiebt einen (zusammenhängenden) Block von Elementen hinter 'after'."""
    if not ids:
        raise BadRequest("Keine Elemente angegeben")
    with tx() as c:
        rows = [c.execute("SELECT * FROM items WHERE id=?", (int(i),)).fetchone() for i in ids]
        if any(r is None for r in rows):
            raise NotFound("Element nicht gefunden")
        pid = rows[0]["project_id"]
        doc_id = int(doc_id) if doc_id else None
        if doc_id and not c.execute("SELECT 1 FROM documents WHERE id=? AND project_id=?", (doc_id, pid)).fetchone():
            raise BadRequest("Dokument gehört nicht zum Projekt")
        if after not in (None, "top", "end") and int(after) in [int(i) for i in ids]:
            raise BadRequest("Ziel liegt innerhalb des verschobenen Blocks")
        # Erst aus der Reihenfolge nehmen, damit die Einfügeposition stimmt
        c.execute("UPDATE items SET sort=-1 WHERE id IN (%s)" % ",".join("?" * len(ids)), [int(i) for i in ids])
        prev = after
        for r in rows:
            s = _insert_sort(c, doc_id, prev)
            c.execute("UPDATE items SET document_id=?, sort=?, updated_at=? WHERE id=?", (doc_id, s, now_iso(), r["id"]))
            if r["document_id"] != doc_id:
                _history(c, r, user, "update", {"document_id": {"old": r["document_id"], "new": doc_id}})
            prev = r["id"]
    for r in rows:
        note_change(pid, "item", r["id"], uname(user), doc_id)
        if r["document_id"] != doc_id and r["document_id"]:
            note_change(pid, "item", r["id"], uname(user), r["document_id"])


def bulk_update(ids, values, user):
    out = []
    with tx() as c:
        for i in ids:
            out.append(update_item(int(i), dict(values), user, c))
    for r in out:
        if r.pop("_changed", False):
            note_change(r["project_id"], "item", r["id"], uname(user), r["document_id"])
    return out


def item_detail(iid):
    r = get_item_row(iid)
    d = item_dict(r)
    d["links_out"] = [dict(x) for x in q(
        """SELECT l.id, l.role, l.suspect, l.created_at, l.created_by, i.id AS item_id, i.key, i.title, i.type,
                  i.status, i.project_id FROM links l JOIN items i ON i.id=l.target_id WHERE l.source_id=?
           ORDER BY l.role, i.num""", (iid,))]
    d["links_in"] = [dict(x) for x in q(
        """SELECT l.id, l.role, l.suspect, l.created_at, l.created_by, i.id AS item_id, i.key, i.title, i.type,
                  i.status, i.project_id FROM links l JOIN items i ON i.id=l.source_id WHERE l.target_id=?
           ORDER BY l.role, i.num""", (iid,))]
    d["comments"] = [dict(x) for x in q("SELECT * FROM comments WHERE item_id=? ORDER BY id", (iid,))]
    d["attachments"] = list_attachments(item_id=iid)
    d["history"] = []
    for h in q("SELECT * FROM history WHERE item_id=? ORDER BY id DESC LIMIT 200", (iid,)):
        hd = dict(h)
        hd["changes"] = json.loads(hd["changes"])
        d["history"].append(hd)
    with _lk:
        lk = _locks.get(iid)
        d["lock"] = lk if lk and lk["exp"] > time.time() else None
    return d


def list_items(pid, document_id=None):
    if document_id:
        rows = q("SELECT * FROM items WHERE document_id=? ORDER BY sort, id", (document_id,))
    else:
        rows = q("SELECT * FROM items WHERE project_id=? ORDER BY num", (pid,))
    return [item_dict(r) for r in rows]


def find_item_by_key(key):
    r = q1("SELECT * FROM items WHERE key=?", ((key or "").strip(),))
    return item_dict(r) if r else None


def search_items(text, limit=20, project_id=None):
    like = "%" + (text or "").strip() + "%"
    sql = "SELECT * FROM items WHERE (key LIKE ? OR title LIKE ?)"
    args = [like, like]
    if project_id:
        sql += " ORDER BY (project_id=?) DESC, num LIMIT ?"
        args += [project_id, limit]
    else:
        sql += " ORDER BY num LIMIT ?"
        args.append(limit)
    return [item_dict(r) for r in q(sql, args)]


# --------------------------------------------------------------------------
# Papierkorb
# --------------------------------------------------------------------------


def _chunks(lst, n=400):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]


def _trash(c, pid, rows, user, document=None, members=()):
    """Legt die zu löschenden Daten als einen Papierkorb-Eintrag ab (vor dem eigentlichen Löschen aufrufen)."""
    ids = {r["id"] for r in rows}
    links, comments = {}, []
    for part in _chunks(list(ids)):
        marks = ",".join("?" * len(part))
        for side in ("source_id", "target_id"):
            for l in c.execute("""SELECT l.*, s.key AS source_key, t.key AS target_key FROM links l
                                  JOIN items s ON s.id=l.source_id JOIN items t ON t.id=l.target_id
                                  WHERE l.%s IN (%s)""" % (side, marks), part):
                links[l["id"]] = dict(l)
        comments += [dict(x) for x in c.execute(
            "SELECT * FROM comments WHERE item_id IN (%s) ORDER BY id" % marks, part)]
    atts = []
    for part in _chunks(list(ids)):
        atts += [r[0] for r in c.execute("SELECT id FROM attachments WHERE item_id IN (%s)" % ",".join("?" * len(part)), part)]
    # Bilder bleiben in ihrer Tabelle liegen und hängen nach dem Zurückholen wieder am Element (gleiche ID)
    data = {"items": [dict(r) for r in rows], "links": list(links.values()), "comments": comments, "attachments": atts}
    if document:
        did = document["id"]
        data["document"] = document
        data["members"] = list(members)
        data["baselines"] = [dict(b) for b in c.execute("SELECT * FROM baselines WHERE document_id=? ORDER BY id", (did,))]
        kind, label = "document", document["name"]
    else:
        # leere, gerade erst angelegte Elemente nicht aufheben
        if not links and not comments and not atts and not any(r["title"] or r["description"] for r in rows):
            return None
        data["runs"] = []
        for did in {r["document_id"] for r in rows if r["document_id"]}:
            order = [r[0] for r in c.execute("SELECT id FROM items WHERE document_id=? ORDER BY sort, id", (did,))]
            prev, run = None, None
            for iid in order:
                if iid in ids:
                    if run is None:
                        run = {"document_id": did, "prev": prev, "next": None, "ids": []}
                        data["runs"].append(run)
                    run["ids"].append(iid)
                else:
                    if run:
                        run["next"] = iid
                    prev, run = iid, None
        kind = "item" if len(rows) == 1 else "items"
        label = "%s %s" % (rows[0]["key"], rows[0]["title"] or "(ohne Titel)")
    cur = c.execute("INSERT INTO trash(project_id, kind, label, count, user, ts, data) VALUES(?,?,?,?,?,?,?)",
                    (pid, kind, label, len(rows), uname(user), now_iso(), json.dumps(data, ensure_ascii=False)))
    return cur.lastrowid


def _insert_row(c, table, row, skip=()):
    cols = [x[1] for x in c.execute("PRAGMA table_info(%s)" % table) if x[1] in row and x[1] not in skip]
    return c.execute("INSERT INTO %s(%s) VALUES(%s)" % (table, ",".join(cols), ",".join("?" * len(cols))),
                     [row[k] for k in cols]).lastrowid


def list_trash(pid):
    return [dict(r) for r in q("SELECT id, project_id, kind, label, count, user, ts FROM trash WHERE project_id=? ORDER BY id DESC", (pid,))]


def restore_trash(tid, user):
    with tx() as c:
        t = c.execute("SELECT * FROM trash WHERE id=?", (tid,)).fetchone()
        if not t:
            raise NotFound("Eintrag ist nicht mehr im Papierkorb")
        pid, data = t["project_id"], json.loads(t["data"])
        for it in data["items"]:
            if c.execute("SELECT 1 FROM items WHERE id=? OR key=?", (it["id"], it["key"])).fetchone():
                raise Conflict("%s existiert bereits" % it["key"])
        if data.get("document"):
            _insert_row(c, "documents", data["document"])
        docs = {r[0] for r in c.execute("SELECT id FROM documents WHERE project_id=?", (pid,))}
        no_doc = 0
        for it in data["items"]:
            if it["document_id"] and it["document_id"] not in docs:
                it["document_id"] = None
                no_doc += 1
        for it in data["items"]:
            _insert_row(c, "items", it)
            _history(c, it, user, "restore", {})
        _restore_order(c, [r for r in data.get("runs", []) if r["document_id"] in docs],
                       {it["id"]: it["sort"] for it in data["items"]})
        for iid, s in data.get("members", []):  # behaltene Elemente wieder einsortieren
            c.execute("UPDATE items SET document_id=?, sort=? WHERE id=? AND project_id=? AND document_id IS NULL",
                      (data["document"]["id"], s, iid, pid))
        for b in data.get("baselines", []):
            _insert_row(c, "baselines", b, skip=("id",))
        for cm in data["comments"]:
            _insert_row(c, "comments", cm, skip=("id",))
        c.execute("DELETE FROM trash WHERE id=?", (tid,))
        nlinks, skipped = 0, 0
        for l in data["links"]:
            missing = [l[x + "_key"] for x in ("source", "target") if not c.execute(
                "SELECT 1 FROM items WHERE id=? AND key=?", (l[x + "_id"], l[x + "_key"])).fetchone()]
            if missing:
                skipped += not _hand_over_link(c, l, missing[0])
            elif not c.execute("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?",
                               (l["source_id"], l["target_id"], l["role"])).fetchone():
                _insert_row(c, "links", l, skip=("id",))
                nlinks += 1
    did = data["document"]["id"] if data.get("document") else None
    note_change(pid, "document" if did else "item", did or (data["items"][0]["id"] if data["items"] else 0), uname(user), did)
    one = data["items"][0] if t["kind"] == "item" else None
    return {"project_id": pid, "kind": t["kind"], "label": t["label"], "count": len(data["items"]), "links": nlinks,
            "skipped_links": skipped, "without_document": no_doc, "item_id": one["id"] if one else None,
            "document_id": did or (one["document_id"] if one else None)}


def _restore_order(c, runs, old_sort):
    """Setzt zusammenhängende Blöcke hinter ihren früheren Vorgänger (sonst vor den Nachfolger, sonst an die alte Position)."""
    for did in {r["document_id"] for r in runs}:
        mine = [r for r in runs if r["document_id"] == did]
        back = {i for r in mine for i in r["ids"]}
        rows = c.execute("SELECT id, sort FROM items WHERE document_id=? ORDER BY sort, id", (did,)).fetchall()
        stay = [r["id"] for r in rows if r["id"] not in back]
        cur = {r["id"]: r["sort"] for r in rows}
        index = {x: n for n, x in enumerate(stay)}
        sorts = [cur[x] for x in stay]
        at = {}  # Einfügestelle in 'stay' -> Blöcke
        for r in mine:
            old, nxt = old_sort[r["ids"][0]], index.get(r["next"], len(stay))
            if (r["prev"] not in index or cur[r["prev"]] < old) and (
                    r["next"] not in index or old_sort[r["ids"][-1]] < cur[r["next"]]):
                for x in r["ids"]:  # alte Positionen passen noch: einzeln einsortieren
                    at.setdefault(bisect.bisect_left(sorts, old_sort[x]), []).append((old_sort[x], [x]))
                continue
            if r["prev"] in index:
                k = index[r["prev"]] + 1
            elif r["next"] in index:
                k = nxt
                while k and cur[stay[k - 1]] > old:
                    k -= 1
            else:
                k = 0
            # inzwischen dazwischen Stehendes, das früher davor stand, überspringen
            while k < nxt and cur[stay[k]] < old and (r["prev"] in index or r["next"] not in index):
                k += 1
            at.setdefault(k, []).append((old, r["ids"]))
        order = []
        for k in range(len(stay) + 1):
            for _, ids in sorted(at.get(k, [])):
                order += ids
            order += stay[k:k + 1]
        if any(cur[a] >= cur[b] for a, b in zip(order, order[1:])):
            c.executemany("UPDATE items SET sort=? WHERE id=?", [(n, x) for n, x in enumerate(order) if cur[x] != n])


def _hand_over_link(c, link, key):
    """Das andere Ende liegt selbst im Papierkorb: Link dort hinterlegen, damit er beim Zurückholen entsteht."""
    needle = json.dumps(key, ensure_ascii=False)
    for r in c.execute("SELECT id, data FROM trash WHERE instr(data, ?) > 0", (needle,)).fetchall():
        d = json.loads(r["data"])
        if any(i["key"] == key for i in d["items"]):
            d["links"].append(link)
            c.execute("UPDATE trash SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), r["id"]))
            return True
    return False


def purge_trash(pid=None, tid=None):
    with tx() as c:
        sql, arg = ("WHERE id=?", tid) if tid is not None else ("WHERE project_id=?", pid)
        for r in c.execute("SELECT data FROM trash " + sql, (arg,)).fetchall():
            _purge_attachments(c, [it["id"] for it in json.loads(r["data"])["items"]])
        return c.execute("DELETE FROM trash " + sql, (arg,)).rowcount


def _purge_attachments(c, item_ids):
    """Bilder endgültig gelöschter Elemente entfernen (nur, wenn das Element nicht mehr existiert)."""
    for part in _chunks(list(item_ids)):
        c.execute("DELETE FROM attachments WHERE item_id IN (%s) AND item_id NOT IN (SELECT id FROM items)"
                  % ",".join("?" * len(part)), part)


# --------------------------------------------------------------------------
# Frühere Versionen
# --------------------------------------------------------------------------

VERSION_FIELDS = ("title", "description", "priority", "tags", "fields")


def item_version(iid, history_id):
    """Stand eines Elements direkt nach dem Verlaufseintrag, aus den späteren Änderungen zurückgerechnet."""
    cur = item_dict(get_item_row(iid))
    if not q1("SELECT 1 FROM history WHERE id=? AND item_id=?", (history_id, iid)):
        raise NotFound("Verlaufseintrag nicht gefunden")
    state = {f: cur[f] for f in VERSION_FIELDS}
    for h in q("SELECT changes FROM history WHERE item_id=? AND id>? ORDER BY id DESC", (iid, history_id)):
        for f, ch in json.loads(h["changes"]).items():
            if f in state and isinstance(ch, dict) and "old" in ch:
                state[f] = ch["old"]
    if isinstance(state["tags"], str):
        state["tags"] = [t for t in state["tags"].split(",") if t]
    return state


def restore_version(iid, history_id, user, version=None):
    state = item_version(iid, history_id)
    r = get_item_row(iid)
    cfg = get_project(r["project_id"])["config"]
    if state["priority"] and state["priority"] not in [p["id"] for p in cfg["priorities"]]:
        state.pop("priority")  # gibt es nicht mehr: aktuellen Wert behalten
    if version is not None:
        state["version"] = version
    return update_item(iid, state, user)


# --------------------------------------------------------------------------
# Gespeicherte Ansichten der Tabelle
# --------------------------------------------------------------------------


def _view_dict(r):
    return dict(r, data=json.loads(r["data"]))


def _view_values(d):
    name = str(d.get("name") or "").strip()[:80]
    if not name:
        raise BadRequest("Name fehlt")
    if not isinstance(d.get("data"), dict):
        raise BadRequest("Ungültige Ansicht")
    data = json.dumps(d["data"], ensure_ascii=False)
    if len(data) > 20000:
        raise BadRequest("Ansicht ist zu groß")
    return name, data


def list_views(pid):
    return [_view_dict(r) for r in q("SELECT * FROM views WHERE project_id=? ORDER BY name COLLATE NOCASE", (pid,))]


def save_view(d, user, pid=None, vid=None):
    """Legt eine Ansicht an (pid) oder ändert Name/Inhalt einer vorhandenen (vid)."""
    with tx() as c:
        if vid is not None:
            old = c.execute("SELECT * FROM views WHERE id=?", (vid,)).fetchone()
            if not old:
                raise NotFound("Ansicht nicht gefunden")
            pid = old["project_id"]
            d = dict(_view_dict(old), **{k: d[k] for k in ("name", "data") if k in d})
        elif not c.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
            raise NotFound("Projekt nicht gefunden")
        name, data = _view_values(d)
        if c.execute("SELECT 1 FROM views WHERE project_id=? AND name=? AND id<>?", (pid, name, vid or 0)).fetchone():
            raise BadRequest("Eine Ansicht mit diesem Namen gibt es schon")
        if vid is not None:
            c.execute("UPDATE views SET name=?, data=? WHERE id=?", (name, data, vid))
        else:
            vid = c.execute("INSERT INTO views(project_id, name, data, created_by, created_at) VALUES(?,?,?,?,?)",
                            (pid, name, data, uname(user), now_iso())).lastrowid
        res = _view_dict(c.execute("SELECT * FROM views WHERE id=?", (vid,)).fetchone())
    note_change(pid, "view", vid, uname(user))
    return res


def delete_view(vid, user):
    r = q1("SELECT project_id FROM views WHERE id=?", (vid,))
    if not r:
        raise NotFound("Ansicht nicht gefunden")
    with tx() as c:
        c.execute("DELETE FROM views WHERE id=?", (vid,))
    note_change(r["project_id"], "view", vid, uname(user))


# --------------------------------------------------------------------------
# Bilder an Elementen
# --------------------------------------------------------------------------

MAX_ATTACHMENT = 10 * 1024 * 1024
ATT_COLS = "id, project_id, item_id, name, mime, size, width, height, sha1, created_by, created_at"
ATT_REF = re.compile(r"\(anhang:(\d+)\)")


def sniff_image(data):
    """Bildtyp anhand der ersten Bytes (Dateiendung und Content-Type werden nicht geglaubt). Kein SVG (Skripte)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def image_size(data, mime):
    """Breite und Höhe aus dem Dateikopf; (0, 0), wenn unbekannt."""
    try:
        if mime == "image/png":
            return struct.unpack(">II", data[16:24])
        if mime == "image/gif":
            return struct.unpack("<HH", data[6:10])
        if mime == "image/webp":
            kind = data[12:16]
            if kind == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if kind == b"VP8L":
                b = data[21:25]
                return 1 + (((b[1] & 0x3F) << 8) | b[0]), 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            if kind == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if mime == "image/jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                m = data[i + 1]
                if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                    i += 2
                    continue
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    except (struct.error, IndexError):
        pass
    return 0, 0


def _att_dict(r):
    return {k: r[k] for k in ATT_COLS.split(", ")}


def list_attachments(pid=None, item_id=None):
    if item_id is not None:
        rows = q("SELECT %s FROM attachments WHERE item_id=? ORDER BY id" % ATT_COLS, (item_id,))
    else:  # nur Bilder vorhandener Elemente (die übrigen liegen mit ihrem Element im Papierkorb)
        rows = q("SELECT %s FROM attachments WHERE project_id=? AND item_id IN (SELECT id FROM items WHERE project_id=?) ORDER BY id"
                 % ATT_COLS, (pid, pid))
    return [_att_dict(r) for r in rows]


def get_attachment(aid):
    r = q1("SELECT a.*, i.id AS live FROM attachments a LEFT JOIN items i ON i.id=a.item_id WHERE a.id=?", (aid,))
    if not r:
        raise NotFound("Bild nicht gefunden")
    return r


def _check_attach_lock(r, cfg):
    """Im Status mit Textsperre gehören Bilder zum gesperrten Inhalt."""
    locked = {s["id"]: s["name"] for s in cfg["statuses"] if s.get("text_locked")}
    if r["type"] != "heading" and (r["title"] or r["description"]) and r["status"] in locked:
        raise Forbidden("%s: Im Status „%s“ dürfen keine Bilder hinzugefügt oder entfernt werden. Bitte zuerst den Status wechseln."
                        % (r["key"], locked[r["status"]]))


def _clean_name(name, mime):
    name = re.sub(r"[\x00-\x1f/\\\[\]()]+", "_", os.path.basename(str(name or "").replace("\\", "/"))).strip()[:120]
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}[mime]
    if not name:
        name = "bild" + ext
    elif not re.search(r"\.(png|jpe?g|gif|webp)$", name, re.I):
        name += ext
    return name


def add_attachment(iid, name, data, user, c=None, check_lock=True, history=True, created=None):
    """Hängt ein Bild an. Mit c=<conn> innerhalb einer bestehenden Transaktion (ohne Sperrprüfung des Status)."""
    if not data:
        raise BadRequest("Leere Datei")
    if len(data) > MAX_ATTACHMENT:
        raise BadRequest("Bild ist zu groß (höchstens %d MB)" % (MAX_ATTACHMENT // (1024 * 1024)))
    mime = sniff_image(data)
    if not mime:
        raise BadRequest("Nur PNG, JPEG, GIF und WebP werden unterstützt")
    if c is None:
        if check_lock:
            lock_check(iid, user)
        with tx() as c2:
            r = get_item_row(iid)
            _check_attach_lock(r, json.loads(c2.execute("SELECT config FROM projects WHERE id=?", (r["project_id"],)).fetchone()[0]))
            att = add_attachment(iid, name, data, user, c2, history=history)
        note_change(att["project_id"], "item", iid, uname(user), r["document_id"])
        return att
    r = c.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not r:
        raise NotFound("Element nicht gefunden")
    w, h = image_size(data, mime)
    name = _clean_name(name, mime)
    by, at = (created or {}).get("created_by") or uname(user), (created or {}).get("created_at") or now_iso()
    aid = c.execute("""INSERT INTO attachments(project_id, item_id, name, mime, size, width, height, sha1, data, created_by, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (r["project_id"], iid, name, mime, len(data), int(w), int(h), hashlib.sha1(data).hexdigest(),
                     sqlite3.Binary(data), by, at)).lastrowid
    if history:
        _history(c, r, user, "update", {"attachments": {"new": name}})
    return _att_dict(c.execute("SELECT %s FROM attachments WHERE id=?" % ATT_COLS, (aid,)).fetchone())


def delete_attachment(aid, user):
    a = get_attachment(aid)
    if not a["live"]:
        raise NotFound("Bild nicht gefunden")
    lock_check(a["item_id"], user)
    with tx() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (a["item_id"],)).fetchone()
        _check_attach_lock(r, json.loads(c.execute("SELECT config FROM projects WHERE id=?", (r["project_id"],)).fetchone()[0]))
        c.execute("DELETE FROM attachments WHERE id=?", (aid,))
        _history(c, r, user, "update", {"attachments": {"old": a["name"]}})
    note_change(r["project_id"], "item", r["id"], uname(user), r["document_id"])


def rewrite_refs(text, idmap):
    """Verweise ![…](anhang:ALT) auf neue Bild-IDs umstellen."""
    return ATT_REF.sub(lambda m: "(anhang:%s)" % idmap.get(int(m.group(1)), m.group(1)), text or "")


def copy_attachments(src_id, dst_id, user):
    """Beim Duplizieren: Bilder mitkopieren und Verweise im Text auf die Kopien umstellen."""
    lock_check(dst_id, user)
    with tx() as c:
        dst = c.execute("SELECT * FROM items WHERE id=?", (dst_id,)).fetchone()
        src = c.execute("SELECT project_id FROM items WHERE id=?", (src_id,)).fetchone()
        if not dst or not src or src["project_id"] != dst["project_id"]:
            raise NotFound("Element nicht gefunden")
        idmap = {}
        for a in c.execute("SELECT * FROM attachments WHERE item_id=? ORDER BY id", (src_id,)).fetchall():
            idmap[a["id"]] = add_attachment(dst_id, a["name"], bytes(a["data"]), user, c, history=False)["id"]
        desc = rewrite_refs(dst["description"], idmap)
        if desc != dst["description"]:
            c.execute("UPDATE items SET description=? WHERE id=?", (desc, dst_id))
    note_change(dst["project_id"], "item", dst_id, uname(user), dst["document_id"])
    return {"copied": len(idmap)}


# --------------------------------------------------------------------------
# Links & Kommentare
# --------------------------------------------------------------------------


def project_links(pid):
    return [dict(r) for r in q(
        """SELECT l.* FROM links l JOIN items s ON s.id=l.source_id JOIN items t ON t.id=l.target_id
           WHERE s.project_id=? OR t.project_id=?""", (pid, pid))]


def create_link(source_id, target_id, role, user, c=None):
    if c is None:
        with tx() as c2:
            res = create_link(source_id, target_id, role, user, c2)
        note_change(res["_pid"], "link", res["id"], uname(user))
        if res["_tpid"] != res["_pid"]:
            note_change(res["_tpid"], "link", res["id"], uname(user))
        return res
    source_id, target_id = int(source_id), int(target_id)
    if source_id == target_id:
        raise BadRequest("Ein Element kann nicht mit sich selbst verlinkt werden")
    s = c.execute("SELECT * FROM items WHERE id=?", (source_id,)).fetchone()
    t = c.execute("SELECT * FROM items WHERE id=?", (target_id,)).fetchone()
    if not s or not t:
        raise NotFound("Element nicht gefunden")
    cfg = json.loads(c.execute("SELECT config FROM projects WHERE id=?", (s["project_id"],)).fetchone()[0])
    if role not in [x["id"] for x in cfg["link_roles"]]:
        raise BadRequest("Unbekannte Linkrolle: %s" % role)
    if c.execute("SELECT 1 FROM links WHERE source_id=? AND target_id=? AND role=?", (source_id, target_id, role)).fetchone():
        raise Conflict("Link existiert bereits")
    cur = c.execute("INSERT INTO links(source_id, target_id, role, created_by, created_at) VALUES(?,?,?,?,?)",
                    (source_id, target_id, role, uname(user), now_iso()))
    _history(c, s, user, "link", {"link": {"new": "%s %s" % (role, t["key"])}})
    res = dict(c.execute("SELECT * FROM links WHERE id=?", (cur.lastrowid,)).fetchone())
    res["_pid"], res["_tpid"] = s["project_id"], t["project_id"]
    return res


def delete_link(lid, user):
    with tx() as c:
        r = c.execute("""SELECT l.*, s.project_id AS pid, t.key AS tkey FROM links l JOIN items s ON s.id=l.source_id
                         JOIN items t ON t.id=l.target_id WHERE l.id=?""", (lid,)).fetchone()
        if not r:
            raise NotFound("Link nicht gefunden")
        s = c.execute("SELECT * FROM items WHERE id=?", (r["source_id"],)).fetchone()
        _history(c, s, user, "unlink", {"link": {"old": "%s %s" % (r["role"], r["tkey"])}})
        c.execute("DELETE FROM links WHERE id=?", (lid,))
    note_change(r["pid"], "link", lid, uname(user))


def clear_suspect(lid, user):
    with tx() as c:
        r = c.execute("SELECT l.*, s.project_id AS pid FROM links l JOIN items s ON s.id=l.source_id WHERE l.id=?",
                      (lid,)).fetchone()
        if not r:
            raise NotFound("Link nicht gefunden")
        c.execute("UPDATE links SET suspect=0 WHERE id=?", (lid,))
    note_change(r["pid"], "link", lid, uname(user))


def add_comment(iid, text, user):
    r = get_item_row(iid)
    text = (text or "").strip()
    if not text:
        raise BadRequest("Kommentar ist leer")
    with tx() as c:
        cur = c.execute("INSERT INTO comments(item_id, user, ts, text) VALUES(?,?,?,?)", (iid, uname(user), now_iso(), text))
        res = dict(c.execute("SELECT * FROM comments WHERE id=?", (cur.lastrowid,)).fetchone())
    note_change(r["project_id"], "comment", iid, uname(user), r["document_id"])
    return res


def delete_comment(cid, user):
    r = q1("SELECT c.*, i.project_id FROM comments c JOIN items i ON i.id=c.item_id WHERE c.id=?", (cid,))
    if not r:
        raise NotFound("Kommentar nicht gefunden")
    if r["user"] != uname(user) and not user["is_admin"]:
        raise Forbidden("Nur eigene Kommentare können gelöscht werden")
    with tx() as c:
        c.execute("DELETE FROM comments WHERE id=?", (cid,))
    note_change(r["project_id"], "comment", r["item_id"], uname(user))


# --------------------------------------------------------------------------
# Baselines
# --------------------------------------------------------------------------


def create_baseline(did, data, user, c=None):
    """Mit c innerhalb einer laufenden Transaktion (liest dann über diese Verbindung)."""
    if c is None:
        with tx() as c2:
            res = create_baseline(did, data, user, c2)
        note_change(res["project_id"], "baseline", res["id"], uname(user), did)
        return res
    r = c.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
    if not r:
        raise NotFound("Dokument nicht gefunden")
    d = doc_dict(r)
    items = [item_dict(x) for x in c.execute("SELECT * FROM items WHERE document_id=? ORDER BY sort, id", (did,))]
    ids = {i["id"] for i in items}
    links = [dict(r) for r in c.execute(
        """SELECT l.source_id, l.target_id, l.role, l.suspect, s.key AS source_key, t.key AS target_key
           FROM links l JOIN items s ON s.id=l.source_id JOIN items t ON t.id=l.target_id
           WHERE l.source_id IN (SELECT id FROM items WHERE document_id=?) OR
                 l.target_id IN (SELECT id FROM items WHERE document_id=?)""", (did, did))]
    snap = {"document": d, "items": items, "links": links}
    name = (data.get("name") or "").strip() or ("Baseline " + now_iso()[:10])
    cur = c.execute(
        "INSERT INTO baselines(project_id, document_id, name, description, created_by, created_at, snapshot) VALUES(?,?,?,?,?,?,?)",
        (d["project_id"], did, name, data.get("description") or "", uname(user), now_iso(),
         json.dumps(snap, ensure_ascii=False)))
    return {"id": cur.lastrowid, "name": name, "item_count": len(ids), "project_id": d["project_id"]}


def list_baselines(did):
    return [dict(r) for r in q(
        "SELECT id, project_id, document_id, name, description, created_by, created_at FROM baselines WHERE document_id=? ORDER BY id DESC",
        (did,))]


def get_baseline(bid):
    r = q1("SELECT * FROM baselines WHERE id=?", (bid,))
    if not r:
        raise NotFound("Baseline nicht gefunden")
    d = dict(r)
    d["snapshot"] = json.loads(d["snapshot"])
    return d


def delete_baseline(bid):
    with tx() as c:
        c.execute("DELETE FROM baselines WHERE id=?", (bid,))


# --------------------------------------------------------------------------
# Statistiken
# --------------------------------------------------------------------------


def coverage_eval(cfg, items, links):
    by_id = {i["id"]: i for i in items}
    results = []
    for rule in cfg.get("coverage", []):
        t, role, other = rule.get("type"), rule.get("role"), rule.get("other_type")
        direction = rule.get("direction", "in")
        subjects = [i for i in items if i["type"] == t]
        covered = set()
        for l in links:
            if role and l["role"] != role:
                continue
            if direction == "in":
                subj, oth = l["target_id"], l["source_id"]
            else:
                subj, oth = l["source_id"], l["target_id"]
            if subj in by_id and by_id[subj]["type"] == t:
                o = by_id.get(oth)
                if o is None and other:
                    # Partner liegt evtl. in anderem Projekt
                    orow = q1("SELECT type FROM items WHERE id=?", (oth,))
                    if not orow or orow[0] != other:
                        continue
                elif other and o["type"] != other:
                    continue
                covered.add(subj)
        results.append({
            "name": rule.get("name") or "%s/%s/%s" % (t, role, other),
            "rule": rule, "total": len(subjects), "covered": len(covered),
            "uncovered": [{"id": i["id"], "key": i["key"], "title": i["title"]} for i in subjects if i["id"] not in covered][:200],
        })
    return results


def stats(pid):
    p = get_project(pid)
    cfg = p["config"]
    items = list_items(pid)
    links = project_links(pid)
    docs = {d["id"]: d["name"] for d in list_documents(pid)}

    def count(key, fn=None, only_content=False):
        out = {}
        for i in items:
            if only_content and i["type"] == "heading":
                continue
            k = fn(i) if fn else i[key]
            out[k] = out.get(k, 0) + 1
        return out

    by_field = {}
    for f in cfg.get("fields", []):
        if f.get("type") == "enum":
            out = by_field[f["id"]] = {}
            for i in items:
                if i["type"] != "heading" and (not f.get("for") or i["type"] in f["for"]):
                    k = str(i["fields"].get(f["id"]) or "(leer)")
                    out[k] = out.get(k, 0) + 1

    linked = set()
    for l in links:
        linked.add(l["source_id"])
        linked.add(l["target_id"])
    non_heading = [i for i in items if i["type"] != "heading"]
    # Wochenverlauf (letzte 12 Wochen) – angelegte Elemente
    today = datetime.date.today()
    weeks = []
    for w in range(11, -1, -1):
        start = today - datetime.timedelta(days=today.weekday() + 7 * w)
        weeks.append(start)
    trend = []
    for idx, start in enumerate(weeks):
        end = weeks[idx + 1] if idx + 1 < len(weeks) else today + datetime.timedelta(days=1)
        s, e = start.isoformat(), end.isoformat()
        created = sum(1 for i in items if s <= i["created_at"][:10] < e)
        changed = q1("SELECT COUNT(DISTINCT item_id) FROM history WHERE project_id=? AND ts>=? AND ts<?", (pid, s, e))[0]
        trend.append({"week": s, "created": created, "changed": changed})
    recent = []
    for h in q("SELECT * FROM history WHERE project_id=? ORDER BY id DESC LIMIT 25", (pid,)):
        hd = dict(h)
        hd["changes"] = list(json.loads(hd["changes"]).keys())
        recent.append(hd)
    return {
        "total": len(items),
        "total_non_heading": len(non_heading),
        "documents": len(docs),
        "links": len(links),
        "suspect_links": sum(1 for l in links if l["suspect"]),
        "unlinked": sum(1 for i in non_heading if i["id"] not in linked),
        "by_type": count("type"),
        "by_status": count("status", lambda i: i["status"] or "(leer)", True),
        "by_priority": count("priority", lambda i: i["priority"] or "(leer)", True),
        "by_document": {docs.get(k, "(kein Dokument)") if k else "(kein Dokument)": v
                        for k, v in count("document_id").items()},
        "by_assignee": count("assignee", lambda i: i["assignee"] or "(niemand)", True),
        "by_field": by_field,
        "by_link_role": {r: sum(1 for l in links if l["role"] == r) for r in {l["role"] for l in links}},
        "coverage": coverage_eval(cfg, items, links),
        "trend": trend,
        "recent": recent,
    }


# --------------------------------------------------------------------------
# Datensicherung
# --------------------------------------------------------------------------


def backup_to(path):
    src = conn()
    dst = sqlite3.connect(path)
    with dst:
        src.backup(dst)
    dst.close()
