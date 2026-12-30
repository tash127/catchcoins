"""The Lava Field arena skin: basalt plates split by glowing magma cracks, small flames round the border and drifting embers (drawn by skins.py).
Only numpy and Pillow are needed."""
import math, random
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter


def nearest(pts, q, k=1):
    """The distances and indices of the k nearest seeds of every query point (numpy only, done in chunks)."""
    pts = np.asarray(pts, dtype="float32")
    q = np.asarray(q, dtype="float32")
    k = min(k, len(pts))
    dist_out = np.empty((len(q), k), dtype="float32")
    idx_out = np.empty((len(q), k), dtype="int64")
    for a in range(0, len(q), 20000):
        part = q[a:a + 20000]
        d2 = (part[:, None, 0] - pts[None, :, 0]) ** 2 + (part[:, None, 1] - pts[None, :, 1]) ** 2
        order = np.argsort(d2, axis=1)[:, :k]
        dist_out[a:a + 20000] = np.sqrt(np.take_along_axis(d2, order, axis=1))
        idx_out[a:a + 20000] = order
    if k == 1:
        return dist_out[:, 0], idx_out[:, 0]
    return dist_out, idx_out

CORE = globals()["CORE"]
PW, PH = 1280, 720
PX0, PY0, PX1, PY1 = 24, 96, PW - 24, PH - 32
CY = (PY0 + PY1) // 2
K = 2


def noise(h, w, cell, amp, rng):
    small = rng.standard_normal((max(2, h // cell + 2), max(2, w // cell + 2))).astype("float32")
    return np.asarray(Image.fromarray(small).resize((w, h), Image.BICUBIC)) * amp


def lerp_ramp(t, stops):
    """t array 0..1 -> rgb array through colour stops [(pos, (r,g,b))]."""
    out = np.zeros(t.shape + (3,), dtype="float32")
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        m = (t >= p0) & (t <= p1); f = ((t - p0) / (p1 - p0))[m][:, None]
        out[m] = np.array(c0) * (1 - f) + np.array(c1) * f
    out[t < stops[0][0]] = stops[0][1]; out[t > stops[-1][0]] = stops[-1][1]
    return out


def ground(ww, hh):
    """Dark basalt plates split by a few glowing magma cracks. Few, evenly sized plates (relaxed seeds) so the cracks stay clean."""
    nr = np.random.default_rng(31)
    h2, w2 = hh // 2, ww // 2
    n = 46
    pts = np.column_stack([nr.uniform(0, w2, n), nr.uniform(0, h2, n)])
    yy, xx = np.mgrid[0:h2:2, 0:w2:2]
    q = np.column_stack([xx.ravel(), yy.ravel()]).astype("float32")
    for _ in range(2):  # Lloyd relaxation: move each seed to the middle of its plate
        _d, idx = nearest(pts, q)
        for i in range(n):
            sel = q[idx == i]
            if len(sel): pts[i] = sel.mean(axis=0)
    dist, idx = nearest(pts, q, 2)
    edge = (dist[:, 1] - dist[:, 0]).reshape(yy.shape).astype("float32")
    plate = (idx[:, 0].reshape(yy.shape) % 13) / 13.0
    sh, sw = edge.shape
    var = np.clip(.5 + noise(sh, sw, 90, .6, nr), 0, 1)
    width = 7.5 + 3.5 * var  # in half-resolution units
    heat = np.clip(1 - edge / width, 0, 1)
    heat = heat * heat * (3 - 2 * heat)
    heat = np.asarray(Image.fromarray((heat * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.2))).astype("float32") / 255
    # the plates: dark basalt, each a touch different, lit slightly towards the cracks
    seed_pos = pts[idx[:, 0]].reshape(sh, sw, 2)
    ang = (np.arange(n) * 2.399963) % 6.2832
    dirs = np.stack([np.cos(ang), np.sin(ang)], axis=-1)[idx[:, 0]].reshape(sh, sw, 2)
    qq = np.stack([xx, yy], axis=-1).astype("float32")
    facet = ((qq - seed_pos) * dirs).sum(axis=-1) / 38.0  # each plate is lit from its own side, like cut obsidian
    tone = 22 + 9 * plate + 3.5 * np.clip(facet, -1.2, 1.2) + noise(sh, sw, 40, 1.6, nr) + noise(sh, sw, 5, 1.8, nr)
    crust = np.stack([tone * 1.0, tone * .78, tone * .84], axis=-1)
    bleed = np.clip(1 - edge / (width * 3.2), 0, 1) ** 2.2
    crust = crust + bleed[..., None] * np.array([150, 44, 6], dtype="float32") * .6
    sheen = np.clip(1 - np.abs((np.arange(sw)[None, :] / sw * .9 + np.arange(sh)[:, None] / sh * .5) % 1.0 - .5) * 6, 0, 1) * .1
    crust = crust + sheen[..., None] * np.array([46, 34, 44], dtype="float32")
    # hairline cracks inside the plates (a second, finer network that glows dimly) and a bright crust rim along the main cracks
    pts2 = np.column_stack([nr.uniform(0, w2, 190), nr.uniform(0, h2, 190)])
    d2, _i2 = nearest(pts2, q, 2)
    e2 = (d2[:, 1] - d2[:, 0]).reshape(sh, sw).astype("float32")
    fine = np.clip(1 - e2 / 1.35, 0, 1) * np.clip(.35 + noise(sh, sw, 70, 1, nr), 0, 1) * np.clip(edge / (width * 1.6), 0, 1)
    crust = crust + fine[..., None] * np.array([210, 78, 14], dtype="float32") * .55
    rim = np.clip(1 - np.abs(edge - width * 1.08) / 1.2, 0, 1) * np.clip(edge > width * .9, 0, 1)
    crust = crust + rim[..., None] * np.array([120, 70, 40], dtype="float32") * .6
    lava = lerp_ramp(np.clip(heat, 0, 1), [(0, (120, 18, 4)), (.28, (222, 54, 8)), (.6, (255, 134, 26)), (.86, (255, 206, 86)), (1.0, (255, 246, 190))])
    m = np.clip(heat * 2.0, 0, 1)[..., None]
    img = crust * (1 - m) + lava * m
    out = Image.fromarray(np.clip(img, 0, 255).astype("uint8")).resize((ww, hh), Image.BICUBIC)
    glow = Image.fromarray(np.clip(heat * 255, 0, 255).astype("uint8")).resize((ww, hh), Image.BICUBIC)
    return out.convert("RGBA"), glow


def flame_shape(d, x, base_y, h, w, rng, cols):
    pts = [(x - w / 2, base_y)]
    n = 7
    for i in range(1, n):
        t = i / n; side = -1 if i % 2 else 1
        pts.append((x - w / 2 + w * t + side * w * .12, base_y - h * (1 - abs(t - .5) * 1.5) * rng.uniform(.6, 1.0)))
    pts.append((x + w / 2, base_y))
    # tip
    tip = (x + rng.uniform(-w * .15, w * .15), base_y - h)
    pts = [pts[0]] + sorted(pts[1:-1] + [tip], key=lambda p: p[0]) + [pts[-1]]
    for scale, col in zip((1.0, .72, .46), cols):
        d.polygon([(x + (px - x) * scale, base_y + (py - base_y) * scale) for px, py in pts], fill=col + (255,))


def flames_row(lay, x0, x1, base_y, h, rng, down=False, density=44):
    d = ImageDraw.Draw(lay, "RGBA")
    x = x0
    while x < x1:
        w = rng.randint(int(density * .8), int(density * 1.6)); hh = h * rng.uniform(.45, 1.0)
        tmp = Image.new("RGBA", (w * 2, int(hh * 2) + 40), (0, 0, 0, 0)); td = ImageDraw.Draw(tmp)
        flame_shape(td, w, hh * 2 + 20, hh * 2, w * 1.5, rng, [(214, 54, 8), (255, 138, 22), (255, 226, 130)])
        tmp = tmp.filter(ImageFilter.GaussianBlur(1.5))
        if down: tmp = tmp.transpose(Image.FLIP_TOP_BOTTOM)
        lay.alpha_composite(tmp, (int(x - w), int(base_y - (0 if down else tmp.height - 20))))
        x += w * .8


def volcano(ww, hh, rng):
    """The landscape across the top: a glowing sky, ash clouds, three volcanoes (two erupting) with lava running down."""
    H = int(hh * .36)
    t = (np.arange(H) / H)[:, None]
    top = np.array([58, 14, 20]); mid = np.array([186, 56, 20]); low = np.array([255, 168, 56])
    col = np.where(t < .6, top * (1 - t / .6) + mid * (t / .6), mid * (1 - (t - .6) / .4) + low * ((t - .6) / .4))
    img = Image.fromarray(np.clip(np.broadcast_to(col[:, None, :], (H, ww, 3)), 0, 255).astype("uint8")).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(30):  # ash clouds
        x, y = rng.randint(-100, ww), rng.randint(0, int(H * .55)); w = rng.randint(260, 600)
        d.ellipse([x, y, x + w, y + w // 5], fill=(34, 20, 24, rng.randint(70, 130)))
    img = img.filter(ImageFilter.GaussianBlur(12)); d = ImageDraw.Draw(img, "RGBA")
    def cone(cx, base, w, h, col, seed, flat=0):
        r = random.Random(seed)
        pts = [(cx - w, base)]
        for i in range(1, 12):
            t_ = i / 12; x = cx - w + 2 * w * t_; prof = 1 - abs(t_ - .5) * 2
            y = base - h * (prof ** .85) + r.randint(-4, 4)
            if flat and abs(t_ - .5) < flat: y = base - h * (1 - flat * 2 * .85) + 0
            pts.append((x, y))
        pts.append((cx + w, base)); d.polygon(pts, fill=col + (255,)); return pts
    for cx, w, h in ((int(ww * .08), 400, 120), (int(ww * .37), 360, 100), (int(ww * .64), 380, 110), (int(ww * .94), 400, 130)):
        cone(cx, H, w, h, (42, 18, 20), cx)
    plumes = []
    for cx, w, h, erupt in ((int(ww * .21), 330, 200, True), (int(ww * .5), 400, 240, True), (int(ww * .79), 310, 180, False)):
        cone(cx, H, w, h, (18, 7, 9), cx, flat=.045)
        ctop = H - int(h * (1 - .045 * 2 * .85))
        # lava rivers: wide at the crater, thinning, with a glow
        riv = Image.new("RGBA", (ww, H), (0, 0, 0, 0)); rd = ImageDraw.Draw(riv)
        for k in range(2):
            r = random.Random(cx + k * 7); x, y = cx + (k - .5) * 16, ctop + 4; pts = [(x, y)]
            for _ in range(9): x += r.randint(-5, 5) + (k - .5) * 20; y += h * .1; pts.append((x, y))
            for i, ((x0, y0), (x1, y1)) in enumerate(zip(pts, pts[1:])):
                wd = max(5, int(24 - i * 2.2)); rd.line([(x0, y0), (x1, y1)], fill=(255, 98, 14, 255), width=wd + 6); rd.line([(x0, y0), (x1, y1)], fill=(255, 214, 110, 255), width=max(3, wd // 2))
                rd.ellipse([x1 - (wd + 6) / 2, y1 - (wd + 6) / 2, x1 + (wd + 6) / 2, y1 + (wd + 6) / 2], fill=(255, 98, 14, 255))
        img.alpha_composite(riv.filter(ImageFilter.GaussianBlur(7))); img.alpha_composite(riv)
        d = ImageDraw.Draw(img, "RGBA")
        d.ellipse([cx - 36, ctop - 8, cx + 36, ctop + 10], fill=(255, 130, 30, 255)); d.ellipse([cx - 22, ctop - 4, cx + 22, ctop + 6], fill=(255, 238, 160, 255))
        if erupt:
            pl = Image.new("RGBA", (ww, H), (0, 0, 0, 0)); pd = ImageDraw.Draw(pl)
            for i in range(14):  # fire column
                yy = ctop - i * 6; wd = 16 + i * 2.6 + rng.randint(-3, 3); xx = cx + rng.randint(-6, 6) + (i * rng.choice((-1, 1)) * .8)
                c = (255, 214, 90, 255) if i < 4 else ((255, 140, 30, 240) if i < 10 else (226, 66, 14, 210))
                pd.ellipse([xx - wd, yy - wd, xx + wd, yy + wd], fill=c)
            for i in range(10):  # the smoke cloud spreading at the top
                xx = cx + rng.randint(-150, 150); yy = max(36, ctop - 110 - rng.randint(0, 30)); wd = rng.randint(60, 120)
                pd.ellipse([xx - wd, yy - wd * .5, xx + wd, yy + wd * .5], fill=(40, 24, 28, 230))
            img.alpha_composite(pl.filter(ImageFilter.GaussianBlur(7))); img.alpha_composite(pl.filter(ImageFilter.GaussianBlur(1.5)))
            d = ImageDraw.Draw(img, "RGBA")
            for _ in range(22):  # lava bombs
                x, y = cx + rng.randint(-200, 200), max(24, ctop - rng.randint(20, 120)); r_ = rng.randint(3, 7)
                d.ellipse([x - r_, y - r_, x + r_, y + r_], fill=(255, 210, 90, 255))
    return img


def braziers(lay, rng):
    d = ImageDraw.Draw(lay, "RGBA")
    def P(x, y): return ((x - PX0) * K, (y - PY0) * K)
    for cx, cy in ((PX0 + 24, PY0 + 150), (PX1 - 24, PY0 + 150), (PX1 - 24, PY1 - 24), (PX0 + 24, PY1 - 24)):
        x, y = P(cx, cy)
        fl = Image.new("RGBA", (200, 200), (0, 0, 0, 0)); fd = ImageDraw.Draw(fl)
        flame_shape(fd, 100, 120, 100, 60, rng, [(214, 54, 8), (255, 138, 22), (255, 226, 130)])
        lay.alpha_composite(fl.filter(ImageFilter.GaussianBlur(1)), (int(x - 100), int(y - 130)))
        d.polygon([(x - 30, y - 12), (x + 30, y - 12), (x + 20, y + 14), (x - 20, y + 14)], fill=(30, 28, 34, 255), outline=(120, 110, 110, 255))
        d.rectangle([x - 34, y - 16, x + 34, y - 8], fill=(60, 56, 62, 255)); d.rectangle([x - 5, y + 14, x + 5, y + 34], fill=(40, 38, 44, 255))
        d.ellipse([x - 28, y - 18, x + 28, y - 2], fill=(255, 150, 40, 255))


def embers(lay, rng, n=240):
    d = ImageDraw.Draw(lay, "RGBA"); ww, hh = lay.size
    for _ in range(n):
        x, y = rng.randint(0, ww), rng.randint(0, hh); r_ = rng.choice((2, 2, 3, 3, 4, 6)); a = rng.randint(130, 255)
        col = rng.choice(((255, 190, 70), (255, 120, 30), (255, 120, 30), (255, 90, 20)))
        d.ellipse([x - r_, y - r_, x + r_, y + r_], fill=col + (a,))
    for _ in range(160):  # grey ash
        x, y = rng.randint(0, ww), rng.randint(0, hh); r_ = rng.randint(2, 5)
        d.ellipse([x - r_, y - r_ // 2, x + r_, y + r_ // 2], fill=(120, 112, 112, rng.randint(70, 150)))


def embers_soft(lay, rng):
    ww, hh = lay.size
    soft = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); d = ImageDraw.Draw(soft)
    for _ in range(30):
        x, y = rng.randint(0, ww), rng.randint(0, hh); r_ = rng.randint(3, 8)
        d.ellipse([x - r_, y - r_, x + r_, y + r_], fill=rng.choice(((255, 150, 40), (255, 100, 24), (255, 210, 110))) + (rng.randint(90, 200),))
    lay.alpha_composite(soft.filter(ImageFilter.GaussianBlur(3)))
    lay.alpha_composite(soft.filter(ImageFilter.GaussianBlur(.8)))


def border_flames(scene, rng):
    """Small, slight flames all round the border of the pitch."""
    ww, hh = scene.size
    def row(length, big):
        lay = Image.new("RGBA", (length, 90), (0, 0, 0, 0))
        flames_row(lay, -10, length + 10, 96, big, rng, density=22)
        return lay
    h_row = row(ww, 40)
    bottom = h_row.crop((0, 18, ww, 90)); scene.alpha_composite(bottom, (0, hh - bottom.height + 6))
    top = h_row.transpose(Image.FLIP_TOP_BOTTOM).crop((0, 0, ww, 72)); scene.alpha_composite(top, (0, -6))
    v_row = row(hh, 36).crop((0, 22, hh, 90))
    left = v_row.rotate(-90, expand=True); right = v_row.rotate(90, expand=True)
    scene.alpha_composite(left, (-6, 0)); scene.alpha_composite(right, (ww - right.width + 6, 0))
    g = Image.new("RGBA", (ww, hh), (255, 120, 30, 0))
    edge = Image.new("L", (ww, hh), 0); ed = ImageDraw.Draw(edge)
    ed.rectangle([0, 0, ww, hh], outline=255, width=40)
    g.putalpha(edge.filter(ImageFilter.GaussianBlur(34)).point(lambda v: int(v * .5)))
    scene.alpha_composite(g)


def sparks_on_cracks(scene, glow, rng):
    arr = np.asarray(glow)
    ys, xs = np.nonzero(arr > 150)
    d = ImageDraw.Draw(scene, "RGBA")
    for i in rng.sample(range(len(xs)), min(260, len(xs))):
        x, y = int(xs[i]), int(ys[i]); r_ = rng.choice((2, 2, 3, 4)); dx, dy = rng.randint(-16, 16), -rng.randint(6, 30)
        d.ellipse([x + dx - r_, y + dy - r_, x + dx + r_, y + dy + r_], fill=(255, rng.randint(170, 230), 80, rng.randint(150, 255)))


def lava_detail(bg):
    w, h = PX1 - PX0, PY1 - PY0
    ww, hh = w * K, h * K
    rng = random.Random(12)
    scene, glow = ground(ww, hh)
    # heat glow that spills out of the lava over the plates
    g = Image.new("RGBA", (ww, hh), (255, 110, 20, 0)); g.putalpha(glow.filter(ImageFilter.GaussianBlur(46)).point(lambda v: int(v * .75)))
    scene.alpha_composite(g)
    g2 = Image.new("RGBA", (ww, hh), (255, 190, 80, 0)); g2.putalpha(glow.filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * .55)))
    scene.alpha_composite(g2)
    border_flames(scene, rng)
    sparks_on_cracks(scene, glow, rng)
    # smoke haze and a dark vignette
    sm = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); sd = ImageDraw.Draw(sm)
    for _ in range(18):
        x, y = rng.randint(0, ww), rng.randint(int(hh * .25), hh); r_ = rng.randint(160, 340); sd.ellipse([x - r_, y - r_ // 3, x + r_, y + r_ // 3], fill=(20, 12, 14, rng.randint(6, 14)))
    scene.alpha_composite(sm.filter(ImageFilter.GaussianBlur(50)))
    vig = Image.radial_gradient("L").resize((ww, hh)).point(lambda v: int(.55 * v * v / 255))
    scene.alpha_composite(Image.merge("RGBA", (Image.new("L", (ww, hh), 0),) * 3 + (vig,)))
    embers_soft(scene, rng)
    scene = scene.resize((w, h), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.3, 70, 2))
    bg.paste(scene, (PX0, PY0))
    # glowing pitch lines
    lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    CORE.load_sibling("derby")._lines(d, (255, 226, 150, 230), 3)
    for sx in (PX0 + 88, PX1 - 88): d.ellipse([sx - 5, CY - 5, sx + 5, CY + 5], fill=(255, 214, 120, 255))
    glow_l = lay.filter(ImageFilter.GaussianBlur(5)); bg.alpha_composite(glow_l); bg.alpha_composite(glow_l); bg.alpha_composite(lay)
    # goals with a fiery net
    d2 = ImageDraw.Draw(bg, "RGBA")
    for side in (0, 1):
        xi = PX0 if side == 0 else PX1; sg = -1 if side == 0 else 1; xo = xi + sg * 22
        d2.rectangle([min(xi, xo), CY - 62, max(xi, xo), CY + 62], fill=(20, 8, 8, 120), outline=(240, 220, 200, 255), width=3)
        for y in range(CY - 62, CY + 62, 8): d2.line([(xi, y), (xo, y)], fill=(255, 150, 60, 130))
    return bg
