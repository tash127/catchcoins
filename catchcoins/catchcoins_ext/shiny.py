"""Shiny gradient borders and a slightly brighter background for the Prismatic, Cosmic, Eclipse, Supernova and Dark Void slots in the gallery.
Prismatic: a rainbow (pink, amber, pale yellow, green, blue, violet). Cosmic: deep violet, bright violet, cyan, white and pink.
Eclipse: amber, pale gold and near-white. Supernova: a cooler violet, icy cyan, white and pink. Dark Void: blood red, bright crimson and pale pink.
Pillow only (no numpy needed)."""
import functools
import random

from PIL import Image, ImageDraw, ImageFilter

CORE = globals()["CORE"]

STOPS = {
    "eclipse": [(0.0, (255, 176, 70)), (0.22, (255, 232, 170)), (0.40, (255, 255, 250)), (0.55, (255, 214, 120)), (0.78, (255, 150, 60)), (1.0, (255, 176, 70))],
    "darkvoid": [(0.0, (120, 0, 20)), (0.2, (255, 40, 60)), (0.38, (255, 200, 210)), (0.5, (255, 70, 90)), (0.7, (90, 0, 25)), (0.85, (200, 20, 45)), (1.0, (120, 0, 20))],
    "supernova": [(0.0, (150, 90, 255)), (0.2, (90, 200, 255)), (0.38, (250, 250, 255)), (0.55, (255, 120, 225)), (0.78, (130, 80, 255)), (1.0, (150, 90, 255))],
    "prismatic": [(0.0, (255, 90, 120)), (0.16, (255, 190, 80)), (0.33, (255, 250, 150)), (0.5, (90, 240, 160)), (0.66, (90, 190, 255)), (0.83, (190, 120, 255)), (1.0, (255, 90, 120))],
    "cosmic": [(0.0, (60, 40, 170)), (0.2, (150, 90, 255)), (0.38, (120, 220, 255)), (0.5, (255, 255, 255)), (0.66, (255, 120, 220)), (0.85, (90, 60, 200)), (1.0, (60, 40, 170))],
}
GLOW = {"eclipse": (255, 190, 100), "supernova": (150, 130, 255), "darkvoid": (255, 40, 60), "prismatic": (255, 200, 240), "cosmic": (150, 130, 255)}
GAMMA = {"eclipse": 0.84, "supernova": 0.90, "darkvoid": 0.86, "prismatic": 0.90, "cosmic": 0.88}  # below 1 lifts the shadows: "a tiny bit brighter"
GAIN = {"eclipse": 1.05, "supernova": 1.02, "darkvoid": 1.06, "prismatic": 1.04, "cosmic": 1.04}
PAD = 14  # the ring's glow reaches this far outside the slot


def _lift(gamma: float, gain: float) -> list:
    return [min(255, int(round(((v / 255.0) ** gamma) * gain * 255))) for v in range(256)]


def brighten(art: Image.Image, tier: str) -> Image.Image:
    """The slot background a little brighter (mostly in the dark parts). The picture's shape (alpha) is kept."""
    if tier not in GAMMA:
        return art
    r, g, b, a = art.convert("RGBA").split()
    table = _lift(GAMMA[tier], GAIN[tier])
    return Image.merge("RGBA", (r.point(table), g.point(table), b.point(table), a))


@functools.lru_cache(maxsize=16)
def _palette(kind: str) -> tuple:
    """1024 colours along the gradient."""
    stops = STOPS[kind]
    out = []
    for i in range(1024):
        t = i / 1023.0
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= t <= p1:
                u = (t - p0) / (p1 - p0)
                out.append(tuple(int(c0[k] * (1 - u) + c1[k] * u) for k in range(3)))
                break
        else:
            out.append(stops[-1][1])
    return tuple(out)


@functools.lru_cache(maxsize=96)
def _ring(w: int, h: int, radius: int, width: int, kind: str, phase: float) -> Image.Image:
    W, H = w + 2 * PAD, h + 2 * PAD
    palette = _palette(kind)
    scale = 1.0 / (W + H * 0.8)
    data = []
    for y in range(H):  # the colours run diagonally, each slot starts at a different spot
        base = y * 0.8 * scale + phase
        data.extend(palette[int(((x * scale + base) % 1.0) * 1023)] for x in range(W))
    mask = Image.new("L", (W * 3, H * 3), 0)
    ImageDraw.Draw(mask).rounded_rectangle([PAD * 3, PAD * 3, (PAD + w) * 3 - 1, (PAD + h) * 3 - 1], radius=radius * 3, outline=255, width=width * 3)
    mask = mask.resize((W, H), Image.LANCZOS)
    colours = Image.new("RGB", (W, H))
    colours.putdata(data)
    ring = colours.convert("RGBA")
    ring.putalpha(mask)
    glow = Image.new("RGBA", (W, H), GLOW[kind] + (0,))
    glow.putalpha(mask.filter(ImageFilter.GaussianBlur(5)).point(lambda v: int(v * 0.55)))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(ring)
    d = ImageDraw.Draw(out)  # three small glints on the ring
    rnd = random.Random(w * 31 + int(phase * 100))
    for _ in range(3):
        side = rnd.choice("tblr")
        if side in "tb":
            x, y = PAD + rnd.randint(40, w - 40), PAD + (3 if side == "t" else h - 3)
        else:
            x, y = PAD + (3 if side == "l" else w - 3), PAD + rnd.randint(40, h - 40)
        for r, a in ((9, 70), (5, 150), (2, 255)):
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, a))
        d.line([(x - 12, y), (x + 12, y)], fill=(255, 255, 255, 200), width=1)
        d.line([(x, y - 12), (x, y + 12)], fill=(255, 255, 255, 200), width=1)
    return out


def ring(w: int, h: int, radius: int, width: int, kind: str, phase: float = 0.0):
    """(the border picture, how far it sticks out on every side) for a slot of w x h. Paste it at (x - pad, y - pad)."""
    return _ring(int(w), int(h), int(radius), int(width), kind, round(phase % 1.0, 2)), PAD
