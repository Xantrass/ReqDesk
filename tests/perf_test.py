"""Lasttest: legt N Elemente an und misst die wichtigsten Lesezugriffe."""
import json, os, subprocess, sys, tempfile, time, urllib.request, http.cookiejar
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import store

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
tmp = tempfile.mkdtemp()
store.init(os.path.join(tmp, "reqdesk.db"))
u = store.create_user("perf", "perftest1", "Perf", True)
p = store.create_project({"key": "PERF", "name": "Perf"}, u)
d = store.create_document(p["id"], {"name": "Groß"}, u)
t = time.time()
with store.tx() as c:
    ids = []
    for i in range(N):
        it = store.create_item(p["id"], {"document_id": d["id"], "type": "heading" if i % 50 == 0 else "requirement",
                                         "title": "Anforderung %d" % i, "description": "Das System muss Funktion %d bereitstellen. " % i * 3},
                               u, c, notify=False)
        ids.append(it["id"])
    for i in range(1, N, 3):
        store.create_link(ids[i], ids[i - 1], "relates_to", u, c)
print("Anlegen von %d Elementen + Links: %.2fs" % (N, time.time() - t))
for name, fn in [("list_items (Projekt)", lambda: store.list_items(p["id"])),
                 ("list_items (Dokument)", lambda: store.list_items(p["id"], d["id"])),
                 ("project_links", lambda: store.project_links(p["id"])),
                 ("stats", lambda: store.stats(p["id"])),
                 ("search", lambda: store.search_items("Anforderung 42", 20, p["id"]))]:
    t = time.time(); r = fn(); print("%-24s %6.0f ms" % (name, (time.time() - t) * 1000))
t = time.time(); tid = store.delete_document(d["id"], u); print("Dokument löschen            %6.0f ms" % ((time.time() - t) * 1000))
t = time.time(); r = store.restore_trash(tid, u); print("Dokument wiederherstellen   %6.0f ms" % ((time.time() - t) * 1000))
assert r["count"] == N and not r["skipped_links"]
t = time.time(); tid = store.delete_items(ids[::2], u); print("Halbe Auswahl löschen       %6.0f ms" % ((time.time() - t) * 1000))
t = time.time(); store.restore_trash(tid, u); print("Halbe Auswahl zurückholen   %6.0f ms" % ((time.time() - t) * 1000))
assert [i["id"] for i in store.list_items(p["id"], d["id"])] == ids
body = json.dumps({"items": store.list_items(p["id"]), "links": store.project_links(p["id"])}).encode()
import gzip
print("JSON-Antwort: %.1f MB, gzip %.2f MB" % (len(body) / 1e6, len(gzip.compress(body, 5)) / 1e6))
