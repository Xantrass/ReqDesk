# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

ReqDesk: a small self-hosted requirements-management web app (modeled on common requirements-management tools: live documents, work items, traceability, baselines, ReqIF exchange). Don't name specific commercial tools in README or UI. UI, README, error messages and all user communication are **German**.

Hard constraints from the owner:
- **Python ≥ 3.9 standard library only** + SQLite. No pip packages, no Node, no build step, no CDN.
- **No Docker.** Deployment is a Debian LXC container on Proxmox via systemd.
- Git: repo on `main`, remote `origin` = https://github.com/Xantrass/ReqDesk.git. Commit or push only when the owner asks. `data/` and `data-dev/` (real data, dev logins) are git-ignored and must stay out of the repo.

## Commands

```powershell
# Dev server (isolated test data in data-dev/, also configured in .claude/launch.json as "reqdesk")
python server.py --host 127.0.0.1 --port 8080 --data data-dev

# API smoke test: starts its own server on port 18765 with a temp DB; prints "ALLE TESTS OK"
python tests/smoke_test.py

# Load test with N items
python tests/perf_test.py 5000

# Regenerate the ReqIF spec of ReqDesk itself (edit the SPEC/TESTS lists in the script).
# Anforderungen/ is local only (git-ignored, removed from the repo history) - never commit it.
# New entries must also be listed in NACHTRAG / NACHTRAG_TESTS so existing items keep their IDs.
python Anforderungen/erzeuge_reqif.py
```

There is no linter and no way to run a single test: `smoke_test.py` is one sequential `main()` of asserts against the HTTP API. Add new checks there.

`data/` holds the owner's real database — never test against it; use `data-dev/` or a copy. Login data for `data-dev` is in `data-dev/DEV-LOGIN.txt` (don't echo it).

## Architecture

**Backend (3 modules + renderer)**
- `server.py` — `ThreadingHTTPServer`. Endpoints are registered with `@route(method, regex, auth=, admin=)` into `ROUTES`; handlers get a `Request` and return dicts (JSON) or a `Response`. Non-GET requests must send header `X-ReqDesk: 1` (CSRF guard). Responses > 1 KB are gzipped; API responses are `no-store`. `ApiError` subclasses from `store.py` map to HTTP codes (`BadRequest` 400, `Unauthorized` 401, `Forbidden` 403, `NotFound` 404, `Conflict` 409, `Locked` 423). Also CLI helpers `--set-password`, `--backup`.
- `store.py` — all SQLite access and domain logic. One connection per thread (`conn()`); writes go through `with tx() as c:` (process-wide lock + `BEGIN IMMEDIATE`). Functions that may run inside an existing transaction take an optional `c` parameter — pass it through instead of opening a nested `tx()`.
  - Schema lives in `SCHEMA` (`CREATE TABLE IF NOT EXISTS`); data migrations are numbered steps in `_migrate()` keyed on `meta.schema_version`. New tables → add to `SCHEMA`; config/data changes → new `if v < N` step.
  - Project configuration (types, statuses, priorities, link roles, custom fields, coverage rules) is a JSON blob per project, normalized by `validate_config()`, which **drops unknown keys** — don't stash new data there without extending it.
  - Every write calls `note_change(...)` (in-memory change log polled by clients) and writes `history` rows with old/new values; version restore and the trash rely on that.
  - Items: `key` like `LM-42` (project prefix + `num`), `level` + `sort` define position/outline inside a `document_id`; headings are items of type `heading`. `version` is the optimistic-concurrency counter (409 on stale save). Per-item edit locks expire after 90 s. Statuses can lock title/description (`_check_text_lock`).
  - Deletes go to the `trash` table (items with links, comments, baselines) in the same transaction and can be restored with the original keys.
  - Images live as BLOBs in `attachments` (`item_id` without FK). Deleting an item leaves its images in place so a trash restore (same item id) reconnects them; `purge_trash` removes them. Descriptions embed them as `![alt](anhang:ID)`; IDs are never reused, so `/api/attachments/<id>` is served `immutable`. Status text locks also block adding/removing images.
- `exchange.py` — import/export: CSV, ReqDesk-JSON (lossless), ReqIF/ReqIFz, HTML, Markdown, demo project, plus the ReqIF *diff/apply* flow (`reqif_preview` stores a pending token, `reqif_apply` applies the selected changes; items are matched via `fields.reqif_id` / `fields.reqif_oid`). Contains its own Markdown→HTML (`md_to_html`) and XHTML→Markdown converters; round-trips must not produce spurious diffs (`_norm_desc`). Images go into ReqIFz archives as `<xhtml:object>`; the diff compares them by SHA-1 (`bild:<sha>`), and images not embedded in text travel in a `div.reqdesk-anhaenge`. Item matching (`_match_mode`) picks key-first or stored-ReqIF-id-first per file, because a re-imported project can reuse the same prefix with different numbering.
- `diagram.py` — Mermaid flowchart subset → SVG, no external libs. Used by the `/api/diagram` endpoint and by HTML exports.

**Frontend (`static/`, Vanilla JS, no modules)**
- Scripts are loaded in fixed order from `index.html`; everything hangs off the global `window.RD`. `util.js` (API helpers `RD.api/get/post`, `RD.modal`, `RD.toast`, `RD.md`, …), `app.js` (state `RD.S`, hash router, shell/sidebar, polling), `views/*.js` (one `RD.views.<name>` per page), `main.js` (boot).
- `RD.S` holds the loaded project in memory (`items`, `byId`, `links`, `docs`, `locks`, `seq`). `poll()` hits `/api/projects/<id>/changes?since=seq` every 4 s; foreign changes trigger `RD.refresh()` unless the user is editing (`RD.isEditing()`).
- For responsiveness, single-item saves update local state with `RD.applyItem/addItem/dropItem` instead of `RD.refresh()` (which reloads the whole project). Structural operations (move, indent, delete, bulk) still refresh.
- One stylesheet `css/app.css` with light/dark themes; check narrow (~420 px) and dark layouts after UI changes.

**Deployment (`deploy/`)**
- `install.sh` (run as root from any copy of the repo, e.g. `/tmp/reqdesk`): installs python3, creates user `reqdesk`, copies app to `/opt/reqdesk`, data in `/var/lib/reqdesk`, backs up the DB before an update, installs/restarts `reqdesk.service` and the daily `reqdesk-backup.timer` (3:00, keeps 14).
- Files that must be copied to the server: `server.py store.py exchange.py diagram.py static deploy`. Frontend-only changes take effect after a browser reload; Python changes need `install.sh` (service restart).
