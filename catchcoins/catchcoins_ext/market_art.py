"""Background art for an empty market slot: a gothic storm scene with glitch bands (no figures, no animals)."""
import math
import random
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps


def _noise(size, octaves, rng_seed):
    w, h = size
    result = None
    for o in range(octaves):
        cells = 2 ** (o + 2)
        layer = Image.effect_noise((cells, cells), 70).resize((w, h), Image.Resampling.BICUBIC)
        result = layer if result is None else Image.blend(result, layer, 0.4 * 0.5 ** (o - 1))
    return ImageOps.autocontrast(result, cutoff=1)


def _mountains(w, h, base, tall, rng, color, step=40):
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    pts = [(-10, h)]; x = -10
    while x < w + 40:
        peak = rng.random() < 0.5
        pts.append((x, base - (rng.randint(tall // 2, tall) if peak else rng.randint(0, tall // 3))))
        x += rng.randint(step // 2, step)
    pts.append((w + 10, h)); d.polygon(pts, fill=color)
    return layer


def _castle(w, h, base, rng, color, window=(210, 50, 36, 120)):
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    x = rng.randint(-10, 10)
    while x < w:
        tw = rng.randint(30, 58); th = rng.randint(160, 340)
        d.rectangle([x, base - th, x + tw, base], fill=color)
        # battlements
        for k in range(0, tw, 12):
            d.rectangle([x + k, base - th - 8, x + k + 7, base - th], fill=color)
        if rng.random() < 0.75:  # spire
            d.polygon([(x - 4, base - th - 8), (x + tw / 2, base - th - rng.randint(60, 130)), (x + tw + 4, base - th - 8)], fill=color)
            if rng.random() < .5:
                sx = x + tw * .5; d.line([(sx, base - th - 70), (sx, base - th - 110)], fill=color, width=2)
        # small side turrets
        if rng.random() < .5:
            t2 = tw // 2; d.rectangle([x + tw, base - th // 2, x + tw + t2, base], fill=color)
            d.polygon([(x + tw - 2, base - th // 2), (x + tw + t2 / 2, base - th // 2 - 46), (x + tw + t2 + 2, base - th // 2)], fill=color)
        for _ in range(rng.randint(1, 3)):  # pointed windows
            wx = x + rng.randint(8, max(9, tw - 14)); wy = base - rng.randint(30, max(31, th - 20))
            d.polygon([(wx, wy), (wx, wy - 14), (wx + 4, wy - 22), (wx + 8, wy - 14), (wx + 8, wy)], fill=window)
        x += tw + rng.randint(-8, 14)
    d.rectangle([0, base, w, h], fill=color)
    return layer


def _glitch(img, rng, bands, mosaic):
    w, h = img.size
    img = img.copy()
    for _ in range(bands):
        y = rng.randint(0, h - 20); bh = rng.randint(4, 26); dx = rng.randint(-40, 40)
        strip = img.crop((0, y, w, y + bh)); strip = ImageChops.offset(strip, dx, 0)
        r, g, b, a = strip.split()
        r = ImageChops.offset(r, rng.randint(2, 9), 0); b = ImageChops.offset(b, -rng.randint(2, 9), 0)
        img.paste(Image.merge("RGBA", (r, g, b, a)), (0, y))
    for _ in range(mosaic):
        y = rng.randint(20, h - 120); bh = rng.randint(40, 110); x = rng.randint(0, w - 120); bw = rng.randint(80, 260)
        box = (x, y, min(w, x + bw), y + bh); blk = rng.choice([8, 10, 14, 18])
        part = img.crop(box); small = part.resize((max(1, part.width // blk), max(1, part.height // blk)), Image.Resampling.BILINEAR)
        img.paste(small.resize(part.size, Image.Resampling.NEAREST), box)
    return img


def _arcs(w, h, cx, cy, rng):
    """Thin concentric ribs fanning out from a point: abstract, like light through a ribbed vault."""
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    for k in range(26):
        a = math.radians(200 + k * (140 / 25))
        d.line([(cx, cy), (cx + 900 * math.cos(a), cy + 900 * math.sin(a))], fill=(190, 40, 44, 46), width=2)
    for r in range(60, 600, 46):
        d.arc([cx - r, cy - r, cx + r, cy + r], 205, 335, fill=(200, 60, 56, 70), width=3)
    return layer


def _sigil(w, h, cx, cy, r):
    """The glowing ring and pentagram star (the same one as the market background)."""
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 110, 96, 255), width=5)
    d.ellipse([cx - r + 16, cy - r + 16, cx + r - 16, cy + r - 16], outline=(255, 110, 96, 170), width=3)
    pts = [(cx + r * math.cos(math.radians(-90 + 144 * k)), cy + r * math.sin(math.radians(-90 + 144 * k))) for k in range(6)]
    d.line(pts, fill=(255, 130, 112, 255), width=5)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(9)))
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(1.2)))
    return out


def _hazard(size):
    """The standard biohazard symbol (three claws, inner bands, ringed centre) in dark chrome with a red glow."""
    K = 3; n = 960 * K; f = K
    C = (480, 517); R, Dc = 275, 202; rh, Dh = 193, 279
    def pt(dist, deg): return (C[0] + dist * math.cos(math.radians(deg)), C[1] + dist * math.sin(math.radians(deg)))
    def disc(m, p, r): ImageDraw.Draw(m).ellipse([(p[0] - r) * f, (p[1] - r) * f, (p[0] + r) * f, (p[1] + r) * f], fill=255)
    def strip(m, deg, d0, d1, half, fill):
        ux, uy = math.cos(math.radians(deg)), math.sin(math.radians(deg)); px, py = -uy, ux
        p0, p1 = pt(d0, deg), pt(d1, deg)
        ImageDraw.Draw(m).polygon([((p0[0] + px * half) * f, (p0[1] + py * half) * f), ((p1[0] + px * half) * f, (p1[1] + py * half) * f), ((p1[0] - px * half) * f, (p1[1] - py * half) * f), ((p0[0] - px * half) * f, (p0[1] - py * half) * f)], fill=fill)
    mask = Image.new("L", (n, n), 0)
    for deg in (-90, 30, 150):
        claw = Image.new("L", (n, n), 0); disc(claw, pt(Dc, deg), R)
        hole = Image.new("L", (n, n), 0); disc(hole, pt(Dh, deg), rh); strip(hole, deg, 430, 700, 37, 255)  # the hollow, open at the tip by a slit
        mask = ImageChops.lighter(mask, ImageChops.subtract(claw, hole))
        # the curved band inside the hollow (an arc of a ring around the centre)
        band = Image.new("L", (n, n), 0); bd = ImageDraw.Draw(band)
        steps = 40; outer, inner = [], []
        for i in range(steps + 1):
            ang = deg - 38 + 76 * i / steps
            outer.append(tuple(v * f for v in pt(249, ang))); inner.append(tuple(v * f for v in pt(187, ang)))
        bd.polygon(outer + inner[::-1], fill=255)
        mask = ImageChops.lighter(mask, band)
    centre = Image.new("L", (n, n), 0); disc(centre, C, 55)
    mask = ImageChops.subtract(mask, centre)
    for deg in (-90, 30, 150):  # three slits from the centre out to the hollows
        slit = Image.new("L", (n, n), 0); strip(slit, deg, 40, 96, 9, 255)
        mask = ImageChops.subtract(mask, slit)
    box = mask.getbbox(); mask = mask.crop(box)
    side = max(mask.size); sq = Image.new("L", (side, side), 0); sq.paste(mask, ((side - mask.width) // 2, (side - mask.height) // 2))
    mask = sq.resize((size, size), Image.Resampling.LANCZOS)
    grad = Image.new("RGB", (size, size)); gd = ImageDraw.Draw(grad)
    stops = [(0, (150, 154, 168)), (.4, (70, 74, 88)), (.52, (10, 10, 16)), (.64, (84, 88, 102)), (1, (24, 24, 32))]
    for y in range(size):
        t = y / size
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                u = (t - t0) / (t1 - t0); col = tuple(int(c0[i] + (c1[i] - c0[i]) * u) for i in range(3)); break
        gd.line([(0, y), (size, y)], fill=col)
    pad = size // 2
    big = Image.new("L", (size * 2, size * 2), 0); big.paste(mask, (pad, pad))
    out = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    glow = Image.new("RGBA", (size * 2, size * 2), (255, 36, 48, 255)); glow.putalpha(big.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 1.0)))
    out.alpha_composite(glow)
    edge = Image.new("RGBA", (size * 2, size * 2), (255, 70, 80, 255)); edge.putalpha(ImageChops.subtract(big.filter(ImageFilter.MaxFilter(3)), big))
    chrome = grad.convert("RGBA"); chrome.putalpha(mask)
    out.alpha_composite(chrome, (pad, pad))
    out.alpha_composite(edge)
    return out


def _distort(img, rng):
    """A slight glitch: a wavy shear, a few shifted slices and a colour split."""
    w, h = img.size; out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ph = rng.random() * 6
    for y in range(h):
        dx = int(1.6 * math.sin(y / 17 + ph) + 1 * math.sin(y / 5 + ph * 2))
        out.paste(img.crop((0, y, w, y + 1)), (dx, y))
    for _ in range(2):
        y = rng.randint(h // 5, h - h // 5); bh = rng.randint(3, 7); dx = rng.choice([-1, 1]) * rng.randint(3, 7)
        out.paste(ImageChops.offset(out.crop((0, y, w, y + bh)), dx, 0), (0, y))
    r, g, b, a = out.split()
    r = ImageChops.offset(r, 1, 0); b = ImageChops.offset(b, -1, 0)
    return Image.merge("RGBA", (r, g, b, a))


def empty_slot_art(w, h, variant=0, radius=26):
    rng = random.Random(100 + variant * 17)
    top, bottom = ((70, 8, 14), (8, 2, 5)) if variant % 2 == 0 else ((46, 6, 16), (6, 2, 6))
    img = ImageOps.colorize(Image.linear_gradient("L").resize((w, h)).point(lambda v: int(255 * (v / 255) ** 0.7)), top, bottom).convert("RGBA")
    # storm clouds with a glowing gap
    cx, cy = (int(w * (.62 if variant % 2 == 0 else .38)), int(h * .30))
    glow = Image.new("L", (w, h), 0); ImageDraw.Draw(glow).ellipse([cx - 190, cy - 140, cx + 190, cy + 140], fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(46))
    img = Image.composite(Image.new("RGBA", (w, h), (230, 70, 60, 255)), img, glow.point(lambda v: int(v * .95)))
    clouds = _noise((w // 3, h // 3), 5, variant).resize((w, h), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(6))
    cm = clouds.point(lambda v: max(0, min(255, (v - 118) * 3)))
    vert = Image.linear_gradient("L").resize((w, h)).point(lambda v: 255 if v < 110 else max(0, 255 - (v - 110) * 3))
    cm = ImageChops.multiply(cm, vert)
    img = Image.composite(Image.new("RGBA", (w, h), (14, 3, 7, 255)), img, cm.point(lambda v: int(v * .8)))
    rim = clouds.filter(ImageFilter.FIND_EDGES).point(lambda v: min(255, v * 4))
    rim = ImageChops.multiply(rim, glow.point(lambda v: v // 2))
    img = Image.composite(Image.new("RGBA", (w, h), (255, 120, 100, 255)), img, rim.point(lambda v: int(v * .5)))
    if variant % 2 == 1:
        img.alpha_composite(_arcs(w, h, cx, cy + 40, rng))
    # far mountains, then the castle (or a second mountain range)
    img.alpha_composite(_mountains(w, h, int(h * .64), 190, rng, (40, 6, 12, 255), 46).filter(ImageFilter.GaussianBlur(1.2)))
    fog = _noise((w // 4, h // 4), 4, variant).resize((w, h), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(9))
    band = Image.linear_gradient("L").resize((w, h)).point(lambda v: int(255 * math.exp(-(((v / 255 * h) - h * .72) / 70.0) ** 2)))
    fm = ImageChops.multiply(fog.point(lambda v: max(0, min(255, (v - 100) * 2))), band).point(lambda v: int(v * .55))
    img = Image.composite(Image.new("RGBA", (w, h), (150, 32, 40, 255)), img, fm)
    img = _glitch(img, rng, 8 + variant * 2, 2 + variant)
    img.alpha_composite(_sigil(w, h, cx, int(h * .30), 120 if variant % 2 == 0 else 108))
    if variant % 2 == 0:
        img.alpha_composite(_castle(w, h, int(h * .9), rng, (8, 1, 3, 255), (255, 90, 60, 170)))
    else:
        img.alpha_composite(_mountains(w, h, int(h * .78), 250, rng, (14, 3, 6, 255), 52))
        img.alpha_composite(_castle(w, h, int(h * .95), rng, (6, 1, 3, 255), (255, 90, 60, 170)))
    img = _glitch(img, rng, 4, 0)
    hz = _distort(_hazard(96 if variant % 2 == 0 else 84), rng); img.alpha_composite(hz, (int(w * (.27 if variant % 2 == 0 else .73)) - hz.width // 2, int(h * .64)))
    # grain + scanlines + vignette
    grain = Image.effect_noise((w, h), 26).convert("L")
    img = Image.blend(img.convert("RGB"), Image.merge("RGB", (grain, grain, grain)), .09).convert("RGBA")
    sl = Image.new("RGBA", (w, h), (0, 0, 0, 0)); sd = ImageDraw.Draw(sl)
    for y in range(0, h, 4): sd.line([(0, y), (w, y)], fill=(0, 0, 0, 38))
    img.alpha_composite(sl)
    vig = Image.radial_gradient("L").resize((w, h)).point(lambda v: int(.55 * v * v / 255))
    img = Image.composite(Image.new("RGBA", (w, h), (0, 0, 0, 255)), img, vig)
    mask = Image.new("L", (w, h), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    img.putalpha(mask)
    return img
