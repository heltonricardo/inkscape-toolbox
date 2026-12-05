import contextlib
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import warnings

warnings.filterwarnings("ignore")


@contextlib.contextmanager
def quiet():
    fd = None
    try:
        sys.stderr.flush()
        dn = os.open(os.devnull, os.O_WRONLY)
        fd = os.dup(2)
        os.dup2(dn, 2)
        os.close(dn)
    except Exception:
        fd = None
    try:
        yield
    finally:
        if fd is not None:
            try:
                sys.stderr.flush()
            except Exception:
                pass
            os.dup2(fd, 2)
            os.close(fd)


import numpy as np
import inkex
from inkex import Transform

with quiet():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk, GLib
        _r = Gtk.init_check()
        HAS_GTK = bool(_r[0] if isinstance(_r, tuple) else _r)
    except Exception:
        HAS_GTK = False

SKIP_CTX = {"defs", "clipPath", "mask", "marker", "pattern", "symbol", "metadata", "title", "desc", "filter"}
SUB_TEXT = {"tspan", "flowPara", "flowRegion", "flowSpan", "textPath"}
TEXT_ROOTS = {"text", "flowRoot"}
TARGET_CELLS = 200000.0
COMPACT_ROUNDS = 2
TIME_BUDGET = 60.0
MAX_PASSES = 60


def flatten(superpath, n=8):
    t = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
    out = []
    for sub in superpath:
        if len(sub) < 2:
            continue
        parts = []
        for a, b in zip(sub[:-1], sub[1:]):
            p0 = np.array(a[1], float)
            p1 = np.array(a[2], float)
            p2 = np.array(b[0], float)
            p3 = np.array(b[1], float)
            u = 1.0 - t
            parts.append(u ** 3 * p0 + 3 * u ** 2 * t * p1 + 3 * u * t ** 2 * p2 + t ** 3 * p3)
        parts.append(np.array([sub[-1][1]], dtype=float))
        out.append(np.vstack(parts))
    return out or None


def convex_hull(pts):
    p = sorted(set(map(tuple, np.round(pts, 6).tolist())))
    if len(p) <= 2:
        return np.array(p, dtype=float)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo = []
    for q in p:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    up = []
    for q in reversed(p):
        while len(up) >= 2 and cross(up[-2], up[-1], q) <= 0:
            up.pop()
        up.append(q)
    return np.array(lo[:-1] + up[:-1], dtype=float)


def visibility(d):
    try:
        st = d.specified_style()
    except Exception:
        return True, False, None

    def num(key, default=1.0):
        try:
            return float(str(st.get(key, default)))
        except Exception:
            return default

    if str(st.get("display", "inline")).lower() == "none":
        return False, False, None
    if str(st.get("visibility", "visible")).lower() in ("hidden", "collapse"):
        return False, False, None
    if num("opacity") <= 0:
        return False, False, None
    fill = st.get("fill")
    filled = fill is None or str(fill).strip().lower() not in ("none", "transparent", "")
    if filled and num("fill-opacity") <= 0:
        filled = False
    stroke = st.get("stroke")
    stroked = stroke is not None and str(stroke).strip().lower() not in ("none", "transparent", "")
    if stroked and num("stroke-opacity") <= 0:
        stroked = False
    return filled, stroked, st


def in_skipped(d, root):
    p = d
    while p is not None:
        if getattr(p, "tag_name", "") in SKIP_CTX:
            return True
        if p is root:
            return False
        p = p.getparent()
    return False


def shape_geometry(svg, el):
    shapes = []
    fills = []
    pad = 0.0
    for d in el.descendants():
        if not isinstance(d, inkex.ShapeElement) or isinstance(d, inkex.Group):
            continue
        if d.tag_name in SUB_TEXT or in_skipped(d, el):
            continue
        filled, stroked, st = visibility(d)
        if not filled and not stroked:
            continue
        polys = None
        tr = Transform()
        try:
            tr = d.composed_transform()
            p = d.path
            if len(p) > 0:
                polys = flatten(p.transform(tr).to_superpath())
        except Exception:
            polys = None
        if not polys:
            try:
                bb = d.bounding_box(d.getparent().composed_transform())
                if bb is not None:
                    polys = [np.array([[bb.left, bb.top], [bb.right, bb.top],
                                       [bb.right, bb.bottom], [bb.left, bb.bottom]], dtype=float)]
                    filled = True
            except Exception:
                polys = None
        if not polys:
            continue
        shapes.append(polys)
        fills.append(filled)
        if stroked and st is not None:
            try:
                sw = svg.unittouu(str(st.get("stroke-width", "1")))
                det = abs(tr.a * tr.d - tr.b * tr.c)
                pad = max(pad, sw * math.sqrt(det) / 2.0)
            except Exception:
                pass
    return shapes, fills, pad


def pick_angles(hull, pad, step, W, H):
    angles = np.arange(0.0, 180.0, step)
    rad = np.radians(angles)
    c = np.cos(rad)
    s = np.sin(rad)
    X = hull[:, 0:1] * c - hull[:, 1:2] * s
    Y = hull[:, 0:1] * s + hull[:, 1:2] * c
    area = (X.max(0) - X.min(0) + 2 * pad) * (Y.max(0) - Y.min(0) + 2 * pad)
    a0 = float(angles[int(np.argmin(area))])
    base = [0.0, 90.0]
    r = a0 % 90.0
    if min(r, 90.0 - r) > 3.0:
        base += [a0 % 180.0, (a0 + 90.0) % 180.0]
    cand = []
    for a in base:
        for b in (a, a + 180.0):
            b = b % 360.0
            if all(abs(b - q) > 1e-6 for q in cand):
                cand.append(b)
    out = []
    for a in cand:
        rr = math.radians(a)
        cc = math.cos(rr)
        ss = math.sin(rr)
        x = hull[:, 0] * cc - hull[:, 1] * ss
        y = hull[:, 0] * ss + hull[:, 1] * cc
        w = x.max() - x.min() + 2 * pad
        h = y.max() - y.min() + 2 * pad
        if w <= W + 1e-9 and h <= H + 1e-9:
            out.append(a)
    return out or None


def rotate(polys, c, s):
    return [np.column_stack((p[:, 0] * c - p[:, 1] * s, p[:, 0] * s + p[:, 1] * c)) for p in polys]


def fill_polys(polys, ox, oy, cell, h, w):
    edges = []
    org = np.array([ox, oy])
    for p in polys:
        g = (p - org) / cell - 0.5
        edges.append(np.hstack((g, np.roll(g, -1, axis=0))))
    e = np.vstack(edges)
    x1, y1, x2, y2 = e[:, 0], e[:, 1], e[:, 2], e[:, 3]
    rows = np.arange(h, dtype=float)[None, :]
    a = y1[:, None]
    b = y2[:, None]
    cond = ((a <= rows) & (rows < b)) | ((b <= rows) & (rows < a))
    ei, ri = np.nonzero(cond)
    if ei.size == 0:
        return np.zeros((h, w), dtype=bool)
    xs = x1[ei] + (ri - y1[ei]) * (x2[ei] - x1[ei]) / (y2[ei] - y1[ei])
    j = np.clip(np.ceil(xs).astype(np.int64), 0, w)
    diff = np.bincount(ri.astype(np.int64) * (w + 1) + j, minlength=h * (w + 1)).reshape(h, w + 1)
    return (np.cumsum(diff, axis=1)[:, :w] & 1).astype(bool)


def trace_polys(polys, ox, oy, cell, h, w, m):
    org = np.array([ox, oy])
    for p in polys:
        a = (p - org) / cell - 0.5
        b = np.roll(a, -1, axis=0)
        d = np.abs(b - a).max(axis=1)
        cnt = np.maximum(np.ceil(d * 2).astype(np.int64), 1)
        idx = np.repeat(np.arange(len(a)), cnt)
        pos = np.arange(idx.size) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        tt = (pos / cnt[idx])[:, None]
        pts = a[idx] * (1 - tt) + b[idx] * tt
        ix = np.clip(np.rint(pts[:, 0]).astype(np.int64), 0, w - 1)
        iy = np.clip(np.rint(pts[:, 1]).astype(np.int64), 0, h - 1)
        m[iy, ix] = True


def dilate(m, r):
    if r <= 0:
        return m
    h, w = m.shape
    out = m.copy()
    for dy in range(-r, r + 1):
        wx = int(math.isqrt(r * r - dy * dy))
        ys = slice(max(0, dy), h + min(0, dy))
        yd = slice(max(0, -dy), h + min(0, -dy))
        for dx in range(-wx, wx + 1):
            if dx == 0 and dy == 0:
                continue
            xs = slice(max(0, dx), w + min(0, dx))
            xd = slice(max(0, -dx), w + min(0, -dx))
            out[ys, xs] |= m[yd, xd]
    return out


def make_candidate(shapes, fills, pad, ang, cell):
    rad = math.radians(ang)
    c = math.cos(rad)
    s = math.sin(rad)
    rs = [rotate(sh, c, s) for sh in shapes]
    allp = np.vstack([q for sh in rs for q in sh])
    mnx, mny = allp.min(axis=0)
    mxx, mxy = allp.max(axis=0)
    kp = int(math.ceil(pad / cell)) if pad > 0 else 0
    b = kp + 2
    ox = mnx - b * cell
    oy = mny - b * cell
    w = int(math.ceil((mxx - ox) / cell)) + b + 1
    h = int(math.ceil((mxy - oy) / cell)) + b + 1
    m = np.zeros((h, w), dtype=bool)
    for sh, filled in zip(rs, fills):
        if filled:
            m |= fill_polys(sh, ox, oy, cell, h, w)
        trace_polys(sh, ox, oy, cell, h, w, m)
    m = dilate(m, kp)
    ys = np.nonzero(m.any(axis=1))[0]
    xs = np.nonzero(m.any(axis=0))[0]
    if ys.size == 0 or xs.size == 0:
        return None
    y0, y1 = int(ys[0]), int(ys[-1]) + 1
    x0, x1 = int(xs[0]), int(xs[-1]) + 1
    m = np.ascontiguousarray(m[y0:y1, x0:x1])
    ox = float(ox + x0 * cell)
    oy = float(oy + y0 * cell)
    py, px = np.nonzero(m)
    return {
        "mask": m, "h": int(m.shape[0]), "w": int(m.shape[1]), "c": c, "s": s,
        "ox": ox, "oy": oy, "cy": float(py.mean()), "cx": float(px.mean()),
        "area": int(m.sum()), "F": None, "occ": None, "occ_r": -1, "keep": False,
    }


def cand_fft(cd, cy, cx, full):
    if full and cd["F"] is not None:
        return cd["F"]
    pad = np.zeros((cy, cx), dtype=np.float32)
    pad[:cd["h"], :cd["w"]] = cd["mask"]
    F = np.conj(np.fft.rfft2(pad)).astype(np.complex64)
    if full and cd["keep"]:
        cd["F"] = F
    return F


def occ_mask(cd, R):
    om = cd["occ"]
    if om is None or cd["occ_r"] != R:
        om = dilate(np.pad(cd["mask"], R), R) if R > 0 else cd["mask"]
        cd["occ"] = om
        cd["occ_r"] = R
    return om


def pos_score(cd, x, y, mode):
    if mode == 0:
        return (y + 0.5 * (cd["h"] + cd["cy"]), x)
    return (x + 0.5 * (cd["w"] + cd["cx"]), y)


def find_spot(occ, cs, mode, cy=None, cx=None):
    Hb, Wb = occ.shape
    if cy is None:
        cy = Hb
    if cx is None:
        cx = Wb
    full = cy == Hb and cx == Wb
    F = np.fft.rfft2(occ[:cy, :cx])
    best = None
    for ci, cd in enumerate(cs):
        mh = cd["h"]
        mw = cd["w"]
        if mh > cy or mw > cx:
            continue
        Fc = cand_fft(cd, cy, cx, full)
        ov = np.fft.irfft2(F * Fc, s=(cy, cx))
        valid = ov[:cy - mh + 1, :cx - mw + 1] < 0.5
        if not valid.any():
            continue
        if mode == 0:
            kk = int(np.argmax(valid.ravel()))
            y, x = divmod(kk, valid.shape[1])
        else:
            kk = int(np.argmax(valid.T.ravel()))
            x, y = divmod(kk, valid.shape[0])
        score = pos_score(cd, x, y, mode)
        if best is None or score < best[0]:
            best = (score, ci, x, y)
    return best


def stamp(occ, cd, x, y, R, val=1.0):
    om = occ_mask(cd, R)
    Hb, Wb = occ.shape
    y0 = y - R
    x0 = x - R
    ys = max(0, -y0)
    xs = max(0, -x0)
    ye = min(om.shape[0], Hb - y0)
    xe = min(om.shape[1], Wb - x0)
    if ye > ys and xe > xs:
        sub = occ[y0 + ys:y0 + ye, x0 + xs:x0 + xe]
        sub[om[ys:ye, xs:xe]] += val


def run_pass(items, order, Hb, Wb, R, mode, cancel, tick):
    occ = np.zeros((Hb, Wb), dtype=np.float32)
    placed = {}
    lost = []
    for n, i in enumerate(order):
        if cancel.is_set():
            return None
        cs = items[i]["cands"]
        best = find_spot(occ, cs, mode)
        if best is None:
            lost.append(i)
        else:
            _, ci, x, y = best
            stamp(occ, cs[ci], x, y, R)
            placed[i] = (ci, x, y)
        tick(n + 1)
    return placed, lost, occ


def compact(items, placed, occ, mode, R, cancel, tick):
    Hb, Wb = occ.shape
    total = COMPACT_ROUNDS * len(placed)
    done = 0

    def sc(i):
        ci, x, y = placed[i]
        return pos_score(items[i]["cands"][ci], x, y, mode)

    for rnd in range(COMPACT_ROUNDS):
        order = sorted(placed, key=sc, reverse=True)
        moved = 0
        for i in order:
            if cancel.is_set():
                return False
            ci, x, y = placed[i]
            cs = items[i]["cands"]
            cd = cs[ci]
            old = pos_score(cd, x, y, mode)
            stamp(occ, cd, x, y, R, -1.0)
            if mode == 0:
                cy = min(Hb, y + cd["h"])
                cx = Wb
            else:
                cy = Hb
                cx = min(Wb, x + cd["w"])
            best = find_spot(occ, cs, mode, cy, cx)
            if best is not None and best[0] < old:
                _, nci, nx, ny = best
                placed[i] = (nci, nx, ny)
                stamp(occ, cs[nci], nx, ny, R)
                moved += 1
            else:
                stamp(occ, cd, x, y, R)
            done += 1
            tick(done, total)
        if moved == 0:
            break
    return True


def extents(items, placed, cell):
    x0 = y0 = float("inf")
    x1 = y1 = float("-inf")
    for i, (ci, x, y) in placed.items():
        cd = items[i]["cands"][ci]
        x0 = min(x0, x * cell)
        y0 = min(y0, y * cell)
        x1 = max(x1, (x + cd["w"]) * cell)
        y1 = max(y1, (y + cd["h"]) * cell)
    return x0, y0, x1, y1


def run_with_ui(job):
    cancel = threading.Event()
    state = {"result": None, "error": None}

    if not HAS_GTK:
        def report(frac, stage, count):
            pass
        try:
            state["result"] = job(report, cancel)
        except Exception:
            state["error"] = traceback.format_exc()
        return state

    win = Gtk.Window(title="Smart Nesting")
    win.set_default_size(420, -1)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_keep_above(True)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.set_border_width(14)
    stage = Gtk.Label(label="Starting...", xalign=0)
    count = Gtk.Label(label="", xalign=0)
    bar = Gtk.ProgressBar()
    bar.set_show_text(True)
    btn = Gtk.Button(label="Cancel")
    box.pack_start(stage, False, False, 0)
    box.pack_start(bar, False, False, 0)
    box.pack_start(count, False, False, 0)
    box.pack_start(btn, False, False, 0)
    win.add(box)

    def update(frac, st, ct):
        bar.set_fraction(min(max(frac, 0.0), 1.0))
        bar.set_text("%d%%" % int(frac * 100))
        stage.set_text(st)
        count.set_text(ct)
        return False

    def report(frac, st, ct):
        GLib.idle_add(update, frac, st, ct)

    def on_cancel(*_):
        cancel.set()
        btn.set_sensitive(False)
        stage.set_text("Cancelling...")

    def on_delete(*_):
        on_cancel()
        return True

    def finish():
        win.destroy()
        Gtk.main_quit()
        return False

    def work():
        try:
            state["result"] = job(report, cancel)
        except Exception:
            state["error"] = traceback.format_exc()
        GLib.idle_add(finish)

    btn.connect("clicked", on_cancel)
    win.connect("delete-event", on_delete)
    with quiet():
        win.show_all()
        threading.Thread(target=work, daemon=True).start()
        Gtk.main()
    return state


class SmartNesting(inkex.EffectExtension):
    def add_arguments(self, pars):
        pars.add_argument("--margin", type=float, default=10.0)
        pars.add_argument("--gap", type=float, default=3.0)
        pars.add_argument("--step", type=float, default=1.0)

    def has_text(self, el):
        for d in el.descendants():
            if getattr(d, "tag_name", "") in TEXT_ROOTS:
                return True
        return False

    def convert_texts(self):
        exe = shutil.which("inkscape")
        if not exe:
            return None
        tmp = tempfile.mkdtemp()
        try:
            src = os.path.join(tmp, "in.svg")
            dst = os.path.join(tmp, "out.svg")
            self.document.write(src)
            act = "select-all:all;object-to-path;export-filename:%s;export-do" % dst
            subprocess.run([exe, "--without-gui", "--actions=" + act, src],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=180, check=False)
            if os.path.exists(dst):
                return inkex.load_svg(dst).getroot()
        except Exception:
            return None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return None

    def compute(self, sel, W, H, gap, step, report, cancel):
        n = len(sel)
        last = [0.0]

        def prog(frac, stage, count, force=False):
            now = time.monotonic()
            if force or now - last[0] >= 0.05:
                last[0] = now
                report(frac, stage, count)

        cell = math.sqrt(W * H / TARGET_CELLS)
        Wb = max(1, int(W / cell))
        Hb = max(1, int(H / cell))
        R = int(math.ceil(gap / cell)) if gap > 0 else 0

        conv = None
        if any(self.has_text(el) for el in sel):
            prog(0.0, "Measuring text outlines", "", True)
            conv = self.convert_texts()
            if cancel.is_set():
                return None

        items = []
        groups = {}
        skipped = 0
        for i, el in enumerate(sel):
            if cancel.is_set():
                return None
            prog(0.05 * i / n, "Analyzing shapes", "%d / %d objects" % (i, n))
            src = el
            if conv is not None and self.has_text(el):
                alt = conv.getElementById(el.get_id())
                if alt is not None:
                    src = alt
            shapes, fills, pad = shape_geometry(self.svg, src)
            if not shapes:
                skipped += 1
                continue
            allp = np.vstack([p for sh in shapes for p in sh])
            org = allp.min(axis=0)
            relall = allp - org
            sig = (len(shapes), tuple(fills), round(pad, 2), relall.shape[0],
                   hash(np.round(relall * 20).astype(np.int64).tobytes()))
            g = groups.get(sig)
            if g is None:
                angs = pick_angles(convex_hull(relall), pad, step, W, H)
                if angs is None:
                    return {"error": "Object '%s' is larger than the usable page area." % el.get_id()}
                g = {"shapes": [[p - org for p in sh] for sh in shapes], "fills": fills, "pad": pad,
                     "angles": angs, "n": 0, "cands": None, "first": el.get_id()}
                groups[sig] = g
            g["n"] += 1
            items.append({"el": el, "org": org, "group": g})
        if not items:
            return {"error": "No visible objects in the selection."}
        k = len(items)

        gl = list(groups.values())
        for j, g in enumerate(gl):
            if cancel.is_set():
                return None
            prog(0.05 + 0.20 * j / len(gl), "Building contours", "%d / %d distinct shapes" % (j, len(gl)))
            seen = set()
            cs = []
            for a in g["angles"]:
                cd = make_candidate(g["shapes"], g["fills"], g["pad"], a, cell)
                if cd is None or cd["h"] > Hb or cd["w"] > Wb:
                    continue
                key = (cd["h"], cd["w"], hash(cd["mask"].tobytes()))
                if key in seen:
                    continue
                seen.add(key)
                cd["keep"] = g["n"] > 1
                cs.append(cd)
            if not cs:
                return {"error": "Object '%s' does not fit inside the page with the current margin." % g["first"]}
            g["cands"] = cs
            g["seen"] = seen
        for it in items:
            it["cands"] = it["group"]["cands"]

        c0 = lambda i: items[i]["cands"][0]
        base_orders = [
            sorted(range(k), key=lambda i: -c0(i)["area"]),
            sorted(range(k), key=lambda i: -max(c0(i)["h"], c0(i)["w"])),
            sorted(range(k), key=lambda i: -c0(i)["h"]),
            sorted(range(k), key=lambda i: -c0(i)["w"]),
        ]
        rng = random.Random(7)
        best = None
        t0 = time.monotonic()
        si = 0
        while si < MAX_PASSES:
            elapsed = time.monotonic() - t0
            if si >= 2 and elapsed >= TIME_BUDGET:
                break
            if si < 8:
                order = base_orders[si // 2]
                mode = si % 2
            else:
                order = sorted(range(k), key=lambda i: -c0(i)["area"] * rng.uniform(0.6, 1.4))
                mode = rng.randint(0, 1)

            def tick(c, si=si, elapsed=elapsed):
                f = 0.25 + 0.50 * min(1.0, elapsed / TIME_BUDGET)
                prog(f, "Trying layouts (attempt %d)" % (si + 1), "%d / %d objects placed" % (c, k))

            out = run_pass(items, order, Hb, Wb, R, mode, cancel, tick)
            if out is None:
                return None
            placed, lost, occ = out
            if placed:
                ex = extents(items, placed, cell)
                area = (ex[2] - ex[0]) * (ex[3] - ex[1])
                key = (len(lost), area)
                if best is None or key < best[0]:
                    best = (key, placed, lost, occ, mode)
            si += 1
        if best is None:
            return {"error": "The objects do not fit inside the page with the current margin and spacing."}
        _, placed, lost, occ, mode = best

        def ctick(c, total):
            prog(0.75 + 0.17 * c / total, "Compacting layout", "%d / %d moves tested" % (c, total))

        if not compact(items, placed, occ, mode, R, cancel, ctick):
            return None

        still = []
        for j, i in enumerate(lost):
            if cancel.is_set():
                return None
            prog(0.92 + 0.08 * j / len(lost), "Fitting leftovers", "%d / %d objects" % (j, len(lost)), True)
            it = items[i]
            g = it["group"]
            cs = it["cands"]
            for a in range(0, 360, 15):
                cd = make_candidate(g["shapes"], g["fills"], g["pad"], float(a), cell)
                if cd is None or cd["h"] > Hb or cd["w"] > Wb:
                    continue
                key = (cd["h"], cd["w"], hash(cd["mask"].tobytes()))
                if key in g["seen"]:
                    continue
                g["seen"].add(key)
                cs.append(cd)
            b = find_spot(occ, cs, mode)
            if b is None:
                still.append(i)
            else:
                _, ci, x, y = b
                stamp(occ, cs[ci], x, y, R)
                placed[i] = (ci, x, y)

        ex = extents(items, placed, cell)

        outside = {}
        gx = Wb + 10
        cx = gx
        cy = 0
        rh = 0
        lim = gx + Wb
        for i in still:
            cd = items[i]["cands"][0]
            if cx + cd["w"] > lim:
                cx = gx
                cy += rh
                rh = 0
            if cy + cd["h"] > Hb:
                gx += Wb + 10
                cx = gx
                lim = gx + Wb
                cy = 0
                rh = 0
            outside[i] = (0, cx, cy)
            cx += cd["w"]
            rh = max(rh, cd["h"])
        return {"placed": placed, "outside": outside, "extents": ex, "items": items, "cell": cell, "skipped": skipped}

    def effect(self):
        sel = list(self.svg.selection)
        if not sel:
            inkex.errormsg("Select at least one object.")
            return
        page = self.svg.get_page_bbox()
        m = self.svg.unittouu("%fmm" % self.options.margin)
        gap = self.svg.unittouu("%fmm" % self.options.gap)
        W = page.width - 2 * m
        H = page.height - 2 * m
        if W <= 0 or H <= 0:
            inkex.errormsg("Margin is larger than the page.")
            return
        step = max(0.1, self.options.step)

        state = run_with_ui(lambda report, cancel: self.compute(sel, W, H, gap, step, report, cancel))
        if state["error"]:
            inkex.errormsg(state["error"])
            return
        res = state["result"]
        if res is None:
            inkex.errormsg("Cancelled. No changes were made.")
            return
        if "error" in res:
            inkex.errormsg(res["error"])
            return

        cell = res["cell"]
        items = res["items"]
        x0, y0, x1, y1 = res["extents"]
        offx = W / 2.0 - (x0 + x1) / 2.0
        offy = H / 2.0 - (y0 + y1) / 2.0
        px = page.left + m
        py = page.top + m

        def apply(i, ci, x, y, dx, dy):
            it = items[i]
            el = it["el"]
            cd = it["cands"][ci]
            c = cd["c"]
            s = cd["s"]
            org = it["org"]
            rx = c * org[0] - s * org[1]
            ry = s * org[0] + c * org[1]
            tx = px + dx + x * cell - cd["ox"] - rx
            ty = py + dy + y * cell - cd["oy"] - ry
            M = Transform(matrix=((c, -s, tx), (s, c, ty)))
            parent = el.getparent()
            P = parent.composed_transform() if hasattr(parent, "composed_transform") else Transform()
            el.transform = (-P) @ M @ P @ el.transform

        for i, (ci, x, y) in res["placed"].items():
            apply(i, ci, x, y, offx, offy)
        for i, (ci, x, y) in res["outside"].items():
            apply(i, ci, x, y, 0.0, 0.0)
        if res["outside"]:
            inkex.errormsg("%d object(s) do not fit on the page and were moved to the right of it." % len(res["outside"]))
        if res["skipped"]:
            inkex.errormsg("%d object(s) without visible geometry were skipped." % res["skipped"])


if __name__ == "__main__":
    SmartNesting().run()
