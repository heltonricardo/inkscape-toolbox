#!/usr/bin/env python3
import math
import inkex

TBL = bytes.maketrans(b"\x00\x01", b"01")


def num(value, default):
    try:
        return float(str(value).replace("px", "").strip())
    except Exception:
        return default


def get_style(node):
    try:
        return node.specified_style()
    except Exception:
        return node.style


def orient(poly):
    s = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return poly if s >= 0 else poly[::-1]


def flatten(sub, ox, oy, inv):
    def conv(p):
        return ((p[0] - ox) * inv, (p[1] - oy) * inv)

    pts = []
    nodes = []
    for i in range(len(sub) - 1):
        p0 = conv(sub[i][1])
        p1 = conv(sub[i][2])
        p2 = conv(sub[i + 1][0])
        p3 = conv(sub[i + 1][1])
        nodes.append(len(pts))
        if p1 == p0 and p2 == p3:
            pts.append(p0)
            continue
        length = (
            math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            + math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            + math.hypot(p3[0] - p2[0], p3[1] - p2[1])
        )
        steps = max(2, min(100, int(length / 2.0) + 2))
        for j in range(steps):
            t = j / steps
            mt = 1.0 - t
            a = mt * mt * mt
            b = 3 * mt * mt * t
            c = 3 * mt * t * t
            d = t * t * t
            pts.append(
                (
                    a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
                )
            )
    nodes.append(len(pts))
    pts.append(conv(sub[-1][1]))
    return pts, nodes


def stroke_polys(pts, nodes, h, out):
    h = max(h, 0.5)
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        dx = x1 - x0
        dy = y1 - y0
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        nx = -dy / length * h
        ny = dx / length * h
        out.append(
            orient(
                [
                    (x0 + nx, y0 + ny),
                    (x1 + nx, y1 + ny),
                    (x1 - nx, y1 - ny),
                    (x0 - nx, y0 - ny),
                ]
            )
        )
    if h >= 0.6:
        for i in nodes:
            x, y = pts[i]
            out.append(
                orient(
                    [
                        (
                            x + h * math.cos(a * math.pi / 6),
                            y + h * math.sin(a * math.pi / 6),
                        )
                        for a in range(12)
                    ]
                )
            )


def fill_polys(mask, W, H, ones, polys, evenodd):
    rows = {}
    for poly in polys:
        n = len(poly)
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            if y0 == y1:
                continue
            if y0 < y1:
                xa, ya, xb, yb, d = x0, y0, x1, y1, 1
            else:
                xa, ya, xb, yb, d = x1, y1, x0, y0, -1
            slope = (xb - xa) / (yb - ya)
            rs = max(0, math.ceil(ya - 0.5))
            re = min(H - 1, math.ceil(yb - 0.5) - 1)
            for y in range(rs, re + 1):
                rows.setdefault(y, []).append((xa + (y + 0.5 - ya) * slope, d))
    for y, xs in rows.items():
        xs.sort()
        w = 0
        start = 0.0
        base = y * W
        for x, d in xs:
            if evenodd:
                if w == 0:
                    start = x
                    w = 1
                    continue
                w = 0
                emit = True
            else:
                if w == 0:
                    start = x
                w += d
                emit = w == 0
            if emit:
                a = max(0, math.ceil(start - 0.5))
                b = min(W, math.ceil(x - 0.5))
                if b > a:
                    mask[base + a : base + b] = ones[: b - a]


def rdp(pts, eps):
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        s, e = stack.pop()
        if e <= s + 1:
            continue
        ax, ay = pts[s]
        bx, by = pts[e]
        dx = bx - ax
        dy = by - ay
        length = math.hypot(dx, dy)
        best = -1.0
        bi = -1
        for i in range(s + 1, e):
            px, py = pts[i]
            if length == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                d = abs(dy * (px - ax) - dx * (py - ay)) / length
            if d > best:
                best = d
                bi = i
        if best > eps:
            keep[bi] = True
            stack.append((s, bi))
            stack.append((bi, e))
    return [p for p, k in zip(pts, keep) if k]


def simplify(loop, eps):
    n = len(loop)
    if n <= 4:
        return loop
    x0, y0 = loop[0]
    far = max(range(n), key=lambda i: (loop[i][0] - x0) ** 2 + (loop[i][1] - y0) ** 2)
    a = rdp(loop[: far + 1], eps)
    b = rdp(loop[far:] + [loop[0]], eps)
    return a[:-1] + b[:-1]


def row_to_int(chunk):
    return int(bytes(chunk).translate(TBL)[::-1], 2)


def hdilate(v, d):
    res = v
    cur = 0
    while cur < d:
        step = min(max(cur, 1), d - cur)
        res |= (res << step) | (res >> step)
        cur += step
    return res


def dilate_rows(rows, r, W):
    if r <= 0:
        return list(rows)
    H = len(rows)
    full = (1 << W) - 1
    out = [0] * H
    last_dx = -1
    cache = None
    for dy in range(r + 1):
        dx = int(math.sqrt(r * r - dy * dy))
        if dx != last_dx:
            cache = [hdilate(v, dx) if v else 0 for v in rows]
            last_dx = dx
        for y in range(H):
            hd = cache[y]
            if not hd:
                continue
            if y + dy < H:
                out[y + dy] |= hd
            if dy and y - dy >= 0:
                out[y - dy] |= hd
    return [v & full for v in out]


def iter_bits(v):
    while v:
        low = v & -v
        yield low.bit_length() - 1
        v ^= low


def smooth_loop(pts, s, passes):
    n = len(pts)
    s = min(s, (n - 1) // 2)
    if s < 1:
        return [(float(x), float(y)) for x, y in pts]
    cur = [(float(x), float(y)) for x, y in pts]
    w = 2 * s + 1
    for _ in range(passes):
        n = len(cur)
        ex = [p[0] for p in cur[-s:]] + [p[0] for p in cur] + [p[0] for p in cur[:s]]
        ey = [p[1] for p in cur[-s:]] + [p[1] for p in cur] + [p[1] for p in cur[:s]]
        px = [0.0]
        py = [0.0]
        for i in range(len(ex)):
            px.append(px[-1] + ex[i])
            py.append(py[-1] + ey[i])
        cur = [((px[i + w] - px[i]) / w, (py[i + w] - py[i]) / w) for i in range(n)]
    return cur


def to_bezier(loop, ox, oy, ps):
    n = len(loop)
    P = [(ox + x * ps, oy + y * ps) for x, y in loop]
    T = []
    for i in range(n):
        a = P[i - 1]
        b = P[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        l = math.hypot(dx, dy)
        T.append((dx / l, dy / l) if l > 0 else (0.0, 0.0))
    d = ["M {:.4f},{:.4f}".format(P[0][0], P[0][1])]
    for i in range(n):
        j = (i + 1) % n
        seg = math.hypot(P[j][0] - P[i][0], P[j][1] - P[i][1]) / 3.0
        d.append(
            "C {:.4f},{:.4f} {:.4f},{:.4f} {:.4f},{:.4f}".format(
                P[i][0] + T[i][0] * seg,
                P[i][1] + T[i][1] * seg,
                P[j][0] - T[j][0] * seg,
                P[j][1] - T[j][1] * seg,
                P[j][0],
                P[j][1],
            )
        )
    d.append("Z")
    return " ".join(d)


class FillEnclosedHoles(inkex.EffectExtension):

    def add_arguments(self, pars):
        pars.add_argument("--outline", type=float, default=3.0)
        pars.add_argument("--resolution", type=int, default=1000)
        pars.add_argument("--tolerance", type=float, default=0.25)
        pars.add_argument("--smooth", type=int, default=4)
        pars.add_argument("--minpixels", type=int, default=4)

    def collect(self, selected):
        shapes = []
        for el in selected:
            for node in el.iter():
                if not isinstance(node, inkex.ShapeElement):
                    continue
                if isinstance(node, (inkex.Group, inkex.Use)):
                    continue
                try:
                    tr = node.composed_transform()
                    style = get_style(node)
                    path = node.path.to_absolute().transform(tr)
                    sp = inkex.paths.CubicSuperPath(path)
                except Exception:
                    continue
                if str(style.get("display", "")).strip() == "none":
                    continue
                fill = str(style.get("fill", "black")).strip()
                filled = fill != "none" and num(style.get("fill-opacity", 1), 1) > 0
                stroke = str(style.get("stroke", "none")).strip()
                scale = math.sqrt(abs(tr.a * tr.d - tr.b * tr.c))
                sw = num(style.get("stroke-width", 1), 1) * scale
                stroked = (
                    stroke != "none"
                    and num(style.get("stroke-opacity", 1), 1) > 0
                    and sw > 0
                )
                if not filled and not stroked:
                    continue
                subs = []
                for sub in sp:
                    nodes = [
                        (
                            (n[0][0], n[0][1]),
                            (n[1][0], n[1][1]),
                            (n[2][0], n[2][1]),
                        )
                        for n in sub
                    ]
                    if len(nodes) >= 2:
                        subs.append(nodes)
                if not subs:
                    continue
                shapes.append(
                    {
                        "subs": subs,
                        "filled": filled,
                        "stroked": stroked,
                        "sw": sw if stroked else 0.0,
                        "evenodd": str(style.get("fill-rule", "nonzero")).strip()
                        == "evenodd",
                    }
                )
        return shapes

    def effect(self):
        selected = list(self.svg.selection.values())
        if not selected:
            raise inkex.AbortExtension("Selecione os objetos que deseja processar.")

        shapes = self.collect(selected)
        if not shapes:
            raise inkex.AbortExtension(
                "Nenhum path/forma com preenchimento ou contorno na seleção. "
                "Converta textos com Path > Object to Path."
            )

        xs = []
        ys = []
        pad = 0.0
        for s in shapes:
            pad = max(pad, s["sw"] / 2.0)
            for sub in s["subs"]:
                for n in sub:
                    for p in n:
                        xs.append(p[0])
                        ys.append(p[1])
        minx = min(xs) - pad
        miny = min(ys) - pad
        bw = max(xs) + pad - minx
        bh = max(ys) + pad - miny
        ps = max(bw, bh) / float(self.options.resolution)
        if ps <= 0:
            raise inkex.AbortExtension("Geometria inválida.")
        inv = 1.0 / ps

        outline = max(0.0, self.options.outline)
        r = int(math.ceil(outline / ps)) if outline > 0 else 0
        if r > 600:
            raise inkex.AbortExtension(
                "Contorno grande demais para a resolução atual. "
                "Reduza o contorno ou a resolução."
            )
        margin = r + 3
        ox = minx - margin * ps
        oy = miny - margin * ps
        W = int(math.ceil(bw / ps)) + 2 * margin + 1
        H = int(math.ceil(bh / ps)) + 2 * margin + 1

        mask = bytearray(W * H)
        ones = b"\x01" * W

        for s in shapes:
            fills = []
            strokes = []
            for sub in s["subs"]:
                pts, nodes = flatten(sub, ox, oy, inv)
                if s["filled"] and len(pts) >= 3:
                    fills.append(pts)
                if s["stroked"]:
                    stroke_polys(pts, nodes, s["sw"] * inv / 2.0, strokes)
            if fills:
                fill_polys(mask, W, H, ones, fills, s["evenodd"])
            if strokes:
                fill_polys(mask, W, H, ones, strokes, False)

        seen = bytearray(mask)
        seen[0] = 2
        stack = [0]
        last_row = W * (H - 1)
        while stack:
            i = stack.pop()
            x = i % W
            if x > 0 and not seen[i - 1]:
                seen[i - 1] = 2
                stack.append(i - 1)
            if x < W - 1 and not seen[i + 1]:
                seen[i + 1] = 2
                stack.append(i + 1)
            if i >= W and not seen[i - W]:
                seen[i - W] = 2
                stack.append(i - W)
            if i < last_row and not seen[i + W]:
                seen[i + W] = 2
                stack.append(i + W)

        hole = bytearray(W * H)
        found = 0
        pos = 0
        while True:
            pos = seen.find(0, pos)
            if pos < 0:
                break
            comp = [pos]
            seen[pos] = 3
            k = 0
            while k < len(comp):
                i = comp[k]
                k += 1
                for j in (i - 1, i + 1, i - W, i + W):
                    if not seen[j]:
                        seen[j] = 3
                        comp.append(j)
            if len(comp) >= self.options.minpixels:
                for i in comp:
                    hole[i] = 1
                found += 1

        if not found and r == 0:
            raise inkex.AbortExtension(
                "Nenhum buraco fechado detectado. Aumente a resolução ou verifique "
                "se o desenho realmente fecha a região."
            )

        total = W * H
        filled = (int.from_bytes(mask, "big") | int.from_bytes(hole, "big")).to_bytes(
            total, "big"
        )

        rows = [row_to_int(filled[y * W : (y + 1) * W]) for y in range(H)]
        rows = dilate_rows(rows, r, W)

        Wv = W + 1
        nxt = {}

        def add(a, b):
            nxt.setdefault(a, []).append(b)

        for y in range(H):
            v = rows[y]
            if not v:
                continue
            up = rows[y - 1] if y > 0 else 0
            dn = rows[y + 1] if y < H - 1 else 0
            for x in iter_bits(v & ~up):
                add(y * Wv + x, y * Wv + x + 1)
            for x in iter_bits(v & ~(v >> 1)):
                add(y * Wv + x + 1, (y + 1) * Wv + x + 1)
            for x in iter_bits(v & ~dn):
                add((y + 1) * Wv + x + 1, (y + 1) * Wv + x)
            for x in iter_bits(v & ~(v << 1)):
                add((y + 1) * Wv + x, y * Wv + x)

        parts = []
        while nxt:
            start = next(iter(nxt))
            keys = [start]
            cur = start
            while True:
                lst = nxt.get(cur)
                if not lst:
                    break
                nk = lst.pop()
                if not lst:
                    del nxt[cur]
                if nk == start:
                    break
                keys.append(nk)
                cur = nk
            loop = [(k % Wv, k // Wv) for k in keys]
            if len(loop) < 8:
                continue
            loop = smooth_loop(loop, self.options.smooth, 3)
            loop = simplify(loop, self.options.tolerance)
            if len(loop) < 3:
                continue
            parts.append(to_bezier(loop, ox, oy, ps))

        if not parts:
            raise inkex.AbortExtension("Falha ao vetorizar o resultado.")

        ids = set(e.get("id") for e in selected)
        first = None
        for e in self.svg.iter():
            if e.get("id") in ids:
                first = e
                break
        if first is None:
            first = selected[0]

        parent = first.getparent()
        group = inkex.Group()
        group.set("id", self.svg.get_unique_id("white-base"))
        group.set("inkscape:label", "White base")
        if not isinstance(parent, inkex.SvgDocumentElement):
            group.transform = -parent.composed_transform()

        white = inkex.PathElement()
        white.set("d", " ".join(parts))
        white.set(
            "style",
            "fill:#ffffff;fill-opacity:1;fill-rule:evenodd;stroke:none",
        )
        group.add(white)
        parent.insert(parent.index(first), group)


if __name__ == "__main__":
    FillEnclosedHoles().run()
