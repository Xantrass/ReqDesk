"""API-Smoke-Test: startet einen Server mit temporärer DB und prüft die Kernfunktionen."""
import io, json, os, struct, subprocess, sys, tempfile, time, urllib.request, http.cookiejar, zipfile, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 18765
BASE = "http://127.0.0.1:%d" % PORT
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def call(method, path, body=None, raw=None, expect=200):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-ReqDesk": "1"})
    try:
        r = opener.open(req)
        status, payload = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, payload = e.code, e.read()
    assert status == expect, "%s %s -> %s %s" % (method, path, status, payload[:300])
    try:
        return json.loads(payload)
    except ValueError:
        return payload.decode("utf-8", "replace")


def png(w, h, rgb):
    """Kleines einfarbiges PNG."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def raw_get(path):
    r = opener.open(BASE + path)
    return r.status, r.headers, r.read()


def check_attachments(pid):
    """Bilder: hochladen, anzeigen, Papierkorb, Duplizieren, Textsperre, JSON, HTML, ReqIFz und Abgleich."""
    doc = call("POST", "/api/projects/%d/documents" % pid, {"name": "Bilder"})
    a1 = call("POST", "/api/projects/%d/items" % pid, {"document_id": doc["id"], "title": "Mit Bild im Text"})
    a2 = call("POST", "/api/projects/%d/items" % pid, {"document_id": doc["id"], "title": "Mit losem Bild", "after": a1["id"]})
    red, blue, green = png(3, 2, (255, 0, 0)), png(4, 4, (0, 0, 255)), png(2, 2, (0, 255, 0))
    up = call("POST", "/api/items/%d/attachments?name=rot.png" % a1["id"], raw=red)
    assert (up["width"], up["height"], up["mime"], up["name"]) == (3, 2, "image/png", "rot.png"), up
    call("POST", "/api/items/%d/attachments?name=x.png" % a1["id"], raw=b"<svg onload=alert(1)>", expect=400)
    st, hd, body = raw_get("/api/attachments/%d" % up["id"])
    assert body == red and hd["Content-Type"] == "image/png" and "immutable" in hd["Cache-Control"] and "sandbox" in hd["Content-Security-Policy"]
    call("PUT", "/api/items/%d" % a1["id"], {"description": "Vorher\n\n![Rot](anhang:%d)\n\nNachher" % up["id"]})
    loose = call("POST", "/api/items/%d/attachments?name=blau.png" % a2["id"], raw=blue)
    data = call("GET", "/api/projects/%d/items" % pid)
    assert {a["id"] for a in data["attachments"]} >= {up["id"], loose["id"]}
    det = call("GET", "/api/items/%d" % a1["id"])
    assert [a["id"] for a in det["attachments"]] == [up["id"]] and any("attachments" in h["changes"] for h in det["history"])
    # HTML-Export bettet Bilder ein
    html_out = call("GET", "/api/documents/%d/export?format=html" % doc["id"])
    assert html_out.count("data:image/png;base64,") == 2, "beide Bilder eingebettet"
    # Duplizieren: Bilder werden mitkopiert, Verweise zeigen auf die Kopie
    dup = call("POST", "/api/projects/%d/items" % pid, {"document_id": doc["id"], "title": "Kopie", "description": call("GET", "/api/items/%d" % a1["id"])["description"]})
    call("POST", "/api/items/%d/attachments/copy" % dup["id"], {"from": a1["id"]})
    dd = call("GET", "/api/items/%d" % dup["id"])
    assert len(dd["attachments"]) == 1 and "(anhang:%d)" % dd["attachments"][0]["id"] in dd["description"]
    # ReqIFz-Export und Abgleich mit dem eigenen Export: keine Scheinänderungen
    z = opener.open(BASE + "/api/documents/%d/export?format=reqif" % doc["id"]).read()
    assert z[:2] == b"PK"
    names = zipfile.ZipFile(io.BytesIO(z)).namelist()
    assert any(n.endswith(".reqif") for n in names) and sum(n.startswith("bilder/") for n in names) == 3, names
    pv = call("POST", "/api/projects/%d/import?format=reqif&document_id=%d" % (pid, doc["id"]), raw=z)
    assert all(e["kind"] == "same" for e in pv["entries"]) and not pv["removed"], [(e["key"], e.get("changes")) for e in pv["entries"] if e["kind"] != "same"]
    # Geänderte Datei: Bild im Text getauscht, loses Bild ersetzt
    zin = zipfile.ZipFile(io.BytesIO(z))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zo:
        for n in zin.namelist():
            d = zin.read(n)
            if n.startswith("bilder/%d_" % up["id"]):
                d = green
            if n.startswith("bilder/%d_" % loose["id"]):
                d = red
            zo.writestr(n, d)
    pv = call("POST", "/api/projects/%d/import?format=reqif&document_id=%d" % (pid, doc["id"]), raw=out.getvalue())
    changed = {e["key"]: [c["field"] for c in e["changes"]] for e in pv["entries"] if e["kind"] == "changed"}
    assert changed == {a1["key"]: ["description"], a2["key"]: ["images"]}, changed
    res = call("POST", "/api/reqif/%s/apply" % pv["token"], {"selected": [e["id"] for e in pv["entries"] if e["kind"] == "changed"]})
    assert res["updated"] == 2
    n1, n2 = call("GET", "/api/items/%d" % a1["id"]), call("GET", "/api/items/%d" % a2["id"])
    # das Element übernimmt genau die Bilder der Datei: das alte rote Bild steht nirgends mehr und wird entfernt
    assert len(n1["attachments"]) == 1 and "(anhang:%d)" % n1["attachments"][0]["id"] in n1["description"]
    assert raw_get("/api/attachments/%d" % n1["attachments"][0]["id"])[2] == green
    call("GET", "/api/attachments/%d" % up["id"], expect=404)
    assert any(h["changes"].get("attachments", {}).get("old") == "rot.png" for h in n1["history"])
    assert [raw_get("/api/attachments/%d" % a["id"])[2] for a in n2["attachments"]] == [red]
    # ReqIFz als neue Dokumente importieren
    p3 = call("POST", "/api/projects", {"key": "IMG", "name": "Bilder-Import"})
    res = call("POST", "/api/projects/%d/import?format=reqif" % p3["id"], raw=z)
    imp = call("GET", "/api/projects/%d/items" % p3["id"])
    assert len(imp["attachments"]) == 3, imp["attachments"]
    first = next(i for i in imp["items"] if i["title"] == "Mit Bild im Text")
    ref = int(first["description"].split("(anhang:")[1].split(")")[0])
    assert raw_get("/api/attachments/%d" % ref)[2] == red
    # JSON-Export/-Import nimmt Bilder mit und stellt Verweise um
    js = opener.open(BASE + "/api/projects/%d/export?format=json" % pid).read()
    p4 = call("POST", "/api/projects/import?key=JIM&name=JSON-Bilder", raw=js)["project"]
    ji = call("GET", "/api/projects/%d/items" % p4["id"])
    jfirst = next(i for i in ji["items"] if i["title"] == "Mit Bild im Text")
    jref = int(jfirst["description"].split("(anhang:")[1].split(")")[0])
    assert jref in {a["id"] for a in ji["attachments"]} and raw_get("/api/attachments/%d" % jref)[2] == green
    # Textsperre: im gesperrten Status keine Bilder hinzufügen oder entfernen
    proj = call("GET", "/api/projects/%d" % pid)
    cfg = proj["config"]
    cfg["statuses"][1]["text_locked"] = True
    call("PUT", "/api/projects/%d" % pid, {"config": cfg})
    call("PUT", "/api/items/%d" % a2["id"], {"status": cfg["statuses"][1]["id"]})
    call("POST", "/api/items/%d/attachments?name=g.png" % a2["id"], raw=green, expect=403)
    call("DELETE", "/api/attachments/%d" % n2["attachments"][0]["id"], expect=403)
    cfg["statuses"][1].pop("text_locked")
    call("PUT", "/api/projects/%d" % pid, {"config": cfg})
    # Entfernen
    call("DELETE", "/api/attachments/%d" % n2["attachments"][0]["id"])
    assert not call("GET", "/api/items/%d" % a2["id"])["attachments"]
    # Papierkorb: Bilder kommen mit dem Element zurück, endgültiges Löschen entfernt sie
    tid = call("DELETE", "/api/items/%d" % a1["id"])["trash_id"]
    assert not [a for a in call("GET", "/api/projects/%d/items" % pid)["attachments"] if a["item_id"] == a1["id"]]
    call("POST", "/api/trash/%d/restore" % tid)
    assert [a["id"] for a in call("GET", "/api/items/%d" % a1["id"])["attachments"]] == [n1["attachments"][0]["id"]]
    tid = call("DELETE", "/api/items/%d" % a1["id"])["trash_id"]
    call("DELETE", "/api/trash/%d" % tid)
    call("GET", "/api/attachments/%d" % n1["attachments"][0]["id"], expect=404)
    print("Bilder: OK")


def main():
    tmp = tempfile.mkdtemp()
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py"), "--port", str(PORT),
                             "--host", "127.0.0.1", "--data", tmp])
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(BASE + "/api/status")
                break
            except Exception:
                time.sleep(0.1)
        assert call("GET", "/api/status")["needs_setup"]
        call("GET", "/api/projects", expect=401)
        call("POST", "/api/setup", {"username": "admin", "password": "geheim123", "demo": True})
        projects = call("GET", "/api/projects")
        assert projects[0]["key"] == "DEMO" and projects[0]["item_count"] > 10
        pid = projects[0]["id"]
        st = call("GET", "/api/projects/%d/stats" % pid)
        print("Stats:", st["total"], "Elemente,", st["links"], "Links, Coverage:",
              [(c["name"], c["covered"], c["total"]) for c in st["coverage"]])
        docs = call("GET", "/api/projects/%d/documents" % pid)
        did = docs[0]["id"]
        doc = call("GET", "/api/documents/%d" % did)
        first = doc["items"][0]
        it = call("POST", "/api/projects/%d/items" % pid, {"document_id": did, "after": first["id"],
                                                         "title": "Neu", "type": "requirement"})
        doc2 = call("GET", "/api/documents/%d" % did)
        assert doc2["items"][1]["id"] == it["id"], "Einfügeposition falsch"
        upd = call("PUT", "/api/items/%d" % it["id"], {"title": "Neu 2", "version": it["version"]})
        call("PUT", "/api/items/%d" % it["id"], {"title": "Konflikt", "version": it["version"]}, expect=409)
        # Suspect-Links
        r1 = next(i for i in doc["items"] if i["title"] == "Geräte einschalten")
        call("PUT", "/api/items/%d" % r1["id"], {"description": "geändert"})
        det = call("GET", "/api/items/%d" % r1["id"])
        assert any(l["suspect"] for l in det["links_in"]), "Suspect-Flag fehlt"
        # Anforderungsart (IREB): einzelnes Feld setzen, andere Felder behalten
        call("POST", "/api/items/bulk", {"ids": [r1["id"]], "set": {"fields_patch": {"req_kind": "Randbedingung"}}})
        f1 = call("GET", "/api/items/%d" % r1["id"])["fields"]
        assert f1["req_kind"] == "Randbedingung" and f1["verification"] == "Test", f1
        assert call("GET", "/api/projects/%d/stats" % pid)["by_field"]["req_kind"]["Randbedingung"] == 1
        # Textsperre je Status
        cfg = call("GET", "/api/projects/%d" % pid)["config"]
        for s in cfg["statuses"]:
            if s["id"] in ("approved", "verified"):
                s["text_locked"] = True
        call("PUT", "/api/projects/%d" % pid, {"config": cfg})
        url = "/api/items/%d" % r1["id"]
        old = call("GET", url)
        call("PUT", url, {"status": "approved"})
        assert "Status" in call("PUT", url, {"title": "Neu"}, expect=403)["error"]
        call("PUT", url, {"description": "Neu", "status": "verified"}, expect=403)
        call("PUT", url, {"title": old["title"], "description": old["description"], "priority": "low"})  # Rest bleibt änderbar
        assert call("GET", url)["title"] == old["title"]
        call("PUT", url, {"title": "Neu", "status": "draft"})  # Statuswechsel hebt die Sperre auf
        call("PUT", url, {"title": old["title"], "status": old["status"], "priority": old["priority"]})
        for s in cfg["statuses"]:
            s.pop("text_locked", None)
        call("PUT", "/api/projects/%d" % pid, {"config": cfg})
        # Papierkorb: Element mit Links und Kommentar
        P = "/api/projects/%d" % pid
        order = lambda d: [i["id"] for i in call("GET", "/api/documents/%d" % d)["items"]]
        keys = lambda i: sorted((l["role"], l["key"]) for k in ("links_in", "links_out") for l in call("GET", "/api/items/%d" % i)[k])
        call("POST", url + "/comments", {"text": "bleibt"})
        o0, l0 = order(did), keys(r1["id"])
        assert l0
        t1 = call("DELETE", url)["trash_id"]
        call("GET", url, expect=404)
        n1 = call("POST", P + "/items", {"document_id": did, "after": o0[0], "title": "Zwischendurch"})
        assert n1["id"] > max(o0) and len(call("GET", "/api/items/%d" % n1["id"])["history"]) == 1
        res = call("POST", "/api/trash/%d/restore" % t1)
        assert res["links"] == len(l0) and not res["skipped_links"], res
        assert keys(r1["id"]) == l0 and call("GET", url)["comments"][0]["text"] == "bleibt"
        call("DELETE", "/api/items/%d" % n1["id"])
        assert order(did) == o0, (order(did), o0)
        call("POST", "/api/trash/%d/restore" % t1, expect=404)
        # beide Enden eines Links einzeln löschen, in beliebiger Reihenfolge zurückholen
        other = call("GET", url)["links_in"][0]["item_id"]
        ta = call("DELETE", url)["trash_id"]
        tb = call("DELETE", "/api/items/%d" % other)["trash_id"]
        call("POST", "/api/trash/%d/restore" % ta)
        call("POST", "/api/trash/%d/restore" % tb)
        assert keys(r1["id"]) == l0
        # Mehrere Elemente an verschiedenen Stellen (auch erstes und letztes)
        pick = [o0[0], o0[2], o0[3], o0[-1]]
        tc = call("POST", "/api/items/bulk", {"ids": pick, "action": "delete"})["trash_id"]
        assert len(order(did)) == len(o0) - 4
        assert call("POST", "/api/trash/%d/restore" % tc)["count"] == 4
        assert order(did) == o0, (order(did), o0)
        # Dokument samt Baseline; erst ein Element, dann das Dokument löschen
        call("POST", "/api/documents/%d/baselines" % did, {"name": "B1"})
        t_item = call("DELETE", "/api/items/%d" % o0[1])["trash_id"]
        t_doc = call("DELETE", "/api/documents/%d" % did)["trash_id"]
        nd = call("POST", P + "/documents", {"name": "Neu"})
        assert nd["id"] > did
        call("POST", "/api/trash/%d/restore" % t_doc)
        call("POST", "/api/trash/%d/restore" % t_item)
        assert order(did) == o0 and call("GET", "/api/documents/%d/baselines" % did)[0]["name"] == "B1"
        # Element eines gelöschten Dokuments landet ohne Dokument; behaltene Elemente kehren zurück
        x = call("POST", P + "/items", {"document_id": nd["id"], "title": "X"})
        y = call("POST", P + "/items", {"document_id": nd["id"], "title": "Y"})
        t_x = call("DELETE", "/api/items/%d" % x["id"])["trash_id"]
        t_nd = call("DELETE", "/api/documents/%d?keep_items=1" % nd["id"])["trash_id"]
        assert call("POST", "/api/trash/%d/restore" % t_x)["without_document"] == 1
        call("POST", "/api/trash/%d/restore" % t_nd)
        assert order(nd["id"]) == [y["id"]]
        # leeres neues Element füllt den Papierkorb nicht; endgültig leeren
        e = call("POST", P + "/items", {"title": ""})
        assert call("DELETE", "/api/items/%d" % e["id"])["trash_id"] is None
        assert len(call("GET", P + "/trash")) == 1
        call("DELETE", "/api/documents/%d" % nd["id"])
        call("DELETE", "/api/items/%d" % x["id"])
        # endgültig löschen nur als Administrator
        call("POST", "/api/users", {"username": "normal", "password": "geheim123", "display_name": "Normal"})
        call("POST", "/api/login", {"username": "normal", "password": "geheim123"})
        tid = call("GET", P + "/trash")[0]["id"]
        call("DELETE", P + "/trash", expect=403)
        call("DELETE", "/api/trash/%d" % tid, expect=403)
        call("POST", "/api/login", {"username": "admin", "password": "geheim123"})
        call("DELETE", "/api/trash/%d" % tid)
        call("DELETE", P + "/trash")
        assert call("GET", P + "/trash") == []
        # Frühere Version
        v0 = call("GET", url)
        h0 = v0["history"][0]["id"]
        call("PUT", url, {"title": "V1", "tags": ["a", "b"], "fields_patch": {"source": "neu"}, "priority": "critical"})
        h1 = call("GET", url)["history"][0]["id"]
        call("PUT", url, {"title": "V2", "description": "zwei", "tags": [], "status": "in_review"})
        s1 = call("GET", url + "/versions/%d" % h1)
        assert (s1["title"], s1["tags"], s1["description"]) == ("V1", ["a", "b"], v0["description"]), s1
        back = call("POST", url + "/versions/%d/restore" % h0, {})
        assert all(back[k] == v0[k] for k in ("title", "description", "tags", "fields", "priority")) and back["status"] == "in_review"
        cfg["statuses"][1]["text_locked"] = True
        call("PUT", P, {"config": cfg})
        call("POST", url + "/versions/%d/restore" % h1, {}, expect=403)
        cfg["statuses"][1].pop("text_locked")
        call("PUT", P, {"config": cfg})
        call("PUT", url, {"status": old["status"]})
        call("GET", url + "/versions/999999", expect=404)
        # Ansichten
        vw = call("POST", P + "/views", {"name": "Offen", "data": {"f": {"status": "draft", "doc": str(did)}, "sort": {"key": "key", "dir": 1}}})
        call("POST", P + "/views", {"name": "offen", "data": {}}, expect=400)
        assert call("PUT", "/api/views/%d" % vw["id"], {"name": "Entwürfe"})["data"]["f"]["status"] == "draft"
        assert [v["name"] for v in call("GET", P + "/views")] == ["Entwürfe"]
        ex = call("GET", P + "/export?format=json")
        assert ex["views"][0]["name"] == "Entwürfe"
        ex["project"]["key"] = "VIEW"
        np = call("POST", "/api/projects/import", raw=json.dumps(ex).encode())["project"]["id"]
        nf = call("GET", "/api/projects/%d/views" % np)[0]["data"]["f"]["doc"]
        assert int(nf) in [d["id"] for d in call("GET", "/api/projects/%d/documents" % np)] and int(nf) != did
        call("DELETE", "/api/projects/%d" % np)
        call("DELETE", "/api/views/%d" % vw["id"])
        assert call("GET", P + "/views") == []
        # Flowchart
        dg = call("POST", "/api/diagram", {"source": "flowchart LR\nA[<b>x</b>] -->|ja| B[(DB)]"})
        assert dg["svg"].startswith("<svg") and "<b>" not in dg["svg"], dg
        assert "error" in call("POST", "/api/diagram", {"source": "sequenceDiagram"})
        # Verschieben
        call("POST", "/api/items/move", {"ids": [it["id"]], "document_id": did, "after": "end"})
        doc3 = call("GET", "/api/documents/%d" % did)
        assert doc3["items"][-1]["id"] == it["id"]
        # Exporte
        for fmt in ("json", "csv", "reqif"):
            out = call("GET", "/api/projects/%d/export?format=%s" % (pid, fmt))
            assert out, fmt
        for fmt in ("html", "md", "csv", "reqif"):
            assert call("GET", "/api/documents/%d/export?format=%s" % (did, fmt))
        # Roundtrip JSON -> neues Projekt
        js = opener.open(BASE + "/api/projects/%d/export?format=json" % pid).read()
        res = call("POST", "/api/projects/import?key=COPY", raw=js)
        assert res["created"] == st["total"] + 1, res
        # ReqIF -> neues Projekt
        rq = opener.open(BASE + "/api/documents/%d/export?format=reqif" % did).read()
        p2 = call("POST", "/api/projects", {"key": "RQ", "name": "ReqIF-Test"})
        res = call("POST", "/api/projects/%d/import?format=reqif" % p2["id"], raw=rq)
        print("ReqIF-Import:", res)
        assert res["created"] == len(doc3["items"])
        items2 = call("GET", "/api/projects/%d/items" % p2["id"])
        assert sum(1 for i in items2["items"] if i["type"] == "heading") == sum(1 for i in doc3["items"] if i["type"] == "heading")
        # ReqIF in bestehendes Dokument abgleichen
        import xml.etree.ElementTree as ET
        d2 = call("GET", "/api/projects/%d/documents" % p2["id"])[0]["id"]
        prev = lambda raw, q="": call("POST", "/api/projects/%d/import?format=reqif&document_id=%d%s" % (p2["id"], d2, q), raw=raw)
        same = prev(rq)
        assert {e["kind"] for e in same["entries"]} == {"same"}, [(e["key"], e.get("changes")) for e in same["entries"] if e["kind"] != "same"]
        assert not same["removed"] and same["moved"] == 0 and not same["links"], same["links"]
        root = ET.fromstring(rq)
        loc = lambda e: e.tag.rsplit("}", 1)[-1]
        ns = root.tag[:root.tag.index("}") + 1]
        reqs = [i for i in doc3["items"] if i["type"] != "heading"]
        a, b, cc = reqs[0], reqs[1], reqs[2]
        for av in root.iter():
            if loc(av) == "ATTRIBUTE-VALUE-STRING" and av.get("THE-VALUE") == a["title"]:
                av.set("THE-VALUE", "Neuer Titel aus ReqIF")
        parent = {ch: p for p in root.iter() for ch in p}
        hier = {h.find(ns + "OBJECT")[0].text: h for h in root.iter(ns + "SPEC-HIERARCHY")}
        hb = hier["SO-" + b["key"]]; parent[hb].remove(hb)
        hc = hier["SO-" + cc["key"]]; parent[hc].remove(hc); next(root.iter(ns + "SPECIFICATION")).find(ns + "CHILDREN").insert(0, hc)
        so_a = next(o for o in root.iter(ns + "SPEC-OBJECT") if o.get("IDENTIFIER") == "SO-" + a["key"])
        import copy
        so_n = copy.deepcopy(so_a); so_n.set("IDENTIFIER", "SO-EXT-1")
        for av in so_n.iter(ns + "ATTRIBUTE-VALUE-STRING"):
            if av.get("THE-VALUE") == a["key"]:
                av.set("THE-VALUE", "EXT-1")
            elif av.get("THE-VALUE") == "Neuer Titel aus ReqIF":
                av.set("THE-VALUE", "Ganz neu")
        parent[so_a].append(so_n)
        hn = copy.deepcopy(hier["SO-" + a["key"]]); hn.find(ns + "OBJECT")[0].text = "SO-EXT-1"
        for ch in list(hn):
            if loc(ch) == "CHILDREN":
                hn.remove(ch)
        parent[hier["SO-" + a["key"]]].append(hn)
        rel = next(root.iter(ns + "SPEC-RELATION"), None)
        mod = ET.tostring(root)
        pv = prev(mod)
        kinds = {}
        for e in pv["entries"] + pv["removed"]:
            kinds.setdefault(e["kind"], []).append(e)
        assert [e["key"] for e in kinds["changed"]] and kinds["changed"][0]["changes"][0]["new"] == "Neuer Titel aus ReqIF", kinds
        assert [e["title"] for e in kinds["new"]] == ["Ganz neu"] and len(kinds["removed"]) == 1 and pv["moved"] >= 1, ({k: [(e["key"], e["title"], e.get("reason")) for e in v] for k, v in kinds.items() if k != "same"}, pv["moved"])
        sel = [e["id"] for e in kinds["changed"] + kinds["new"] + kinds["removed"]]
        out = call("POST", "/api/reqif/%s/apply" % pv["token"], {"selected": sel, "order": True, "links": True, "baseline": True})
        assert (out["updated"], out["created"], out["removed"]) == (1, 1, 1) and out["trash_id"] and out["baseline"] and out["moved"] == pv["moved"], (out, pv["moved"])
        call("POST", "/api/reqif/%s/apply" % pv["token"], {"selected": sel}, expect=400)
        after = prev(mod)
        assert {e["kind"] for e in after["entries"]} == {"same"} and not after["removed"] and after["moved"] == 0, \
            [(e["key"], e["kind"], e.get("changes")) for e in after["entries"] if e["kind"] != "same"]
        titles = [i["title"] for i in call("GET", "/api/documents/%d" % d2)["items"]]
        assert titles[0] == cc["title"] and "Ganz neu" in titles and b["title"] not in titles, titles
        assert any(x["name"].startswith("Vor ReqIF-Import") for x in call("GET", "/api/documents/%d/baselines" % d2))
        # zwischendurch geändert -> Konflikt; Textsperre -> blockiert
        ia = next(i for i in call("GET", "/api/documents/%d" % d2)["items"] if i["title"] == "Neuer Titel aus ReqIF")
        pv = prev(rq)
        call("PUT", "/api/items/%d" % ia["id"], {"title": "Zwischendurch"})
        chg = [e["id"] for e in pv["entries"] if e["kind"] == "changed"]
        call("POST", "/api/reqif/%s/apply" % pv["token"], {"selected": chg}, expect=409)
        cfg2 = call("GET", "/api/projects/%d" % p2["id"])["config"]
        cfg2["statuses"][0]["text_locked"] = True
        call("PUT", "/api/projects/%d" % p2["id"], {"config": cfg2})
        call("PUT", "/api/items/%d" % ia["id"], {"status": cfg2["statuses"][0]["id"]}, expect=200)
        bl = [e for e in prev(rq)["entries"] if e.get("item_id") == ia["id"]][0]
        assert bl["kind"] == "blocked" and "Status" in bl["reason"], bl
        cfg2["statuses"][0].pop("text_locked")
        call("PUT", "/api/projects/%d" % p2["id"], {"config": cfg2})
        # CSV -> Import
        csvdata = opener.open(BASE + "/api/documents/%d/export?format=csv" % did).read()
        res = call("POST", "/api/projects/%d/import?format=csv&new_document=CSV-Import" % p2["id"], raw=csvdata)
        print("CSV-Import:", res["created"], "neu,", res["updated"], "aktualisiert,", res["links"], "Links, Warnungen:", res["warnings"][:3])
        # Baseline
        b = call("POST", "/api/documents/%d/baselines" % did, {"name": "v1"})
        assert call("GET", "/api/baselines/%d" % b["id"])["snapshot"]["items"]
        # Locks
        call("POST", "/api/items/%d/lock" % it["id"])
        ch = call("GET", "/api/projects/%d/changes?since=0" % pid)
        assert ch["locks"]
        # Löschen
        call("DELETE", "/api/items/%d" % it["id"])
        call("GET", "/api/items/%d" % it["id"], expect=404)
        check_attachments(pid)
        # CSRF
        req = urllib.request.Request(BASE + "/api/projects", data=b"{}", method="POST")
        try:
            opener.open(req)
            raise AssertionError("CSRF-Schutz fehlt")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        # Statische Dateien
        assert b"<html" in urllib.request.urlopen(BASE + "/").read().lower()
        print("ALLE TESTS OK")
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    main()
