"""The Street Cage arena skin: a concrete street court with painted lines, graffiti, a chain-link cage and floodlights (drawn by skins.py)."""
import math, random
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

CORE = globals()["CORE"]
PW, PH = 1280, 720
PX0, PY0, PX1, PY1 = 24, 96, PW - 24, PH - 32
CY = (PY0 + PY1) // 2
K = 2


def noise(h, w, cell, amp, rng):
    small = rng.standard_normal((max(2, h // cell + 2), max(2, w // cell + 2))).astype("float32")
    im = Image.fromarray(small).resize((w, h), Image.BICUBIC)
    return np.asarray(im) * amp


def font(size):
    return CORE.get_font(size)


def glow(layer, radius, strength=1.0):
    b = layer.filter(ImageFilter.GaussianBlur(radius))
    if strength != 1.0:
        a = b.getchannel("A").point(lambda v: min(255, int(v * strength)))
        b.putalpha(a)
    return b


def spray_text(canvas, xy, text, size, color, angle=0, seed=1, shadow=(0, 0, 0), outline=None):
    """Spray-paint lettering: soft edge, over-spray dots, a few drips."""
    r = random.Random(seed)
    f = font(size)
    tmp = Image.new("RGBA", (int(len(text) * size * 0.9) + 80, int(size * 1.7) + 60), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    sw = max(2, size // 14)
    td.text((40 + 5, 30 + 6), text, font=f, fill=shadow + (170,), stroke_width=sw, stroke_fill=shadow + (170,))
    if outline:
        td.text((40, 30), text, font=f, fill=outline + (255,), stroke_width=sw + max(2, size // 16), stroke_fill=outline + (255,))
    td.text((40, 30), text, font=f, fill=color + (255,))
    bbox = td.textbbox((40, 30), text, font=f)
    for _ in range(int(size * 9)):  # over-spray
        x = r.randint(bbox[0] - 10, bbox[2] + 10); y = r.randint(bbox[1] - 10, bbox[3] + 10)
        td.point((x, y), fill=color + (r.randint(40, 120),))
    for _ in range(max(3, len(text))):  # drips
        x = r.randint(bbox[0] + 4, bbox[2] - 4); y0 = bbox[3] - r.randint(0, size // 4)
        ln = r.randint(size // 6, size // 2)
        td.line([(x, y0), (x, y0 + ln)], fill=color + (210,), width=max(2, size // 22))
        td.ellipse([x - size // 40 - 1, y0 + ln - 2, x + size // 40 + 1, y0 + ln + 3], fill=color + (210,))
    soft = tmp.filter(ImageFilter.GaussianBlur(max(1, size // 70)))
    tmp = Image.alpha_composite(soft, tmp.filter(ImageFilter.GaussianBlur(0.6)))
    if angle:
        tmp = tmp.rotate(angle, expand=True, resample=Image.BICUBIC)
    canvas.alpha_composite(tmp, (int(xy[0] - tmp.width / 2), int(xy[1] - tmp.height / 2)))


PAL = [(255, 92, 150), (90, 230, 255), (255, 214, 40), (160, 240, 90), (255, 140, 40), (170, 110, 255), (255, 255, 255)]


def curve(rng, x, y, n, step):
    pts = []
    a = rng.uniform(0, 6.28)
    for _ in range(n):
        pts.append((x, y)); a += rng.uniform(-1.1, 1.1); x += math.cos(a) * step; y += math.sin(a) * step
    return pts


def smooth(pts, k=6):
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        for i in range(k): t = i / k; out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def wildstyle(canvas, cx, cy, size, rng, cols, angle=0):
    """Bubble throw-up art: fat rounded loops and arrows with a black outline, a colour fill and a white shine. No letters."""
    tmp = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(tmp)
    strokes = []
    for k in range(rng.randint(3, 4)):
        pts = smooth(curve(rng, size * (.5 + k * .35), size * rng.uniform(.7, 1.3), rng.randint(5, 7), size * .3), 5)
        strokes.append(pts)
    wd = max(14, size // 5)
    def draw_path(pts, width, col):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            d.line([(x0, y0), (x1, y1)], fill=col, width=width)
            d.ellipse([x1 - width / 2, y1 - width / 2, x1 + width / 2, y1 + width / 2], fill=col)
    for pts in strokes: draw_path([(x + 7, y + 8) for x, y in pts], wd + 14, (0, 0, 0, 120))
    for pts in strokes: draw_path(pts, wd + 12, (12, 10, 16, 255))
    for i, pts in enumerate(strokes): draw_path(pts, wd, cols[i % len(cols)] + (255,))
    for pts in strokes: draw_path([(x - wd * .18, y - wd * .22) for x, y in pts], max(3, wd // 5), (255, 255, 255, 190))
    for pts in strokes:  # arrow heads
        (x0, y0), (x1, y1) = pts[-2], pts[-1]; a = math.atan2(y1 - y0, x1 - x0); L_ = wd * 1.1
        tri = [(x1 + math.cos(a) * L_, y1 + math.sin(a) * L_), (x1 + math.cos(a + 2.4) * L_, y1 + math.sin(a + 2.4) * L_), (x1 + math.cos(a - 2.4) * L_, y1 + math.sin(a - 2.4) * L_)]
        d.polygon(tri, fill=(12, 10, 16, 255)); d.polygon([(x1 + (tx - x1) * .72, y1 + (ty - y1) * .72) for tx, ty in tri], fill=cols[0] + (255,))
    tmp = Image.alpha_composite(tmp.filter(ImageFilter.GaussianBlur(1.4)), tmp.filter(ImageFilter.GaussianBlur(.5)))
    if angle: tmp = tmp.rotate(angle, expand=True, resample=Image.BICUBIC)
    canvas.alpha_composite(tmp, (int(cx - tmp.width / 2), int(cy - tmp.height / 2)))


def splat(canvas, cx, cy, r, col, rng):
    d = ImageDraw.Draw(canvas, "RGBA")
    for _ in range(14):
        a = rng.uniform(0, 6.28); dist = r * rng.uniform(.3, 1.0); rr = r * rng.uniform(.1, .32)
        x, y = cx + math.cos(a) * dist, cy + math.sin(a) * dist
        d.line([(cx, cy), (x, y)], fill=col + (255,), width=int(rr * .9)); d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col + (255,))
    d.ellipse([cx - r * .45, cy - r * .45, cx + r * .45, cy + r * .45], fill=col + (255,))
    for _ in range(40):
        a = rng.uniform(0, 6.28); dist = r * rng.uniform(1.1, 1.9); rr = rng.randint(2, 6)
        d.ellipse([cx + math.cos(a) * dist - rr, cy + math.sin(a) * dist - rr, cx + math.cos(a) * dist + rr, cy + math.sin(a) * dist + rr], fill=col + (230,))
    for _ in range(3):
        x = cx + rng.randint(-int(r * .5), int(r * .5)); d.line([(x, cy + r * .4), (x, cy + r * rng.uniform(1.1, 1.8))], fill=col + (255,), width=max(3, int(r * .1)))


def star_burst(canvas, cx, cy, r, col):
    d = ImageDraw.Draw(canvas, "RGBA"); pts = []
    for i in range(16):
        a = math.radians(-90 + 22.5 * i); rr = r if i % 2 == 0 else r * .52; pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    d.polygon([(x + 6, y + 7) for x, y in pts], fill=(0, 0, 0, 140)); d.polygon(pts, fill=(12, 10, 16, 255), outline=(12, 10, 16, 255))
    d.polygon([(cx + (x - cx) * .84, cy + (y - cy) * .84) for x, y in pts], fill=col + (255,))


def bolt(canvas, cx, cy, h, col):
    d = ImageDraw.Draw(canvas, "RGBA")
    pts = [(cx + .1 * h, cy - h), (cx - .35 * h, cy + .05 * h), (cx - .04 * h, cy + .05 * h), (cx - .18 * h, cy + h), (cx + .38 * h, cy - .15 * h), (cx + .05 * h, cy - .15 * h)]
    d.polygon([(x + 6, y + 7) for x, y in pts], fill=(0, 0, 0, 140)); d.polygon(pts, fill=col + (255,), outline=(12, 10, 16, 255)); 
    d.line(pts + [pts[0]], fill=(12, 10, 16, 255), width=5)


def halftone(canvas, box, col, step=14):
    d = ImageDraw.Draw(canvas, "RGBA"); x0, y0, x1, y1 = box
    for j, y in enumerate(range(int(y0), int(y1), step)):
        for x in range(int(x0) + (step // 2 if j % 2 else 0), int(x1), step):
            t = (y - y0) / max(1, y1 - y0); r = max(1, int(step * .46 * (1 - t)))
            d.ellipse([x - r, y - r, x + r, y + r], fill=col + (255,))


def zigzag_box(canvas, box, c1, c2):
    x0, y0, x1, y1 = [int(v) for v in box]
    tmp = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0)); d = ImageDraw.Draw(tmp, "RGBA"); step = 62; w = x1 - x0
    for k, y in enumerate(range(-step, y1 - y0 + step, step)):
        d.polygon([(0, y), (w, y + step * .5), (w, y + step), (0, y + step * .5)], fill=(c1 if k % 2 == 0 else c2) + (120,))
    canvas.alpha_composite(tmp, (x0, y0))


def asphalt(ww, hh, rng):
    nr = np.random.default_rng(7)
    base = np.zeros((hh, ww, 3), dtype="float32") + np.array([128, 130, 136], dtype="float32")
    low = noise(hh, ww, 300, 5, nr) + noise(hh, ww, 90, 3.5, nr) + noise(hh, ww, 16, 2.2, nr)
    fine = nr.standard_normal((hh, ww)).astype("float32") * 4.5
    base += (low + fine)[..., None]
    # a few repair patches (smooth darker/lighter rectangles with a hard seam) and expansion joints
    img = Image.fromarray(np.clip(base, 0, 255).astype("uint8"))
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(6):
        x, y = rng.randint(0, ww - 300), rng.randint(0, hh - 200)
        w, h = rng.randint(200, 560), rng.randint(110, 330)
        tone = rng.choice(((0, 0, 0, 26), (255, 255, 255, 12), (0, 0, 0, 20)))
        d.polygon([(x + rng.randint(0, 30), y), (x + w, y + rng.randint(0, 24)), (x + w - rng.randint(0, 30), y + h), (x, y + h - rng.randint(0, 30))], fill=tone)
    for x in range(ww // 4, ww, ww // 4):  # slab joints  # joints between the concrete slabs, with a light edge
        jx = x + rng.randint(-20, 20)
        d.line([(jx, 0), (jx + rng.randint(-8, 8), hh)], fill=(50, 52, 58, 220), width=5)
        d.line([(jx + 4, 0), (jx + 4, hh)], fill=(215, 217, 224, 80), width=2)
    d.line([(0, hh // 2 + 6), (ww, hh // 2 + 2)], fill=(14, 14, 18, 150), width=4)
    # cracks that branch
    for _ in range(11):
        x, y = rng.randint(0, ww), rng.randint(0, hh)
        pts = [(x, y)]
        for _ in range(rng.randint(6, 16)):
            x += rng.randint(-46, 46); y += rng.randint(-20, 28); pts.append((x, y))
        d.line(pts, fill=(10, 10, 12, 190), width=rng.choice((2, 3)))
        d.line([(px + 2, py + 2) for px, py in pts], fill=(120, 122, 130, 40), width=1)
        if rng.random() < .5:
            j = rng.randint(1, len(pts) - 1); bx, by = pts[j]
            bp = [(bx, by)]
            for _ in range(rng.randint(3, 7)): bx += rng.randint(-30, 30); by += rng.randint(-16, 24); bp.append((bx, by))
            d.line(bp, fill=(10, 10, 12, 160), width=2)
    # chewing gum, oil stains, ball scuffs
    for _ in range(1400):  # pores and pits in the concrete
        x, y = rng.randint(0, ww), rng.randint(0, hh); r_ = rng.choice((1, 1, 2, 2, 3))
        d.ellipse([x, y, x + r_, y + r_], fill=(70, 72, 78, rng.randint(90, 190)))
    for _ in range(7):  # damp stains
        x, y = rng.randint(0, ww), rng.randint(0, hh); r_ = rng.randint(60, 160)
        d.ellipse([x - r_, y - r_ // 2, x + r_, y + r_ // 2], fill=(40, 42, 50, 38))
    for _ in range(60):  # scuffs left by balls and trainers
        x, y = rng.randint(0, ww), rng.randint(0, hh); a = rng.uniform(-.4, .4); ln = rng.randint(40, 140)
        d.line([(x, y), (x + math.cos(a) * ln, y + math.sin(a) * ln)], fill=(170, 172, 180, 38), width=rng.choice((2, 3)))
    return img.convert("RGBA")


def painted(ww, hh, rng):
    """All the paint on the court: coloured boxes, worn white lines, the ball emblem, tags, chalk."""
    lay = Image.new("RGBA", (ww, hh), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay, "RGBA")
    ox, oy = PX0 * K, PY0 * K
    def P(x, y): return ((x - PX0) * K, (y - PY0) * K)
    wl = 5 * K
    # coloured rubber zones (penalty areas) and a darker centre disc
    for side, col in ((0, (22, 150, 160)), (1, (214, 78, 52))):
        x = PX0 if side == 0 else PX1; sgn = 1 if side == 0 else -1
        a = P(min(x, x + sgn * 120), CY - 152); b = P(max(x, x + sgn * 120), CY + 152)
        d.rectangle([a[0], a[1], b[0], b[1]], fill=col + (150,))
        a = P(min(x, x + sgn * 44), CY - 72); b = P(max(x, x + sgn * 44), CY + 72)
        d.rectangle([a[0], a[1], b[0], b[1]], fill=tuple(int(c * .7) for c in col) + (120,))
    c = P(PW / 2, CY)
    d.ellipse([c[0] - 76 * K, c[1] - 76 * K, c[0] + 76 * K, c[1] + 76 * K], fill=(250, 200, 40, 54))
    line = (236, 236, 224, 255)
    a, b = P(PX0, PY0), P(PX1, PY1)
    d.rectangle([a[0], a[1], b[0], b[1]], outline=line, width=wl + 2)
    d.line([P(PW / 2, PY0), P(PW / 2, PY1)], fill=line, width=wl)
    d.ellipse([c[0] - 76 * K, c[1] - 76 * K, c[0] + 76 * K, c[1] + 76 * K], outline=line, width=wl)
    for side in (0, 1):
        x = PX0 if side == 0 else PX1; sgn = 1 if side == 0 else -1
        for wd, hh_ in ((120, 152), (44, 72)):
            a = P(min(x, x + sgn * wd), CY - hh_); b = P(max(x, x + sgn * wd), CY + hh_)
            d.rectangle([a[0], a[1], b[0], b[1]], outline=line, width=wl)
        sx, sy = P(x + sgn * 88, CY)
        d.ellipse([sx - 7 * K, sy - 7 * K, sx + 7 * K, sy + 7 * K], fill=line)
        r = 76 * K
        if side == 0: d.arc([sx - r, sy - r, sx + r, sy + r], -52, 52, fill=line, width=wl)
        else: d.arc([sx - r, sy - r, sx + r, sy + r], 128, 232, fill=line, width=wl)
    for cx, cy_, ang in ((PX0, PY0, 0), (PX1, PY0, 90), (PX1, PY1, 180), (PX0, PY1, 270)):
        p = P(cx, cy_); r = 16 * K
        d.arc([p[0] - r, p[1] - r, p[0] + r, p[1] + r], ang, ang + 90, fill=line, width=wl)
    # wear: erase the paint in patches and along scuffs so the lines look old
    nr = np.random.default_rng(11)
    wear = noise(hh, ww, 7, .7, nr) + noise(hh, ww, 60, .7, nr)
    mask = Image.fromarray(np.clip((wear + 1.9) * 255 / 2.2, 0, 255).astype("uint8"))
    mask = mask.point(lambda v: 255 if v > 70 else int(v * 3.6))
    alpha = ImageChops.multiply(lay.getchannel("A"), mask)
    lay.putalpha(alpha)
    # the ball emblem in the centre, sprayed
    emb = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); ed = ImageDraw.Draw(emb)
    R = 50 * K
    ed.ellipse([c[0] - R, c[1] - R, c[0] + R, c[1] + R], outline=(250, 250, 244, 255), width=6)
    def pent(cx_, cy_, rad, rot):
        return [(cx_ + math.cos(math.radians(rot + 72 * i)) * rad, cy_ + math.sin(math.radians(rot + 72 * i)) * rad) for i in range(5)]
    ed.polygon(pent(c[0], c[1], R * .36, -90), fill=(250, 250, 244, 255))
    for i in range(5):
        a = math.radians(-90 + 72 * i)
        ed.line([(c[0] + math.cos(a) * R * .36, c[1] + math.sin(a) * R * .36), (c[0] + math.cos(a) * R * .74, c[1] + math.sin(a) * R * .74)], fill=(250, 250, 244, 255), width=5)
        ed.polygon(pent(c[0] + math.cos(a) * R * .95, c[1] + math.sin(a) * R * .95, R * .22, math.degrees(a) + 180), fill=(250, 250, 244, 255))
    emb = Image.alpha_composite(emb.filter(ImageFilter.GaussianBlur(3)), emb.filter(ImageFilter.GaussianBlur(1)))
    lay.alpha_composite(emb)
    # street art: zig-zag boxes, bubble throw-ups, bursts, bolts and splats (no words)
    rr = random.Random(77)
    for side, (c1, c2) in ((0, ((255, 214, 40), (22, 120, 160))), (1, ((255, 92, 150), (214, 78, 52)))):
        x = PX0 if side == 0 else PX1; sgn = 1 if side == 0 else -1
        a_ = P(min(x, x + sgn * 120), CY - 152); b_ = P(max(x, x + sgn * 120), CY + 152)
        zigzag_box(lay, (a_[0], a_[1], b_[0], b_[1]), c1, c2)
    wildstyle(lay, *P(PX0 + 64, CY), 150, rr, [PAL[2], PAL[1], PAL[0]], angle=90)
    wildstyle(lay, *P(PX1 - 64, CY), 150, rr, [PAL[0], PAL[4], PAL[5]], angle=-90)
    wildstyle(lay, *P(PW / 2 - 262, PY0 + 100), 130, rr, [PAL[1], PAL[3], PAL[2]], angle=-6)
    wildstyle(lay, *P(PW / 2 + 262, PY1 - 92), 130, rr, [PAL[5], PAL[0], PAL[1]], angle=5)
    splat(lay, *P(PW / 2 + 255, PY0 + 100), 44, PAL[3], rr); splat(lay, *P(PW / 2 - 262, PY1 - 90), 44, PAL[4], rr)
    splat(lay, *P(PX0 + 210, PY0 + 70), 30, PAL[0], rr); splat(lay, *P(PX1 - 210, PY1 - 60), 30, PAL[1], rr)
    star_burst(lay, *P(PW / 2 - 140, CY - 118), 40, PAL[2]); star_burst(lay, *P(PW / 2 + 146, CY + 122), 34, PAL[1])
    bolt(lay, *P(PW / 2 + 160, CY - 118), 42, PAL[2]); bolt(lay, *P(PW / 2 - 156, CY + 116), 38, PAL[0])
    halftone(lay, (*P(PX0 + 170, PY1 - 70), *P(PX0 + 330, PY1 - 14)), PAL[1], 16)
    halftone(lay, (*P(PX1 - 330, PY0 + 18), *P(PX1 - 170, PY0 + 74)), PAL[0], 16)
    # a crown over the centre line tag
    cx_, cy2 = P(PW / 2 - 12, PY1 - 60)
    crown = [(cx_ - 46, cy2 + 26), (cx_ - 54, cy2 - 24), (cx_ - 24, cy2), (cx_, cy2 - 34), (cx_ + 24, cy2), (cx_ + 54, cy2 - 24), (cx_ + 46, cy2 + 26)]
    cr = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); cd = ImageDraw.Draw(cr)
    cd.polygon([(x + 5, y + 6) for x, y in crown], fill=(0, 0, 0, 150)); cd.polygon(crown, fill=(255, 196, 40, 255), outline=(60, 36, 8, 255))
    for i, x in enumerate((-54, 0, 54)): cd.ellipse([cx_ + x - 7, cy2 - 34 * (i == 1) - 24 * (i != 1) - 7, cx_ + x + 7, cy2 - 34 * (i == 1) - 24 * (i != 1) + 7], fill=(255, 90, 120, 255))
    lay.alpha_composite(cr.filter(ImageFilter.GaussianBlur(1.1)))
    # chalk doodles: a tally, a star, an arrow, a scoreboard
    ch = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); cd = ImageDraw.Draw(ch)
    x0, y0 = P(PX0 + 150, PY1 - 40)
    for i in range(4): cd.line([(x0 + i * 16, y0), (x0 + i * 16 + 3, y0 + 40)], fill=(240, 240, 236, 200), width=4)
    cd.line([(x0 - 8, y0 + 30), (x0 + 62, y0 + 8)], fill=(240, 240, 236, 200), width=4)
    sx0, sy0 = P(PX1 - 170, PY1 - 50)
    for i in range(10):
        a1, a2 = math.radians(-90 + 36 * i), math.radians(-90 + 36 * (i + 1)); rr = 28 if i % 2 == 0 else 12; rr2 = 12 if i % 2 == 0 else 28
        cd.line([(sx0 + math.cos(a1) * rr, sy0 + math.sin(a1) * rr), (sx0 + math.cos(a2) * rr2, sy0 + math.sin(a2) * rr2)], fill=(250, 220, 90, 200), width=4)
    ax, ay = P(PW / 2 - 150, CY + 120)
    cd.line([(ax, ay), (ax + 120, ay - 18)], fill=(240, 240, 236, 170), width=5); cd.line([(ax + 120, ay - 18), (ax + 96, ay - 40)], fill=(240, 240, 236, 170), width=5); cd.line([(ax + 120, ay - 18), (ax + 92, ay + 2)], fill=(240, 240, 236, 170), width=5)
    ch = Image.alpha_composite(ch.filter(ImageFilter.GaussianBlur(1.6)), ch.filter(ImageFilter.GaussianBlur(.5)))
    ch.putalpha(ImageChops.multiply(ch.getchannel("A"), Image.fromarray(np.clip(noise(hh, ww, 5, 1, nr) * 200 + 170, 0, 255).astype("uint8"))))
    lay.alpha_composite(ch)
    return lay


def fence(ww, hh, rng):
    """Chain-link cage on all four sides: diamond mesh, posts, top rail, barbed wire, shadows on the court."""
    lay = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); d = ImageDraw.Draw(lay, "RGBA")
    def P(x, y): return ((x - PX0) * K, (y - PY0) * K)
    sp = 22
    def mesh(x0, y0, x1, y1, fade=None):
        m = Image.new("RGBA", (max(1, int(x1 - x0)), max(1, int(y1 - y0))), (0, 0, 0, 0)); md = ImageDraw.Draw(m)
        for k in range(-int(y1 - y0), int(x1 - x0) + 1, sp):
            md.line([(k, 0), (k + (y1 - y0), y1 - y0)], fill=(196, 200, 212, 190), width=3)
            md.line([(k + (y1 - y0), 0), (k, y1 - y0)], fill=(196, 200, 212, 190), width=3)
            md.line([(k + 2, 0), (k + 2 + (y1 - y0), y1 - y0)], fill=(60, 62, 72, 110), width=1)
        if fade == "v":
            g = Image.linear_gradient("L").resize(m.size)
            m.putalpha(ImageChops.multiply(m.getchannel("A"), g.point(lambda v: 255 - v)))
        elif fade == "^":
            g = Image.linear_gradient("L").resize(m.size)
            m.putalpha(ImageChops.multiply(m.getchannel("A"), g))
        lay.alpha_composite(m, (int(x0), int(y0)))
    a, b = P(PX0, PY0), P(PX1, PY1)
    shadow = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); sd = ImageDraw.Draw(shadow)
    sd.rectangle([0, 0, ww, 70], fill=(0, 0, 0, 120)); sd.rectangle([0, hh - 70, ww, hh], fill=(0, 0, 0, 120))
    sd.rectangle([0, 0, 40, hh], fill=(0, 0, 0, 110)); sd.rectangle([ww - 40, 0, ww, hh], fill=(0, 0, 0, 110))
    lay.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
    mesh(0, 0, ww, 120, "v"); mesh(0, hh - 120, ww, hh, "^")
    mesh(0, 0, 48, hh); mesh(ww - 48, 0, ww, hh)
    d.rectangle([0, 0, ww, 14], fill=(118, 122, 134, 255)); d.rectangle([0, 14, ww, 18], fill=(210, 214, 224, 150)); d.rectangle([0, 18, ww, 26], fill=(40, 42, 50, 150))
    d.rectangle([0, hh - 14, ww, hh], fill=(118, 122, 134, 255)); d.rectangle([0, hh - 18, ww, hh - 14], fill=(210, 214, 224, 150))
    for x in list(range(0, ww, 320)) + [ww - 14]:  # posts
        d.rectangle([x, 0, x + 14, 150], fill=(96, 100, 112, 255)); d.rectangle([x + 3, 0, x + 6, 150], fill=(190, 194, 206, 255)); d.rectangle([x + 11, 0, x + 14, 150], fill=(40, 42, 50, 255))
        d.rectangle([x, hh - 150, x + 14, hh], fill=(96, 100, 112, 255)); d.rectangle([x + 3, hh - 150, x + 6, hh], fill=(190, 194, 206, 255))
    for y in (0, hh // 2 - 100, hh - 14):  # side posts
        pass
    for y in range(120, hh - 120, 330):
        d.rectangle([0, y, 18, y + 16], fill=(96, 100, 112, 255)); d.rectangle([ww - 18, y, ww, y + 16], fill=(96, 100, 112, 255))
    # zip ties and a hanging scarf
    for x in range(90, ww, 310): d.rectangle([x, 20, x + 4, 40], fill=(20, 20, 24, 255))
    sc = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); sd = ImageDraw.Draw(sc)
    sx = ww * 0.31
    for i, col in enumerate(((210, 30, 45), (240, 240, 240), (210, 30, 45), (240, 240, 240), (210, 30, 45))):
        sd.polygon([(sx + i * 18, 22), (sx + i * 18 + 18, 22), (sx + i * 18 + 15 + math.sin(i) * 4, 96), (sx + i * 18 - 3 + math.sin(i) * 4, 98)], fill=col + (235,))
    lay.alpha_composite(sc)
    return lay


def cones(lay, rng):
    d = ImageDraw.Draw(lay, "RGBA")
    def P(x, y): return ((x - PX0) * K, (y - PY0) * K)
    for cx, cy in ((PX0 + 30, PY0 + 40), (PX1 - 30, PY0 + 40), (PX1 - 30, PY1 - 22), (PX0 + 30, PY1 - 22)):
        x, y = P(cx, cy)
        d.ellipse([x - 26, y + 18, x + 30, y + 36], fill=(0, 0, 0, 120))
        d.polygon([(x - 22, y + 26), (x + 22, y + 26), (x + 8, y - 30), (x - 8, y - 30)], fill=(244, 112, 22, 255))
        d.polygon([(x - 16, y + 8), (x + 16, y + 8), (x + 12, y - 8), (x - 12, y - 8)], fill=(248, 248, 244, 255))
        d.polygon([(x + 8, y - 30), (x + 22, y + 26), (x + 10, y + 26), (x + 3, y - 30)], fill=(0, 0, 0, 55))
        d.rectangle([x - 28, y + 24, x + 28, y + 32], fill=(228, 92, 16, 255)); d.rectangle([x - 28, y + 30, x + 28, y + 34], fill=(0, 0, 0, 70))


def puddles(lay, rng):
    ww, hh = lay.size
    mask = Image.new("L", (ww, hh), 0); md = ImageDraw.Draw(mask)
    spots = []
    for _ in range(6):
        cx, cy = rng.randint(220, ww - 420), rng.randint(260, hh - 200)
        while ww * .3 < cx < ww * .7 and hh * .25 < cy < hh * .75:
            cx, cy = rng.randint(220, ww - 420), rng.randint(260, hh - 200)
        spots.append((cx, cy))
        for _ in range(rng.randint(4, 7)):
            ex, ey = cx + rng.randint(-120, 120), cy + rng.randint(-26, 26); rw = rng.randint(50, 130)
            md.ellipse([ex - rw, ey - rw * .3, ex + rw, ey + rw * .3], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(14)).point(lambda v: 255 if v > 120 else 0).filter(ImageFilter.GaussianBlur(2))
    water = Image.new("RGBA", (ww, hh), (34, 52, 84, 0)); water.putalpha(mask.point(lambda v: int(v * .78)))
    lay.alpha_composite(water)
    refl = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); rd = ImageDraw.Draw(refl)
    for cx, cy in spots:
        rd.ellipse([cx - 90, cy - 10, cx + 90, cy + 10], fill=(255, 196, 120, 120)); rd.ellipse([cx - 40, cy - 6, cx + 40, cy + 6], fill=(255, 240, 200, 150))
        rd.line([(cx - 160, cy - 18), (cx - 40, cy - 24)], fill=(190, 210, 240, 90), width=3)
    refl = refl.filter(ImageFilter.GaussianBlur(6)); refl.putalpha(ImageChops.multiply(refl.getchannel("A"), mask))
    lay.alpha_composite(refl)
    edge = mask.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(1))
    rim = Image.new("RGBA", (ww, hh), (200, 214, 236, 0)); rim.putalpha(edge.point(lambda v: min(255, v * 2) // 2))
    lay.alpha_composite(rim)


def litter(lay, rng):
    d = ImageDraw.Draw(lay, "RGBA")
    for _ in range(46):
        x, y = rng.randint(60, lay.width - 60), rng.randint(160, lay.height - 100)
        kind = rng.random()
        if kind < .5:
            pts = [(x, y), (x + rng.randint(8, 22), y + rng.randint(-6, 4)), (x + rng.randint(10, 26), y + rng.randint(6, 16)), (x + rng.randint(-4, 6), y + rng.randint(8, 14))]
            d.polygon(pts, fill=rng.choice(((226, 226, 218, 200), (200, 60, 60, 190), (230, 200, 80, 190))))
        elif kind < .75:
            d.ellipse([x, y, x + 8, y + 8], fill=(180, 190, 200, 220))
        else:
            d.ellipse([x, y, x + 14, y + 8], fill=(112, 84, 40, 190)); d.line([(x + 2, y + 4), (x + 12, y + 4)], fill=(70, 50, 24, 200), width=1)
    for x, y, col in ((620, 1180, (210, 40, 40)), (2230, 300, (40, 140, 210))):  # a squashed can
        d.rectangle([x, y, x + 30, y + 52], fill=col + (255,)); d.ellipse([x - 1, y - 6, x + 31, y + 8], fill=(190, 194, 202, 255)); d.rectangle([x + 4, y + 18, x + 26, y + 30], fill=(250, 250, 250, 220))
        d.ellipse([x - 4, y + 50, x + 38, y + 62], fill=(0, 0, 0, 90))


def lights(ww, hh):
    """Warm sodium lamps over the court: pools of light, a faint haze, a cool shadow on the other side."""
    out = Image.new("RGBA", (ww, hh), (0, 0, 0, 0))
    def pool(cx, cy, rx, ry, col, a):
        g = Image.radial_gradient("L").resize((int(rx * 2), int(ry * 2))).point(lambda v: int(a * (255 - v) / 255 * (255 - v) / 255))
        lay = Image.new("RGBA", (int(rx * 2), int(ry * 2)), col + (0,)); lay.putalpha(g)
        out.alpha_composite(lay, (int(cx - rx), int(cy - ry)))
    for cx in (0.2, 0.8):
        pool(ww * cx, hh * .1, ww * .26, hh * .62, (255, 190, 100), 105)
    pool(ww * .5, hh * .55, ww * .34, hh * .5, (255, 190, 120), 54)
    pool(ww * .5, hh * 1.0, ww * .6, hh * .35, (40, 70, 140), 60)
    for cx in (0.2, 0.8):  # beams
        bm = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); bd = ImageDraw.Draw(bm)
        x = ww * cx
        bd.polygon([(x - 26, 18), (x + 26, 18), (x + 330, hh * .92), (x - 330, hh * .92)], fill=(255, 190, 110, 26))
        out.alpha_composite(bm.filter(ImageFilter.GaussianBlur(22)))
    return out


def lamps(ww, hh):
    lay = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for cx in (0.2, 0.8):
        x = int(ww * cx)
        d.rectangle([x - 6, 0, x + 6, 56], fill=(70, 72, 80, 255)); d.rounded_rectangle([x - 64, 30, x + 64, 66], radius=14, fill=(58, 60, 68, 255), outline=(150, 154, 166, 255), width=3)
        d.rounded_rectangle([x - 52, 50, x + 52, 64], radius=7, fill=(255, 226, 150, 255))
    halo = lay.filter(ImageFilter.GaussianBlur(26)); lay.alpha_composite(halo)
    return lay


def street_detail(bg):
    w, h = PX1 - PX0, PY1 - PY0
    ww, hh = w * K, h * K
    rng = random.Random(41)
    scene = asphalt(ww, hh, rng)
    scene.alpha_composite(painted(ww, hh, rng))
    litter(scene, rng)
    cones(scene, rng)
    scene.alpha_composite(lights(ww, hh))
    scene.alpha_composite(fence(ww, hh, rng))
    scene.alpha_composite(lamps(ww, hh))
    vig = Image.radial_gradient("L").resize((ww, hh)).point(lambda v: int(.4 * v * v / 255))
    scene.alpha_composite(Image.merge("RGBA", (Image.new("L", (ww, hh), 0),) * 3 + (vig,)))
    scene = scene.resize((w, h), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.4, 80, 2))
    bg.paste(scene, (PX0, PY0))
    # the outside: low wall with tags along the bottom, the dark side strips
    lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rectangle([0, PY1, PW, PH], fill=(40, 38, 44, 255)); d.rectangle([0, PY1 + 2, PW, PY1 + 6], fill=(250, 200, 40, 255))
    for x in range(0, PW, 34): d.rectangle([x, PY1 + 2, x + 10, PY1 + 6], fill=(30, 28, 32, 255))
    for y in range(PY1 + 10, PH, 8):
        for x in range(-(y // 8 % 2) * 20, PW, 40): d.rectangle([x, y, x + 38, y + 6], outline=(58, 54, 60, 255))
    rr = random.Random(9)
    for i, x in enumerate(range(90, PW, 150)):
        wildstyle(lay, x, PY1 + 22, 17, rr, [PAL[i % 7], PAL[(i + 2) % 7]], angle=rr.randint(-4, 4))
    for x in range(40, PW - 40, 150):
        d.rectangle([x + 66, PY1 + 10, x + 78, PY1 + 16], fill=rr.choice(((250, 250, 250, 220), (240, 60, 90, 220), (60, 200, 240, 220))))
    d.rectangle([0, PY0, PX0, PY1], fill=(24, 24, 30, 255)); d.rectangle([PX1, PY0, PW, PY1], fill=(24, 24, 30, 255))
    bg.alpha_composite(lay)
    return bg
