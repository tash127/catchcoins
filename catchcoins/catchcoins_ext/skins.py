"""More detailed arena skins for Derby Clash and Season (the pitch picture).

This file sits next to derby.py and is loaded by it. derby.draw_skin_plain draws the plain pitch of a skin; draw_detailed(skin, base) puts the
extra detail on top: mowing stripes and grass or ground texture, goals with nets, corner flags, penalty spots and arcs, advertising boards
along the touchlines and a scene for every skin (floodlights, snow, sand ripples, a neon grid, waves, lava rivers, a gold star, petals, a chain fence).
The top band of the picture (names, round, HP) is put back exactly as the plain pitch has it, so nothing here ever shows behind that text.
"""

import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

CORE = globals()["CORE"]  # put in by the main file before this file runs

PW, PH = 1280, 720
PX0, PY0, PX1, PY1 = 24, 96, PW - 24, PH - 32  # the pitch inside the picture (the same as in derby.py)

HEADER_DARK = (20, 24, 34)
CY = (PY0 + PY1) // 2
LINE = {"classic": (225, 240, 225), "night": (170, 205, 235), "snow": (120, 160, 195), "sand": (122, 84, 44), "neon": (255, 120, 220), "tidebound": (206, 244, 252),
        "sunset": (255, 236, 210), "lava": (255, 190, 110), "gold": (246, 214, 110), "cherry": (255, 248, 250), "cage": (240, 150, 30), "sangue": (226, 104, 104)}
BOARDS = {"classic": [(200, 40, 40), (240, 240, 240), (40, 90, 200)], "night": [(40, 60, 110), (200, 200, 220), (30, 40, 80)], "snow": [(60, 110, 170), (235, 245, 252), (90, 150, 200)],
          "sand": [(220, 120, 50), (250, 230, 190), (60, 150, 160)], "neon": [(255, 40, 190), (40, 230, 255), (140, 70, 255)], "tidebound": [(20, 90, 160), (210, 245, 252), (40, 160, 190)],
          "sunset": [(230, 90, 60), (255, 220, 180), (150, 70, 130)], "lava": [(90, 30, 20), (230, 110, 30), (50, 40, 40)], "gold": [(30, 44, 96), (230, 190, 70), (20, 30, 70)],
          "cherry": [(230, 130, 170), (255, 240, 245), (150, 90, 90)], "cage": [(70, 72, 80), (230, 140, 30), (50, 52, 60)], "sangue": [(54, 14, 20), (120, 22, 30), (30, 10, 14)]}


def L(a=None):
    return Image.new("RGBA", (PW, PH), (0, 0, 0, 0))


def comp(bg, layer, blur=0):
    if blur:
        layer = layer.filter(ImageFilter.GaussianBlur(blur))
    bg.alpha_composite(layer)


def grain(bg, box, amount=10, seed=1):
    x0, y0, x1, y1 = box
    noise = Image.effect_noise((x1 - x0, y1 - y0), 40).convert("RGB")
    region = bg.crop(box).convert("RGB")
    mixed = ImageChops.add(region, ImageChops.subtract(noise, Image.new("RGB", noise.size, (128, 128, 128))).point(lambda v: v * amount // 40), 1, 0)
    bg.paste(mixed.convert("RGBA"), (x0, y0))


def crowd(bg, y0, y1, palette, seed, dark=0.0, density=1.0, x0=0, x1=PW, size=(5, 8)):
    """Rows of heads and shoulders. The back rows are darker."""
    r = random.Random(seed)
    lay = L()
    d = ImageDraw.Draw(lay)
    rows = max(2, (y1 - y0) // 11)
    for row in range(rows):
        y = y0 + row * (y1 - y0) / rows + 6
        shade = 1.0 - dark * (1 - row / rows)
        x = x0 + r.randint(0, 8)
        while x < x1:
            if r.random() < density:
                c = r.choice(palette)
                c = tuple(int(v * shade) for v in c)
                hr = r.randint(*size) * 0.55
                d.ellipse([x - hr * 1.5, y + 3, x + hr * 1.5, y + 3 + hr * 3.4], fill=c + (255,))  # shoulders
                d.ellipse([x - hr, y - hr, x + hr, y + hr], fill=tuple(min(255, int(v * 1.1)) for v in (214, 170, 140)) if r.random() < 0.7 else (110, 80, 60))
            x += r.randint(9, 13)
    comp(bg, lay)


def stands(bg, y0, y1, wall, rail, seed=3):
    """Stepped terraces behind the crowd."""
    lay = L()
    d = ImageDraw.Draw(lay)
    d.rectangle([0, y0, PW, y1], fill=wall + (255,))
    for y in range(y0, y1, 11):
        d.line([(0, y), (PW, y)], fill=rail + (255,), width=2)
    comp(bg, lay)


def boards(bg, skin, y0=PY0 - 16, y1=PY0 - 2, seed=5):
    """Advertising boards along the top touchline and the bottom strip."""
    r = random.Random(seed)
    lay = L()
    d = ImageDraw.Draw(lay)
    cols = BOARDS[skin]
    for (ya, yb) in ((y0, y1), (PY1 + 3, PY1 + 16)):
        x = PX0
        while x < PX1:
            w = r.randint(90, 170)
            c = r.choice(cols)
            d.rectangle([x, ya, min(PX1, x + w - 3), yb], fill=c + (255,), outline=(0, 0, 0, 120))
            for k in range(r.randint(2, 4)):  # fake lettering
                lx = x + 8 + k * 22
                d.rectangle([lx, ya + 4, lx + r.randint(8, 16), yb - 4], fill=(255, 255, 255, 190) if sum(c) < 540 else (30, 30, 30, 190))
            x += w
    comp(bg, lay)


def goals(bg, line, net=(255, 255, 255, 110)):
    """A goal with a net behind each goal line (in the margin)."""
    lay = L()
    d = ImageDraw.Draw(lay)
    for side in (0, 1):
        x_in = PX0 if side == 0 else PX1
        sgn = -1 if side == 0 else 1
        x_out = x_in + sgn * 22
        top, bot = CY - 62, CY + 62
        d.rectangle([min(x_in, x_out), top, max(x_in, x_out), bot], fill=(0, 0, 0, 70))
        for y in range(top, bot + 1, 8):
            d.line([(x_in, y), (x_out, y)], fill=net, width=1)
        for k in range(1, 4):
            xx = x_in + sgn * k * 6
            d.line([(xx, top), (xx, bot)], fill=net, width=1)
        d.rectangle([min(x_in, x_out), top, max(x_in, x_out), bot], outline=(240, 240, 240, 255), width=3)
    comp(bg, lay)


def extra_lines(bg, line, w=4):
    """Penalty spots, the arcs of the penalty areas, the corner arcs."""
    lay = L()
    d = ImageDraw.Draw(lay)
    for side in (0, 1):
        x = PX0 if side == 0 else PX1
        sgn = 1 if side == 0 else -1
        sx = x + sgn * 88
        d.ellipse([sx - 5, CY - 5, sx + 5, CY + 5], fill=line + (255,))
        # the D: the part of a circle round the spot that sticks out of the penalty area
        r = 76
        if side == 0:
            d.arc([sx - r, CY - r, sx + r, CY + r], -52, 52, fill=line + (255,), width=w)
        else:
            d.arc([sx - r, CY - r, sx + r, CY + r], 128, 232, fill=line + (255,), width=w)
    for cx, cy, a in ((PX0, PY0, 0), (PX1, PY0, 90), (PX1, PY1, 180), (PX0, PY1, 270)):
        d.arc([cx - 16, cy - 16, cx + 16, cy + 16], a, a + 90, fill=line + (255,), width=w)
    comp(bg, lay)


def flags(bg, color=(255, 210, 40)):
    lay = L()
    d = ImageDraw.Draw(lay)
    for cx, cy in ((PX0, PY0), (PX1, PY0), (PX1, PY1), (PX0, PY1)):
        up = -1 if cy > CY else 1  # top corners: the flag hangs down into the pitch
        d.line([(cx, cy), (cx, cy + up * 22)], fill=(235, 235, 235, 255), width=3)
        d.polygon([(cx, cy + up * 22), (cx + 15 * (1 if cx < PW / 2 else -1), cy + up * 17), (cx, cy + up * 11)], fill=color + (255,))
    comp(bg, lay)


def mow(bg, strength=26):
    """Soft roller shading on every stripe, so the pitch isn't flat colour."""
    lay = L()
    d = ImageDraw.Draw(lay)
    n = 10
    sw = (PX1 - PX0) / n
    for i in range(n):
        x0 = PX0 + i * sw
        for k in range(int(sw)):
            a = int(strength * (0.5 - abs(k / sw - 0.5)) * 2 * 0.5)
            d.line([(x0 + k, PY0), (x0 + k, PY1)], fill=(255, 255, 255, a) if i % 2 == 0 else (0, 0, 0, a))
    comp(bg, lay)


def blades(bg, color_a, color_b, count=2600, seed=9, length=(3, 6)):
    r = random.Random(seed)
    lay = L()
    d = ImageDraw.Draw(lay)
    for _ in range(count):
        x, y = r.randint(PX0, PX1), r.randint(PY0, PY1)
        ln = r.randint(*length)
        d.line([(x, y), (x + r.randint(-2, 2), y - ln)], fill=r.choice((color_a, color_b)), width=1)
    comp(bg, lay)


def pitch_vignette(bg, amount=90):
    lay = L()
    d = ImageDraw.Draw(lay)
    d.rectangle([0, 0, PW, PH], fill=(0, 0, 0, amount))
    d.rectangle([PX0 + 30, PY0 + 24, PX1 - 30, PY1 - 24], fill=(0, 0, 0, 0))
    lay = lay.filter(ImageFilter.GaussianBlur(60))
    mask = Image.new("L", (PW, PH), 0)
    ImageDraw.Draw(mask).rectangle([PX0, PY0, PX1, PY1], fill=255)
    lay.putalpha(ImageChops.multiply(lay.split()[3], mask))
    comp(bg, lay)


def header_fade(bg, strength=150):
    """Keeps the text in the top band readable: dark at the top, the scenery shows towards the pitch."""
    lay = L()
    d = ImageDraw.Draw(lay)
    for y in range(0, PY0):
        t = 1 - y / PY0
        d.line([(0, y), (PW, y)], fill=HEADER_DARK + (int(strength * t ** 1.2),))
    comp(bg, lay)


def snow_flakes(bg, n, seed, box):
    r = random.Random(seed)
    lay = L()
    d = ImageDraw.Draw(lay)
    for _ in range(n):
        x, y = r.randint(box[0], box[2]), r.randint(box[1], box[3])
        s = r.choice((1, 1, 2, 2, 3))
        d.ellipse([x - s, y - s, x + s, y + s], fill=(255, 255, 255, r.randint(140, 240)))
    comp(bg, lay)


def tree(d, x, base, h, trunk, leaf, kind="pine"):
    if kind == "pine":
        d.rectangle([x - 3, base - 10, x + 3, base], fill=trunk)
        for k in range(4):
            w = h * (0.34 - k * 0.06)
            y = base - 10 - k * h * 0.22
            d.polygon([(x - w, y), (x + w, y), (x, y - h * 0.32)], fill=leaf)
    elif kind == "palm":
        d.line([(x, base), (x + h * 0.08, base - h * 0.55), (x + h * 0.02, base - h)], fill=trunk, width=5)
        tx, ty = x + h * 0.02, base - h
        for ang in (-170, -140, -110, -70, -40, -10):
            a = math.radians(ang)
            ex, ey = tx + math.cos(a) * h * 0.55, ty + math.sin(a) * h * 0.30 + h * 0.18
            d.line([(tx, ty), ((tx + ex) / 2, ty - h * 0.14), (ex, ey)], fill=leaf, width=4)
    elif kind == "blossom":
        d.line([(x, base), (x - 4, base - h * 0.5), (x + 6, base - h * 0.8)], fill=trunk, width=6)
        r = random.Random(int(x))
        for _ in range(26):
            cx, cy = x + r.randint(-int(h * 0.5), int(h * 0.5)), base - h * 0.78 + r.randint(-int(h * 0.3), int(h * 0.25))
            rad = r.randint(int(h * 0.12), int(h * 0.22))
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=r.choice(leaf))


# ----------------------------------------------------------------- the skins
def finish(bg, skin, goal_net=(255, 255, 255, 110)):
    extra_lines(bg, LINE[skin])
    goals(bg, LINE[skin], goal_net)
    flags(bg)


def sangue_detail(bg):
    """The Sangue arena (only /sangue play): the Dark Void card scene (a blood moon over ruined spires, chains, a faint sigil, embers) on the pitch,
    with one hazard sign in the open space between the two active clubs. Drawn at double size and scaled down, so the lines are crisp."""
    DV = CORE.load_sibling("darkvoid_art")
    MA = CORE.load_sibling("market_art")
    w, h = PX1 - PX0, PY1 - PY0
    K = 2
    ww, hh = w * K, h * K
    scene, _cx, _cy = DV._below(ww, hh)
    scene = scene.copy()
    r2 = random.Random(33)
    front = Image.new("RGBA", (ww, hh), (0, 0, 0, 0))  # the card's front layer, without its hazard signs
    _glow, fence = DV._spikes(ww, hh, random.Random(5))
    front.alpha_composite(fence)
    front.alpha_composite(DV._chain(ww, hh, int(ww * .045), -10, int(hh * .62), r2))
    front.alpha_composite(DV._chain(ww, hh, int(ww * .955), -10, int(hh * .55), random.Random(4)))
    front.alpha_composite(DV._streaks(ww, hh, r2))
    front.alpha_composite(DV._embers(ww, hh, r2))
    fd = ImageDraw.Draw(front, "RGBA")
    front.alpha_composite(DV._hazard_bar(ww - 40, 16), (20, 17))
    fd.rectangle([20, 33, ww - 20, 34], fill=(190, 40, 48, 255))
    vig = Image.radial_gradient("L").resize((ww, hh)).point(lambda v: int(.45 * v * v / 255))
    front.alpha_composite(Image.merge("RGBA", (Image.new("L", (ww, hh), 0),) * 3 + (vig,)))
    for y in range(0, hh, 4):
        fd.line([(0, y), (ww, y)], fill=(0, 0, 0, 30))
    scene.alpha_composite(front)
    sign = MA._distort(MA._hazard(int(h * K * 0.22)), random.Random(3))
    scene.alpha_composite(sign, (ww // 2 - sign.width // 2, int(hh * 0.635)))
    scene = scene.resize((w, h), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 70, 2))
    bg.paste(scene, (PX0, PY0))
    lay = L()
    d = ImageDraw.Draw(lay)
    CORE.load_sibling("derby")._lines(d, (240, 160, 160, 190), 3)
    bg.alpha_composite(lay)
    pitch_vignette(bg, 90)
    extra_lines(bg, LINE["sangue"])
    goals(bg, LINE["sangue"], (200, 120, 120, 90))
    flags(bg, (200, 40, 50))
    boards(bg, "sangue")


def draw_detailed(skin: str, base: Image.Image) -> Image.Image:
    """The pitch picture of one arena skin with all the extra detail. `base` is the plain pitch (see derby.draw_skin_plain): the top band
    keeps looking exactly like it, whatever is drawn near it here."""
    rng = random.Random(21)
    bg = base.convert("RGBA")  # the plain pitch is the base: same look, more detail on top
    if skin == "classic":
        mow(bg); blades(bg, (255, 255, 255, 18), (0, 40, 0, 40))
        grain(bg, (PX0, PY0, PX1, PY1), 14)
        stands(bg, 0, PY0 - 16, (44, 48, 62), (30, 33, 44))
        crowd(bg, 8, PY0 - 16, [(200, 50, 50), (240, 240, 240), (50, 100, 210), (240, 190, 40), (60, 170, 90)], 4, dark=0.55)
        header_fade(bg, 150); boards(bg, "classic"); pitch_vignette(bg, 70); finish(bg, skin)
    elif skin == "night":
        stands(bg, 0, PY0 - 16, (16, 20, 34), (10, 13, 24))
        lay = L(); d = ImageDraw.Draw(lay)
        for _ in range(60): d.ellipse([(x := rng.randint(0, PW)) - 1, (y := rng.randint(2, 40)) - 1, x + 1, y + 1], fill=(255, 255, 230, rng.randint(120, 220)))
        comp(bg, lay)
        crowd(bg, 22, PY0 - 16, [(30, 40, 70), (50, 60, 100), (80, 40, 50), (40, 70, 90)], 6, dark=0.5)
        lay = L(); d = ImageDraw.Draw(lay)
        for _ in range(90): d.ellipse([(x := rng.randint(10, PW - 10)) - 2, (y := rng.randint(30, PY0 - 22)) - 2, x + 2, y + 2], fill=rng.choice(((255, 250, 220, 235), (255, 240, 150, 220), (190, 230, 255, 220))))
        comp(bg, lay, 0.6); comp(bg, lay)
        # floodlight beams
        for cx, sx in ((PX0 + 40, 1), (PX1 - 40, -1)):
            beam = L(); bd = ImageDraw.Draw(beam)
            bd.polygon([(cx - 14, 8), (cx + 14, 8), (cx + sx * 640 + 160, PY1), (cx + sx * 640 - 220, PY1)], fill=(255, 246, 200, 46))
            comp(bg, beam, 14)
        mow(bg, 14); blades(bg, (200, 255, 230, 14), (0, 20, 10, 40)); grain(bg, (PX0, PY0, PX1, PY1), 10)
        header_fade(bg, 110); boards(bg, "night"); pitch_vignette(bg, 110); finish(bg, skin)
    elif skin == "snow":
        stands(bg, 0, PY0 - 16, (62, 78, 104), (46, 60, 84))
        lay = L(); d = ImageDraw.Draw(lay)
        for x in range(10, PW, rng.randint(38, 60)): tree(d, x + rng.randint(-8, 8), PY0 - 18, rng.randint(52, 80), (60, 40, 30, 255), (28, 70, 60, 255))
        comp(bg, lay)
        crowd(bg, 40, PY0 - 16, [(210, 60, 60), (60, 110, 200), (240, 240, 250), (240, 180, 50)], 7, dark=0.4)
        lay = L(); d = ImageDraw.Draw(lay)  # snow on the trees and on the stand roofs
        for x in range(0, PW, 9): d.ellipse([x, PY0 - 22 - rng.randint(0, 4), x + 14, PY0 - 14], fill=(240, 248, 255, 255))
        comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)  # snow banks along the touchlines and drifts in the corners
        for x in range(PX0 - 10, PX1 + 10, 14): d.ellipse([x, PY1 - 2, x + 34, PY1 + 22], fill=(250, 252, 255, 255))
        for cx, cy in ((PX0, PY1), (PX1, PY1)): d.ellipse([cx - 90, cy - 22, cx + 90, cy + 40], fill=(252, 254, 255, 230))
        comp(bg, lay, 1)
        header_fade(bg, 150); grain(bg, (PX0, PY0, PX1, PY1), 7); boards(bg, "snow"); snow_flakes(bg, 260, 11, (0, 0, PW, PH))
        pitch_vignette(bg, 40); finish(bg, skin)
    elif skin == "sand":
        lay = L(); d = ImageDraw.Draw(lay)  # sea and sky behind the stands
        for y in range(0, PY0 - 16):
            t = y / (PY0 - 16)
            d.line([(0, y), (PW, y)], fill=(int(250 - 100 * t), int(190 - 20 * t), int(110 + 60 * t), 255))
        d.ellipse([PW * 0.72 - 40, PY0 - 78, PW * 0.72 + 40, PY0 - 2], fill=(255, 236, 170, 255))
        comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)
        d.rectangle([0, PY0 - 46, PW, PY0 - 16], fill=(40, 130, 150, 255))
        for y in range(PY0 - 44, PY0 - 16, 6):
            for x in range(rng.randint(0, 20), PW, 34): d.line([(x, y), (x + 16, y)], fill=(210, 245, 250, 170), width=2)
        for x in range(30, PW, rng.randint(150, 230)): tree(d, x, PY0 - 16, rng.randint(50, 76), (70, 44, 30, 255), (22, 90, 54, 255), "palm")
        comp(bg, lay)
        header_fade(bg, 140)
        lay = L(); d = ImageDraw.Draw(lay)  # beach umbrellas
        for x in (120, 470, 860, 1130):
            c = rng.choice(((220, 60, 60), (250, 250, 250), (60, 140, 220))); d.line([(x, PY0 - 40), (x, PY0 - 14)], fill=(110, 80, 50, 255), width=3)
            d.pieslice([x - 24, PY0 - 58, x + 24, PY0 - 22], 180, 360, fill=c + (255,))
        comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)  # sand ripples, footprints, shells
        for _ in range(70):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1); w = rng.randint(30, 80)
            d.arc([x, y, x + w, y + 10], 200, 340, fill=(160, 118, 66, 90), width=2)
        for _ in range(26):
            x, y = rng.randint(PX0 + 20, PX1 - 20), rng.randint(PY0 + 20, PY1 - 20)
            d.ellipse([x - 3, y - 5, x + 3, y + 5], fill=(150, 108, 60, 90)); d.ellipse([x + 6, y, x + 11, y + 8], fill=(150, 108, 60, 80))
        for _ in range(16):
            x, y = rng.randint(PX0 + 20, PX1 - 20), rng.randint(PY0 + 20, PY1 - 20)
            d.pieslice([x - 6, y - 6, x + 6, y + 6], 180, 360, fill=(250, 230, 220, 230), outline=(200, 160, 140, 255))
        comp(bg, lay)
        grain(bg, (PX0, PY0, PX1, PY1), 10); boards(bg, "sand"); pitch_vignette(bg, 40); finish(bg, skin)
    elif skin == "neon":
        lay = L(); d = ImageDraw.Draw(lay)  # a city skyline with lit windows
        d.rectangle([0, 0, PW, PY0 - 16], fill=(10, 8, 24, 255))
        x = 0
        while x < PW:
            w, h = rng.randint(34, 78), rng.randint(24, 86)
            col = rng.choice(((24, 16, 52), (30, 14, 60), (18, 22, 56)))
            d.rectangle([x, PY0 - 16 - h, x + w, PY0 - 16], fill=col + (255,))
            for wy in range(PY0 - 12 - h, PY0 - 20, 9):
                for wx in range(x + 5, x + w - 5, 9):
                    if rng.random() < 0.45: d.rectangle([wx, wy, wx + 3, wy + 4], fill=rng.choice(((255, 60, 200, 220), (60, 230, 255, 220), (170, 100, 255, 220))))
            if rng.random() < 0.3: d.line([(x + w / 2, PY0 - 16 - h), (x + w / 2, PY0 - 28 - h)], fill=(255, 60, 200, 255), width=2)
            x += w + rng.randint(0, 5)
        comp(bg, lay); comp(bg, lay, 5)
        header_fade(bg, 70)
        lay = L(); d = ImageDraw.Draw(lay)  # a perspective grid glowing out of the dark
        for k in range(-18, 19): d.line([(PW / 2 + k * 20, PY0), (PW / 2 + k * 120, PY1)], fill=(120, 60, 220, 34), width=1)
        for k in range(1, 9): y = PY0 + (PY1 - PY0) * (k / 9) ** 1.6; d.line([(PX0, y), (PX1, y)], fill=(120, 60, 220, 30), width=1)
        for y in range(PY0, PY1, 4): d.line([(PX0, y), (PX1, y)], fill=(0, 0, 0, 30), width=1)  # scan lines
        comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)  # glowing corner brackets
        for cx, cy, sx, sy in ((PX0, PY0, 1, 1), (PX1, PY0, -1, 1), (PX1, PY1, -1, -1), (PX0, PY1, 1, -1)):
            d.line([(cx, cy + sy * 60), (cx, cy), (cx + sx * 60, cy)], fill=(40, 230, 255, 255), width=5)
        comp(bg, lay, 4); comp(bg, lay)
        boards(bg, "neon"); finish(bg, skin, (255, 80, 210, 120))
    elif skin == "tidebound":
        lay = L(); d = ImageDraw.Draw(lay)  # open sea behind the pitch, with a lighthouse
        for y in range(0, PY0 - 16):
            t = y / (PY0 - 16); d.line([(0, y), (PW, y)], fill=(int(8 + 10 * t), int(40 + 40 * t), int(90 + 50 * t), 255))
        d.polygon([(PW - 190, PY0 - 16), (PW - 178, PY0 - 74), (PW - 162, PY0 - 74), (PW - 150, PY0 - 16)], fill=(236, 236, 240, 255))
        for k in range(3): d.polygon([(PW - 188 + k * 4, PY0 - 32 - k * 16), (PW - 152 - k * 4, PY0 - 32 - k * 16), (PW - 152 - k * 4, PY0 - 40 - k * 16), (PW - 188 + k * 4, PY0 - 40 - k * 16)], fill=(210, 50, 50, 255))
        d.rectangle([PW - 176, PY0 - 86, PW - 164, PY0 - 74], fill=(255, 236, 150, 255))
        for x in range(0, PW, 40):
            y = PY0 - 20 - rng.randint(0, 8); d.arc([x, y, x + 40, y + 16], 180, 360, fill=(150, 220, 250, 200), width=3)
        d.polygon([(260, PY0 - 22), (330, PY0 - 22), (318, PY0 - 8), (274, PY0 - 8)], fill=(120, 70, 40, 255)); d.line([(296, PY0 - 22), (296, PY0 - 60)], fill=(220, 220, 220, 255), width=3); d.polygon([(296, PY0 - 58), (296, PY0 - 28), (326, PY0 - 28)], fill=(245, 245, 245, 255))
        comp(bg, lay); header_fade(bg, 120)
        lay = L(); d = ImageDraw.Draw(lay)  # foam on the waves, bubbles, fish shadows, sunbeams
        for _ in range(240): x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1); d.ellipse([x - 3, y - 1, x + 3, y + 1], fill=(235, 250, 255, 190))
        for _ in range(70):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1); r_ = rng.randint(3, 8); d.ellipse([x - r_, y - r_, x + r_, y + r_], outline=(210, 240, 255, 150), width=1)
        for _ in range(9):
            x, y = rng.randint(PX0 + 40, PX1 - 140), rng.randint(PY0 + 30, PY1 - 30); d.ellipse([x, y, x + 46, y + 18], fill=(6, 36, 90, 90)); d.polygon([(x + 44, y + 9), (x + 62, y - 2), (x + 62, y + 20)], fill=(6, 36, 90, 90))
        for k in range(6): x = PX0 + 120 + k * 220; d.polygon([(x, PY0), (x + 40, PY0), (x + 150, PY1), (x + 60, PY1)], fill=(190, 240, 255, 16))
        comp(bg, lay)
        grain(bg, (PX0, PY0, PX1, PY1), 8); boards(bg, "tidebound"); pitch_vignette(bg, 60); finish(bg, skin)
    elif skin == "sunset":
        lay = L(); d = ImageDraw.Draw(lay)
        for y in range(0, PY0 - 16):
            t = y / (PY0 - 16); d.line([(0, y), (PW, y)], fill=(int(70 + 170 * t), int(40 + 80 * t), int(110 - 10 * t), 255))
        d.rectangle([0, PY0 - 30, PW, PY0 - 16], fill=(120, 50, 100, 255))
        for x in range(0, PW, 46): d.line([(x, PY0 - 28), (x + 24, PY0 - 28)], fill=(255, 190, 120, 200), width=2)
        for x in (70, 290, 960, 1190): tree(d, x, PY0 - 16, rng.randint(56, 80), (30, 16, 30, 255), (30, 16, 40, 255), "palm")
        for _ in range(7):
            x, y = rng.randint(100, PW - 100), rng.randint(10, 50); d.arc([x, y, x + 12, y + 8], 200, 340, fill=(40, 20, 40, 255), width=2); d.arc([x + 10, y, x + 22, y + 8], 200, 340, fill=(40, 20, 40, 255), width=2)
        comp(bg, lay); comp(bg, lay, 0.8); header_fade(bg, 130)
        lay = L(); d = ImageDraw.Draw(lay)  # long evening shadows and a warm flare
        for k in range(8): x = PX0 + 40 + k * 160; d.polygon([(x, PY0), (x + 60, PY0), (x + 230, PY1), (x + 150, PY1)], fill=(70, 20, 80, 36))
        d.ellipse([PW / 2 - 260, PY0 - 120, PW / 2 + 260, PY0 + 160], fill=(255, 200, 120, 50))
        comp(bg, lay, 18)
        grain(bg, (PX0, PY0, PX1, PY1), 8); boards(bg, "sunset"); pitch_vignette(bg, 60); finish(bg, skin)
    elif skin == "lava":
        lay = L(); d = ImageDraw.Draw(lay)  # a volcano with a glowing crater and an ash cloud
        d.rectangle([0, 0, PW, PY0 - 16], fill=(22, 12, 14, 255))
        d.polygon([(PW / 2 - 330, PY0 - 16), (PW / 2 - 70, 26), (PW / 2 + 70, 26), (PW / 2 + 330, PY0 - 16)], fill=(36, 22, 24, 255))
        d.polygon([(PW / 2 - 60, 26), (PW / 2 + 60, 26), (PW / 2 + 36, 44), (PW / 2 - 36, 44)], fill=(255, 110, 30, 255))
        for sx in (-1, 1): d.line([(PW / 2 + sx * 20, 40), (PW / 2 + sx * 60, PY0 - 16)], fill=(255, 100, 30, 255), width=4)
        for x in (150, 420, 900, 1120): d.polygon([(x - 60, PY0 - 16), (x - 20, PY0 - 54), (x + 14, PY0 - 40), (x + 60, PY0 - 16)], fill=(30, 20, 22, 255))
        comp(bg, lay); comp(bg, lay, 6)
        header_fade(bg, 110)
        lay = L(); d = ImageDraw.Draw(lay)
        for _ in range(26):
            x, y = rng.randint(200, PW - 200), rng.randint(2, 40); r_ = rng.randint(12, 26); d.ellipse([x - r_ * 2, y - r_, x + r_ * 2, y + r_], fill=(60, 48, 50, 110))
        comp(bg, lay, 8)
        lay = L(); d = ImageDraw.Draw(lay)  # lava rivers: thick glowing cracks that branch
        def river(x, y, steps, w, ang=None):
            ang = rng.uniform(0, 6.28) if ang is None else ang
            for _ in range(steps):
                ang += rng.uniform(-0.45, 0.45)  # a slow bend, so it flows like a river
                nx, ny = x + math.cos(ang) * 22, y + math.sin(ang) * 22
                if not (PX0 + 6 < nx < PX1 - 6 and PY0 + 6 < ny < PY1 - 6): break
                d.line([(x, y), (nx, ny)], fill=(255, 80, 20, 235), width=w + 2); d.line([(x, y), (nx, ny)], fill=(255, 190, 80, 255), width=max(1, w - 1))
                if w > 2 and rng.random() < 0.12: river(nx, ny, steps // 2, w - 1, ang + rng.choice((-0.9, 0.9)))
                x, y = nx, ny
        for _ in range(7): river(rng.randint(PX0 + 60, PX1 - 60), rng.randint(PY0 + 60, PY1 - 60), 14, 4)
        comp(bg, lay, 5); comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)
        for _ in range(150):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0 - 30, PY1); s = rng.choice((1, 2, 2, 3)); d.ellipse([x - s, y - s, x + s, y + s], fill=rng.choice(((255, 180, 70, 230), (255, 120, 40, 220))))
        for _ in range(40):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1); r_ = rng.randint(4, 12); d.ellipse([x - r_, y - r_ * 0.6, x + r_, y + r_ * 0.6], fill=(20, 14, 16, 160))
        comp(bg, lay)
        grain(bg, (PX0, PY0, PX1, PY1), 12); boards(bg, "lava"); pitch_vignette(bg, 110); finish(bg, skin)
    elif skin == "gold":
        lay = L(); d = ImageDraw.Draw(lay)  # a royal hall: arches with gold trim
        d.rectangle([0, 0, PW, PY0 - 16], fill=(10, 16, 40, 255))
        for x in range(0, PW, 128):
            d.rectangle([x + 4, 18, x + 124, PY0 - 16], fill=(14, 24, 58, 255)); d.pieslice([x + 4, 2, x + 124, 78], 180, 360, fill=(14, 24, 58, 255))
            d.arc([x + 4, 2, x + 124, 78], 180, 360, fill=(240, 200, 80, 255), width=3); d.line([(x + 4, 40), (x + 4, PY0 - 16)], fill=(240, 200, 80, 255), width=3)
            d.line([(x + 124, 40), (x + 124, PY0 - 16)], fill=(240, 200, 80, 255), width=3)
        comp(bg, lay)
        crowd(bg, 40, PY0 - 16, [(30, 44, 100), (230, 190, 70), (240, 240, 250), (150, 30, 50)], 12, dark=0.5)
        header_fade(bg, 90)
        lay = L(); d = ImageDraw.Draw(lay)  # a gold star in the centre circle, laurel arcs, filigree in the corners, confetti
        pts = [(PW / 2 + (40 if k % 2 == 0 else 17) * math.cos(math.radians(-90 + 36 * k)), CY + (40 if k % 2 == 0 else 17) * math.sin(math.radians(-90 + 36 * k))) for k in range(10)]
        d.polygon(pts, fill=(246, 214, 110, 110))
        for sx in (-1, 1):
            for k in range(9):
                a = math.radians(-70 + k * 17); x, y = PW / 2 + sx * 98 * math.cos(a), CY + 98 * math.sin(a)
                d.ellipse([x - 7, y - 3, x + 7, y + 3], fill=(246, 214, 110, 130))
        for cx, cy, sx, sy in ((PX0, PY0, 1, 1), (PX1, PY0, -1, 1), (PX1, PY1, -1, -1), (PX0, PY1, 1, -1)):
            for k in range(4): d.arc([cx + sx * 8 - 30 * k, cy + sy * 8 - 30 * k, cx + sx * 8 + 30 * k, cy + sy * 8 + 30 * k] if False else [min(cx, cx + sx * 70) , min(cy, cy + sy * 70), max(cx, cx + sx * 70), max(cy, cy + sy * 70)], 0, 0, fill=(246, 214, 110, 0))
            d.arc([cx - 40 if sx > 0 else cx - 40, cy - 40, cx + 40, cy + 40], 0 if (sx, sy) == (1, 1) else (90 if (sx, sy) == (-1, 1) else (180 if (sx, sy) == (-1, -1) else 270)), (90 if (sx, sy) == (1, 1) else (180 if (sx, sy) == (-1, 1) else (270 if (sx, sy) == (-1, -1) else 360))), fill=(246, 214, 110, 170), width=3)
        for _ in range(110):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0 - 30, PY1); d.rectangle([x, y, x + rng.randint(3, 6), y + rng.randint(2, 4)], fill=rng.choice(((246, 214, 110, 200), (255, 240, 170, 200), (200, 150, 40, 200))))
        comp(bg, lay)
        mow(bg, 16); grain(bg, (PX0, PY0, PX1, PY1), 9); boards(bg, "gold"); pitch_vignette(bg, 80); finish(bg, skin)
    elif skin == "cherry":
        lay = L(); d = ImageDraw.Draw(lay)
        for y in range(0, PY0 - 16):
            t = y / (PY0 - 16); d.line([(0, y), (PW, y)], fill=(int(120 + 60 * t), int(80 + 40 * t), int(110 + 50 * t), 255))
        for x in range(0, PW, 150): tree(d, x + rng.randint(-20, 20), PY0 - 14, rng.randint(80, 110), (70, 44, 44, 255), [(250, 170, 200, 255), (255, 198, 220, 255), (240, 140, 180, 255)], "blossom")
        comp(bg, lay); header_fade(bg, 120)
        lay = L(); d = ImageDraw.Draw(lay)  # a string of paper lanterns
        d.line([(0, 14), (PW / 2, 34), (PW, 14)], fill=(70, 44, 44, 255), width=2)
        for x in range(30, PW, 70):
            y = 14 + 20 * (1 - ((x - PW / 2) / (PW / 2)) ** 2) * 1.0 + 6; y = 14 + (34 - 14) * (1 - abs(x - PW / 2) / (PW / 2))
            d.ellipse([x - 9, y + 2, x + 9, y + 26], fill=(230, 70, 80, 255)); d.line([(x, y), (x, y + 3)], fill=(70, 44, 44, 255), width=2); d.line([(x - 5, y + 14), (x + 5, y + 14)], fill=(255, 190, 120, 255), width=1)
        comp(bg, lay); comp(bg, lay.filter(ImageFilter.GaussianBlur(7)))
        lay = L(); d = ImageDraw.Draw(lay)  # petals drifting, some in clumps; a wooden fence along the bottom
        for _ in range(170):
            x, y = rng.randint(0, PW), rng.randint(0, PH); w, h = rng.randint(4, 8), rng.randint(2, 5); d.ellipse([x - w, y - h, x + w, y + h], fill=rng.choice(((255, 170, 200, 220), (255, 192, 214, 230), (240, 140, 180, 210))))
        for x in range(PX0, PX1, 26): d.rectangle([x, PY1 + 4, x + 18, PY1 + 22], fill=(150, 96, 80, 255), outline=(110, 70, 60, 255))
        comp(bg, lay)
        grain(bg, (PX0, PY0, PX1, PY1), 6); pitch_vignette(bg, 30); finish(bg, skin)
    elif skin == "cage":
        lay = L(); d = ImageDraw.Draw(lay)  # a street court at night: brick wall, graffiti
        d.rectangle([0, 0, PW, PY0 - 16], fill=(34, 30, 34, 255))
        for y in range(0, PY0 - 16, 12):
            for x in range(-(y // 12 % 2) * 24, PW, 48): d.rectangle([x, y, x + 46, y + 10], outline=(52, 44, 46, 255))
        for txt, x, col in (("DERBY", 120, (240, 150, 30)), ("FC", 480, (80, 200, 230)), ("CLASH", 760, (240, 70, 110)), ("1v1", 1100, (150, 230, 90))):
            d.text((x, 14), txt, font=CORE.get_font(46), fill=col + (230,))
        comp(bg, lay); header_fade(bg, 130)
        lay = L(); d = ImageDraw.Draw(lay)  # chain-link fence on all four sides, posts and barbed wire
        for (xa, ya, xb, yb) in ((PX0 - 22, PY0 - 16, PX1 + 22, PY0 - 2), ):
            for x in range(xa, xb, 12):
                d.line([(x, ya), (x + 12, yb)], fill=(150, 154, 164, 120), width=1); d.line([(x + 12, ya), (x, yb)], fill=(150, 154, 164, 120), width=1)
        for x in range(PX0, PX1, 14): d.line([(x, PY0 - 3), (x + 7, PY0 + 5), (x + 14, PY0 - 3)], fill=(150, 154, 164, 210), width=2); d.line([(x, PY1 + 3), (x + 7, PY1 - 5), (x + 14, PY1 + 3)], fill=(150, 154, 164, 210), width=2)
        for y in range(PY0, PY1, 14): d.line([(PX0 - 2, y), (PX0 + 6, y + 7), (PX0 - 2, y + 14)], fill=(150, 154, 164, 200), width=2); d.line([(PX1 + 2, y), (PX1 - 6, y + 7), (PX1 + 2, y + 14)], fill=(150, 154, 164, 200), width=2)
        for x in range(PX0, PX1 + 1, 160): d.rectangle([x - 3, PY0 - 34, x + 3, PY0 - 2], fill=(110, 114, 124, 255))
        for x in range(PX0, PX1, 22): d.ellipse([x, PY0 - 40, x + 8, PY0 - 32], outline=(120, 124, 134, 255), width=1)
        comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)  # puddles with a reflection, oil stains, cracks
        for _ in range(7):
            x, y = rng.randint(PX0 + 40, PX1 - 140), rng.randint(PY0 + 30, PY1 - 40); w = rng.randint(60, 130); d.ellipse([x, y, x + w, y + w // 4], fill=(70, 90, 120, 110)); d.arc([x + 6, y + 2, x + w - 6, y + w // 4 - 2], 200, 340, fill=(220, 230, 250, 120), width=2)
        for _ in range(8): x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1); r_ = rng.randint(14, 34); d.ellipse([x - r_, y - r_ // 2, x + r_, y + r_ // 2], fill=(16, 14, 18, 100))
        for _ in range(18):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1); pts = [(x, y)]
            for _ in range(rng.randint(3, 7)): x += rng.randint(-30, 30); y += rng.randint(-14, 14); pts.append((x, y))
            d.line(pts, fill=(12, 12, 14, 150), width=2)
        comp(bg, lay)
        lay = L(); d = ImageDraw.Draw(lay)  # floodlights
        for cx in (PX0 + 60, PX1 - 60): d.rectangle([cx - 20, 6, cx + 20, 18], fill=(70, 72, 80, 255)); d.ellipse([cx - 30, 10, cx + 30, 40], fill=(255, 240, 190, 80))
        comp(bg, lay, 6)
        mow(bg, 10); grain(bg, (PX0, PY0, PX1, PY1), 14); pitch_vignette(bg, 100); finish(bg, skin)
    elif skin == "sangue":
        sangue_detail(bg)
    out = bg.convert("RGB")
    out.paste(base.convert("RGB").crop((0, 0, PW, PY0)), (0, 0))  # the top band (names, round, HP) is left exactly as it is
    return out
