"""Shiny gradient borders and a slightly brighter background for the Eclipse and Supernova slots in the gallery.
Eclipse: amber, pale gold and near-white. Supernova: a cooler violet, icy cyan, white and pink. Numpy and Pillow only."""
import functools
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

CORE = globals()["CORE"]

STOPS = {
    "eclipse": [(0.0, (255, 176, 70)), (0.22, (255, 232, 170)), (0.40, (255, 255, 250)), (0.55, (255, 214, 120)), (0.78, (255, 150, 60)), (1.0, (255, 176, 70))],
    "supernova": [(0.0, (150, 90, 255)), (0.2, (90, 200, 255)), (0.38, (250, 250, 255)), (0.55, (255, 120, 225)), (0.78, (130, 80, 255)), (1.0, (150, 90, 255))],
}
GLOW = {"eclipse": (255, 190, 100), "supernova": (150, 130, 255)}
GAMMA = {"eclipse": 0.84, "supernova": 0.90}  # below 1 lifts the shadows: "a tiny bit brighter"
GAIN = {"eclipse": 1.05, "supernova": 1.02}
PAD = 14  # the ring's glow reaches this far outside the slot


def brighten(art: Image.Image, tier: str) -> Image.Image:
    """The slot background a little brighter (mostly in the dark parts). The picture's shape (alpha) is kept."""
    if tier not in GAMMA:
        return art
    arr = np.asarray(art.convert("RGBA")).astype("float32")
    rgb = np.power(arr[..., :3] / 255.0, GAMMA[tier]) * GAIN[tier]
    arr[..., :3] = np.clip(rgb, 0, 1) * 255
    return Image.fromarray(arr.astype("uint8"), "RGBA")


@functools.lru_cache(maxsize=96)
def _ring(w: int, h: int, radius: int, width: int, kind: str, phase: float) -> Image.Image:
    W, H = w + 2 * PAD, h + 2 * PAD
    yy, xx = np.mgrid[0:H, 0:W].astype("float32")
    t = ((xx + yy * 0.8) / (W + H * 0.8) + phase) % 1.0  # the colours run diagonally, each slot starts at a different spot
    col = np.zeros((H, W, 3), dtype="float32")
    stops = STOPS[kind]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        m = (t >= p0) & (t <= p1)
        u = ((t - p0) / (p1 - p0))[m][:, None]
        col[m] = np.array(c0) * (1 - u) + np.array(c1) * u
    mask = Image.new("L", (W * 3, H * 3), 0)
    ImageDraw.Draw(mask).rounded_rectangle([PAD * 3, PAD * 3, (PAD + w) * 3 - 1, (PAD + h) * 3 - 1], radius=radius * 3, outline=255, width=width * 3)
    mask = mask.resize((W, H), Image.LANCZOS)
    ring = Image.fromarray(col.astype("uint8"), "RGB").convert("RGBA")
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
