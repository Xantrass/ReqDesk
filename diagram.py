"""Zeichnet Mermaid-Flowcharts (Teilmenge) als SVG – ohne externe Bibliotheken.

Unterstützt: flowchart/graph mit LR, RL, TD, TB, BT; die üblichen Knotenformen; Pfeile -->, ---, -.->, ==>, <-->
mit Beschriftung (-->|Text| oder -- Text -->), Ketten und "&". Nicht unterstützt: subgraph und andere Diagrammarten.
"""
import functools
import html
import re

MAX_SOURCE, MAX_NODES, MAX_EDGES = 20000, 150, 300


class DiagramError(ValueError):
    pass


# (öffnend, schließend, Form) – längere Klammern zuerst
SHAPES = [("([", "])", "stadium"), ("[(", ")]", "cylinder"), ("((", "))", "circle"), ("[[", "]]", "subroutine"),
          ("{{", "}}", "hexagon"), ("{", "}", "rhombus"), ("(", ")", "round"), ("[", "]", "rect")]
NODE_ID = re.compile(r"\w+(?:-\w+)*")
LINK = re.compile(r"""\s*(?P<left><)?(?:
      --\s+(?P<t1>[^\s>|-].*?)\s+-->            | --\s+(?P<t2>[^\s>|-].*?)\s+---
    | -\.\s+(?P<t3>.+?)\s+\.->                  | ==\s+(?P<t4>.+?)\s+==>
    | (?P<dot>-\.+->?) | (?P<thick>==+>?) | (?P<line>--+>?)
    )\s*(?:\|(?P<label>[^|]*)\|)?\s*""", re.X)
IGNORED = re.compile(r"(classDef|class|style|linkStyle|click|accTitle|accDescr)\b")


def _text(t):
    t = t.strip()
    if len(t) > 1 and t[0] == t[-1] == '"':
        t = t[1:-1]
    return html.unescape(re.sub(r"<br\s*/?>", "\n", t)).strip()


def parse(source):
    if len(source) > MAX_SOURCE:
        raise DiagramError("Diagramm ist zu groß")
    lines = [ln.strip() for ln in source.splitlines()]
    lines = [ln.rstrip(";") for ln in lines if ln and not ln.startswith("%%")]
    m = re.match(r"(?:flowchart|graph)(?:\s+(LR|RL|TD|TB|BT))?$", lines[0].strip()) if lines else None
    if not m:
        raise DiagramError("Nur Flowcharts werden gezeichnet (erste Zeile z. B. „flowchart LR“)")
    nodes, edges = {}, []

    def node(s, pos):
        k = NODE_ID.match(s, pos)
        if not k:
            raise DiagramError("Nicht verstanden: " + s)
        nid, pos = k.group(), k.end()
        nodes.setdefault(nid, (nid, "rect"))
        for op, cl, shape in SHAPES:
            if s.startswith(op, pos):
                quoted = re.compile(r'\s*"[^"]*"\s*').match(s, pos + len(op))
                end = s.find(cl, quoted.end() if quoted else pos + len(op))
                if end < 0:
                    raise DiagramError("Klammer nicht geschlossen: " + s)
                nodes[nid] = (_text(s[pos + len(op):end]), shape)
                pos = end + len(cl)
                break
        c = re.compile(r":::\w+").match(s, pos)
        return nid, c.end() if c else pos

    def group(s, pos):
        ids = []
        while True:
            nid, pos = node(s, pos)
            ids.append(nid)
            amp = re.compile(r"\s*&\s*").match(s, pos)
            if not amp:
                return ids, pos
            pos = amp.end()

    for ln in lines[1:]:
        if IGNORED.match(ln):
            continue
        if re.match(r"(subgraph|end|direction)\b", ln):
            raise DiagramError("„subgraph“ wird nicht unterstützt")
        src, pos = group(ln, 0)
        while pos < len(ln) and ln[pos:].strip():
            k = LINK.match(ln, pos)
            if not k:
                raise DiagramError("Nicht verstanden: " + ln)
            dst, pos = group(ln, k.end())
            g = k.groupdict()
            label = _text(g["t1"] or g["t2"] or g["t3"] or g["t4"] or g["label"] or "")
            kind = "dot" if g["t3"] or g["dot"] else "thick" if g["t4"] or g["thick"] else "line"
            arrow = not (g["t2"] or any(g[x] and not g[x].endswith(">") for x in ("dot", "thick", "line")))
            edges += [(a, b, label, kind, arrow, bool(g["left"])) for a in src for b in dst]
            src = dst
    if not nodes:
        raise DiagramError("Diagramm enthält keine Knoten")
    if len(nodes) > MAX_NODES or len(edges) > MAX_EDGES:
        raise DiagramError("Diagramm ist zu groß")
    return m.group(1) or "TD", nodes, edges


def _wrap(text, n):
    out = []
    for part in text.split("\n"):
        cur = ""
        for w in part.split():
            if cur and len(cur) + 1 + len(w) > n:
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        out.append(cur)
    return out


def _width(lines, size):
    return max(sum(.32 if c in "iljtfr.,:;|!'() " else .86 if c in "mwMW@" else .68 if c.isupper() else .56
                   for c in ln) for ln in lines) * size


def _ranks(nodes, edges):
    """Ebene je Knoten (längster Weg); Rückwärtskanten von Kreisen werden dabei umgedreht."""
    succ = {n: [] for n in nodes}
    for a, b, *_ in edges:
        if a != b:
            succ[a].append(b)
    state, back, order = {}, set(), []
    for root in nodes:
        stack = [(root, iter(succ[root]))] if root not in state else []
        if stack:
            state[root] = 1
        while stack:
            n, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[n] = 2
                order.append(n)
                stack.pop()
            elif state.get(nxt) == 1:
                back.add((n, nxt))
            elif nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter(succ[nxt])))
    dag = [(b, a) if (a, b) in back else (a, b) for a, b, *_ in edges if a != b]
    out, inc = {n: set() for n in nodes}, {n: set() for n in nodes}
    for a, b in dag:
        out[a].add(b)
        inc[b].add(a)
    rank, todo = {}, [n for n in nodes if not inc[n]]
    left = {n: len(inc[n]) for n in nodes}
    topo = []
    while todo:
        n = todo.pop(0)
        topo.append(n)
        rank[n] = max([rank[p] + 1 for p in inc[n]], default=0)
        for s in out[n]:
            left[s] -= 1
            if not left[s]:
                todo.append(s)
    for n in reversed(topo):  # Quellen möglichst nah an ihre Ziele rücken
        if out[n] and not inc[n]:
            rank[n] = min(rank[s] for s in out[n]) - 1
    return rank, back


def _spread(want, gap):
    """Positionen möglichst nah an 'want', mit Mindestabständen gap[i] zwischen i und i+1 (isotone Regression)."""
    off = [0]
    for g in gap:
        off.append(off[-1] + g)
    blocks = []
    for w, o in zip(want, off):
        blocks.append([w - o, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v, k = blocks.pop()
            blocks[-1] = [(blocks[-1][0] * blocks[-1][1] + v * k) / (blocks[-1][1] + k), blocks[-1][1] + k]
    flat = [v for v, k in blocks for _ in range(k)]
    return [v + o for v, o in zip(flat, off)]


@functools.lru_cache(maxsize=128)
def render(source):
    """Mermaid-Quelltext -> SVG; wirft DiagramError, wenn etwas nicht unterstützt wird."""
    direction, nodes, edges = parse(source)
    horiz = direction in ("LR", "RL")
    rank, back = _ranks(nodes, edges)
    degree = {n: [0, 0] for n in nodes}
    for a, b, *_ in edges:
        if a != b:
            a, b = (b, a) if (a, b) in back else (a, b)
            degree[a][1] += 1
            degree[b][0] += 1

    # Kästen: key -> [Breite, Höhe]; Zwischenpunkte und Kantenbeschriftungen liegen auf ungeraden Ebenen
    box, lines, layer = {}, {}, {}
    for n, (text, shape) in nodes.items():
        ls = lines[n] = _wrap(text, 12 if shape == "circle" else 24)
        w, h = _width(ls, 13) + 26, len(ls) * 17 + 16
        if shape == "circle":
            w = h = max(w, h)
        elif shape == "rhombus":
            w, h = w * 1.5, h * 1.7
        elif shape == "cylinder":
            h += 14
        elif shape in ("stadium", "hexagon", "subroutine"):
            w += 14
        need = max(degree[n]) * 15
        if shape != "circle":
            w, h = (w, max(h, need)) if horiz else (max(w, need), h)
        box[n] = [w, h]
        layer.setdefault(rank[n] * 2, []).append(n)
    chains = []
    for i, (a, b, label, *_) in enumerate(edges):
        if a == b:
            continue
        a, b = (b, a) if (a, b) in back else (a, b)
        ra, rb = rank[a] * 2, rank[b] * 2
        chain, mid = [a], (ra + rb) // 2
        mid += (mid % 2 == 0)
        for r in range(ra + 1, rb):
            k = ("e", i, r)
            box[k] = [0, 0]
            if label and r == min(mid, rb - 1):
                lines[k] = _wrap(label, 26)
                box[k] = [_width(lines[k], 12) + 12, len(lines[k]) * 15 + 4]
            layer.setdefault(r, []).append(k)
            chain.append(k)
        chains.append((i, chain + [b]))
    levels = [layer[r] for r in sorted(layer)]
    prev, nxt = {k: [] for k in box}, {k: [] for k in box}
    for _, ch in chains:
        for a, b in zip(ch, ch[1:]):
            nxt[a].append(b)
            prev[b].append(a)

    # Reihenfolge: Schwerpunktverfahren, beste Variante (wenigste Kreuzungen) behalten
    def crossings(lv):
        pos = {k: i for l in lv for i, k in enumerate(l)}
        total = 0
        for l in lv:
            e = [(pos[a], pos[b]) for a in l for b in nxt[a]]
            total += sum(1 for i, x in enumerate(e) for y in e[i + 1:] if (x[0] - y[0]) * (x[1] - y[1]) < 0)
        return total
    best, best_c = [list(l) for l in levels], crossings(levels)
    for sweep in range(12):
        if not best_c:
            break
        down = sweep % 2 == 0
        for l in (levels if down else levels[::-1]):
            pos = {k: i for x in levels for i, k in enumerate(x)}
            nb = prev if down else nxt
            l.sort(key=lambda k: sum(pos[x] for x in nb[k]) / len(nb[k]) if nb[k] else pos[k])
        c = crossings(levels)
        if c < best_c:
            best, best_c = [list(l) for l in levels], c
    levels = best

    # Koordinaten: "main" in Flussrichtung, "cross" quer dazu
    mi, ci = (0, 1) if horiz else (1, 0)
    cross = {}
    gaps = [[(box[a][ci] + box[b][ci]) / 2 + (16 if horiz else 22) for a, b in zip(l, l[1:])] for l in levels]
    for l, g in zip(levels, gaps):
        cross.update(zip(l, _spread([0] * len(l), g)))
    for sweep in range(30):
        for l, g in (list(zip(levels, gaps)) if sweep % 2 == 0 else list(zip(levels, gaps))[::-1]):
            want = []
            for k in l:
                nb = prev[k] + nxt[k]
                want.append(sum(cross[x] for x in nb) / len(nb) if nb else cross[k])
            cross.update(zip(l, _spread(want, g)))
    main, half_level, at = {}, {}, 0
    for l in levels:
        size = max(box[k][mi] for k in l)
        for k in l:
            main[k], half_level[k] = at + size / 2, size / 2
        at += size + 38
    total_main = at - 38
    low = min(cross[k] - box[k][ci] / 2 for k in box)
    total_cross = max(cross[k] + box[k][ci] / 2 for k in box) - low
    flip = direction in ("RL", "BT")
    pad = 8

    def pt(m, c):
        m = (total_main - m if flip else m) + pad
        c = c - low + pad
        return (m, c) if horiz else (c, m)

    # Anschlusspunkte gleichmäßig auf die Knotenseite verteilen
    port = {}
    for n in nodes:
        for side, idx, other in ((1, 0, 1), (-1, -1, -2)):
            ch = sorted((c for c in chains if c[1][idx] == n), key=lambda c: cross[c[1][other]])
            shape = nodes[n][1]
            usable = box[n][ci] * (.0 if shape == "rhombus" else .5 if shape in ("circle", "stadium") else .8)
            step = min(26, usable / max(1, len(ch)))
            for j, (i, _) in enumerate(ch):
                d = (j - (len(ch) - 1) / 2) * step
                half = box[n][mi] / 2
                if shape == "circle":
                    half = (half * half - d * d) ** .5
                elif shape == "stadium" and horiz:
                    r = box[n][1] / 2
                    half = half - r + (r * r - d * d) ** .5
                port[(i, side)] = (main[n] + side * half, cross[n] + d)

    line, soft = "var(--text-2,#5b6776)", "var(--text,#1c2430)"
    o = []

    def head(tip, d):
        x, y = tip
        dx, dy = (d, 0) if horiz else (0, d)
        o.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" style="fill:%s"/>' % (
            x, y, x - dx * 9 - dy * 4.5, y - dy * 9 - dx * 4.5, x - dx * 9 + dy * 4.5, y - dy * 9 + dx * 4.5, line))

    texts = []
    for i, ch in chains:
        a, b, label, kind, arrow, both = edges[i]
        rev = (a, b) in back
        pts = [port[(i, 1)]]
        for k in ch[1:-1]:
            half = half_level[k]  # über die ganze Ebene gerade, damit sich Linien nicht kreuzen
            pts += [(main[k] - half, cross[k]), (main[k] + half, cross[k])]
        pts.append(port[(i, -1)])
        d = "M%.1f,%.1f" % pt(*pts[0])
        for j in range(0, len(pts) - 1, 2):
            (m1, c1), (m2, c2) = pts[j], pts[j + 1]
            h = (m1 + m2) / 2
            d += " C%.1f,%.1f %.1f,%.1f %.1f,%.1f" % (pt(h, c1) + pt(h, c2) + pt(m2, c2))
            if j + 2 < len(pts):
                d += " L%.1f,%.1f" % pt(*pts[j + 2])
        style = {"dot": ";stroke-dasharray:4 4", "thick": ";stroke-width:3"}.get(kind, "")
        o.append('<path d="%s" style="fill:none;stroke:%s;stroke-width:1.4%s"/>' % (d, line, style))
        fwd = -1 if flip else 1
        at_end, at_start = (both, arrow) if rev else (arrow, both)
        if at_end:
            head(pt(*pts[-1]), fwd)
        if at_start:
            head(pt(*pts[0]), -fwd)
        for k in ch[1:-1]:
            if k in lines:
                x, y = pt(main[k], cross[k])
                w, h = box[k]
                texts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" style="fill:var(--surface,#fff)"/>'
                             % (x - w / 2, y - h / 2, w, h))
                texts.append(_label(x, y, lines[k], 12, 15, line))
    for a, b, label, kind, arrow, both in edges:  # Schleife auf sich selbst
        if a == b:
            x, y = pt(main[a], cross[a])
            y += box[a][1] / 2
            o.append('<path d="M%.1f,%.1f c-14,30 34,30 20,0" style="fill:none;stroke:%s;stroke-width:1.4"/>' % (x - 10, y, line))
            texts.append(_label(x + 26, y + 16, [label], 12, 15, line, "start"))
    o += texts
    for n, (text, shape) in nodes.items():
        x, y = pt(main[n], cross[n])
        o.append(_shape(shape, x, y, *box[n]))
        o.append(_label(x, y + (5 if shape == "cylinder" else 0), lines[n], 13, 17, soft))
    w, h = (total_main, total_cross) if horiz else (total_cross, total_main)
    w, h = w + 2 * pad, h + 2 * pad + (30 if any(a == b for a, b, *_ in edges) else 0)
    title = "Flowchart: " + ", ".join(t.replace("\n", " ") for t, _ in nodes.values())
    return ('<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="%s" viewBox="0 0 %.0f %.0f" width="%.0f" height="%.0f" '
            'style="max-width:100%%;min-width:%.0fpx;height:auto;font-family:Segoe UI,system-ui,Arial,sans-serif">%s</svg>'
            % (html.escape(title, True), w, h, w, h, min(w, 560), "".join(o)))


def _label(x, y, ls, size, lh, color, anchor="middle"):
    top = y - (len(ls) - 1) * lh / 2 + size * .35
    spans = "".join('<tspan x="%.1f" y="%.1f">%s</tspan>' % (x, top + i * lh, html.escape(t)) for i, t in enumerate(ls))
    return '<text text-anchor="%s" style="font-size:%dpx;fill:%s">%s</text>' % (anchor, size, color, spans)


def _shape(shape, x, y, w, h):
    st = 'style="fill:var(--accent-soft,#e0e9ff);stroke:var(--accent,#1d4ed8);stroke-width:1.2"'
    l, t, r, b = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    if shape == "circle":
        return '<circle cx="%.1f" cy="%.1f" r="%.1f" %s/>' % (x, y, w / 2, st)
    if shape == "rhombus":
        return '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" %s/>' % (x, t, r, y, x, b, l, y, st)
    if shape == "hexagon":
        return '<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" %s/>' % (
            l + 10, t, r - 10, t, r, y, r - 10, b, l + 10, b, l, y, st)
    if shape == "cylinder":
        return ('<path d="M%.1f,%.1f v%.1f a%.1f,7 0 0 0 %.1f,0 v%.1f a%.1f,7 0 0 0 %.1f,0 a%.1f,7 0 0 0 %.1f,0" %s/>'
                % (l, t + 7, h - 14, w / 2, w, 14 - h, w / 2, -w, w / 2, w, st))
    rx = {"stadium": h / 2, "round": 8}.get(shape, 3)
    s = '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" %s/>' % (l, t, w, h, rx, st)
    if shape == "subroutine":
        s += '<path d="M%.1f,%.1f v%.1f M%.1f,%.1f v%.1f" %s/>' % (l + 6, t, h, r - 6, t, h, st)
    return s
