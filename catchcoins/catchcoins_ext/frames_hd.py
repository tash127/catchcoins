"""The showcase frames, drawn at 3x size with metal ramps, gems, beads and filigree (every frame except Eclipse, Supernova and Cherry blossom).

`draw(canvas, box, key, radius)` draws the frame into a window around `box` of the picture and pastes it back. It returns False for a frame it
doesn't draw, so the caller can use the older drawing. Each frame is a function `f_<key>(L, size, box, radius)` drawing on the transparent layer L."""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

# ---- fx ----
"""Toolkit for refined showcase frames: supersampled layers, metal ramps, beads, gems, filigree."""

S = 3  # supersample


def rr(size, box, grow, radius):
    """A filled rounded rectangle mask at S scale (box grown by `grow`)."""
    x0, y0, x1, y1 = box
    m = Image.new("L", (size[0] * S, size[1] * S), 0)
    ImageDraw.Draw(m).rounded_rectangle([(x0 - grow) * S, (y0 - grow) * S, (x1 + grow) * S, (y1 + grow) * S], radius=max(1, (radius + grow)) * S, fill=255)
    return m


def ring(size, box, grow, width, radius):
    return ImageChops.subtract(rr(size, box, grow, radius), rr(size, box, grow - width, radius))


def grad(size, stops, angle=45.0, bbox=None, region=None):
    """A linear colour ramp (stops: [(t, (r,g,b)), ...]) at S scale, running along `angle` degrees across bbox.
    `region` (x0, y0, x1, y1) works out only that window (the rest stays black), for a small shape on a big picture."""
    w, h = size[0] * S, size[1] * S
    x0, y0, x1, y1 = [v * S for v in (bbox or (0, 0, size[0], size[1]))]
    a = math.radians(angle); dx, dy = math.cos(a), math.sin(a)
    corners_ = [(x0 * dx + y0 * dy), (x1 * dx + y0 * dy), (x0 * dx + y1 * dy), (x1 * dx + y1 * dy)]
    lo, hi = min(corners_), max(corners_)
    rx0, ry0, rx1, ry1 = 0, 0, w, h
    if region is not None:
        rx0, ry0 = max(0, int(region[0] * S)), max(0, int(region[1] * S))
        rx1, ry1 = min(w, int(region[2] * S) + 1), min(h, int(region[3] * S) + 1)
        if rx1 <= rx0 or ry1 <= ry0:
            return Image.new("RGB", (w, h), (0, 0, 0))
    # a 1D ramp (flat, then the colours from t=0 to t=1, then flat) stretched along the angle with an affine transform (Pillow only, no numpy)
    K = 3072
    span = max(1e-6, hi - lo)
    ts_ = [(x_ * dx + y_ * dy - lo) / span for x_ in (rx0, rx1) for y_ in (ry0, ry1)]
    left = min(int(math.ceil(max(0.0, -min(ts_)) * K)) + 4, 60000)
    right = min(int(math.ceil(max(0.0, max(ts_) - 1) * K)) + 4, 60000)
    row = []
    for k in range(K):
        t = (k + 0.5) / K
        for j in range(len(stops) - 1):
            if t <= stops[j + 1][0] or j == len(stops) - 2:
                t0, c0 = stops[j]; t1, c1 = stops[j + 1]
                f = 0 if t1 <= t0 else min(1.0, max(0.0, (t - t0) / (t1 - t0)))
                row.append(tuple(int(c0[c] + (c1[c] - c0[c]) * f) for c in range(3)))
                break
    mid = Image.new("RGB", (K, 4)); mid.putdata(row * 4)
    ramp = Image.new("RGB", (left + K + right, 4), tuple(stops[0][1]))
    ramp.paste(Image.new("RGB", (right, 4), tuple(stops[-1][1])), (left + K, 0))
    ramp.paste(mid, (left, 0))
    c = left + K * ((rx0 - 0.5) * dx + (ry0 - 0.5) * dy - lo) / span
    piece = ramp.transform((rx1 - rx0, ry1 - ry0), Image.Transform.AFFINE, (K * dx / span, K * dy / span, c, 0, 0, 2), Image.Resampling.BILINEAR)
    if region is None:
        return piece
    full = Image.new("RGB", (w, h), (0, 0, 0))
    full.paste(piece, (rx0, ry0))
    return full


def paint(layer, fill, mask, alpha=1.0):
    src = fill if isinstance(fill, Image.Image) else Image.new("RGB", layer.size, fill[:3])
    if alpha < 1.0:
        mask = mask.point(lambda v: int(v * alpha))
    r, g, b = src.convert("RGB").split()
    layer.alpha_composite(Image.merge("RGBA", (r, g, b, mask)))


def glow(layer, mask, color, blur, strength=1.0):
    g = mask.filter(ImageFilter.GaussianBlur(blur * S)).point(lambda v: min(255, int(v * strength)))
    paint(layer, color, g)


def metal(layer, size, box, grow, width, radius, stops, angle=45, bevel=True, light=(255, 255, 255), dark=(0, 0, 0), grain=0):
    m = ring(size, box, grow, width, radius)
    fill = grad(size, stops, angle)
    if grain:
        n = Image.effect_noise(fill.size, grain).convert("RGB"); fill = Image.blend(fill, n, 0.07)
    paint(layer, fill, m)
    if bevel:
        paint(layer, light, ring(size, box, grow, 1.1, radius), 0.75)
        paint(layer, dark, ring(size, box, grow - width + 1.1, 1.1, radius), 0.65)
    return m


def line(layer, size, box, grow, w, radius, color, alpha=1.0):
    paint(layer, color, ring(size, box, grow, w, radius), alpha)


def perimeter(box, grow, radius, step):
    """Points along an offset rounded rectangle: [(x, y, outward_nx, outward_ny, corner_flag)] spaced by ~step."""
    x0, y0, x1, y1 = box; g = grow; r = radius + grow
    x0 -= g; y0 -= g; x1 += g; y1 += g
    segs = []
    def line_seg(ax, ay, bx, by, nx, ny): segs.append(("l", ax, ay, bx, by, nx, ny, math.hypot(bx - ax, by - ay)))
    def arc_seg(cx, cy, a0, a1): segs.append(("a", cx, cy, a0, a1, r, math.radians(abs(a1 - a0)) * r))
    line_seg(x0 + r, y0, x1 - r, y0, 0, -1); arc_seg(x1 - r, y0 + r, -90, 0)
    line_seg(x1, y0 + r, x1, y1 - r, 1, 0); arc_seg(x1 - r, y1 - r, 0, 90)
    line_seg(x1 - r, y1, x0 + r, y1, 0, 1); arc_seg(x0 + r, y1 - r, 90, 180)
    line_seg(x0, y1 - r, x0, y0 + r, -1, 0); arc_seg(x0 + r, y0 + r, 180, 270)
    total = sum(s[-1] for s in segs); n = max(4, int(total / step)); pts = []
    for i in range(n):
        d = total * i / n
        for s in segs:
            if d <= s[-1]:
                if s[0] == "l":
                    t = d / s[-1]; pts.append((s[1] + (s[3] - s[1]) * t, s[2] + (s[4] - s[2]) * t, s[5], s[6], 0))
                else:
                    a = math.radians(s[3] + (s[4] - s[3]) * d / s[-1]); pts.append((s[1] + s[5] * math.cos(a), s[2] + s[5] * math.sin(a), math.cos(a), math.sin(a), 1))
                break
            d -= s[-1]
    return pts


def corners(box, grow=0, radius=None):
    """The four corners: the point on the offset ring at 45 degrees (or the sharp corner when no radius is given)."""
    x0, y0, x1, y1 = box
    if radius is None:
        return [(x0 - grow, y0 - grow, -1, -1), (x1 + grow, y0 - grow, 1, -1), (x0 - grow, y1 + grow, -1, 1), (x1 + grow, y1 + grow, 1, 1)]
    k = (radius + grow) * 0.70710678
    return [(x0 + radius - k, y0 + radius - k, -1, -1), (x1 - radius + k, y0 + radius - k, 1, -1), (x0 + radius - k, y1 - radius + k, -1, 1), (x1 - radius + k, y1 - radius + k, 1, 1)]


def corner_mask(size, box, grow, reach):
    """A mask covering the four corners of the grown box (squares `reach` wide)."""
    x0, y0, x1, y1 = box; m = Image.new("L", (size[0] * S, size[1] * S), 0); d = ImageDraw.Draw(m)
    for cx, cy, sx, sy in corners(box, grow):
        d.rectangle([min(cx, cx - sx * reach) * S, min(cy, cy - sy * reach) * S, max(cx, cx - sx * reach) * S, max(cy, cy - sy * reach) * S], fill=255)
    return m


def dots(layer, size, pts, r, color, rim=None, alpha=1.0):
    m = Image.new("L", layer.size, 0); d = ImageDraw.Draw(m)
    for x, y in pts:
        d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=255)
    if rim:
        m2 = Image.new("L", layer.size, 0); d2 = ImageDraw.Draw(m2)
        for x, y in pts:
            d2.ellipse([(x - r - 1) * S, (y - r - 1) * S, (x + r + 1) * S, (y + r + 1) * S], fill=255)
        paint(layer, rim, m2, alpha)
    paint(layer, color, m, alpha)


def beads(layer, size, box, grow, radius, step, r, stops, rim=(0, 0, 0)):
    """Round beads with a lit top-left (a tiny radial highlight is drawn on each)."""
    pts = [(p[0], p[1]) for p in perimeter(box, grow, radius, step)]
    dots(layer, size, pts, r, stops[1], rim=rim, alpha=1.0)
    dots(layer, size, [(x - r * .25, y - r * .3) for x, y in pts], r * .55, stops[0])
    dots(layer, size, [(x - r * .4, y - r * .45) for x, y in pts], r * .22, (255, 255, 255), alpha=.9)


def gem(layer, cx, cy, r, color, dark=None, facets=8, rot=0.0):
    """A cut gem: facets lit from the top left, a table in the middle and a glint."""
    dark = dark or tuple(int(c * .35) for c in color)
    m = Image.new("RGB", layer.size, (0, 0, 0)); mk = Image.new("L", layer.size, 0)
    d = ImageDraw.Draw(m); dk = ImageDraw.Draw(mk)
    pts = [(cx + r * math.cos(rot + 2 * math.pi * i / facets), cy + r * math.sin(rot + 2 * math.pi * i / facets)) for i in range(facets)]
    dk.polygon([(x * S, y * S) for x, y in pts], fill=255)
    inner = [(cx + r * .52 * math.cos(rot + 2 * math.pi * (i + .5) / facets), cy + r * .52 * math.sin(rot + 2 * math.pi * (i + .5) / facets)) for i in range(facets)]
    for i in range(facets):
        a = pts[i]; b = pts[(i + 1) % facets]; c = inner[i]
        ang = rot + 2 * math.pi * (i + .5) / facets
        lit = .5 + .5 * math.cos(ang + math.radians(135))
        col = tuple(int(dark[k] + (min(255, color[k] * 1.25) - dark[k]) * lit) for k in range(3))
        d.polygon([(a[0] * S, a[1] * S), (b[0] * S, b[1] * S), (c[0] * S, c[1] * S)], fill=col)
        c2 = inner[(i - 1) % facets]
        col2 = tuple(int(dark[k] + (min(255, color[k] * 1.1) - dark[k]) * (.35 + .5 * lit)) for k in range(3))
        d.polygon([(a[0] * S, a[1] * S), (c2[0] * S, c2[1] * S), (c[0] * S, c[1] * S)], fill=col2)
    table = [(x, y) for x, y in inner]
    d.polygon([(x * S, y * S) for x, y in table], fill=tuple(int(min(255, c * 1.35)) for c in color))
    paint(layer, m, mk)
    rim = Image.new("L", layer.size, 0); ImageDraw.Draw(rim).polygon([(x * S, y * S) for x, y in pts], outline=255, width=max(1, int(S * .9)))
    paint(layer, dark, rim, .9)
    glint(layer, cx - r * .28, cy - r * .32, r * .5, (255, 255, 255))


def glint(layer, cx, cy, r, color=(255, 255, 255), alpha=1.0):
    m = Image.new("L", layer.size, 0); d = ImageDraw.Draw(m)
    d.polygon([(cx * S, (cy - r) * S), ((cx + r * .16) * S, (cy - r * .16) * S), ((cx + r) * S, cy * S), ((cx + r * .16) * S, (cy + r * .16) * S), (cx * S, (cy + r) * S), ((cx - r * .16) * S, (cy + r * .16) * S), ((cx - r) * S, cy * S), ((cx - r * .16) * S, (cy - r * .16) * S)], fill=255)
    paint(layer, color, m.filter(ImageFilter.GaussianBlur(.4 * S)), alpha)


def bez(p0, p1, p2, p3, n=40):
    out = []
    for i in range(n + 1):
        t = i / n; a = (1 - t) ** 3; b = 3 * (1 - t) ** 2 * t; c = 3 * (1 - t) * t * t; d = t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def stroke(layer, pts, w0, w1, color, alpha=1.0, mask_only=False):
    """A tapered stroke along pts (width w0 -> w1)."""
    m = Image.new("L", layer.size, 0); d = ImageDraw.Draw(m)
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        j = min(i + 1, len(pts) - 1); k = max(i - 1, 0)
        dx, dy = pts[j][0] - pts[k][0], pts[j][1] - pts[k][1]; L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L; t = i / (len(pts) - 1); w = (w0 + (w1 - w0) * t) / 2
        left.append(((x + nx * w) * S, (y + ny * w) * S)); right.append(((x - nx * w) * S, (y - ny * w) * S))
    d.polygon(left + right[::-1], fill=255)
    if mask_only: return m
    paint(layer, color, m, alpha); return m


def finish(layer, size):
    return layer.resize(size, Image.Resampling.LANCZOS)

# ---- hd1 ----

GOLD = [(0, (255, 240, 170)), (.22, (222, 170, 60)), (.48, (112, 74, 14)), (.74, (240, 196, 92)), (1, (140, 98, 22))]
SILVER = [(0, (255, 255, 255)), (.25, (186, 194, 210)), (.5, (84, 90, 106)), (.75, (226, 232, 244)), (1, (120, 128, 146))]

def f_gold(L, size, box, r):
    glow(L, ring(size, box, 14, 8, r), (255, 200, 70), 6, .35)
    metal(L, size, box, 15, 13, r, GOLD, grain=30)
    line(L, size, box, 17.5, 1.3, r, (255, 246, 200), .55); line(L, size, box, 4.8, 1.3, r, (96, 62, 10), .8)
    metal(L, size, box, 3.6, 2.2, r, GOLD, bevel=False)
    beads(L, size, box, 9.6, r, 8.5, 1.7, [(255, 244, 190), (222, 168, 58)], rim=(90, 58, 8))
    for cx, cy, sx, sy in corners(box, 9.6, r):
        gem(L, cx, cy, 6.5, (255, 214, 96), facets=8, rot=math.pi / 8)

def f_ruby(L, size, box, r):
    glow(L, ring(size, box, 14, 8, r), (220, 30, 60), 6, .4)
    metal(L, size, box, 15, 13, r, [(0, (255, 120, 140)), (.25, (190, 28, 58)), (.5, (80, 6, 24)), (.75, (206, 40, 70)), (1, (110, 10, 32))], grain=30)
    line(L, size, box, 15.2, 1.6, r, (236, 190, 96), .95); line(L, size, box, 3.2, 1.6, r, (236, 190, 96), .95)
    line(L, size, box, 17, 1, r, (255, 150, 170), .5)
    for p in perimeter(box, 8.6, r, 17):
        if p[4] == 0: glint(L, p[0], p[1], 2.2, (255, 200, 210), .7)
    for cx, cy, sx, sy in corners(box, 8.6, r):
        gem(L, cx, cy, 11, (214, 24, 60), facets=8, rot=math.pi / 8)
        line(L, size, (cx - 11, cy - 11, cx + 11, cy + 11), 2.5, 1.6, 11, (236, 190, 96))
    x0, y0, x1, y1 = box
    for cx, cy in (((x0 + x1) / 2, y0 - 8.6), ((x0 + x1) / 2, y1 + 8.6), (x0 - 8.6, (y0 + y1) / 2), (x1 + 8.6, (y0 + y1) / 2)):
        gem(L, cx, cy, 6, (214, 24, 60), facets=6, rot=math.pi / 6)

def f_neon(L, size, box, r):
    glow(L, ring(size, box, 9, 6, r), (0, 220, 255), 9, 1.0)
    glow(L, ring(size, box, 9, 4, r), (0, 220, 255), 3, 1.0)
    paint(L, (0, 214, 250), ring(size, box, 9, 5, r))
    paint(L, (225, 255, 255), ring(size, box, 8, 2, r))
    glow(L, ring(size, box, 18, 3, r), (255, 40, 190), 5, .45)
    paint(L, (255, 90, 210), ring(size, box, 18, 1.6, r), .85)
    br = ImageChops.multiply(ring(size, box, 18, 3.4, r), corner_mask(size, box, 18, 46))
    glow(L, br, (255, 40, 190), 4, 1.0); paint(L, (255, 225, 247), br)

def f_shiny(L, size, box, r):
    glow(L, ring(size, box, 15, 9, r), (140, 210, 255), 7, .7)
    metal(L, size, box, 15, 14, r, [(0, (255, 255, 255)), (.2, (190, 228, 255)), (.45, (96, 160, 232)), (.7, (210, 238, 255)), (1, (120, 176, 240))], grain=25)
    # facets: crossing hairlines clipped to the band
    band = ring(size, box, 15, 14, r); fac = Image.new("L", L.size, 0); d = ImageDraw.Draw(fac)
    x0, y0, x1, y1 = box; step = 13
    for i in range(-40, int((x1 - x0 + y1 - y0) / step) + 40):
        o = i * step
        d.line([((x0 - 30 + o) * S, (y0 - 30) * S), ((x0 - 30 + o - (y1 - y0 + 60)) * S, (y1 + 30) * S)], fill=255, width=int(1.1 * S))
        d.line([((x0 - 30 + o - (y1 - y0 + 60)) * S, (y0 - 30) * S), ((x0 - 30 + o) * S, (y1 + 30) * S)], fill=120, width=int(1.0 * S))
    paint(L, (255, 255, 255), ImageChops.multiply(fac, band), .55)
    line(L, size, box, 1.2, 1.4, r, (255, 255, 255), .9); line(L, size, box, 15, 1.2, r, (60, 110, 200), .7)
    rnd = random.Random(4)
    for p in perimeter(box, 8, r, 26):
        if rnd.random() < .6: glint(L, p[0], p[1], rnd.choice([3, 4, 5]), (255, 255, 255), .95)
    for cx, cy, sx, sy in corners(box, 8, r): glint(L, cx, cy, 10, (255, 255, 255))

def f_legacy(L, size, box, r):
    glow(L, ring(size, box, 15, 9, r), (255, 190, 60), 7, .4)
    metal(L, size, box, 16, 15, r, [(0, (236, 206, 130)), (.25, (178, 128, 40)), (.5, (86, 56, 10)), (.75, (206, 160, 70)), (1, (110, 76, 18))], grain=40)
    # engraved scroll: a row of small arcs on the band
    for p in perimeter(box, 8.5, r, 12):
        x, y, nx, ny, c = p; m = Image.new("L", L.size, 0)
        ImageDraw.Draw(m).ellipse([(x - 3.2) * S, (y - 3.2) * S, (x + 3.2) * S, (y + 3.2) * S], outline=255, width=int(.9 * S))
        paint(L, (60, 38, 6), m, .75)
    line(L, size, box, 16.2, 1.4, r, (250, 232, 170), .8); line(L, size, box, 2.5, 1.6, r, (240, 210, 130)); line(L, size, box, 1.2, 1.2, r, (70, 44, 6), .8)
    for cx, cy, sx, sy in corners(box, 9, r):
        m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
        for k in range(8):
            a = k * math.pi / 4
            d.ellipse([(cx + math.cos(a) * 10 - 5.2) * S, (cy + math.sin(a) * 10 - 5.2) * S, (cx + math.cos(a) * 10 + 5.2) * S, (cy + math.sin(a) * 10 + 5.2) * S], fill=255)
        paint(L, grad(size, GOLD, 45, (cx - 16, cy - 16, cx + 16, cy + 16)), m)
        paint(L, (70, 44, 6), ImageChops.subtract(m.filter(ImageFilter.MaxFilter(3)), m), .8)
        gem(L, cx, cy, 7, (176, 30, 54), facets=8, rot=math.pi / 8)

def f_prismatic(L, size, box, r):
    glow(L, ring(size, box, 13, 8, r), (200, 160, 255), 8, .55)
    holo = [(0, (255, 120, 190)), (.17, (255, 214, 120)), (.34, (150, 255, 190)), (.5, (120, 220, 255)), (.67, (170, 140, 255)), (.84, (255, 130, 220)), (1, (255, 200, 140))]
    base = metal(L, size, box, 14, 12, r, holo, angle=30, bevel=False)
    sheen = grad(size, [(0, (255, 255, 255)), (.42, (255, 255, 255)), (.5, (255, 255, 255)), (.58, (255, 255, 255)), (1, (255, 255, 255))], 20)
    stripe = Image.new("L", L.size, 0); d = ImageDraw.Draw(stripe); w, h = size
    for k in range(-6, 14):
        x = k * 70
        d.polygon([((x) * S, 0), ((x + 22) * S, 0), ((x - 60 + 22) * S, h * S), ((x - 60) * S, h * S)], fill=140)
    paint(L, sheen, ImageChops.multiply(ImageChops.multiply(stripe, base), base), .6)
    line(L, size, box, 14, 1.4, r, (255, 255, 255), .95); line(L, size, box, 2.4, 1.2, r, (255, 255, 255), .85)
    for cx, cy, sx, sy in corners(box, 8, r): glint(L, cx, cy, 9, (255, 255, 255))

def f_cosmic(L, size, box, r):
    glow(L, ring(size, box, 15, 10, r), (130, 90, 255), 8, .8)
    metal(L, size, box, 15, 14, r, [(0, (30, 26, 90)), (.3, (86, 52, 190)), (.55, (24, 120, 200)), (.8, (116, 60, 200)), (1, (22, 18, 70))], angle=60, bevel=False)
    band = ring(size, box, 15, 14, r); rnd = random.Random(9)
    neb = Image.effect_noise((size[0] * S // 4, size[1] * S // 4), 60).resize(L.size, Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(5))
    neb = neb.point(lambda v: max(0, min(255, (v - 110) * 3)))
    paint(L, grad(size, [(0, (255, 90, 220)), (1, (60, 230, 255))], 30), ImageChops.multiply(neb, band), .75)
    m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
    for _ in range(70):
        t = rnd.random(); p = perimeter(box, 8, r, 3)[int(t * len(perimeter(box, 8, r, 3))) % len(perimeter(box, 8, r, 3))] if False else None
    pts = perimeter(box, 8.5, r, 5)
    for p in pts:
        if rnd.random() < .25:
            rad = rnd.choice([.7, 1.0, 1.4]); ox, oy = rnd.uniform(-4, 4), rnd.uniform(-4, 4)
            d.ellipse([(p[0] + ox - rad) * S, (p[1] + oy - rad) * S, (p[0] + ox + rad) * S, (p[1] + oy + rad) * S], fill=255)
    paint(L, (255, 255, 255), m, .95)
    line(L, size, box, 15, 1.2, r, (190, 230, 255), .9); line(L, size, box, 1.3, 1.2, r, (150, 120, 255), .9)
    for cx, cy, sx, sy in corners(box, 8, r): glint(L, cx, cy, 10, (225, 240, 255))

def leaf(L, x, y, ang, ln, w, c1, c2):
    ex, ey = x + math.cos(ang) * ln, y + math.sin(ang) * ln
    nx, ny = -math.sin(ang), math.cos(ang)
    pts = bez((x, y), (x + math.cos(ang) * ln * .3 + nx * w, y + math.sin(ang) * ln * .3 + ny * w), (x + math.cos(ang) * ln * .75 + nx * w * .8, y + math.sin(ang) * ln * .75 + ny * w * .8), (ex, ey), 16)
    pts2 = bez((x, y), (x + math.cos(ang) * ln * .3 - nx * w, y + math.sin(ang) * ln * .3 - ny * w), (x + math.cos(ang) * ln * .75 - nx * w * .8, y + math.sin(ang) * ln * .75 - ny * w * .8), (ex, ey), 16)
    m = Image.new("L", L.size, 0); ImageDraw.Draw(m).polygon([(a * S, b * S) for a, b in pts + pts2[::-1]], fill=255)
    paint(L, c1, m); stroke(L, [(x, y), (ex, ey)], .9, .3, c2, .8)

def f_questmaster(L, size, box, r):
    glow(L, ring(size, box, 13, 8, r), (255, 200, 70), 7, .4)
    metal(L, size, box, 13, 11, r, GOLD, grain=30)
    line(L, size, box, 2.5, 1.3, r, (96, 62, 10), .8); line(L, size, box, 14.2, 1.1, r, (255, 246, 200), .6)
    x0, y0, x1, y1 = box
    for ex in (x0 - 15, x1 + 15):
        stroke(L, [(ex, y0 + 10), (ex, y1 - 10)], 1.3, 1.3, (70, 40, 6), .9)
        n = 8
        for i in range(n):
            y = y0 + 24 + (y1 - y0 - 48) * i / (n - 1)
            for da in (-.75, .75):
                leaf(L, ex, y, -math.pi / 2 + da, 15, 4.0, (58, 156, 96), (20, 86, 54))
    for cx, cy, sx, sy in corners(box, 7, r):
        gem(L, cx, cy, 8.5, (240, 190, 70), facets=8, rot=math.pi / 8)
    gem(L, (x0 + x1) / 2, y0 - 7, 7, (60, 170, 110), facets=6, rot=math.pi / 6)

BATCH1 = {"gold": f_gold, "ruby": f_ruby, "neon": f_neon, "shiny": f_shiny, "legacy": f_legacy, "prismatic": f_prismatic, "cosmic": f_cosmic, "questmaster": f_questmaster}

# ---- hd2 ----

def band_polys(size, box, grow, width, radius, step, ncolors, group, colors, outline=None, L=None):
    """A band cut into pieces of `group` sampling steps, each filled with the next colour (used by the puzzle frame)."""
    pts = perimeter(box, grow - width / 2, radius, step); n = len(pts)
    masks = [Image.new("L", L.size, 0) for _ in range(ncolors)]; ds = [ImageDraw.Draw(m) for m in masks]
    for i in range(n):
        a = pts[i]; b = pts[(i + 1) % n]; hw = width / 2 + .6
        quad = [((a[0] + a[2] * hw) * S, (a[1] + a[3] * hw) * S), ((b[0] + b[2] * hw) * S, (b[1] + b[3] * hw) * S), ((b[0] - b[2] * hw) * S, (b[1] - b[3] * hw) * S), ((a[0] - a[2] * hw) * S, (a[1] - a[3] * hw) * S)]
        ds[(i // group) % ncolors].polygon(quad, fill=255)
    for m, c in zip(masks, colors): paint(L, c, m)
    return pts

def f_hotstreak(L, size, box, r):
    glow(L, ring(size, box, 14, 8, r), (255, 110, 20), 10, .9)
    metal(L, size, box, 14, 13, r, [(0, (46, 14, 10)), (.5, (20, 8, 8)), (1, (60, 18, 10))], angle=90, bevel=False)
    band = ring(size, box, 14, 13, r)
    heat = grad(size, [(0, (60, 8, 6)), (.55, (190, 40, 10)), (.85, (255, 130, 20)), (1, (255, 214, 80))], 90, box)
    paint(L, heat, band, .85)
    rnd = random.Random(21); crack = Image.new("L", L.size, 0); d = ImageDraw.Draw(crack)
    for p in perimeter(box, 7.5, r, 13):
        x, y = p[0], p[1]; pts = [(x, y)]
        for _ in range(3):
            x += rnd.uniform(-6, 6); y += rnd.uniform(-6, 6); pts.append((x, y))
        d.line([(a * S, b * S) for a, b in pts], fill=255, width=int(1.1 * S))
    glow(L, ImageChops.multiply(crack, band), (255, 150, 40), 1.6, 1.0)
    paint(L, (255, 236, 160), ImageChops.multiply(crack, band), .9)
    line(L, size, box, 14.3, 1.3, r, (255, 190, 90), .9); line(L, size, box, 1.2, 1.4, r, (255, 230, 150), .95); line(L, size, box, 1.2, 1.0, r, (60, 10, 6), .6)
    sp = Image.new("L", L.size, 0); ds = ImageDraw.Draw(sp)
    for _ in range(46):
        p = rnd.choice(perimeter(box, 14, r, 6)); ox = p[2] * rnd.uniform(0, 22); oy = p[3] * rnd.uniform(0, 22) - rnd.uniform(0, 8); rad = rnd.choice([.8, 1.1, 1.5])
        ds.ellipse([(p[0] + ox - rad) * S, (p[1] + oy - rad) * S, (p[0] + ox + rad) * S, (p[1] + oy + rad) * S], fill=255)
    glow(L, sp, (255, 120, 20), 2.4, 1.0); paint(L, (255, 214, 120), sp)

def f_pitch(L, size, box, r):
    glow(L, ring(size, box, 14, 8, r), (60, 200, 100), 6, .4)
    metal(L, size, box, 14, 13, r, [(0, (24, 110, 52)), (1, (24, 110, 52))], bevel=False)
    band = ring(size, box, 14, 13, r)
    mow = Image.new("L", L.size, 0); d = ImageDraw.Draw(mow); w, h = size
    for k in range(0, 60):
        d.polygon([((k * 16) * S, 0), ((k * 16 + 8) * S, 0), ((k * 16 + 8 - 120) * S, h * S), ((k * 16 - 120) * S, h * S)], fill=255)
    paint(L, (48, 150, 76), ImageChops.multiply(mow, band), .9)
    line(L, size, box, 14, 1.6, r, (250, 252, 250), .95); line(L, size, box, 1.3, 1.6, r, (250, 252, 250), .95)
    pts = perimeter(box, 7.5, r, 28)
    for p in pts:
        if p[4] == 0:
            m = Image.new("L", L.size, 0); ImageDraw.Draw(m).line([((p[0] + p[2] * 4.6) * S, (p[1] + p[3] * 4.6) * S), ((p[0] - p[2] * 4.6) * S, (p[1] - p[3] * 4.6) * S)], fill=255, width=int(1.0 * S))
            paint(L, (225, 245, 230), m, .55)
    x0, y0, x1, y1 = box
    for cx, cy in (((x0 + x1) / 2, y0 - 7.5), ((x0 + x1) / 2, y1 + 7.5), (x0 - 7.5, (y0 + y1) / 2), (x1 + 7.5, (y0 + y1) / 2)):
        dots(L, size, [(cx, cy)], 3.4, (250, 252, 250), rim=(10, 60, 28)); dots(L, size, [(cx, cy)], 1.3, (24, 110, 52))
    for cx, cy, sx, sy in corners(box, 7.5, r):
        dots(L, size, [(cx, cy)], 5.2, (250, 252, 250), rim=(10, 60, 28)); dots(L, size, [(cx, cy)], 3.0, (24, 110, 52)); dots(L, size, [(cx, cy)], 1.2, (250, 252, 250))

def crescent(L, cx, cy, r, color, shift=.45):
    a = Image.new("L", L.size, 0); b = Image.new("L", L.size, 0)
    ImageDraw.Draw(a).ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=255)
    ImageDraw.Draw(b).ellipse([(cx - r + r * shift * 1.3) * S, (cy - r - r * .1) * S, (cx + r + r * shift * 1.3) * S, (cy + r - r * .1) * S], fill=255)
    m = ImageChops.subtract(a, b); glow(L, m, (190, 210, 255), 4, .8); paint(L, color, m)

def f_midnight(L, size, box, r):
    glow(L, ring(size, box, 15, 9, r), (90, 110, 255), 8, .65)
    metal(L, size, box, 15, 14, r, [(0, (14, 18, 64)), (.5, (42, 50, 130)), (1, (12, 16, 54))], angle=70, bevel=False)
    band = ring(size, box, 15, 14, r)
    neb = Image.effect_noise((size[0] * S // 5, size[1] * S // 5), 60).resize(L.size, Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(4)).point(lambda v: max(0, min(255, (v - 115) * 3)))
    paint(L, (110, 130, 255), ImageChops.multiply(neb, band), .5)
    line(L, size, box, 15.2, 1.2, r, (200, 214, 255), .9); line(L, size, box, 1.3, 1.2, r, (170, 190, 255), .9); line(L, size, box, 4, .9, r, (150, 170, 240), .6)
    rnd = random.Random(5); m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
    for p in perimeter(box, 8.5, r, 6):
        if rnd.random() < .22:
            rad = rnd.choice([.7, 1.0, 1.4]); ox, oy = rnd.uniform(-4, 4), rnd.uniform(-4, 4)
            d.ellipse([(p[0] + ox - rad) * S, (p[1] + oy - rad) * S, (p[0] + ox + rad) * S, (p[1] + oy + rad) * S], fill=255)
    paint(L, (255, 255, 255), m)
    for p in perimeter(box, 8.5, r, 34):
        if rnd.random() < .5: glint(L, p[0], p[1], rnd.choice([3, 4]), (225, 235, 255))
    x0, y0, x1, y1 = box
    crescent(L, (x0 + x1) / 2, y0 - 8, 12, (236, 242, 255))
    for cx, cy, sx, sy in corners(box, 8.5, r): glint(L, cx, cy, 9, (230, 240, 255))

def f_rosegold(L, size, box, r):
    RG = [(0, (255, 228, 216)), (.22, (232, 164, 152)), (.5, (132, 70, 68)), (.75, (246, 194, 180)), (1, (168, 98, 94))]
    glow(L, ring(size, box, 15, 9, r), (255, 150, 150), 7, .45)
    metal(L, size, box, 15, 13, r, RG, grain=30)
    line(L, size, box, 4.6, 1.2, r, (100, 52, 52), .8); metal(L, size, box, 3.4, 2.2, r, RG, bevel=False)
    beads(L, size, box, 9.5, r, 9, 1.7, [(255, 232, 224), (226, 156, 146)], rim=(100, 52, 52))
    for cx, cy, sx, sy in corners(box, 9.5, r): gem(L, cx, cy, 8.5, (255, 168, 190), facets=8, rot=math.pi / 8); line(L, size, (cx - 8.5, cy - 8.5, cx + 8.5, cy + 8.5), 2.2, 1.5, 8.5, (240, 176, 164))
    x0, y0, x1, y1 = box
    for cx, cy in (((x0 + x1) / 2, y0 - 9.5), ((x0 + x1) / 2, y1 + 9.5), (x0 - 9.5, (y0 + y1) / 2), (x1 + 9.5, (y0 + y1) / 2)): gem(L, cx, cy, 5, (255, 190, 206), facets=6, rot=math.pi / 6)

def star5(L, cx, cy, R, c1, c2):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5; rr_ = R if i % 2 == 0 else R * .42
        pts.append((cx + rr_ * math.cos(a), cy + rr_ * math.sin(a)))
    m = Image.new("L", L.size, 0); ImageDraw.Draw(m).polygon([(x * S, y * S) for x, y in pts], fill=255)
    glow(L, m, (255, 200, 60), 3, .7)
    paint(L, grad((int(L.size[0] / S), int(L.size[1] / S)), [(0, c1), (1, c2)], 90, (cx - R, cy - R, cx + R, cy + R)), m)
    paint(L, (90, 58, 6), ImageChops.subtract(m.filter(ImageFilter.MaxFilter(3)), m), .85)

def f_hattrick(L, size, box, r):
    glow(L, ring(size, box, 15, 9, r), (255, 200, 70), 7, .5)
    metal(L, size, box, 15, 13, r, [(0, (30, 30, 34)), (.5, (8, 8, 10)), (1, (36, 36, 40))], angle=60, bevel=False)
    band = ring(size, box, 15, 13, r); pin = Image.new("L", L.size, 0); d = ImageDraw.Draw(pin); w, h = size
    for k in range(-20, 60): d.line([((k * 7) * S, 0), ((k * 7 - h) * S, h * S)], fill=255, width=int(.8 * S))
    paint(L, (200, 160, 60), ImageChops.multiply(pin, band), .35)
    line(L, size, box, 15.3, 1.5, r, (255, 220, 120)); line(L, size, box, 1.5, 1.5, r, (255, 220, 120)); line(L, size, box, 5.6, .9, r, (200, 160, 60), .9)
    x0, y0, x1, y1 = box; cx = (x0 + x1) / 2
    star5(L, cx - 26, y0 - 9, 9, (255, 240, 170), (214, 160, 40)); star5(L, cx + 26, y0 - 9, 9, (255, 240, 170), (214, 160, 40)); star5(L, cx, y0 - 12, 13, (255, 246, 190), (230, 170, 40))
    for c, s_, sx, sy in corners(box, 8.5, r): pass
    for ccx, ccy, sx, sy in corners(box, 8.5, r): gem(L, ccx, ccy, 5.5, (255, 214, 96), facets=6, rot=math.pi / 6)

def studs_plates(L, size, box, r, metal_stops, light, dark, gemc, step=34):
    for p in perimeter(box, 8.5, r, step):
        if p[4] == 0: dots(L, size, [(p[0], p[1])], 3.1, light, rim=dark); dots(L, size, [(p[0] - .7, p[1] - .8)], 1.1, (255, 255, 255))
    for cx, cy, sx, sy in corners(box, 8.5, r):
        m = Image.new("L", L.size, 0); ImageDraw.Draw(m).regular_polygon((cx * S, cy * S, 13 * S), 6, rotation=0, fill=255)
        paint(L, grad(size, metal_stops, 45, (cx - 14, cy - 14, cx + 14, cy + 14)), m); paint(L, dark, ImageChops.subtract(m.filter(ImageFilter.MaxFilter(5)), m), .9)
        gem(L, cx, cy, 7.5, gemc, facets=8, rot=math.pi / 8)

def f_collector(L, size, box, r, gold):
    stops = GOLD if gold else SILVER
    glow(L, ring(size, box, 16, 10, r), (255, 205, 80) if gold else (190, 215, 255), 8, .5)
    metal(L, size, box, 16, 15, r, stops, grain=30)
    dark = (90, 60, 8) if gold else (50, 56, 72); light = (255, 244, 190) if gold else (250, 252, 255)
    line(L, size, box, 15.5, 1.1, r, light, .7); line(L, size, box, 3.4, 1.4, r, dark, .85); line(L, size, box, 5.3, .8, r, light, .6)
    line(L, size, box, 9.6, .8, r, dark, .5)
    studs_plates(L, size, box, r, stops, light, dark, (255, 232, 140) if gold else (220, 236, 255))

def f_collector_silver(L, size, box, r): f_collector(L, size, box, r, False)
def f_collector_gold(L, size, box, r): f_collector(L, size, box, r, True)

def f_puzzlemaster(L, size, box, r):
    glow(L, ring(size, box, 15, 9, r), (80, 190, 230), 6, .35)
    cols = [(34, 150, 170), (230, 176, 60), (214, 78, 110), (60, 100, 200)]
    band_polys(size, box, 15, 14, r, 3.2, 4, 12, cols, L=L)
    # the knobs: the colour of one piece pokes into the next
    P = perimeter(box, 8, r, 3.2); n = len(P)
    for i in range(0, n, 12):
        a = P[i]; prev = cols[((i // 12) - 1) % 4]
        dots(L, size, [(a[0], a[1])], 4.6, prev, rim=(12, 22, 44)); 
        m = Image.new("L", L.size, 0); ImageDraw.Draw(m).line([((a[0]) * S, (a[1]) * S), ((P[i - 2][0]) * S, (P[i - 2][1]) * S)], fill=255, width=int(3 * S)); paint(L, prev, m)
    line(L, size, box, 15, 1.3, r, (12, 22, 44)); line(L, size, box, 1.3, 1.3, r, (12, 22, 44))
    line(L, size, box, 14, .9, r, (255, 255, 255), .5)

BATCH2 = {"hotstreak": f_hotstreak, "pitch": f_pitch, "midnight": f_midnight, "rosegold": f_rosegold, "hattrick": f_hattrick, "collector_silver": f_collector_silver, "collector_gold": f_collector_gold, "puzzlemaster": f_puzzlemaster}

# ---- hd3 ----

def f_stainedglass(L, size, box, r):
    glow(L, ring(size, box, 17, 10, r), (190, 120, 255), 8, .45)
    metal(L, size, box, 17, 16, r, [(0, (46, 46, 56)), (1, (16, 16, 22))], bevel=False)
    jewels = [(196, 36, 70), (36, 108, 206), (236, 176, 36), (30, 164, 120), (146, 68, 196), (238, 112, 36), (40, 170, 210)]
    rnd = random.Random(12)
    for row, (grow, width) in enumerate(((17, 8), (9, 7))):
        pts = perimeter(box, grow - width / 2 - .3, r, 2.0); n = len(pts); i = rnd.randint(0, 6)
        while i < n:
            ln = rnd.randint(7, 15) * (1 if row == 0 else 1)
            seg = pts[i:min(n, i + ln)]
            if len(seg) >= 2:
                c = rnd.choice(jewels); hw = width / 2 - .55
                poly_l = [((p[0] + p[2] * hw) * S, (p[1] + p[3] * hw) * S) for p in seg]; poly_r = [((p[0] - p[2] * hw) * S, (p[1] - p[3] * hw) * S) for p in seg]
                m = Image.new("L", L.size, 0); ImageDraw.Draw(m).polygon(poly_l + poly_r[::-1], fill=255)
                x0_, y0_, x1_, y1_ = seg[0][0], seg[0][1], seg[-1][0], seg[-1][1]
                shade = grad(size, [(0, tuple(min(255, int(v * 1.35)) for v in c)), (.5, c), (1, tuple(int(v * .55) for v in c))], rnd.choice([20, 60, 110, 200]), (min(x0_, x1_) - 12, min(y0_, y1_) - 12, max(x0_, x1_) + 12, max(y0_, y1_) + 12), region=(min(p[0] for p in seg) - 8, min(p[1] for p in seg) - 8, max(p[0] for p in seg) + 8, max(p[1] for p in seg) + 8))
                paint(L, shade, m)
            i += ln
    nz = Image.effect_noise((size[0] * S // 2, size[1] * S // 2), 40).resize(L.size, Image.Resampling.BICUBIC)
    paint(L, (255, 255, 255), ImageChops.multiply(nz.point(lambda v: max(0, v - 150)), ring(size, box, 17, 16, r)), .25)
    line(L, size, box, 17, 1.7, r, (20, 20, 26)); line(L, size, box, 1.6, 1.8, r, (20, 20, 26)); line(L, size, box, 9.2, 1.4, r, (20, 20, 26))
    line(L, size, box, 17.6, .8, r, (170, 170, 184), .7)
    for cx, cy, sx, sy in corners(box, 8.5, r): glint(L, cx, cy, 9, (255, 255, 255), .8)

def f_goldengloves(L, size, box, r):
    glow(L, ring(size, box, 20, 10, r), (255, 200, 70), 8, .4)
    # a dark goal net with gold mesh, framed by gold goalposts at the corners
    metal(L, size, box, 17, 15, r, [(0, (18, 22, 20)), (1, (8, 10, 10))], bevel=False)
    band = ring(size, box, 17, 15, r); net = Image.new("L", L.size, 0); d = ImageDraw.Draw(net); w, h = size
    for k in range(-60, 90):
        d.line([((k * 5.5) * S, 0), ((k * 5.5 + h) * S, h * S)], fill=255, width=int(.8 * S)); d.line([((k * 5.5 + h) * S, 0), ((k * 5.5) * S, h * S)], fill=255, width=int(.8 * S))
    paint(L, (222, 176, 70), ImageChops.multiply(net, band), .75)
    line(L, size, box, 17.3, 1.3, r, (255, 232, 150), .9); line(L, size, box, 2.5, 1.5, r, (255, 232, 150)); line(L, size, box, 1.2, 1.2, r, (60, 40, 6), .8)
    # goalposts: thick gold L brackets that hug each corner
    post = ImageChops.multiply(ring(size, box, 21, 6, r), corner_mask(size, box, 21, 56))
    paint(L, grad(size, GOLD, 45), post); paint(L, (255, 246, 200), ImageChops.multiply(ring(size, box, 21, 1.2, r), corner_mask(size, box, 21, 56)), .8)
    paint(L, (70, 46, 6), ImageChops.multiply(ring(size, box, 15.5, 1.2, r), corner_mask(size, box, 21, 56)), .8)
    for cx, cy, sx, sy in corners(box, 21):
        for ex, ey in ((cx - sx * 56, cy), (cx, cy - sy * 56)):
            dots(L, size, [(ex, ey)], 3.6, (255, 232, 150), rim=(90, 58, 8))
    for cx, cy, sx, sy in corners(box, 10, r): gem(L, cx, cy, 6, (60, 200, 130), facets=8, rot=math.pi / 8)
    x0, y0, x1, y1 = box; cx = (x0 + x1) / 2
    for ox in (-16, 0, 16): dots(L, size, [(cx + ox, y0 - 8.5)], 2.6, (255, 232, 150), rim=(90, 58, 8))

def f_cloud(L, size, box, r):
    glow(L, ring(size, box, 17, 12, r), (160, 210, 255), 10, .8)
    metal(L, size, box, 15, 12, r, [(0, (206, 232, 255)), (.5, (150, 200, 248)), (1, (196, 224, 252))], angle=90, bevel=False)
    rnd = random.Random(6)
    for layer_i, (grow, rad_lo, rad_hi, sh) in enumerate(((16, 5, 8, (176, 206, 240)), (13, 4.5, 7, (232, 244, 255)))):
        pts = perimeter(box, grow, r, 7); m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
        for p in pts:
            rad = rnd.uniform(rad_lo, rad_hi); ox = rnd.uniform(-2, 2); oy = rnd.uniform(-2, 2)
            d.ellipse([(p[0] + ox - rad) * S, (p[1] + oy - rad) * S, (p[0] + ox + rad) * S, (p[1] + oy + rad) * S], fill=255)
        m = ImageChops.subtract(m, rr(size, box, 7, r)).filter(ImageFilter.GaussianBlur(.9 * S))
        glow(L, m, (255, 255, 255), 4, .35)
        paint(L, grad(size, [(0, (255, 255, 255)), (.5, sh), (1, tuple(int(v * .86) for v in sh))], 90), m)
    for cx, cy, sx, sy in corners(box, 9, r): glint(L, cx, cy, 8, (255, 255, 255), .9)

def f_tidebound(L, size, box, r):
    glow(L, ring(size, box, 18, 10, r), (60, 190, 235), 9, .7)
    metal(L, size, box, 18, 16, r, [(0, (14, 60, 130)), (.5, (6, 30, 84)), (1, (14, 70, 150))], angle=80, bevel=False)
    band = ring(size, box, 18, 16, r); sc = Image.new("L", L.size, 0); d = ImageDraw.Draw(sc)
    for p in perimeter(box, 10, r, 7.5):
        x, y = p[0], p[1]
        for rad, a in ((6.2, 255), (4.4, 0), (2.8, 255)):
            d.ellipse([(x - rad) * S, (y - rad) * S, (x + rad) * S, (y + rad) * S], fill=a)
    paint(L, (110, 205, 238), ImageChops.multiply(sc, band), .75)
    line(L, size, box, 18.3, 1.2, r, (206, 244, 252), .9); line(L, size, box, 2.4, 1.2, r, (206, 244, 252), .9); line(L, size, box, 1.2, 1.2, r, (4, 20, 60), .8)
    for cx, cy, sx, sy in corners(box, 10, r):
        dots(L, size, [(cx, cy)], 8, (255, 226, 130), rim=(110, 74, 10)); dots(L, size, [(cx - 1, cy - 1.5)], 4.2, (255, 250, 220)); dots(L, size, [(cx - 2, cy - 2.6)], 1.4, (255, 255, 255))
    x0, y0, x1, y1 = box; cx = (x0 + x1) / 2
    for ox in (-24, 0, 24): dots(L, size, [(cx + ox, y0 - 14)], 4.4, (240, 252, 255), rim=(90, 160, 210)); dots(L, size, [(cx + ox - 1, y0 - 15)], 1.4, (255, 255, 255))

def f_champion(L, size, box, r):
    glow(L, ring(size, box, 16, 10, r), (255, 200, 70), 8, .5)
    metal(L, size, box, 16, 14, r, GOLD, grain=30)
    # twisted rope: short slanted dashes along the band
    for p in perimeter(box, 9, r, 5):
        x, y, nx, ny, c = p; tx, ty = -ny, nx; m = Image.new("L", L.size, 0)
        ImageDraw.Draw(m).line([((x - nx * 5.2 - tx * 1.6) * S, (y - ny * 5.2 - ty * 1.6) * S), ((x + nx * 5.2 + tx * 1.6) * S, (y + ny * 5.2 + ty * 1.6) * S)], fill=255, width=int(2.2 * S))
        paint(L, (92, 60, 8), m, .75)
        m2 = Image.new("L", L.size, 0); ImageDraw.Draw(m2).line([((x - nx * 5 - tx * 1.6 + tx * .8) * S, (y - ny * 5 - ty * 1.6 + ty * .8) * S), ((x + nx * 5 + tx * 1.6 + tx * .8) * S, (y + ny * 5 + ty * 1.6 + ty * .8) * S)], fill=255, width=int(.9 * S))
        paint(L, (255, 244, 190), m2, .8)
    line(L, size, box, 16.2, 1.2, r, (255, 246, 200), .9); line(L, size, box, 2.5, 1.4, r, (255, 232, 150)); line(L, size, box, 1.2, 1.2, r, (80, 52, 8), .8)
    x0, y0, x1, y1 = box; cx = (x0 + x1) / 2
    star5(L, cx, y0 - 10, 12, (255, 246, 190), (230, 170, 40))
    for ccx, ccy, sx, sy in corners(box, 9, r): gem(L, ccx, ccy, 7, (255, 224, 120), facets=8, rot=math.pi / 8)

def f_aurora(L, size, box, r):
    glow(L, ring(size, box, 22, 16, r), (90, 255, 190), 14, .7)
    glow(L, ring(size, box, 22, 16, r), (150, 90, 255), 20, .55)
    metal(L, size, box, 22, 20, r, [(0, (6, 22, 44)), (1, (14, 10, 40))], bevel=False)
    for k, (c, off, w) in enumerate([((60, 255, 180), 5.5, 7.4), ((80, 190, 255), 10.5, 6.2), ((190, 100, 255), 15.5, 5.6)]):
        m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m); pts = perimeter(box, 22 - off, r, 2.0); n = len(pts); path = []
        for i, p in enumerate(pts):
            wob = math.sin(i / n * math.pi * 2 * (5 + k) + k * 1.7) * 2.6 + math.sin(i / n * math.pi * 2 * (11 + k)) * 1.1
            path.append(((p[0] + p[2] * wob) * S, (p[1] + p[3] * wob) * S))
        d.line(path + path[:2], fill=255, width=int(w * S), joint="curve")
        soft = m.filter(ImageFilter.GaussianBlur(1.4 * S))
        glow(L, m, c, 5, .95); paint(L, c, soft, .95)
        paint(L, (255, 255, 255), m.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1.0 * S)), .55)
    line(L, size, box, 22.3, 1.2, r, (190, 255, 235), .85); line(L, size, box, 3.2, 1.2, r, (190, 255, 235), .85)
    rnd = random.Random(7); sp = Image.new("L", L.size, 0); ds = ImageDraw.Draw(sp)
    for _ in range(26):
        p = rnd.choice(perimeter(box, 22, r, 5)); ox = p[2] * rnd.uniform(0, 9); oy = p[3] * rnd.uniform(0, 9); rad = rnd.choice([.7, 1.0, 1.4])
        ds.ellipse([(p[0] + ox - rad) * S, (p[1] + oy - rad) * S, (p[0] + ox + rad) * S, (p[1] + oy + rad) * S], fill=255)
    paint(L, (235, 255, 250), sp, .9)
    for cx, cy, sx, sy in corners(box, 12, r): glint(L, cx, cy, 11, (230, 255, 250))

BATCH3 = {"stainedglass": f_stainedglass, "goldengloves": f_goldengloves, "cloud": f_cloud, "tidebound": f_tidebound, "champion": f_champion, "aurora": f_aurora}

# ---- hd4 ----

def f_lava(L, size, box, r):
    glow(L, ring(size, box, 15, 10, r), (255, 90, 10), 9, .8)
    metal(L, size, box, 15, 14, r, [(0, (30, 24, 26)), (.5, (12, 10, 12)), (1, (38, 28, 28))], angle=60, bevel=False)
    band = ring(size, box, 15, 14, r)
    nz = Image.effect_noise((size[0] * S // 3, size[1] * S // 3), 70).resize(L.size, Image.Resampling.BICUBIC)
    paint(L, (90, 70, 66), ImageChops.multiply(nz.point(lambda v: max(0, v - 120)), band), .35)
    rnd = random.Random(31); crack = Image.new("L", L.size, 0); d = ImageDraw.Draw(crack)
    pts = perimeter(box, 8, r, 8.5); n = len(pts); mids = []
    for i, p in enumerate(pts):
        x, y, nx, ny = p[0], p[1], p[2], p[3]; path = []
        for k in range(5):
            off = -6 + 12 * k / 4; path.append((x + nx * off + rnd.uniform(-2.5, 2.5) * -ny, y + ny * off + rnd.uniform(-2.5, 2.5) * nx))
        if rnd.random() < .85: d.line([(a * S, b * S) for a, b in path], fill=255, width=int(1.3 * S), joint="curve")
        mids.append(path[2])
    for i in range(n):
        if rnd.random() < .7:
            a, b = mids[i], mids[(i + 1) % n]; mid = ((a[0] + b[0]) / 2 + rnd.uniform(-1.5, 1.5), (a[1] + b[1]) / 2 + rnd.uniform(-1.5, 1.5))
            d.line([(a[0] * S, a[1] * S), (mid[0] * S, mid[1] * S), (b[0] * S, b[1] * S)], fill=255, width=int(1.1 * S))
    cm = ImageChops.multiply(crack, band)
    glow(L, cm, (255, 90, 10), 2.6, 1.0); paint(L, (255, 150, 40), cm); paint(L, (255, 238, 170), cm.filter(ImageFilter.MinFilter(3)), .9)
    line(L, size, box, 15.3, 1.3, r, (255, 120, 30), .9); line(L, size, box, 1.3, 1.3, r, (255, 150, 50), .9)
    sp = Image.new("L", L.size, 0); ds = ImageDraw.Draw(sp)
    for _ in range(22):
        p = rnd.choice(perimeter(box, 15, r, 8)); ox = p[2] * rnd.uniform(0, 12); oy = p[3] * rnd.uniform(0, 12); rad = rnd.choice([.7, 1.0, 1.3])
        ds.ellipse([(p[0] + ox - rad) * S, (p[1] + oy - rad) * S, (p[0] + ox + rad) * S, (p[1] + oy + rad) * S], fill=255)
    glow(L, sp, (255, 120, 20), 2, 1.0); paint(L, (255, 220, 130), sp)

def fan(L, cx, cy, sx, sy, R, color, dark):
    """A deco sunburst fan opening outwards from a corner."""
    m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
    base = math.degrees(math.atan2(sy, sx))
    for k in range(9):
        a = math.radians(base - 50 + 100 * k / 8)
        d.line([(cx * S, cy * S), ((cx + math.cos(a) * R) * S, (cy + math.sin(a) * R) * S)], fill=255, width=int(1.1 * S))
    for rad in (R * .45, R * .72, R):
        d.arc([(cx - rad) * S, (cy - rad) * S, (cx + rad) * S, (cy + rad) * S], base - 52, base + 52, fill=255, width=int(1.4 * S))
    paint(L, color, m); glow(L, m, color, 2, .25)

def f_artdeco(L, size, box, r):
    glow(L, ring(size, box, 15, 9, r), (255, 200, 70), 7, .4)
    metal(L, size, box, 15, 9, r, GOLD, grain=30)
    paint(L, (14, 12, 18), ring(size, box, 6, 6, r))
    line(L, size, box, 6.3, 1.1, r, (255, 232, 150), .9); line(L, size, box, 0.9, 1.2, r, (255, 232, 150), .9); line(L, size, box, 15.2, 1.1, r, (255, 246, 200), .8)
    for p in perimeter(box, 3.2, r, 11):
        if p[4] == 0:
            x, y, nx, ny = p[0], p[1], p[2], p[3]; tx, ty = -ny, nx
            m = Image.new("L", L.size, 0); ImageDraw.Draw(m).polygon([((x + nx * 1.6) * S, (y + ny * 1.6) * S), ((x - nx * 1.6 + tx * 2.4) * S, (y - ny * 1.6 + ty * 2.4) * S), ((x - nx * 1.6 - tx * 2.4) * S, (y - ny * 1.6 - ty * 2.4) * S)], fill=255)
            paint(L, (232, 190, 90), m, .9)
    x0, y0, x1, y1 = box
    for cx, cy, sx, sy in corners(box, 13, r): fan(L, cx - sx * 1, cy - sy * 1, sx, sy, 26, (244, 206, 110), (96, 62, 10))
    cx = (x0 + x1) / 2
    for ox in (-18, 0, 18):
        h = 9 if ox else 14
        m = Image.new("L", L.size, 0); ImageDraw.Draw(m).polygon([((cx + ox - 5) * S, (y0 - 15) * S), ((cx + ox) * S, (y0 - 15 - h) * S), ((cx + ox + 5) * S, (y0 - 15) * S)], fill=255)
        paint(L, (244, 206, 110), m)

def snowflake(L, cx, cy, R, color, alpha=1.0, w=1.3):
    m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
    for k in range(6):
        a = math.radians(60 * k)
        ex, ey = cx + math.cos(a) * R, cy + math.sin(a) * R
        d.line([(cx * S, cy * S), (ex * S, ey * S)], fill=255, width=int(w * S))
        for t, bl in ((.5, .38), (.78, .24)):
            bx, by = cx + math.cos(a) * R * t, cy + math.sin(a) * R * t
            for da in (-.9, .9):
                d.line([(bx * S, by * S), ((bx + math.cos(a + da) * R * bl) * S, (by + math.sin(a + da) * R * bl) * S)], fill=255, width=int(w * S * .85))
    glow(L, m, (190, 230, 255), 2.4, .6); paint(L, color, m, alpha)

def f_frost(L, size, box, r):
    glow(L, ring(size, box, 15, 10, r), (150, 210, 255), 9, .75)
    metal(L, size, box, 15, 13, r, [(0, (250, 254, 255)), (.3, (190, 226, 252)), (.65, (120, 176, 232)), (1, (222, 242, 255))], angle=60, bevel=False)
    band = ring(size, box, 15, 13, r)
    fr = Image.effect_noise((size[0] * S // 2, size[1] * S // 2), 90).resize(L.size, Image.Resampling.BICUBIC)
    paint(L, (255, 255, 255), ImageChops.multiply(fr.point(lambda v: max(0, v - 125) * 2), band), .6)
    line(L, size, box, 15.2, 1.2, r, (255, 255, 255), .95); line(L, size, box, 2.5, 1.2, r, (255, 255, 255), .9); line(L, size, box, 2.5, .6, r, (100, 150, 220), 0)
    rnd = random.Random(2)
    # sparse small frost needles on the outer edge
    for p in perimeter(box, 15, r, 9):
        if rnd.random() < .55:
            ln = rnd.uniform(4, 10); tx, ty = -p[3], p[2]; sh = rnd.uniform(-.3, .3)
            m = Image.new("L", L.size, 0); ImageDraw.Draw(m).polygon([((p[0] - tx * 1.2) * S, (p[1] - ty * 1.2) * S), ((p[0] + p[2] * ln + tx * sh * ln) * S, (p[1] + p[3] * ln + ty * sh * ln) * S), ((p[0] + tx * 1.2) * S, (p[1] + ty * 1.2) * S)], fill=255)
            paint(L, (225, 244, 255), m, .95)
    for cx, cy, sx, sy in corners(box, 9, r): snowflake(L, cx, cy, 12, (255, 255, 255))
    x0, y0, x1, y1 = box
    for cx, cy in (((x0 + x1) / 2, y0 - 8.5), ((x0 + x1) / 2, y1 + 8.5), (x0 - 8.5, (y0 + y1) / 2), (x1 + 8.5, (y0 + y1) / 2)): snowflake(L, cx, cy, 6, (255, 255, 255))

def f_circuit(L, size, box, r):
    glow(L, ring(size, box, 17, 10, r), (30, 230, 170), 9, .6)
    metal(L, size, box, 17, 16, r, [(0, (6, 34, 30)), (1, (4, 22, 24))], bevel=False)
    rnd = random.Random(14)
    for grow, w, c in ((4.5, 1.3, (30, 226, 168)), (8.5, 1.1, (60, 200, 230)), (12.5, 1.3, (30, 226, 168))):
        m = ring(size, box, grow + w / 2, w, r); glow(L, m, c, 1.6, .9); paint(L, c, m)
    # right-angle jogs between the traces
    for p in perimeter(box, 8.5, r, 15):
        if rnd.random() < .6 and p[4] == 0:
            x, y, nx, ny = p[0], p[1], p[2], p[3]; tx, ty = -ny, nx
            for a, b in ((-4, 4), (4, 0)):
                pass
            m = Image.new("L", L.size, 0); ImageDraw.Draw(m).line([((x - nx * 4) * S, (y - ny * 4) * S), ((x - nx * 4 + tx * 5) * S, (y - ny * 4 + ty * 5) * S), ((x + nx * 4 + tx * 5) * S, (y + ny * 4 + ty * 5) * S)], fill=255, width=int(1.1 * S))
            paint(L, (30, 226, 168), m, .9)
    pads = [(p[0] + p[2] * rnd.choice([-4, 0, 4]), p[1] + p[3] * rnd.choice([-4, 0, 4])) for p in perimeter(box, 8.5, r, 21) if p[4] == 0]
    for x, y in pads:
        dots(L, size, [(x, y)], 2.6, (30, 226, 168), rim=(4, 22, 24)); dots(L, size, [(x, y)], 1.1, (4, 22, 24))
    line(L, size, box, 17.3, 1.0, r, (160, 255, 230), .8); line(L, size, box, 1.2, 1.0, r, (160, 255, 230), .8)
    for cx, cy, sx, sy in corners(box, 8.5, r):
        m = Image.new("L", L.size, 0); d = ImageDraw.Draw(m)
        d.rounded_rectangle([(cx - 11) * S, (cy - 11) * S, (cx + 11) * S, (cy + 11) * S], radius=3 * S, fill=255)
        paint(L, (8, 30, 34), m)
        for k in range(5):
            o = -7 + 3.5 * k
            for sx_, sy_ in ((cx + o, cy - 11), (cx + o, cy + 11), (cx - 11, cy + o), (cx + 11, cy + o)):
                dots(L, size, [(sx_, sy_)], .9, (200, 255, 240))
        line(L, size, (cx - 11, cy - 11, cx + 11, cy + 11), 0, 1.2, 3, (30, 226, 168)); line(L, size, (cx - 6, cy - 6, cx + 6, cy + 6), 0, 1, 2, (60, 200, 230), .8)
        dots(L, size, [(cx - 6.5, cy - 6.5)], 1.3, (255, 255, 255))

BATCH4 = {"lava": f_lava, "artdeco": f_artdeco, "frost": f_frost, "circuit": f_circuit}

# ---- the entry point ----------------------------------------------------------------------------------------------------

FRAMES = {**BATCH1, **BATCH2, **BATCH3, **BATCH4}
PAD = 72  # the window around the frame's box (the widest frame grows about 40 pixels out)


_CACHE: dict = {}  # (key, width, height, radius) -> the finished frame window; a frame costs up to a few seconds, so each is drawn once per size
CACHE_LIMIT = 40


def window(key: str, width: int, height: int, radius: int):
    """The frame window (RGBA, the box's size plus PAD all round) of a frame."""
    ck = (key, width, height, radius)
    done = _CACHE.get(ck)
    if done is None:
        size = (width + 2 * PAD, height + 2 * PAD)
        layer = Image.new("RGBA", (size[0] * S, size[1] * S), (0, 0, 0, 0))
        FRAMES[key](layer, size, (PAD, PAD, PAD + width, PAD + height), radius)
        done = finish(layer, size)
        if len(_CACHE) >= CACHE_LIMIT:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[ck] = done
    return done


def draw(canvas, box, key: str, radius: int = 28) -> bool:
    if key not in FRAMES:
        return False
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    done = window(key, x1 - x0, y1 - y0, int(radius))
    left, top = x0 - PAD, y0 - PAD
    if canvas.mode == "RGBA":
        canvas.alpha_composite(done, (max(left, 0), max(top, 0)), (max(-left, 0), max(-top, 0)))
    else:
        canvas.paste(done, (left, top), done)
    return True
