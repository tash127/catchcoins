"""The background of a COMPLETED league logo (all 16 fragments) in /club gallery.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

- With a tier (the rarest version you own of any club of that league: shiny, prismatic, cosmic, dark void, eclipse or supernova) the logo gets that tier's
  gallery art, its glowing border (dark void, eclipse and supernova) and a soft dark shade behind the logo so it stays easy to see.
- Without one (you only own normal clubs of that league) the logo gets a gold sunburst design: a navy glow, golden rays, a gold ring, sparkles and a gold frame.
- Nothing is written on it. Drawn once per size and kept.
"""

import functools
import logging
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

TIER_ORDER = ("shiny", "prismatic", "cosmic", "darkvoid", "eclipse", "supernova")  # the rarest last
GOLD = "gold"


def rarest(tiers) -> str:
    """The rarest tier of a list of tier names, or "" for none/normal only."""
    best = -1
    for tier in tiers:
        if tier in TIER_ORDER:
            best = max(best, TIER_ORDER.index(tier))
    return TIER_ORDER[best] if best >= 0 else ""


@functools.lru_cache(maxsize=12)
def _gold(w: int, h: int) -> Image.Image:
    rng = random.Random(5)
    S = 2
    W, H = w * S, h * S
    cx, cy = W / 2, H / 2
    base = Image.new("RGB", (W, H), (8, 12, 30))
    glow = Image.radial_gradient("L").resize((W, H)).point(lambda v: 255 - v)
    base = Image.composite(Image.new("RGB", (W, H), (40, 60, 120)), base, glow.point(lambda v: int(v * 0.85)))
    img = base.convert("RGBA")
    rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    n = 24
    reach = math.hypot(W, H)
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = a0 + math.pi / n
        rd.polygon([(cx, cy), (cx + reach * math.cos(a0), cy + reach * math.sin(a0)), (cx + reach * math.cos(a1), cy + reach * math.sin(a1))], fill=(255, 214, 110, 60))
    fade = Image.radial_gradient("L").resize((W, H)).point(lambda v: 255 - min(255, int(v * 1.25)))
    rays.putalpha(ImageChops.multiply(rays.getchannel("A"), fade.point(lambda v: int(v * 0.9))))
    img.alpha_composite(rays)
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(ring)
    r = int(min(W, H) * 0.40)
    gd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 215, 110, 255), width=max(2, int(W * 0.012)))
    r2 = int(r * 0.93)
    gd.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=(255, 240, 190, 150), width=max(2, int(W * 0.004)))
    img.alpha_composite(ring.filter(ImageFilter.GaussianBlur(W * 0.012)))
    img.alpha_composite(ring)
    sp = ImageDraw.Draw(img, "RGBA")
    for _ in range(26):
        x, y = rng.uniform(0.05, 0.95) * W, rng.uniform(0.05, 0.95) * H
        if math.hypot(x - cx, y - cy) < r * 0.85:
            continue
        s = rng.choice((W * 0.006, W * 0.010, W * 0.016))
        a = rng.randint(150, 255)
        sp.polygon([(x, y - s * 2), (x + s * .4, y - s * .4), (x + s * 2, y), (x + s * .4, y + s * .4), (x, y + s * 2), (x - s * .4, y + s * .4), (x - s * 2, y), (x - s * .4, y - s * .4)], fill=(255, 240, 200, a))
    fw = max(3, int(W * 0.016))
    sp.rounded_rectangle([fw, fw, W - fw, H - fw], radius=int(W * 0.04), outline=(255, 205, 90, 255), width=fw)
    sp.rounded_rectangle([fw * 2.6, fw * 2.6, W - fw * 2.6, H - fw * 2.6], radius=int(W * 0.03), outline=(255, 235, 170, 120), width=max(2, fw // 3))
    return img.resize((w, h), Image.LANCZOS).convert("RGB")


@functools.lru_cache(maxsize=24)
def _tiered(w: int, h: int, tier: str) -> Image.Image:
    art = CORE.slot_art(tier, w, h, 22, (w - 60, h - 60), h // 2, True).convert("RGBA")
    canvas = Image.new("RGBA", (w, h), CORE.PUZZLE_BG + (255,))
    canvas.alpha_composite(art)
    if tier in ("darkvoid", "eclipse", "supernova"):
        try:
            shiny = CORE.load_sibling("shiny")
            border, edge = shiny.ring(w - 2 * shiny.PAD, h - 2 * shiny.PAD, 22, 6, tier, 0.3)
            canvas.alpha_composite(border, (0, 0))
        except Exception:
            log.exception("Could not draw the border of a finished logo")
    return canvas.convert("RGB")


def background(w: int, h: int, tier: str = "") -> Image.Image:
    """The background (a new copy, RGB) of a finished logo: the tier's art, or the gold design when tier is empty."""
    try:
        base = _tiered(w, h, tier) if tier in TIER_ORDER else _gold(w, h)
        return base.copy()
    except Exception:
        log.exception("Could not draw the background of a finished logo")
        return Image.new("RGB", (w, h), CORE.PUZZLE_BG)


def shade(canvas: Image.Image, box) -> Image.Image:
    """A soft dark glow behind the logo (box = where the logo sits), so it stays readable on busy art."""
    x0, y0, x1, y1 = box
    pad = int(min(x1 - x0, y1 - y0) * 0.08)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([x0 - pad, y0 - pad, x1 + pad, y1 + pad], fill=(0, 0, 0, 105))
    layer = layer.filter(ImageFilter.GaussianBlur(max(8, (x1 - x0) // 10)))
    out = canvas.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")
