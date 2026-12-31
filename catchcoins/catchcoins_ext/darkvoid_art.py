"""The Dark Void art: the dark red gothic card of the Dark Void Market tier (a storm over a castle, a pentagram in a sigil ring, chains, a spiked fence,
embers and two hazard signs). No text, no people, no animals.

This file sits next to __init__.py and is loaded with load_sibling("darkvoid_art"). It only needs Pillow, and it borrows a few drawing helpers
(castle, mountains, glitch bands, the hazard sign) from market_art.py, which sits next to it too.
Everything is drawn once per size and kept (a card takes a second or two the first time), then the club's logo is put on top.
"""

import functools
import io
import logging
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

WORK_WIDTH = 900  # cards are drawn 900 wide (the height follows the shape) and then scaled to the size that is asked for


def _m():
    return CORE.load_sibling("market_art")


def _glow(layer: Image.Image, blur: float, strength: float = 1.0) -> Image.Image:
    g = layer.filter(ImageFilter.GaussianBlur(blur))
    if strength != 1.0:
        g.putalpha(g.split()[3].point(lambda v: min(255, int(v * strength))))
    return g


def _backdrop(w: int, h: int, cy: int, seed: int = 3):
    """The sky, the clouds, the far mountains, the castle and the first glitch bands (no sigil)."""
    M = _m()
    rng = random.Random(seed)
    img = ImageOps.colorize(Image.linear_gradient("L").resize((w, h)).point(lambda v: int(255 * (v / 255) ** 0.7)), (74, 8, 14), (8, 2, 5)).convert("RGBA")
    cx, glow_y = w // 2, int(h * .44)
    glow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glow).ellipse([cx - w * .30, glow_y - h * .36, cx + w * .30, glow_y + h * .36], fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(h * .09))
    img = Image.composite(Image.new("RGBA", (w, h), (232, 70, 60, 255)), img, glow.point(lambda v: int(v * .9)))
    clouds = M._noise((w // 3, h // 3), 5, seed).resize((w, h), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(6))
    cm = clouds.point(lambda v: max(0, min(255, (v - 118) * 3)))
    vert = Image.linear_gradient("L").resize((w, h)).point(lambda v: 255 if v < 110 else max(0, 255 - (v - 110) * 3))
    cm = ImageChops.multiply(cm, vert)
    img = Image.composite(Image.new("RGBA", (w, h), (14, 3, 7, 255)), img, cm.point(lambda v: int(v * .8)))
    img.alpha_composite(M._mountains(w, h, int(h * .64), int(h * .30), rng, (40, 6, 12, 255), 46).filter(ImageFilter.GaussianBlur(1.2)))
    img = M._glitch(img, rng, 9, 3)
    img.alpha_composite(M._castle(w, h, int(h * .97), rng, (8, 1, 3, 255), (255, 90, 60, 170)))
    img = M._glitch(img, rng, 5, 0)
    grain = Image.effect_noise((w, h), 26).convert("L")
    img = Image.blend(img.convert("RGB"), Image.merge("RGB", (grain, grain, grain)), .09).convert("RGBA")
    lines = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    for y in range(0, h, 4):
        ld.line([(0, y), (w, y)], fill=(0, 0, 0, 38))
    img.alpha_composite(lines)
    vig = Image.radial_gradient("L").resize((w, h)).point(lambda v: int(.6 * v * v / 255))
    return Image.composite(Image.new("RGBA", (w, h), (0, 0, 0, 255)), img, vig)


def _rays(w, h, cx, cy, rng, n=22):
    k = 2
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(n):
        a = rng.uniform(0, 2 * math.pi)
        spread = rng.uniform(.015, .05)
        length = max(w, h) * 1.3
        pts = [(cx * k, cy * k), ((cx + math.cos(a - spread) * length) * k, (cy + math.sin(a - spread) * length) * k), ((cx + math.cos(a + spread) * length) * k, (cy + math.sin(a + spread) * length) * k)]
        d.polygon(pts, fill=(255, 70, 60, rng.randrange(14, 40)))
    return im.resize((w, h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(3))


def _rings(w, h, cx, cy, R, rng):
    """Two rings with tick marks and invented rune strokes, and the big bright pentagram touching the outer ring."""
    k = 3
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col, dim = (240, 90, 84, 200), (200, 60, 60, 130)

    def circle(r, width, colour):
        d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], outline=colour, width=width * k // 2)

    circle(R, 3, col)
    circle(R * .93, 2, dim)
    for i in range(120):
        a = i * 2 * math.pi / 120
        r0, r1 = R * .93, R * (.975 if i % 5 else 1.0)
        d.line([((cx + math.cos(a) * r0) * k, (cy + math.sin(a) * r0) * k), ((cx + math.cos(a) * r1) * k, (cy + math.sin(a) * r1) * k)], fill=dim if i % 5 else col, width=k)
    for i in range(36):
        a = i * 2 * math.pi / 36 + .04
        r = R * .815
        pts = []
        for _ in range(rng.randrange(3, 5)):
            rr = r + rng.uniform(-R * .06, R * .06)
            aa = a + rng.uniform(-.025, .025)
            pts.append(((cx + math.cos(aa) * rr) * k, (cy + math.sin(aa) * rr) * k))
        d.line(pts, fill=(255, 120, 110, 190), width=k)
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    im.alpha_composite(_glow(im, 5, 1.6))
    pts = [((cx + math.cos(-math.pi / 2 + i * 4 * math.pi / 5) * R * .93) * k, (cy + math.sin(-math.pi / 2 + i * 4 * math.pi / 5) * R * .93) * k) for i in range(5)]
    star = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    sd = ImageDraw.Draw(star)
    for i in range(5):
        sd.line([pts[i], pts[(i + 1) % 5]], fill=(255, 110, 100, 245), width=7 * k)
    for i in range(5):
        sd.line([pts[i], pts[(i + 1) % 5]], fill=(255, 215, 205, 210), width=3 * k)
    for p in pts:
        sd.ellipse([p[0] - 7 * k, p[1] - 7 * k, p[0] + 7 * k, p[1] + 7 * k], fill=(255, 150, 140, 255))
    star = star.resize((w, h), Image.Resampling.LANCZOS)
    star.alpha_composite(_glow(star, 9, 2.2))
    im.alpha_composite(star)
    return im


def _chain(w, h, x, y0, y1, rng, sway=14):
    k = 3
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    n = max(1, int((y1 - y0) / 15))
    for i in range(n):
        t = i / n
        cx = x + math.sin(t * 3.0 + rng.uniform(0, .2)) * sway * (1 - t * .3)
        cy = y0 + i * 15
        box = [(cx - 7) * k, (cy - 11) * k, (cx + 7) * k, (cy + 11) * k] if i % 2 == 0 else [(cx - 3) * k, (cy - 11) * k, (cx + 3) * k, (cy + 11) * k]
        d.ellipse(box, outline=(70, 66, 78, 255), width=5 * k // 2)
        d.ellipse([b + (k if j < 2 else -k) for j, b in enumerate(box)], outline=(190, 70, 76, 120), width=k // 2 + 1)
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    im.alpha_composite(_glow(im, 4, .9))
    return im


def _embers(w, h, rng, n=110):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(n):
        x = rng.uniform(0, w)
        y = h * (1 - rng.random() ** 1.7)
        r = rng.uniform(1, 3.2)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, rng.randrange(120, 210), 90, rng.randrange(120, 240)))
    im.alpha_composite(_glow(im, 3, 1.8))
    return im


def _streaks(w, h, rng, n=60):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(n):
        x = rng.uniform(-50, w)
        y = rng.uniform(0, h)
        length = rng.uniform(20, 60)
        d.line([(x, y), (x - length * .25, y + length)], fill=(255, 110, 100, rng.randrange(18, 48)), width=1)
    return im


def _datamosh(img, rng, n=12):
    w, h = img.size
    out = img.copy()
    for _ in range(n):
        bw, bh = rng.randrange(18, 90), rng.randrange(6, 26)
        x, y = rng.randrange(0, w - bw), rng.randrange(0, h - bh)
        sx, sy = rng.randrange(0, w - bw), rng.randrange(0, h - bh)
        blk = img.crop((sx, sy, sx + bw, sy + bh)).resize((max(2, bw // 6), max(2, bh // 6)), Image.NEAREST).resize((bw, bh), Image.NEAREST)
        r, g, b, a = blk.split()
        blk = Image.merge("RGBA", (r.point(lambda v: min(255, int(v * 1.5) + 30)), g.point(lambda v: int(v * .6)), b.point(lambda v: int(v * .7)), a))
        out.paste(blk, (x, y))
    return out


def _spikes(w, h, rng):
    """The iron fence along the bottom and the red glow behind it."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    base = int(h * .93)
    d.rectangle([0, base, w, h], fill=(6, 1, 3, 255))
    d.rectangle([0, base + 5, w, base + 9], fill=(30, 6, 10, 255))
    for x in range(-6, w, 26):
        top = base - rng.randrange(34, 58)
        d.polygon([(x, base + 5), (x + 5, top + 12), (x + 9, top), (x + 13, top + 12), (x + 18, base + 5)], fill=(8, 1, 3, 255))
        d.line([(x + 9, top + 3), (x + 9, base)], fill=(150, 36, 44, 90), width=1)
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rectangle([0, base - 18, w, base + 4], fill=(255, 70, 60, 120))
    return glow.filter(ImageFilter.GaussianBlur(10)), im


def _hazard_bar(width, height):
    im = Image.new("RGBA", (width, height), (10, 2, 5, 255))
    d = ImageDraw.Draw(im)
    for x in range(-height, width + height, 22):
        d.polygon([(x, height), (x + 11, height), (x + 11 + height, 0), (x + height, 0)], fill=(150, 30, 38, 255))
    return im


def _brackets(d, w, h, m=26, length=46, col=(255, 110, 100, 230)):
    for sx, sy, ox, oy in ((1, 1, m, m), (-1, 1, w - m, m), (1, -1, m, h - m), (-1, -1, w - m, h - m)):
        d.line([(ox, oy), (ox + sx * length, oy)], fill=col, width=3)
        d.line([(ox, oy), (ox, oy + sy * length)], fill=col, width=3)


def _tinted(logo: Image.Image, amount: float) -> Image.Image:
    a = logo.split()[3]
    out = Image.blend(logo, Image.new("RGBA", logo.size, (190, 20, 30, 255)), amount)
    out.putalpha(a)
    return out


def _sliced(logo: Image.Image, rng, n: int = 3, amp: float = .016) -> Image.Image:
    out = logo.copy()
    w, h = logo.size
    for _ in range(n):
        y = rng.randrange(0, max(1, h - 8))
        hh = rng.randrange(3, max(5, h // 22))
        dx = int(rng.uniform(-amp, amp) * w)
        out.paste(logo.crop((0, y, w, y + hh)).transform((w, hh), Image.AFFINE, (1, 0, -dx, 0, 1, 0)), (0, y))
    return out


@functools.lru_cache(maxsize=4)
def _below(w: int, h: int):
    """Everything behind the logo: sky, castle, light rays, the rings and the pentagram, a few glitch blocks and the fence's glow."""
    rng = random.Random(21)
    cx, cy = w // 2, int(h * .50)
    img = _backdrop(w, h, cy)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(70):  # tiny lit castle windows
        x, y = rng.randrange(0, w), rng.randrange(int(h * .52), int(h * .86))
        if img.getpixel((x, y))[0] < 30:
            d.rectangle([x, y, x + 2, y + 4], fill=(255, rng.randrange(80, 150), 70, 200))
    img.alpha_composite(_rays(w, h, cx, cy, rng))
    img.alpha_composite(_rings(w, h, cx, cy, int(h * .47), rng))
    img = _datamosh(img, rng, 12)
    glow, _fence = _spikes(w, h, random.Random(5))
    img.alpha_composite(glow)
    return img, cx, cy


@functools.lru_cache(maxsize=4)
def _above(w: int, h: int, radius: int):
    """Everything in front of the logo: the fence, chains, rain, embers, the hazard bar and signs, the frame, the vignette and scan lines."""
    M = _m()
    rng = random.Random(33)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    _glow_unused, fence = _spikes(w, h, random.Random(5))
    img.alpha_composite(fence)
    img.alpha_composite(_chain(w, h, int(w * .045), -10, int(h * .62), rng))
    img.alpha_composite(_chain(w, h, int(w * .955), -10, int(h * .55), random.Random(4)))
    img.alpha_composite(_streaks(w, h, rng))
    img.alpha_composite(_embers(w, h, rng))
    d = ImageDraw.Draw(img, "RGBA")
    img.alpha_composite(_hazard_bar(w - 40, 16), (20, 17))
    d.rectangle([20, 33, w - 20, 34], fill=(190, 40, 48, 255))
    for hx, hy, size in ((int(w * .10), int(h * .085), .105), (int(w * .885), int(h * .64), .085)):  # two hazard signs at different heights and sizes
        hz = M._distort(M._hazard(int(h * size)), rng)
        img.alpha_composite(hz, (hx - hz.width // 2, hy))
    _brackets(d, w, h)
    d.rounded_rectangle([3, 3, w - 4, h - 4], radius=radius, outline=(180, 36, 44, 255), width=4)
    d.rounded_rectangle([11, 11, w - 12, h - 12], radius=max(2, radius - 7), outline=(90, 14, 22, 230), width=2)
    vig = Image.radial_gradient("L").resize((w, h)).point(lambda v: int(.45 * v * v / 255))
    img.alpha_composite(Image.merge("RGBA", (Image.new("L", (w, h), 0),) * 3 + (vig,)))
    for y in range(0, h, 4):
        d.line([(0, y), (w, y)], fill=(0, 0, 0, 30))
    return img


def tile(data: bytes, size, radius: int = 36) -> Image.Image:
    """The full Dark Void card with the club's logo in the middle."""
    w, h = size
    ww = WORK_WIDTH
    wh = max(300, int(round(ww * h / w)))
    below, cx, cy = _below(ww, wh)
    img = below.copy()
    try:
        src = Image.open(io.BytesIO(data)).convert("RGBA")
        logo = ImageOps.contain(src, (int(ww * .84), int(wh * .84)))  # the same size as the logo on a normal card
        pos = (cx - logo.width // 2, cy - logo.height // 2)
        a = logo.split()[3]
        aura = Image.new("RGBA", (ww, wh), (0, 0, 0, 0))
        aura.paste(Image.new("RGBA", logo.size, (255, 40, 50, 255)), pos, a)
        img.alpha_composite(aura.filter(ImageFilter.GaussianBlur(wh * .04)))
        img.alpha_composite(aura.filter(ImageFilter.GaussianBlur(wh * .012)))
        ghost = Image.new("RGBA", logo.size, (255, 30, 40, 150))
        ghost.putalpha(a.point(lambda v: int(v * .45)))
        for dx in (-int(ww * .011), int(ww * .011)):
            img.paste(ghost, (pos[0] + dx, pos[1]), ghost)
        img.alpha_composite(_sliced(_tinted(logo, .10), random.Random(9)), pos)
    except Exception:
        log.exception("Could not draw a club image on the Dark Void card")
    img.alpha_composite(_above(ww, wh, 36))
    if (ww, wh) != (w, h):
        img = img.resize((w, h), Image.Resampling.LANCZOS)
    return img


@functools.lru_cache(maxsize=16)
def _slot(w: int, h: int, radius):
    """A gallery or showcase slot's background: the same scene, with the pentagram sized to fit and one hazard sign low on the left."""
    M = _m()
    rng = random.Random(5)
    cx, cy = w // 2, int(h * .44)
    img = _backdrop(w, h, cy)
    img.alpha_composite(_rays(w, h, cx, cy, rng, 14))
    img.alpha_composite(_rings(w, h, cx, cy, int(w * .48), rng))
    glow, fence = _spikes(w, h, rng)
    img.alpha_composite(glow)
    img.alpha_composite(fence)
    img.alpha_composite(_streaks(w, h, rng, 25))
    img.alpha_composite(_embers(w, h, rng, 45))
    hz = M._distort(M._hazard(max(12, int(h * .15))), rng)
    img.alpha_composite(hz, (int(w * .05), int(h * .58)))
    if radius is not None:
        ImageDraw.Draw(img, "RGBA").rounded_rectangle([2, 2, w - 3, h - 3], radius=radius, outline=(180, 36, 44, 255), width=3)
    return img


def background(size, logo_box=None, logo_cy=None, border_radius=None) -> Image.Image:
    """The Dark Void slot background (gallery and showcase slots). Never change the picture it gives back: it is kept."""
    w, h = size
    return _slot(int(w), int(h), border_radius)
