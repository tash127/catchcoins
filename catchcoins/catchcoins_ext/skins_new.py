"""All the newer arena skins in one file: Colosseum, Autumn Park, Space Station, Retro 90s, Cubism, Bergamo, Futsal Court and Aurora Cave.
Numpy and Pillow only. Everything is drawn at 2x (K) and scaled down at the end.

How it is laid out
- The shared drawing helpers come first (fbm, finish, flat_top, goals, Blend ...).
- Each skin is a function make_<name>() that holds all of that skin's own helpers (so two skins can both have a chalk() or a frame())
  and returns its <name>_detail(bg) function, which draws on the plain pitch `bg` and returns it.
- DETAIL at the bottom lists the skins. skins.py draws any skin that is in DETAIL.

Adding a skin later: write a make_<name>() below, add it to DETAIL, and add the skin to derby.py (SKIN_ORDER, SKIN_NAMES, SKIN_EMOJI, NEW_PLAIN, and LIGHT_SKINS if its pitch is pale).
"""
import base64
import io
import math
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

CORE = globals()["CORE"]


PW, PH = 1280, 720
PX0, PY0, PX1, PY1 = 24, 96, PW - 24, PH - 32
CY = (PY0 + PY1) // 2
K = 2
W, H = PX1 - PX0, PY1 - PY0
WW, HH = W * K, H * K


def fbm(h, w, rng, octaves=((64, 1.0), (24, .5), (8, .25), (3, .12))):
    out = np.zeros((h, w), dtype="float32")
    for cell, amp in octaves:
        small = rng.standard_normal((max(2, h // cell + 2), max(2, w // cell + 2))).astype("float32")
        out += np.asarray(Image.fromarray(small).resize((w, h), Image.BICUBIC)) * amp
    return out


def rgb(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB").convert("RGBA")


def tint(shape, c):
    return np.broadcast_to(np.array(c, dtype="float32"), shape + (3,)).copy()


def stripes_mask(ww, hh, n, vertical=True, pad=0):
    m = np.zeros((hh, ww), dtype="float32")
    if vertical:
        sw = ww / n
        for i in range(n):
            if i % 2: m[:, int(i * sw):int((i + 1) * sw)] = 1
    else:
        sh = hh / n
        for i in range(n):
            if i % 2: m[int(i * sh):int((i + 1) * sh), :] = 1
    return m


def S(v):
    return v * K


def sc(x, y):
    """Screen coordinates (1280x720) to scene coordinates."""
    return ((x - PX0) * K, (y - PY0) * K)


def lines_scene(d, col, width=3):
    """The pitch markings, in scene coordinates (same shapes as the bot's own pitch)."""
    def R(x0, y0, x1, y1): return [sc(x0, y0), sc(x1, y1)]
    w = width * K
    d.rectangle(R(PX0, PY0, PX1, PY1), outline=col, width=w)
    d.line([sc(PW / 2, PY0), sc(PW / 2, PY1)], fill=col, width=w)
    cx, cy = sc(PW / 2, CY)
    d.ellipse([cx - 76 * K, cy - 76 * K, cx + 76 * K, cy + 76 * K], outline=col, width=w)
    d.ellipse([cx - 6 * K, cy - 6 * K, cx + 6 * K, cy + 6 * K], fill=col)
    for side in (0, 1):
        x = PX0 if side == 0 else PX1
        sg = 1 if side == 0 else -1
        a = R(min(x, x + sg * 120), CY - 152, max(x, x + sg * 120), CY + 152)
        b = R(min(x, x + sg * 44), CY - 72, max(x, x + sg * 44), CY + 72)
        d.rectangle(a, outline=col, width=w); d.rectangle(b, outline=col, width=w)
        sx, sy = sc(x + sg * 88, CY)
        d.ellipse([sx - 5 * K, sy - 5 * K, sx + 5 * K, sy + 5 * K], fill=col)


def vignette(scene, strength=.5):
    vig = Image.radial_gradient("L").resize(scene.size).point(lambda v: int(strength * v * v / 255))
    scene.alpha_composite(Image.merge("RGBA", (Image.new("L", scene.size, 0),) * 3 + (vig,)))


def light_pool(scene, cx, cy, rx, ry, col, a, power=2):
    g = Image.radial_gradient("L").resize((int(rx * 2), int(ry * 2))).point(lambda v: int(a * (((255 - v) / 255) ** power) * 255 / 255))
    lay = Image.new("RGBA", g.size, col + (0,)); lay.putalpha(g)
    _paste_clipped(scene, lay, int(cx - rx), int(cy - ry))


def _paste_clipped(scene, lay, x, y):
    tmp = Image.new("RGBA", scene.size, (0, 0, 0, 0)); tmp.paste(lay, (x, y)); scene.alpha_composite(tmp)


def finish(bg, scene, sharpen=True):
    scene = scene.resize((W, H), Image.LANCZOS)
    if sharpen:
        scene = scene.filter(ImageFilter.UnsharpMask(1.3, 70, 2))
    bg.paste(scene, (PX0, PY0))


def header(bg, c_top, c_bot):
    """The band above the pitch (where the match title and score sit)."""
    d = ImageDraw.Draw(bg)
    for y in range(0, PY0):
        t = y / (PY0 - 1)
        d.line([(0, y), (PW, y)], fill=tuple(int(c_top[i] + (c_bot[i] - c_top[i]) * t) for i in range(3)) + (255,))


def goals(bg, frame, net, depth=22, alpha=120, fill=(10, 10, 14)):
    d2 = ImageDraw.Draw(bg, "RGBA")
    for side in (0, 1):
        xi = PX0 if side == 0 else PX1; sg = -1 if side == 0 else 1; xo = xi + sg * depth
        d2.rectangle([min(xi, xo), CY - 62, max(xi, xo), CY + 62], fill=fill + (alpha,), outline=frame, width=3)
        for y in range(CY - 62, CY + 62, 8): d2.line([(xi, y), (xo, y)], fill=net)
        for k in range(1, 3): d2.line([(xi + sg * k * depth / 3, CY - 62), (xi + sg * k * depth / 3, CY + 62)], fill=net)


def drop_shadow(layer, dx, dy, blur, a=140):
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0)); sh.putalpha(layer.getchannel("A").point(lambda v: int(v * a / 255)))
    out = Image.new("RGBA", layer.size, (0, 0, 0, 0)); out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)), (dx, dy))
    return out


class Blend:
    """Draws semi-transparent shapes that really blend: they go on a clear layer that is laid over the picture on flush() (ImageDraw on an RGBA picture would overwrite instead)."""

    def __init__(self, img):
        self.img = img
        self.layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.layer)

    def flush(self):
        self.img.alpha_composite(self.layer)
        self.layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        self.d.__init__(self.layer)  # a fresh draw object on the new layer


def flat_top(bg, col, keep=8):
    """No scenery in the strip above the pitch (the match title bar covers it anyway): a plain colour, with the last few pixels left as the pitch trim."""
    ImageDraw.Draw(bg).rectangle([0, 0, PW, PY0 - keep - 1], fill=tuple(col) + (255,))



# ====================================================================================================
# The Clubs Dex logo (300x300 PNG, no wreath) for the middle of the Bergamo skin, kept as text so the bot needs no extra file.
DATA = (
    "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"
    "WdLIpU1mS+6MEMbf+nXxsQWv/caZyxHXZcD6V6/6RUD15Fe395eK4++rFGd/s1aaWjhyYZjZyXHPcepSKz8u5CXvQ94cpYOKXtUJ"
    "QKpc11QdqHuEkZRLLi1ZubSLKzcsYcWKJeQ6BxgvmRw/X+fk+SqTs3VcVwUOB6G+yZASaRgBOOlAM1Wr1SgWi8wWZpmdKTA7O0Ox"
    "WKJareC67j9+ooi5p4z43zyLtJ7/wZdbwUII0ukU2WyWfD5PW3sHHe3ttLe3k8vnSKcyGKZEIlBaxalkAGBBpGhbkp7uHGtWDnDl"
    "+iFWLu+mLe0wM3qWsyePMXz2NG6tHIBXb56+zgztuaDqaBjin7BcdPKj+KYhzFzWoFxVE1KITyhl/EXvHV8bvgxclwHr/+jtwQe3"
    "GRFQ/ejv/0dXaeLsB6rF0gfcyszgpeFzYURVk+jAhkrEep/GF64JKvx1R1OqK0o1TaWuqXkhJ1V3SJmwbFEH1165jPUbV2Hn+jg/"
    "KTh8usqZixWKZRchA3GlaRqhmNJAiEBQ6bou5UqFwuwsk5OTTE1NMT09TaVSCQSfLwEM/9iCRP9kg6zGWzaizdb30Hr+dzQMg0wm"
    "Q0dHJ93dXfR0d9Pe0UE+n8OybUTIqylf4flBlTMoSCja8ilWLu9jy9VL2biun868z9TIWY4f3MfI8FmUV6enK8dAX47uDptcKtB7"
    "JYsM834/TRislWkII5cxKVW9Ka35ay30nw/c8Z2RCLjE/S9jpHj5dhmw/iXtM/cfOiR27tzp79r1cWvq4P53Vyql360Xp1ZdOn+W"
    "yYkx361VpVa+aC0wRamfrzWOB5Uo5aspqnHK54LvM9iX4dorl3L1Vavo6l/IhSmTvSfKnB6uUK75mFJi24HOSEoDaQT9uq7rUilX"
    "mJyeYnJigsnJSQqFAtVq9X8DmDT6n4BGESEfRYpBqhmS8i3Ujw63qZXGVwGhrmPVvPonvZ9IVu8ivNDzA1kqlaKtrY3e3l76+vro"
    "6uoi35bHtmx0+J5K+XheUE31fZ+2vM2q5b1s2byUjesGaEvXGD1/ghOH9zM5eomMBQP9bfR1Z2nPGti2xGgKj/RLV0e11hqtTEMa"
    "uYxBueZdkEL8Wa0g/mrhG/6+ErnBXhagXgasnwpP9YPP/4fXlYqzD7iV2esuDZ9lfOSS71QrUimvOTsSjWhKqYAsL9U1xYqiVAtS"
    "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"
    "2NTRcw4Rb1ezHTR1E0ZYoOLRvVpjBEwOvYBTGg1HweDnUrbNsy8NMVVwEt3ViiNWhEsWD9f19dI5ae1O7LUfeHQLb33TCXT3Vbqr"
    "UfzyWBhBX73BTRSUGJ1UX/7e9zZ4N/+R3dUf3WEFWNYmY266SXa9/z+3v/9Ns05ubU4t9hRKSBF1WUHHI7Fti5KjMDKN5yhS/kEx"
    "obrxZbsw2qOzq4vR0VFGRkaiDsbzFUrDgjld1aw8IVHuFCDJtc0MVrJRxySi8M0ojqzBFpFptoJVZLFqEyJq8JaEJa8IspirNlE1"
    "mFe804t9j9EeLe29tHQvY3zsAKp0kFQqg9KasuuxYnEPx62cxa79U+wPpRCNui3xZxA8/zEbQ2MMGx5/nMsuvSwyj5OinkJhYsZZ"
    "0Y1BBfyfbCZDOh347j/55JN8+zvf5oaP38C//Mu/sH37djAgpVUNEZ2WjC5egxEw6JLOPW0Zn/qb01kwu4N8wQ8kOF4JmuYzd+VV"
    "dPctxPNK0aKkondsJI2p+xjvkOJW3Q14WPGRMALNG2FVMSZ9YpFkkqOk1jp0993P6N4nwYgoONW2JAdHizz4+M5oTA8cGVo56+yz"
    "SKVsPF+Ttv3yictS6bt+u15KW/C3778IX+TQ7iTu1B50eazaXQkURshte52nfvuzF/7uomvhzD+yu/qTOqygy9okTJCs80VfoQO5"
    "TqVYhR+lJJe16e7Ikk4pWjq7yaUFA9YLQinHVO46xx57LLlcLnHxvbh9mD0HJrHtwATNGA3SJj/6EuX8EEJYIZvXoIm94LGQ1oas"
    "4rqTIm5JY+osaxozj02yA5tm01iLORgErlOiuaWLpcdeQ7bvRAqlEsIE5NGpgseC2e38w8fP5d1XHkM2m6rJPZwem5puhDx0Go34"
    "Y5usqg/87t18/vOfq1I/EtFplY5WBTIrFfC5crkcTc2B6Hvjsxv5xje/ycUXX8yZZ53FF7/wRTZv3oyUMnCJwFQ9182h5DPmjy68"
    "FWuY9rYcf/fe0/nU+06ltckmXwzSiVzPI9e3msOO/ys6u2fiOsXEGBXfCEabQZ20RarrhGK8wNpI+kZ8rekyDg7FtTI6PqIGOKPy"
    "Pcb3P4cJx/iKe7LShsee2YPrq8R5sfrY1VHkvee6euXCjD2yf4f1+NN7eMdbTqa1swffdVGlEXRpLGaBHPzu8bwvhqf8f/jeBrwV"
    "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"
    "66+nsbExqKokjuvKle2m2LFeiLGeE+z/l6dItbbxn//oV9l+/bW4c46vr5J5pD3jB0VIC6W8SvsqPel5SpuYynOxf/rzd33goU/6"
    "l8JeTezbJ19L1/drDrCCE0TAfUKIfVL1fPodxLT/TsRoJmeHeK2FH7pUCk03INHAxVPneeo7D1KcHqahIU5aLaXX6lKz3hJ0IYWm"
    "QTQao1gs8uJLL3L82HHy+YWJVV3XWHtFM1s2dNC2JB7ot3xwKDvmCBDKl8boZpxIopVE4wride0YZjz4nQuAVwjAyhdKaNpYC1Ba"
    "iMNaELxq2sCqPUIhFnzmFvKIr30OKm8Mcj6wiVBY40JWNTVgFF4PKoFhFcCVyHTUgsBVcajwQ3uV9LCLcxQyw+RnB7Hzk0jpBlM/"
    "PbRLKMvuEp6EvuE5TpwbYWh0bkGeCmDZsmXs3LmTlStXglLYjkPRclQiKtSOjTHaY5Paoz94ksMvDXL3Pbv4zQ/fSyLVgpMpoAnX"
    "b/3sNMrN+nbGSob9uVzXlUbvUDp/qX/uo2//rYe+rIJ0k59WduAiYP3vThAv7t1CMv514uZ25oq+J+3LzOT9d2CBVldPIe/w5Pd+"
    "yNlDz1Af89DjjQzZa9WQs045KiYM4YlSMOf0zDQ/OnaM06dOlcfttRetYeisW9nMlg3ttLUkEUjfTx5VXsPxJ25+GgwCIrEG4g3L"
    "SKSWE020oGlGcJXLeVVUBYQ0KmFD1YCkhSqxMIleBU41wCR+Eu7qMgr3eQvTZY/38GakqAKjsENEVShsiMBXtQCmwuEYqsxR1mqp"
    "fIDUUIBr5yhmxynMDVHMjuM5xTKIVcWGSb/t1wPh58DwLCcvTDA0Ojvv+Sndp4aGBnbs2EFXVxemaWLbFrYjkdKV6zujbF/taYMX"
    "XuRfH3yeZEsrv/fJ97DzthtRORfPsRHYKGcW5cyCVwxWvWQwKJBKoTzb9owLPVPd5/vSv/zujz7ynApWbQSvPbB6zQNWFRl/6ZMp"
    "IvX/jbr4u8nZVFR/lz+klGhmFOINnD91nqcf/B6ZkV6aGmPktQ767Y1q2l2KQghDV5hmBF3XGBwc4sjRI/R091S5HoRPZtPQWbW8"
    "iSvXLqGzNYlhaLjST1P2tVigidIynosAdCNKJLGEeEMnsboOzGi9D17IssdRNRFfWQQX4eooDGylCy0kS5jn4b7A9xfcK3w5XVbo"
    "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"
    "3X0zj1/qnfrInt/59gml9mqwT70WJQuLgPVvaBEB1NCffBhN30fMbCZT9IK3d+1l28Rg0VWP1UGsjr5LAzz76EHO/+hHJA2LVGM9"
    "trmUKbGGabeDgmsilIepa5gRExBMTk5y9uwZLly4WHYKrfVTD1ce8ZhJZ3sdKzub6Gitpz5pBpWXDO3bUdZllRwgKFdSMshFC4BC"
    "09GNKJoRw4gk/QosADHDiCGMKHqppdT0muXsSgq3CEWFlSml0P0pgWcZRJAgvQCYbDyv6IOQW8C1c7hOAc/O47kFpGv5Y/0gLtoH"
    "ZS3EezEvuQfNr6K0oLIr2pKpdJ6BkVkGhmeZmsmXq6YwTxhW2WuaRmdnJ5s2bWLNmjXU1SXxXNef+jkeEUOxos1k0wqdOsZ58dgx"
    "nn7uHImmVu5979t508+/HqO+EZnJo6SLhgNezv+QRcAra++CJfGgqpJGd990YWQ885ld93790/6p+tqfAi4C1k8CWnv3atx3nxJC"
    "KNX3p2sw+XNi5i9gu2B7wSRRvWy15Z/kOlqyHowY509e4skfHGDw7GkSuk2qsQ4ZW8p0AFx517dQ1oXyfah0g2w2R29/L+fOnmNw"
    "cLBKyyVgvvYoAK+2liTLOhpY2lpHc0OMaFQv26PI6s6rGmiUKifwVOLiZYA6PpAJoaPpZvlDaIb/tWaCZgS6MS24rVaeShJa1pSl"
    "SZd0fYW25yGlg5Iu0nP8Fs61kdL1F62DFOnK7wospqm29ikNQyqSiXLaGwrwpB/bNjaVZ2hsjrGJLOm5wo8FKfA1VKtXr2bD+g10"
    "LO0gEjFxHL+aclxJLAqrOyJcuUwR8yZ48dhxnjl0DrO+mbftfjN333MXyZY2yBTwPMcHKlkAmUfIYrn9I9yOK+V5UurZnEXPwNRj"
    "Z7qnP/au3/7WS0ohuG+vED8jxPoiYP17qq2Bz7wHU/sT4pErmMv7LK1Wq9tS8z8pUMJASzaAZnL29CUOfv8gQ+dOExNFGpuSiHgb"
    "aW0N014nOSeO9BS6pjBMHdM0cRyXsbExLl66SG9PL1NTU/O8rMJao9JhGDrNjTGWLqmjbUkdLak49XVRIhHd37eWfvZdOB2n1L6V"
    "dw5DMztR1fOF20NVDdaoUFMnan4u/O+hOLYg2VkgQnSWqOG0ROh31IBKkEnre+r7v9P1JJmsxVS6wORMnrGpLFPTefJFp+pVK4NU"
    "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"
    "4/8DXdq/eXoXnvUAAAAASUVORK5CYII="
)


def load_logo() -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(DATA))).convert("RGBA")



# ====================================================================================================
def make_colosseum():
    """The Colosseum arena skin (raked sand, chalk lines, a Roman mosaic in the middle, torches, stone arcades)."""
    def sand(rng):
        n = fbm(HH, WW, rng, ((200, 1.0), (60, .6), (18, .45), (5, .3)))
        fine = rng.standard_normal((HH, WW)).astype("float32")
        base = tint((HH, WW), (214, 178, 122))
        base += n[..., None] * np.array([6.0, 5.2, 4.4], dtype="float32")
        base += fine[..., None] * np.array([5.0, 4.4, 3.6], dtype="float32")
        yy, xx = np.mgrid[0:HH, 0:WW].astype("float32")
        # sun from the top left, shade towards the bottom right and the walls
        sun = 1.12 - .28 * ((xx / WW) * .55 + (yy / HH) * .75)
        edge = np.minimum(np.minimum(xx, WW - xx) / 260, np.minimum(yy, HH - yy) / 200).clip(0, 1)
        base *= (sun * (.72 + .28 * edge))[..., None]
        img = rgb(base)
        # rake marks: wide soft ellipses around the middle, like the sand was combed
        rk = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); rd = ImageDraw.Draw(rk)
        cx, cy = WW / 2, HH / 2
        for i in range(1, 22):
            rx, ry = i * 120, i * 60
            rd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=(120, 84, 44, 36), width=3)
            rd.ellipse([cx - rx + 8, cy - ry + 5, cx + rx - 8, cy + ry - 5], outline=(255, 232, 186, 30), width=2)
        img.alpha_composite(rk.filter(ImageFilter.GaussianBlur(1.2)))
        # footprints, hoof marks and little stones
        B = Blend(img); d = B.d
        for _ in range(260):
            x, y = rng.integers(60, WW - 60), rng.integers(60, HH - 60)
            r = rng.integers(3, 7)
            d.ellipse([x - r * 1.6, y - r, x + r * 1.6, y + r], fill=(112, 78, 42, 30))
            d.ellipse([x - r * 1.6 + 2, y - r + 2, x + r * 1.6 - 1, y + r - 1], fill=(240, 212, 160, 26))
        for _ in range(420):
            x, y = rng.integers(40, WW - 40), rng.integers(40, HH - 40); r = rng.integers(2, 6)
            d.ellipse([x + 2, y + 2, x + r * 2 + 2, y + r * 1.4 + 2], fill=(90, 64, 36, 45))
            d.ellipse([x, y, x + r * 2, y + r * 1.4], fill=(int(150 + rng.integers(0, 50)), int(124 + rng.integers(0, 40)), int(88 + rng.integers(0, 30)), 255))
        B.flush()
        return img


    def mosaic(scene, rng):
        """A Roman mosaic around the centre circle: a meander (Greek key) band and a compass star inside."""
        cx, cy = WW / 2, HH / 2
        lay = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        r0, r1 = 76 * K + 24, 76 * K + 96
        d.ellipse([cx - r1 - 10, cy - r1 - 10, cx + r1 + 10, cy + r1 + 10], fill=(86, 52, 34, 255))
        d.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], fill=(232, 214, 170, 255))
        d.ellipse([cx - r0, cy - r0, cx + r0, cy + r0], fill=(86, 52, 34, 255))
        # the meander: little steps going round the band
        steps = 64
        rm = (r0 + r1) / 2; w = (r1 - r0) * .30
        for k in range(steps):
            a = k / steps * math.tau
            for j, (da, off) in enumerate(((0, -.28), (.5, .0), (1.0, .28))):
                aa = a + da * math.tau / steps * .6
                x, y = cx + math.cos(aa) * (rm + off * (r1 - r0)), cy + math.sin(aa) * (rm + off * (r1 - r0))
                d.ellipse([x - w * .42, y - w * .42, x + w * .42, y + w * .42], fill=(168, 62, 44, 255) if k % 2 else (36, 54, 90, 255))
        # tile grout over the band
        for a in range(0, 360, 3):
            t = math.radians(a); d.line([(cx + math.cos(t) * r0, cy + math.sin(t) * r0), (cx + math.cos(t) * r1, cy + math.sin(t) * r1)], fill=(60, 40, 28, 70), width=1)
        # the inside: a cream disc with an 8-point compass star
        ri = r0 - 14
        d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=(238, 222, 182, 255))
        for k in range(16):
            a = k / 16 * math.tau; L = ri * (.92 if k % 2 == 0 else .55); wd = .13 if k % 2 == 0 else .2
            pts = [(cx + math.cos(a - wd) * ri * .2, cy + math.sin(a - wd) * ri * .2), (cx + math.cos(a) * L, cy + math.sin(a) * L), (cx + math.cos(a + wd) * ri * .2, cy + math.sin(a + wd) * ri * .2)]
            d.polygon(pts, fill=(168, 62, 44, 255) if k % 4 == 0 else ((36, 54, 90, 255) if k % 4 == 2 else (196, 150, 64, 255)))
        d.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=(86, 52, 34, 255)); d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=(228, 190, 90, 255))
        # grain, wear and a soft shadow
        tex = rgb(tint((HH, WW), (0, 0, 0)) + 128 + fbm(HH, WW, rng, ((4, 1.0), (1, .6))) [..., None] * 16)
        lay = ImageChops.multiply(lay, Image.merge("RGBA", (tex.getchannel("R"),) * 3 + (Image.new("L", (WW, HH), 255),)).point(lambda v: min(255, int(v * 1.9))))
        sh = drop_shadow(lay, 0, 6, 8, 120)
        scene.alpha_composite(sh); scene.alpha_composite(lay)


    def chalk(scene, rng):
        lay = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (250, 246, 234, 255), 5)
        a = np.asarray(lay.getchannel("A")).astype("float32")
        wear = fbm(HH, WW, rng, ((6, 1.0), (2, .8)))
        a = a * (wear > -1.5)  # worn gaps in the chalk
        lay.putalpha(Image.fromarray(a.astype("uint8")))
        sh = drop_shadow(lay, 0, 2, 2, 90)
        scene.alpha_composite(sh); scene.alpha_composite(lay)


    def hatch(scene, x, y, w, h):
        B = Blend(scene); d = B.d
        d.rectangle([x - w // 2 - 8, y - h // 2 - 8, x + w // 2 + 8, y + h // 2 + 8], fill=(70, 62, 56, 255))
        d.rectangle([x - w // 2, y - h // 2, x + w // 2, y + h // 2], fill=(18, 12, 10, 255))
        for k in range(-w // 2 + 14, w // 2, 22): d.rectangle([x + k - 5, y - h // 2, x + k + 5, y + h // 2], fill=(106, 80, 54, 255)); d.line([(x + k - 5, y - h // 2), (x + k - 5, y + h // 2)], fill=(150, 116, 78, 255), width=2)
        for yy in (-h // 2 + 6, h // 2 - 12): d.rectangle([x - w // 2, y + yy, x + w // 2, y + yy + 6], fill=(58, 60, 66, 255))
        d.ellipse([x - 9, y - 9, x + 9, y + 9], fill=(70, 72, 80, 255), outline=(150, 152, 160, 255), width=3)
        B.flush()


    def torches(scene, rng):
        spots = [sc(PX0 + 44, PY0 + 84), sc(PX1 - 44, PY0 + 84), sc(PX0 + 44, PY1 - 34), sc(PX1 - 44, PY1 - 34)]
        for x, y in spots:
            light_pool(scene, x, y, 460, 360, (255, 170, 80), .62, 2.0)
        B = Blend(scene); d = B.d
        for x, y in spots:
            d.ellipse([x - 40, y + 20, x + 70, y + 50], fill=(60, 36, 18, 70))  # shadow
            d.rectangle([x - 26, y - 6, x + 26, y + 36], fill=(146, 132, 112, 255)); d.rectangle([x - 26, y - 6, x - 8, y + 36], fill=(176, 162, 140, 255)); d.rectangle([x + 10, y - 6, x + 26, y + 36], fill=(104, 92, 76, 255))
            d.rectangle([x - 32, y - 14, x + 32, y - 2], fill=(166, 152, 128, 255)); d.rectangle([x - 32, y + 32, x + 32, y + 42], fill=(120, 108, 90, 255))
            d.ellipse([x - 22, y - 22, x + 22, y - 6], fill=(40, 30, 24, 255))
            B.flush()
            fl = Image.new("RGBA", (200, 200), (0, 0, 0, 0)); fd = ImageDraw.Draw(fl)
            for k in range(9):
                h = rng.integers(38, 76); w = rng.integers(14, 24); ox = rng.integers(-12, 12)
                fd.polygon([(100 + ox - w, 150), (100 + ox, 150 - h * 2 + rng.integers(0, 14)), (100 + ox + w, 150)], fill=(255, 120 + k * 12, 30, 150))
            fd.ellipse([78, 118, 122, 156], fill=(255, 236, 160, 255))
            scene.alpha_composite(fl.filter(ImageFilter.GaussianBlur(2)), (int(x - 100), int(y - 156))) if x > 100 and y > 160 else _clip(scene, fl, int(x - 100), int(y - 156))


    def _clip(scene, lay, x, y):
        tmp = Image.new("RGBA", scene.size, (0, 0, 0, 0)); tmp.paste(lay.filter(ImageFilter.GaussianBlur(2)), (x, y)); scene.alpha_composite(tmp)


    def column(scene, x, y, rng):
        """A fallen column: drums lying on the sand, with a long shadow."""
        B = Blend(scene); d = B.d
        d.polygon([(x - 6, y + 40), (x + 330, y + 56), (x + 330, y + 110), (x - 6, y + 92)], fill=(60, 40, 20, 90))
        for k in range(4):
            x0 = x + k * 78 + rng.integers(-4, 5); y0 = y + rng.integers(-4, 5)
            d.rectangle([x0, y0, x0 + 72, y0 + 76], fill=(206, 194, 170, 255))
            d.rectangle([x0, y0, x0 + 72, y0 + 22], fill=(236, 226, 204, 255)); d.rectangle([x0, y0 + 56, x0 + 72, y0 + 76], fill=(150, 138, 118, 255))
            for fx in range(6, 72, 10): d.line([(x0 + fx, y0 + 2), (x0 + fx, y0 + 74)], fill=(140, 128, 108, 120), width=2)
            d.ellipse([x0 - 8, y0, x0 + 8, y0 + 76], fill=(226, 214, 190, 255), outline=(120, 108, 90, 255), width=2)
        d.rectangle([x + 330, y + 8, x + 380, y + 68], fill=(196, 184, 160, 255)); d.polygon([(x + 380, y + 8), (x + 410, y + 28), (x + 396, y + 60), (x + 380, y + 68)], fill=(150, 138, 118, 255))
        for _ in range(12):
            px, py = x + rng.integers(300, 430), y + rng.integers(60, 120); r = rng.integers(4, 10)
            d.ellipse([px, py, px + r * 2, py + r * 1.4], fill=(190, 176, 150, 255))
        B.flush()


    def haze(scene, rng):
        ray = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); rd = ImageDraw.Draw(ray)
        for k in range(6):
            x = -200 + k * 520
            rd.polygon([(x, 0), (x + 130, 0), (x + 1000, HH), (x + 640, HH)], fill=(255, 226, 160, 22))
        scene.alpha_composite(ray.filter(ImageFilter.GaussianBlur(44)))
        dust = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); dd = ImageDraw.Draw(dust)
        for _ in range(18):
            x, y = rng.integers(0, WW), rng.integers(HH // 4, HH); r = rng.integers(200, 440)
            dd.ellipse([x - r, y - r // 4, x + r, y + r // 4], fill=(236, 200, 140, 14))
        scene.alpha_composite(dust.filter(ImageFilter.GaussianBlur(60)))
        ds = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); sd = ImageDraw.Draw(ds)
        for _ in range(140):
            x, y = rng.integers(0, WW), rng.integers(0, HH); r = rng.integers(2, 5)
            sd.ellipse([x, y, x + r, y + r], fill=(255, 240, 200, int(rng.integers(60, 150))))
        scene.alpha_composite(ds.filter(ImageFilter.GaussianBlur(1)))


    def arena_walls(bg, rng):
        lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        def ashlar(x0, y0, x1, y1, vertical=False):
            d.rectangle([x0, y0, x1, y1], fill=(150, 130, 104, 255))
            if not vertical:
                for yy in range(y0, y1, 8):
                    off = rng.integers(0, 20)
                    for xx in range(x0 - off, x1, 26):
                        shade = rng.integers(-14, 14)
                        d.rectangle([max(x0, xx), yy, min(x1, xx + 24), yy + 6], fill=(158 + shade, 138 + shade, 110 + shade, 255))
            else:
                for yy in range(y0, y1, 14):
                    shade = rng.integers(-14, 14)
                    d.rectangle([x0, yy, x1, yy + 12], fill=(158 + shade, 138 + shade, 110 + shade, 255))
        # below the pitch: the podium wall with a row of arched niches and a cornice
        ashlar(0, PY1, PW, PH)
        d.rectangle([0, PY1, PW, PY1 + 5], fill=(214, 196, 164, 255)); d.rectangle([0, PY1 + 5, PW, PY1 + 8], fill=(90, 74, 58, 255))
        for x in range(30, PW, 92):
            d.rectangle([x - 20, PY1 + 12, x + 20, PH], fill=(40, 30, 24, 255)); d.pieslice([x - 20, PY1 + 6, x + 20, PY1 + 30], 180, 360, fill=(40, 30, 24, 255))
            d.arc([x - 22, PY1 + 4, x + 22, PY1 + 32], 180, 360, fill=(206, 190, 160, 255), width=3)
            d.rectangle([x - 4, PY1 + 3, x + 4, PY1 + 10], fill=(220, 206, 176, 255))  # a keystone
            d.rectangle([x + 38, PY1 + 12, x + 46, PH], fill=(118, 100, 80, 255)); d.rectangle([x + 38, PY1 + 12, x + 41, PH], fill=(184, 166, 136, 255))
        # the side walls: stone with the gates the goals stand in front of, and hanging banners
        for x0, x1 in ((0, PX0), (PX1, PW)):
            ashlar(x0, PY0, x1, PY1, vertical=True)
            gx0, gx1 = x0 + 2, x1 - 2
            d.rectangle([gx0, CY - 78, gx1, CY + 78], fill=(24, 16, 12, 255))
            for yy in range(CY - 74, CY + 78, 10): d.line([(gx0, yy), (gx1, yy)], fill=(96, 98, 106, 255), width=2)
            for yy in (PY0 + 14, PY1 - 70):
                d.rectangle([x0 + 5, yy, x1 - 5, yy + 54], fill=(150, 30, 36, 255)); d.polygon([(x0 + 5, yy + 54), (x1 - 5, yy + 54), ((x0 + x1) // 2, yy + 66)], fill=(150, 30, 36, 255))
                d.rectangle([x0 + 5, yy, x1 - 5, yy + 5], fill=(214, 170, 64, 255)); d.ellipse([(x0 + x1) // 2 - 4, yy + 20, (x0 + x1) // 2 + 4, yy + 28], fill=(224, 182, 70, 255))
        # the top band: the lower seating rows in shadow with a pillared arcade
        d.rectangle([0, 0, PW, PY0], fill=(96, 82, 66, 255))
        for yy in range(0, PY0, 9):
            shade = int(rng.integers(-8, 8)); d.line([(0, yy), (PW, yy)], fill=(112 + shade, 96 + shade, 76 + shade, 255), width=2)
        for x in range(14, PW, 64):
            d.rectangle([x - 18, 22, x + 18, PY0], fill=(30, 22, 20, 255)); d.pieslice([x - 18, 8, x + 18, 40], 180, 360, fill=(30, 22, 20, 255))
            for k in range(rng.integers(0, 4)):  # a few people in the arches
                hx = x - 12 + k * 8; d.ellipse([hx, 40, hx + 6, 46], fill=(190, 150, 110, 255)); d.rectangle([hx, 46, hx + 6, 58], fill=tuple(int(c) for c in rng.choice(((160, 40, 40), (230, 226, 214), (60, 80, 140), (190, 150, 60)))) + (255,))
        d.rectangle([0, PY0 - 8, PW, PY0], fill=(210, 190, 156, 255)); d.rectangle([0, PY0 - 3, PW, PY0], fill=(86, 68, 52, 255))
        sh = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
        sd.rectangle([0, PY0, PW, PY0 + 28], fill=(0, 0, 0, 90))
        lay.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
        bg.alpha_composite(lay)


    def colosseum_detail(bg):
        rng = np.random.default_rng(11)
        scene = sand(rng)
        mosaic(scene, rng)
        chalk(scene, rng)
        hatch(scene, int(WW * .5 - 700), int(HH * .5), 190, 120); hatch(scene, int(WW * .5 + 700), int(HH * .5), 190, 120)
        column(scene, int(WW * .08), int(HH * .74), rng)
        column(scene, int(WW * .72), int(HH * .13), rng)
        torches(scene, rng)
        haze(scene, rng)
        vignette(scene, .42)
        finish(bg, scene)
        arena_walls(bg, np.random.default_rng(4))
        flat_top(bg, (44, 36, 30))
        goals(bg, (190, 150, 70, 255), (230, 214, 180, 120), alpha=110, fill=(26, 18, 14))
        return bg

    return colosseum_detail



# ====================================================================================================
def make_autumn():
    """The Autumn Park arena skin (golden-green grass, fallen leaves, dappled sun, hedge and canopy)."""
    LEAF = [(196, 52, 34), (222, 96, 28), (236, 150, 36), (238, 190, 52), (170, 96, 36), (128, 68, 30), (204, 70, 40), (150, 150, 48)]


    def grass(rng):
        n = fbm(HH, WW, rng, ((220, 1.0), (70, .6), (20, .4), (6, .25)))
        fine = rng.standard_normal((HH, WW)).astype("float32")
        blades = np.asarray(Image.fromarray(rng.standard_normal((HH // 2, WW // 16)).astype("float32")).resize((WW, HH), Image.BICUBIC))
        base = tint((HH, WW), (88, 124, 50))
        base += stripes_mask(WW, HH, 12)[..., None] * np.array([12, 14, 6], dtype="float32")
        dry = np.clip(n * .5 + .2, 0, 1)[..., None]  # patches of dry, golden grass
        base = base * (1 - dry * .5) + np.array([160, 140, 56], dtype="float32") * dry * .5
        base += blades[..., None] * np.array([3, 5, 2], dtype="float32") + fine[..., None] * np.array([3, 3.4, 2], dtype="float32")
        return rgb(base)


    def dapple(scene, rng):
        """Sun coming through the trees: bright patches and soft shade, drifting diagonally."""
        m = fbm(HH, WW, rng, ((150, 1.0), (60, .6), (22, .3)))
        yy, xx = np.mgrid[0:HH, 0:WW].astype("float32")
        diag = (xx * .7 + yy * 1.0)
        m = m + np.sin(diag / 230.0) * .55
        lit = np.clip((m - .1) * 1.6, 0, 1)
        arr = np.asarray(scene.convert("RGB")).astype("float32")
        lit = np.asarray(Image.fromarray((lit * 255).astype('uint8')).filter(ImageFilter.GaussianBlur(26))).astype('float32') / 255.0
        arr *= (.86 + .2 * lit)[..., None]
        arr += lit[..., None] * np.array([16, 12, 2], dtype="float32")
        sun = 1.0 - .22 * (xx / WW) + .12 * (1 - yy / HH)
        arr *= sun[..., None]
        return rgb(arr)


    def leaf(d, x, y, s, ang, col, maple=False):
        ca, sa = math.cos(ang), math.sin(ang)
        def T(px, py): return (x + (px * ca - py * sa) * s, y + (px * sa + py * ca) * s)
        if maple:
            pts = []
            for k in range(10):
                a = k / 10 * math.tau - math.pi / 2; r = 1.0 if k % 2 == 0 else .64
                if k in (0,): r = 1.15
                pts.append(T(math.cos(a) * r, math.sin(a) * r))
        else:
            pts = [T(-1.1, 0), T(-.6, -.55), T(0, -.7), T(.7, -.4), T(1.3, 0), T(.7, .4), T(0, .7), T(-.6, .55)]
        sh = [(px + s * .16, py + s * .2) for px, py in pts]
        d.polygon(sh, fill=(30, 20, 6, 90))
        d.polygon(pts, fill=col + (255,))
        dark = tuple(int(c * .72) for c in col)
        if maple:
            d.line([T(0, 0.1), T(0, 1.3)], fill=dark + (255,), width=max(2, int(s * .09)))
            for k in range(5): a = k / 5 * math.tau - math.pi / 2; d.line([T(0, 0), T(math.cos(a) * .8, math.sin(a) * .8)], fill=dark + (200,), width=max(1, int(s * .06)))
        else:
            d.line([T(-1.1, 0), T(1.2, 0)], fill=dark + (255,), width=max(2, int(s * .09)))
            for k in (-.6, -.1, .4): d.line([T(k, 0), T(k + .4, -.45)], fill=dark + (170,), width=max(1, int(s * .05))); d.line([T(k, 0), T(k + .4, .45)], fill=dark + (170,), width=max(1, int(s * .05)))
        hl = tuple(min(255, int(c * 1.25)) for c in col)
        d.line([T(.2, -.38), T(.9, -.2)], fill=hl + (110,), width=max(1, int(s * .08)))


    def leaves(scene, rng, n_scatter, edge_bias=True):
        B = Blend(scene); d = B.d
        placed = 0
        while placed < n_scatter:
            x, y = rng.uniform(20, WW - 20), rng.uniform(20, HH - 20)
            e = min(x, WW - x, (y) * 1.6, (HH - y) * 1.6) / (WW * .22)
            if edge_bias and rng.random() > (1.0 - min(e, 1.0) * .78) + .07: continue
            leaf(d, x, y, rng.uniform(11, 22), rng.uniform(0, math.tau), LEAF[rng.randint(0, len(LEAF) - 1)], rng.random() < .2)
            placed += 1
        # drifts of leaves in the corners and along the touchlines
        for cx, cy in ((90, 90), (WW - 90, 100), (110, HH - 90), (WW - 100, HH - 80), (WW * .5, 60), (WW * .52, HH - 50)):
            for _ in range(110):
                a = rng.uniform(0, math.tau); r = abs(rng.gauss(0, 120))
                leaf(d, cx + math.cos(a) * r * 1.3, cy + math.sin(a) * r * .8, rng.uniform(13, 24), rng.uniform(0, math.tau), LEAF[rng.randint(0, len(LEAF) - 1)], rng.random() < .2)
        B.flush()


    def puddles(scene, rng):
        mask = Image.new("L", (WW, HH), 0); md = ImageDraw.Draw(mask); spots = []
        for _ in range(4):
            cx, cy = rng.randint(300, WW - 300), rng.randint(260, HH - 200)
            if WW * .38 < cx < WW * .62 and HH * .3 < cy < HH * .7: continue
            spots.append((cx, cy))
            for _ in range(rng.randint(4, 7)):
                ex, ey = cx + rng.randint(-120, 120), cy + rng.randint(-26, 26); rw = rng.randint(50, 130)
                md.ellipse([ex - rw, ey - rw * .3, ex + rw, ey + rw * .3], fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(14)).point(lambda v: 255 if v > 120 else 0).filter(ImageFilter.GaussianBlur(2))
        wat = np.zeros((HH, WW, 3), dtype="float32"); wat[:] = (150, 150, 140)
        yy = np.linspace(0, 1, HH)[:, None, None]; wat += yy * np.array([-30, -10, 10], dtype="float32")
        water = rgb(wat); water.putalpha(mask.point(lambda v: int(v * .72)))
        scene.alpha_composite(water)
        r2 = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); rd = ImageDraw.Draw(r2)
        for cx, cy in spots:
            rd.ellipse([cx - 80, cy - 10, cx + 80, cy + 10], fill=(255, 220, 150, 130))
            rd.ellipse([cx - 120, cy - 22, cx - 50, cy - 8], fill=(220, 130, 60, 90))
        r2 = r2.filter(ImageFilter.GaussianBlur(7)); r2.putalpha(ImageChops.multiply(r2.getchannel("A"), mask))
        scene.alpha_composite(r2)
        edge = mask.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(1.3))
        rim = Image.new("RGBA", (WW, HH), (96, 70, 40, 0)); rim.putalpha(edge.point(lambda v: min(255, v * 2) // 2)); scene.alpha_composite(rim)
        B = Blend(scene); d = B.d
        for cx, cy in spots:  # leaves floating in them
            for _ in range(16):
                leaf(d, cx + rng.randint(-150, 150), cy + rng.randint(-18, 18), rng.uniform(10, 16), rng.uniform(-.4, .4), LEAF[rng.randint(0, 4)], rng.random() < .3)
        B.flush()
        return mask


    def markings(scene):
        lay = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (248, 246, 232, 255), 3)
        scene.alpha_composite(drop_shadow(lay, 0, 2, 2, 90)); scene.alpha_composite(lay)


    def sunlight(scene, rng):
        ray = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); rd = ImageDraw.Draw(ray)
        for k in range(7):
            x = WW * (.35 + k * .13)
            rd.polygon([(x, -20), (x + 70, -20), (x - 760, HH), (x - 1020, HH)], fill=(255, 214, 120, 26))
        scene.alpha_composite(ray.filter(ImageFilter.GaussianBlur(40)))
        light_pool(scene, WW * .92, -HH * .1, WW * .5, HH * .9, (255, 200, 110), .32, 2.0)
        mist = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); md = ImageDraw.Draw(mist)
        for _ in range(14):
            x, y = rng.randint(0, WW), rng.randint(int(HH * .3), HH); r = rng.randint(260, 520)
            md.ellipse([x - r, y - r // 4, x + r, y + r // 4], fill=(255, 220, 170, rng.randint(9, 16)))
        scene.alpha_composite(mist.filter(ImageFilter.GaussianBlur(60)))
        motes = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); mt = ImageDraw.Draw(motes)
        for _ in range(90):
            x, y = rng.randint(0, WW), rng.randint(0, HH); r = rng.randint(3, 6)
            mt.ellipse([x, y, x + r, y + r], fill=(255, 236, 180, rng.randint(70, 160)))
        scene.alpha_composite(motes.filter(ImageFilter.GaussianBlur(1.4)))


    def canopy_and_hedge(bg, rng):
        lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        # the top band: a golden sky seen through hanging branches and leaf clusters
        for y in range(0, PY0):
            t = y / PY0; d.line([(0, y), (PW, y)], fill=(int(250 - 40 * t), int(206 - 70 * t), int(130 - 60 * t), 255))
        for _ in range(46):  # far trunks and branches
            x = rng.randint(0, PW); w = rng.randint(6, 14)
            d.polygon([(x, 0), (x + w, 0), (x + w + rng.randint(-10, 10), PY0), (x + rng.randint(-8, 6), PY0)], fill=(70, 44, 28, 120))
        for _ in range(520):
            x, y = rng.randint(-10, PW), rng.randint(-6, PY0 - 6) if rng.random() < .85 else rng.randint(PY0 - 30, PY0 + 6)
            if rng.random() < .55 and y > 46: continue
            leaf(d, x, y, rng.uniform(7, 13), rng.uniform(0, math.tau), LEAF[rng.randint(0, len(LEAF) - 1)], rng.random() < .4)
        # the hedge and low fence below the pitch
        d.rectangle([0, PY1, PW, PH], fill=(44, 52, 28, 255))
        for x in range(-10, PW + 20, 14):
            h = rng.randint(8, 18)
            d.ellipse([x, PY1 + 6 - h // 2, x + 26, PY1 + 6 + h], fill=(58 + rng.randint(-8, 8), 74 + rng.randint(-8, 8), 30, 255))
        d.rectangle([0, PY1, PW, PY1 + 3], fill=(150, 112, 70, 255)); d.rectangle([0, PY1 + 3, PW, PY1 + 5], fill=(80, 56, 34, 255))
        for x in range(20, PW, 80):
            d.rectangle([x, PY1 - 3, x + 8, PH], fill=(112, 80, 48, 255)); d.rectangle([x, PY1 - 3, x + 3, PH], fill=(160, 120, 76, 255))
        for _ in range(90):
            leaf(d, rng.randint(0, PW), PY1 + rng.randint(6, 28), rng.uniform(6, 10), rng.uniform(0, math.tau), LEAF[rng.randint(0, len(LEAF) - 1)], rng.random() < .3)
        # the sides: a wooden rail and fence posts
        for x0, x1 in ((0, PX0), (PX1, PW)):
            d.rectangle([x0, PY0, x1, PY1], fill=(52, 44, 26, 255))
            for y in range(PY0 + 4, PY1, 40):
                d.rectangle([x0 + 2, y, x1 - 2, y + 10], fill=(128, 92, 54, 255)); d.rectangle([x0 + 2, y, x1 - 2, y + 3], fill=(176, 134, 86, 255))
            d.rectangle([(x0 + x1) // 2 - 3, PY0, (x0 + x1) // 2 + 3, PY1], fill=(96, 70, 40, 255))
            for _ in range(26):
                leaf(d, rng.randint(x0 + 2, x1 - 2), rng.randint(PY0, PY1), rng.uniform(5, 8), rng.uniform(0, math.tau), LEAF[rng.randint(0, len(LEAF) - 1)], False)
        # shade under the canopy
        sh = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); ImageDraw.Draw(sh).rectangle([0, PY0, PW, PY0 + 30], fill=(40, 20, 0, 90))
        lay.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
        bg.alpha_composite(lay)


    def autumn_detail(bg):
        rng = np.random.default_rng(21); pr = random.Random(5)
        scene = grass(rng)
        scene = dapple(scene, rng)
        puddles(scene, pr)
        markings(scene)
        leaves(scene, pr, 430)
        sunlight(scene, pr)
        vignette(scene, .38)
        finish(bg, scene)
        canopy_and_hedge(bg, pr)
        flat_top(bg, (34, 26, 18))
        goals(bg, (248, 246, 232, 255), (240, 236, 220, 150), alpha=70, fill=(60, 50, 30))
        return bg

    return autumn_detail



# ====================================================================================================
def make_space():
    """The Space Station arena skin (steel deck plating, glowing cyan markings, a window onto Earth, energy goals)."""
    CY_ = (90, 230, 255)
    PW_X, PW_Y = 300, 236  # a deck panel in scene pixels


    def deck(rng):
        brushed = np.asarray(Image.fromarray(rng.standard_normal((HH, WW // 24)).astype("float32")).resize((WW, HH), Image.BICUBIC))
        n = fbm(HH, WW, rng, ((260, 1.0), (80, .6), (24, .3)))
        fine = rng.standard_normal((HH, WW)).astype("float32")
        base = tint((HH, WW), (36, 44, 58))
        base += brushed[..., None] * np.array([4.5, 5, 6], dtype="float32") + n[..., None] * np.array([3, 3.6, 4.4], dtype="float32") + fine[..., None] * 1.8
        img = rgb(base); B = Blend(img); d = B.d
        ox, oy = 40, 20
        for gx in range(-ox, WW, PW_X):
            for gy in range(-oy, HH, PW_Y):
                x0, y0, x1, y1 = gx, gy, gx + PW_X, gy + PW_Y
                shade = int(rng.integers(-5, 6))
                d.rectangle([x0 + 3, y0 + 3, x1 - 3, y1 - 3], fill=(40 + shade, 48 + shade, 62 + shade, 120))
                d.line([(x0 + 3, y0 + 3), (x1 - 3, y0 + 3)], fill=(120, 140, 170, 110), width=3)  # lit bevel top and left
                d.line([(x0 + 3, y0 + 3), (x0 + 3, y1 - 3)], fill=(120, 140, 170, 80), width=3)
                d.line([(x0 + 3, y1 - 3), (x1 - 3, y1 - 3)], fill=(4, 8, 14, 200), width=4)  # dark bevel bottom and right
                d.line([(x1 - 3, y0 + 3), (x1 - 3, y1 - 3)], fill=(4, 8, 14, 200), width=4)
                d.rectangle([x0, y0, x1, y1], outline=(6, 10, 16, 255), width=4)  # the seam
                for rx, ry in ((x0 + 18, y0 + 18), (x1 - 18, y0 + 18), (x0 + 18, y1 - 18), (x1 - 18, y1 - 18)):
                    d.ellipse([rx - 6, ry - 6, rx + 6, ry + 6], fill=(86, 98, 118, 255), outline=(10, 14, 22, 255), width=2); d.ellipse([rx - 3, ry - 4, rx + 1, ry], fill=(190, 205, 225, 200))
                kind = int(rng.integers(0, 8))
                cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
                if kind == 0:  # diamond plate
                    for k in range(-6, 7):
                        for j in range(-4, 5):
                            px, py = cx + k * 20 + (j % 2) * 10, cy + j * 20
                            d.polygon([(px, py - 7), (px + 4, py), (px, py + 7), (px - 4, py)], fill=(64, 76, 96, 200), outline=(10, 14, 22, 120))
                elif kind == 1:  # grating
                    for k in range(-6, 7):
                        for j in range(-4, 5): d.ellipse([cx + k * 20 - 5, cy + j * 20 - 5, cx + k * 20 + 5, cy + j * 20 + 5], fill=(8, 12, 20, 255), outline=(66, 80, 100, 180))
                elif kind == 2:  # a hatch
                    d.rounded_rectangle([cx - 70, cy - 50, cx + 70, cy + 50], radius=10, fill=(30, 36, 48, 255), outline=(8, 12, 20, 255), width=4)
                    d.rounded_rectangle([cx - 60, cy - 40, cx + 60, cy + 40], radius=6, outline=(96, 112, 136, 190), width=2)
                    d.rectangle([cx - 20, cy - 6, cx + 20, cy + 6], fill=(220, 170, 40, 255)); d.rectangle([cx - 20, cy - 6, cx + 20, cy - 2], fill=(255, 220, 90, 255))
                elif kind == 3:  # warning chevrons in a corner strip
                    for k in range(0, 200, 28): d.polygon([(x0 + 40 + k, y1 - 40), (x0 + 60 + k, y1 - 40), (x0 + 74 + k, y1 - 22), (x0 + 54 + k, y1 - 22)], fill=(214, 168, 30, 220))
        # scuffs and scratches
        for _ in range(420):
            x, y = rng.integers(0, WW), rng.integers(0, HH); l = rng.integers(14, 70); a = rng.uniform(-.4, .4)
            d.line([(x, y), (x + math.cos(a) * l, y + math.sin(a) * l)], fill=(150, 165, 190, int(rng.integers(30, 80))), width=1)
        for _ in range(60):
            x, y = rng.integers(0, WW), rng.integers(0, HH); r = rng.integers(20, 70)
            d.ellipse([x - r, y - r * .5, x + r, y + r * .5], fill=(0, 0, 0, int(rng.integers(14, 34))))
        B.flush()
        return img


    def cables(scene, rng):
        B = Blend(scene); d = B.d
        for k in range(4):
            pts = []; y0 = rng.integers(160, HH - 160); a = rng.uniform(.4, 1.0); amp = rng.integers(40, 110)
            for i in range(0, 120):
                x = i / 119 * WW; pts.append((x, y0 + math.sin(i / 119 * math.tau * a + k) * amp))
            for off, col in ((8, (4, 6, 12, 150)), (0, (22, 28, 38, 255))):
                d.line([(x, y + off) for x, y in pts], fill=col, width=18, joint="curve")
            d.line([(x, y - 5) for x, y in pts], fill=(96, 110, 134, 120), width=3, joint="curve")
            for i in range(8, 112, 14):  # clamps
                x, y = pts[i]; d.rounded_rectangle([x - 6, y - 16, x + 6, y + 16], radius=3, fill=(70, 82, 104, 255), outline=(8, 12, 20, 255), width=2)
        B.flush()


    def floor_lights(scene, rng):
        lay = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for gx in range(-40 + PW_X, WW, PW_X):
            for gy in range(-20 + PW_Y // 2, HH, PW_Y // 2):
                c = CY_ if rng.random() < .8 else (255, 180, 60)
                d.ellipse([gx - 6, gy - 6, gx + 6, gy + 6], fill=c + (255,))
        g = lay.filter(ImageFilter.GaussianBlur(9)); g.putalpha(g.getchannel("A").point(lambda v: min(255, v * 2)))
        scene.alpha_composite(g); scene.alpha_composite(lay)


    def markings(scene):
        cx, cy = sc(PW / 2, CY)
        lay = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, CY_ + (255,), 3)
        # the middle becomes a hologram: orbit rings, ticks and a planet
        for r, w, a in ((76 * K + 40, 3, 150), (76 * K + 70, 2, 110), (76 * K - 34, 3, 140)):
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=CY_ + (a,), width=w)
        for k in range(72):
            t = k / 72 * math.tau; r0 = 76 * K + 40; r1 = r0 + (20 if k % 6 == 0 else 9)
            d.line([(cx + math.cos(t) * r0, cy + math.sin(t) * r0), (cx + math.cos(t) * r1, cy + math.sin(t) * r1)], fill=CY_ + (200,), width=3)
        for k in range(3):
            t = k * 2.1 + .5; r = 76 * K + 70
            d.ellipse([cx + math.cos(t) * r - 12, cy + math.sin(t) * r - 12, cx + math.cos(t) * r + 12, cy + math.sin(t) * r + 12], fill=(210, 245, 255, 255))
        d.ellipse([cx - 54, cy - 54, cx + 54, cy + 54], fill=(20, 60, 120, 255), outline=CY_ + (255,), width=4)
        d.arc([cx - 54, cy - 54, cx + 54, cy + 54], 200, 330, fill=(180, 240, 255, 255), width=6)
        d.ellipse([cx - 30, cy - 30, cx + 8, cy + 8], fill=(60, 140, 90, 255))
        d.line([(cx - 90, cy + 10), (cx + 90, cy - 10)], fill=(200, 240, 255, 200), width=3)
        # the penalty areas are filled with a faint hex grid
        for side in (0, 1):
            x = PX0 if side == 0 else PX1; sg = 1 if side == 0 else -1
            ax0, ay0 = sc(min(x, x + sg * 120), CY - 152); ax1, ay1 = sc(max(x, x + sg * 120), CY + 152)
            for hx in range(int(ax0) + 18, int(ax1) - 8, 34):
                for hy in range(int(ay0) + 18, int(ay1) - 8, 30):
                    o = 17 if ((hx - int(ax0)) // 34) % 2 else 0
                    if hy + o > ay1 - 10: continue
                    pts = [(hx + math.cos(t * math.pi / 3) * 14, hy + o + math.sin(t * math.pi / 3) * 14) for t in range(6)]
                    d.polygon(pts, outline=CY_ + (60,))
        glow = lay.filter(ImageFilter.GaussianBlur(10)); glow2 = lay.filter(ImageFilter.GaussianBlur(26))
        for g, k in ((glow2, .8), (glow, 1.2)):
            g = g.copy(); g.putalpha(g.getchannel("A").point(lambda v: min(255, int(v * k)))); scene.alpha_composite(g)
        scene.alpha_composite(lay)
        core = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); cd = ImageDraw.Draw(core)
        lines_scene(cd, (235, 252, 255, 255), 1)
        scene.alpha_composite(core)


    def window_light(scene, rng):
        light_pool(scene, WW * .5, HH * 1.05, WW * .7, HH * .5, (60, 140, 255), .55, 1.8)
        light_pool(scene, WW * .86, HH * 1.0, WW * .25, HH * .3, (255, 200, 140), .30, 2)
        sp = Image.new("RGBA", (WW, HH), (0, 0, 0, 0)); sd = ImageDraw.Draw(sp)
        for _ in range(120):
            x, y = rng.integers(0, WW), rng.integers(0, HH); r = rng.integers(2, 5)
            sd.ellipse([x, y, x + r, y + r], fill=(200, 235, 255, int(rng.integers(40, 130))))
        scene.alpha_composite(sp.filter(ImageFilter.GaussianBlur(1.2)))


    def window_and_walls(bg, rng):
        lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        # the big window below the pitch: space, stars and the curve of the Earth
        d.rectangle([0, PY1, PW, PH], fill=(2, 4, 12, 255))
        for _ in range(90):
            x, y = rng.integers(0, PW), rng.integers(PY1 + 4, PH - 2); d.point((x, y), fill=(220, 235, 255, 255))
        earth = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); ed = ImageDraw.Draw(earth)
        ed.ellipse([-500, PY1 + 12, PW + 500, PY1 + 1800], fill=(16, 52, 110, 255))
        ed.ellipse([-500, PY1 + 12, PW + 500, PY1 + 1800], outline=(120, 200, 255, 255), width=3)
        for _ in range(40):  # clouds
            x = rng.integers(0, PW); y = PY1 + rng.integers(14, 30)
            ed.ellipse([x - 40, y - 2, x + 40, y + 4], fill=(210, 230, 250, int(rng.integers(40, 110))))
        for _ in range(26):  # city lights on the night side
            x = rng.integers(0, PW); y = PY1 + rng.integers(18, 30); ed.point((x, y), fill=(255, 210, 120, 255))
        em = Image.new("L", (PW, PH), 0); ImageDraw.Draw(em).rectangle([0, PY1, PW, PH], fill=255)
        earth.putalpha(ImageChops.multiply(earth.getchannel("A"), em)); lay.alpha_composite(earth)
        atm = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); ad = ImageDraw.Draw(atm)
        ad.ellipse([-500, PY1 + 8, PW + 500, PY1 + 1800], outline=(100, 190, 255, 200), width=8)
        atm = atm.filter(ImageFilter.GaussianBlur(5)); atm.putalpha(ImageChops.multiply(atm.getchannel("A"), em)); lay.alpha_composite(atm)
        d = ImageDraw.Draw(lay)
        for x in range(0, PW, 160):  # window frame struts and bolts
            d.rectangle([x, PY1, x + 10, PH], fill=(46, 54, 70, 255)); d.rectangle([x, PY1, x + 3, PH], fill=(120, 134, 160, 255))
            for yy in (PY1 + 6, PH - 8): d.ellipse([x + 3, yy - 2, x + 8, yy + 3], fill=(170, 184, 208, 255))
        d.rectangle([0, PY1, PW, PY1 + 5], fill=(58, 68, 88, 255)); d.rectangle([0, PY1, PW, PY1 + 2], fill=(150, 168, 196, 255))
        # side bulkheads: vents, lights and chevrons
        for x0, x1 in ((0, PX0), (PX1, PW)):
            d.rectangle([x0, PY0, x1, PY1], fill=(24, 30, 42, 255))
            for y in range(PY0 + 6, PY1 - 20, 46):
                d.rounded_rectangle([x0 + 3, y, x1 - 3, y + 34], radius=3, fill=(34, 42, 58, 255), outline=(8, 12, 20, 255))
                for k in range(4): d.line([(x0 + 6, y + 8 + k * 6), (x1 - 6, y + 8 + k * 6)], fill=(10, 14, 24, 255), width=2)
                c = CY_ if rng.random() < .6 else ((255, 170, 50) if rng.random() < .6 else (255, 80, 90))
                d.ellipse([x0 + 8, y + 2, x0 + 14, y + 8], fill=c + (255,))
            for k in range(0, PY1 - PY0, 24):
                if CY - 80 < PY0 + k < CY + 80: continue
                d.polygon([(x0 + 2, PY0 + k), (x1 - 2, PY0 + k + 10), (x1 - 2, PY0 + k + 20), (x0 + 2, PY0 + k + 10)], fill=(214, 168, 30, 40))
        # the ceiling band with light bars and pipes
        d.rectangle([0, 0, PW, PY0], fill=(18, 24, 34, 255))
        for x in range(0, PW, 120): d.line([(x, 0), (x, PY0)], fill=(8, 12, 20, 255), width=4)
        d.rectangle([0, 58, PW, 70], fill=(40, 50, 70, 255)); d.rectangle([0, 58, PW, 61], fill=(110, 128, 158, 255))
        d.rectangle([0, 76, PW, 82], fill=(30, 38, 52, 255))
        for x in range(40, PW, 240): d.rounded_rectangle([x, 20, x + 150, 30], radius=4, fill=(220, 245, 255, 255))
        d.rectangle([0, PY0 - 6, PW, PY0 - 1], fill=(2, 4, 10, 255))
        bg.alpha_composite(lay)
        glow = lay.filter(ImageFilter.GaussianBlur(7)); a = glow.getchannel("A").point(lambda v: 0); 
        top = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); td = ImageDraw.Draw(top)
        for x in range(40, PW, 240): td.rounded_rectangle([x, 20, x + 150, 30], radius=4, fill=(150, 220, 255, 255))
        bg.alpha_composite(top.filter(ImageFilter.GaussianBlur(8)))


    def energy_goals(bg):
        lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for side in (0, 1):
            xi = PX0 if side == 0 else PX1; sg = -1 if side == 0 else 1; xo = xi + sg * 24
            box = [min(xi, xo), CY - 62, max(xi, xo), CY + 62]
            d.rectangle(box, fill=(40, 160, 220, 70), outline=CY_ + (255,), width=3)
            for y in range(CY - 56, CY + 62, 10):
                for x in range(int(box[0]) + 2, int(box[2]), 8): d.polygon([(x, y), (x + 4, y - 3), (x + 8, y), (x + 4, y + 3)], outline=(150, 230, 255, 160))
        g = lay.filter(ImageFilter.GaussianBlur(6)); bg.alpha_composite(g); bg.alpha_composite(lay)


    def space_detail(bg):
        rng = np.random.default_rng(31); pr = np.random.default_rng(8)
        scene = deck(rng)
        cables(scene, pr)
        floor_lights(scene, pr)
        window_light(scene, pr)
        markings(scene)
        vignette(scene, .45)
        finish(bg, scene)
        window_and_walls(bg, pr)
        energy_goals(bg)
        flat_top(bg, (18, 24, 34))
        return bg

    return space_detail



# ====================================================================================================
def make_retro():
    """The Retro 90s arena skin (chunky pixel pitch, 90s geometric patterns, pixel crowd, CRT screen)."""
    PX = 8  # one retro pixel is 8 scene pixels (4 on the final picture)
    SW, SH = WW // PX, HH // PX  # 308 x 148
    PAL = [(255, 70, 150), (30, 210, 220), (255, 220, 40), (150, 80, 230), (255, 130, 40), (60, 220, 110)]


    def pixel_pitch(rng):
        im = Image.new("RGB", (SW, SH), (44, 150, 56)); d = ImageDraw.Draw(im)
        n = 12; sw = SW / n
        for i in range(n):
            col = (58, 176, 64) if i % 2 == 0 else (40, 142, 52)
            d.rectangle([int(i * sw), 0, int((i + 1) * sw) - 1, SH], fill=col)
            # a dithered edge between the stripes (the old 16-colour way)
            x = int(i * sw)
            for y in range(SH):
                if (y + i) % 2 == 0:
                    im.putpixel((min(SW - 1, x + 1), y), (58, 176, 64) if i % 2 else (40, 142, 52))
                if (y + i) % 4 == 0:
                    im.putpixel((min(SW - 1, x + 2), y), (58, 176, 64) if i % 2 else (40, 142, 52))
        # little grass tufts
        for _ in range(260):
            x, y = rng.randint(2, SW - 3), rng.randint(2, SH - 3)
            c = (28, 118, 44) if rng.random() < .6 else (88, 204, 84)
            im.putpixel((x, y), c); im.putpixel((x + 1, y - 1), c)
        return im


    def memphis(im, rng):
        """90s confetti in the penalty boxes and the middle: triangles, squiggles, dots and zig-zags in flat colours."""
        d = ImageDraw.Draw(im)
        def tri(x, y, s, c): d.polygon([(x, y + s), (x + s // 2, y), (x + s, y + s)], fill=c)
        def squig(x, y, c, n=5):
            for k in range(n * 2):
                d.line([(x + k * 3, y + (k % 2) * 3), (x + k * 3 + 3, y + ((k + 1) % 2) * 3)], fill=c)
        def zig(x, y, w, c):
            for k in range(0, w, 4): d.line([(x + k, y), (x + k + 2, y + 3), (x + k + 4, y)], fill=c)
        # penalty boxes: a big zig-zag band and some shapes
        for bx0, bx1 in ((PX0, PX0 + 120), (PX1 - 120, PX1)):
            a, b = sc(bx0, CY - 152)[0] // PX, sc(bx1, CY + 152)[0] // PX
            x0, x1 = min(a, b), max(a, b); y0, y1 = sc(0, CY - 152)[1] // PX, sc(0, CY + 152)[1] // PX
            for y in range(y0 + 6, y1 - 6, 10): zig(x0 + 4, y, x1 - x0 - 8, (36, 128, 50) if (y // 14) % 2 else (74, 190, 76))
            for k in range(5):
                tri(rng.randint(x0 + 4, x1 - 12), rng.randint(y0 + 6, y1 - 12), rng.randint(5, 8), PAL[k % 6])
            for k in range(4):
                squig(rng.randint(x0 + 3, x1 - 18), rng.randint(y0 + 12, y1 - 14), PAL[(k + 2) % 6], 3)
        cx, cy = SW // 2, SH // 2
        # the middle: a ring of triangles and dots inside the circle
        for k in range(12):
            a = k / 12 * math.tau; r = 12.5
            x, y = cx + int(math.cos(a) * r), cy + int(math.sin(a) * r)
            (d.polygon([(x - 2, y + 2), (x, y - 3), (x + 2, y + 2)], fill=PAL[k % 6]) if k % 2 else d.rectangle([x - 1, y - 1, x + 1, y + 1], fill=PAL[k % 6]))
        d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(250, 250, 246)); d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=(40, 40, 50))
        for k in range(5):
            a = k / 5 * math.tau - math.pi / 2; d.polygon([(cx + int(math.cos(a) * 3), cy + int(math.sin(a) * 3)), (cx + int(math.cos(a + .5) * 2), cy + int(math.sin(a + .5) * 2)), (cx, cy)], fill=(250, 250, 246))
        # confetti all over the pitch, a few pieces each
        for _ in range(34):
            x, y = rng.randint(6, SW - 8), rng.randint(6, SH - 8)
            if abs(x - cx) < 22 and abs(y - cy) < 22: continue
            r = rng.random(); c = (rng.choice(PAL))
            c = tuple(int(v * .45 + 60 * .55) for v in c)  # softer than the big shapes
            if r < .4: tri(x, y, rng.randint(4, 6), c)
            elif r < .7: d.rectangle([x, y, x + 2, y + 2], fill=c)
            else: squig(x, y, c, 3)


    def pixel_lines(im):
        """The markings drawn straight on the pixel grid (1 pixel wide), with a darker pixel shadow."""
        def P(x, y): return (sc(x, y)[0] / PX, sc(x, y)[1] / PX)
        def draw(d, col, off):
            ox = oy = off
            def R(x0, y0, x1, y1):
                a = P(x0, y0); b = P(x1, y1); return [a[0] + ox, a[1] + oy, b[0] + ox, b[1] + oy]
            d.rectangle(R(PX0, PY0, PX1, PY1), outline=col)
            d.line([(P(PW / 2, PY0)[0] + ox, P(PW / 2, PY0)[1] + oy), (P(PW / 2, PY1)[0] + ox, P(PW / 2, PY1)[1] + oy)], fill=col)
            cx, cy = P(PW / 2, CY); r = 76 * K / PX
            d.ellipse([cx - r + ox, cy - r + oy, cx + r + ox, cy + r + oy], outline=col)
            for side in (0, 1):
                x = PX0 if side == 0 else PX1; sg = 1 if side == 0 else -1
                d.rectangle(R(min(x, x + sg * 120), CY - 152, max(x, x + sg * 120), CY + 152), outline=col)
                d.rectangle(R(min(x, x + sg * 44), CY - 72, max(x, x + sg * 44), CY + 72), outline=col)
                sx, sy = P(x + sg * 88, CY); d.rectangle([sx - 1 + ox, sy - 1 + oy, sx + 1 + ox, sy + 1 + oy], fill=col)
        im = im.convert("RGBA"); B = Blend(im)
        draw(B.d, (14, 70, 30, 190), 1); B.flush()
        draw(B.d, (250, 250, 246, 255), 0); B.flush()
        return im


    def crowd_and_boards(bg, rng):
        d = ImageDraw.Draw(bg)
        d.rectangle([0, PY1, PW, PH], fill=(22, 20, 52))
        # the stands: rows of pixel heads, with flags and arms up
        for row in range(3):
            y = PY1 + 4 + row * 9
            x = rng.randint(0, 5) - 5
            while x < PW:
                shirt = rng.choice(PAL + [(240, 240, 240), (230, 40, 50), (40, 90, 220)])
                skin = rng.choice(((240, 200, 160), (214, 160, 112), (150, 100, 66), (100, 66, 44)))
                hair = rng.choice(((30, 24, 20), (90, 60, 30), (210, 170, 70), (170, 60, 30), (20, 20, 20)))
                d.rectangle([x, y + 4, x + 7, y + 9], fill=shirt)
                d.rectangle([x + 1, y, x + 6, y + 4], fill=skin); d.rectangle([x + 1, y, x + 6, y + 1], fill=hair)
                if rng.random() < .3:
                    d.rectangle([x - 1, y - 3, x, y + 3], fill=skin)  # an arm up
                if rng.random() < .12:
                    fc = rng.choice(PAL); d.line([(x + 8, y - 5), (x + 8, y + 6)], fill=(230, 230, 230)); d.rectangle([x + 9, y - 5, x + 15, y - 1], fill=fc)
                x += 9
        d.rectangle([0, PY1, PW, PY1 + 2], fill=(250, 250, 246)); d.rectangle([0, PY1 + 2, PW, PY1 + 4], fill=(255, 70, 150))
        # side boards: stripes and Memphis shapes
        for x0, x1 in ((0, PX0), (PX1, PW)):
            d.rectangle([x0, PY0, x1, PY1], fill=(26, 24, 60))
            for y in range(PY0 + 4, PY1 - 8, 28):
                c = PAL[(y // 28) % 6]
                d.rectangle([x0 + 3, y, x1 - 3, y + 22], fill=c)
                d.rectangle([x0 + 3, y + 16, x1 - 3, y + 22], fill=tuple(int(v * .7) for v in c))
                d.polygon([(x0 + 6, y + 18), (x0 + 12, y + 4), (x0 + 18, y + 18)], fill=(250, 250, 246) if (y // 28) % 2 else (26, 24, 60))


    def header_band(bg):
        d = ImageDraw.Draw(bg)
        d.rectangle([0, 0, PW, PY0], fill=(22, 20, 52))
        for y in range(0, PY0, 8): d.line([(0, y), (PW, y)], fill=(34, 30, 76))
        for x in range(0, PW, 8): d.line([(x, 0), (x, PY0)], fill=(30, 28, 66))
        d.rectangle([0, PY0 - 6, PW, PY0 - 3], fill=(255, 70, 150)); d.rectangle([0, PY0 - 3, PW, PY0], fill=(30, 210, 220))


    def crt(bg):
        arr = np.asarray(bg.convert("RGB")).astype("float32")
        r = np.roll(arr[..., 0], -1, axis=1); b = np.roll(arr[..., 2], 1, axis=1)  # a little colour fringing
        arr[..., 0] = r; arr[..., 2] = b
        arr[1::2] *= .84  # scanlines
        yy, xx = np.mgrid[0:PH, 0:PW].astype("float32")
        dx = (xx - PW / 2) / (PW / 2); dy = (yy - PH / 2) / (PH / 2)
        vig = 1 - .33 * (dx ** 2 * .9 + dy ** 2 * 1.1) ** 1.6
        arr *= np.clip(vig, .3, 1)[..., None]
        arr *= 1.08
        arr += np.random.default_rng(3).standard_normal((PH, PW, 1)).astype("float32") * 3
        out = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")
        # rounded black corners like a tube
        mask = Image.new("L", (PW, PH), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, PW - 1, PH - 1], radius=46, fill=255)
        black = Image.new("RGB", (PW, PH), (6, 6, 10)); black.paste(out, (0, 0), mask)
        return black


    def retro_detail(bg):
        rng = random.Random(90)
        im = pixel_pitch(rng)
        memphis(im, rng)
        im = pixel_lines(im)
        scene = im.resize((WW, HH), Image.NEAREST).convert("RGBA")
        finish(bg, scene, sharpen=False)
        header_band(bg)
        flat_top(bg, (22, 16, 44))
        crowd_and_boards(bg, rng)
        goals(bg, (250, 250, 246, 255), (250, 250, 246, 150), alpha=90, fill=(20, 20, 40))
        out = crt(bg)
        bg.paste(out.convert("RGBA"), (0, 0))
        return bg

    return retro_detail



# ====================================================================================================
def make_cubism():
    """The Cubism arena skin - a painted brick wall cut into flat colour planes, stone-edged triangles and drain grates (original geometry)."""
    YEL, ORA, GRN, BLU = (246, 214, 40), (232, 88, 18), (116, 184, 36), (24, 120, 214)
    STONE, STONE_HI, STONE_LO = (86, 92, 88), (150, 156, 146), (34, 38, 36)


    def P(pts):  # normalised polygon -> scene pixels
        return [((1 - x) * WW, (1 - y) * HH) for x, y in pts]  # turned round so the layout is its own


    PLANES = [
        (YEL, [(0, 0), (.30, 0), (.40, .26), (.20, .34), (0, .22)]),
        (ORA, [(0, .22), (.20, .34), (.40, .26), (.34, .62), (.46, 1), (0, 1)]),
        (BLU, [(.70, 1), (.78, .72), (.90, .60), (1, .64), (1, 1)]),
        (YEL, [(.55, 0), (.72, 0), (.80, .18), (.62, .20)]),
        (GRN, [(.10, .78), (.26, .70), (.30, .90), (.12, 1)]),
    ]
    TRIS = [
        (BLU, [(.64, .10), (.74, .36), (.54, .30)], 1),
        (YEL, [(.80, .22), (.96, .34), (.86, .50)], 1),
        (YEL, [(.38, .62), (.56, .46), (.60, .78)], 1),
        (ORA, [(.84, .70), (.97, .76), (.88, .80)], 1),
        (ORA, [(.14, .50), (.30, .42), (.26, .62)], 1),
    ]


    def bricks(rng):
        bw, bh = 96, 44
        img = Image.new("RGB", (WW, HH), (214, 210, 196)); d = ImageDraw.Draw(img)
        for r, y in enumerate(range(0, HH + bh, bh)):
            off = (bw // 2) * (r % 2)
            for x in range(-bw, WW + bw, bw):
                s = int(rng.integers(-14, 15))
                d.rectangle([x + off + 3, y + 3, x + off + bw - 3, y + bh - 3], fill=(224 + s, 220 + s, 206 + s))
                d.line([(x + off + 3, y + 3), (x + off + bw - 3, y + 3)], fill=(240, 238, 228), width=2)
                d.line([(x + off + 3, y + bh - 3), (x + off + bw - 3, y + bh - 3)], fill=(176, 172, 158), width=2)
        arr = np.asarray(img).astype("float32")
        arr += fbm(HH, WW, rng, ((120, 1), (30, .6), (6, .5)))[..., None] * 3.2
        return arr


    def planes(rng):
        flat = Image.new("RGBA", (WW, HH), GRN + (255,)); d = ImageDraw.Draw(flat)
        for c, pts in PLANES: d.polygon(P(pts), fill=c + (255,))
        flat = flat.filter(ImageFilter.GaussianBlur(7))  # painted, slightly soft edges
        return np.asarray(flat.convert("RGB")).astype("float32")


    def stone_tri(scene, c, pts):
        """A flat painted triangle (no outline)."""
        pp = P(pts)
        mask = Image.new("L", scene.size, 0); ImageDraw.Draw(mask).polygon(pp, fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(2))
        scene.paste(Image.new("RGBA", scene.size, c + (255,)), (0, 0), mask)


    def banana(scene, cx, cy, R=300, span=64, thick=118, tilt=-18):
        """An original cartoon banana: a curved yellow crescent with ridges, a stem and a dark tip."""
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        a0 = math.radians(tilt - span / 2 - 90); a1 = math.radians(tilt + span / 2 - 90); n = 60
        outer, inner = [], []
        for i in range(n + 1):
            s = i / n; a = a0 + (a1 - a0) * s; t = math.sin(math.pi * s) ** .7 * thick / 2
            outer.append((cx + math.cos(a) * (R + t * 1.15), cy + math.sin(a) * (R + t * 1.15)))
            inner.append((cx + math.cos(a) * (R - t * .85), cy + math.sin(a) * (R - t * .85)))
        body = outer + inner[::-1]
        # soft shadow
        sh = Image.new("RGBA", scene.size, (0, 0, 0, 0)); ImageDraw.Draw(sh).polygon([(x + 16, y + 22) for x, y in body], fill=(0, 0, 0, 110))
        scene.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
        d.polygon(body, fill=(252, 220, 40, 255), outline=(96, 60, 14, 255), width=6)
        # darker belly and light ridge
        belly = [(ox + (ix - ox) * .55, oy + (iy - oy) * .55) for (ox, oy), (ix, iy) in zip(outer[6:-6], inner[6:-6])]
        d.line(belly, fill=(232, 176, 20, 255), width=14, joint="curve")
        ridge = [(ox + (ix - ox) * .25, oy + (iy - oy) * .25) for (ox, oy), (ix, iy) in zip(outer[6:-6], inner[6:-6])]
        d.line(ridge, fill=(255, 245, 150, 255), width=10, joint="curve")
        for f in (.45, .75):
            d.line([(ox + (ix - ox) * f, oy + (iy - oy) * f) for (ox, oy), (ix, iy) in zip(outer[3:-3], inner[3:-3])], fill=(150, 100, 20, 200), width=3, joint="curve")
        # stem at the start, dark tip at the end
        (sx, sy), (sx2, sy2) = outer[0], inner[0]; mx, my = (sx + sx2) / 2, (sy + sy2) / 2
        ang = a0 + math.pi / 2 * -1
        d.polygon([(mx + math.cos(a0 - .5) * 6 - 18, my - 4), (mx + 22, my - 46), (mx + 44, my - 38), (mx + 20, my + 12)], fill=(110, 80, 24, 255), outline=(60, 38, 8, 255))
        (ex, ey), (ex2, ey2) = outer[-1], inner[-1]; tx, ty = (ex + ex2) / 2, (ey + ey2) / 2
        d.ellipse([tx - 12, ty - 12, tx + 12, ty + 12], fill=(54, 34, 10, 255))
        scene.alpha_composite(lay)


    def grate(scene, cx, cy, w=110, h=70):
        d = ImageDraw.Draw(scene)
        d.rounded_rectangle([cx - w // 2 - 8, cy - h // 2 - 8, cx + w // 2 + 8, cy + h // 2 + 8], radius=8, fill=STONE_HI + (255,))
        d.rectangle([cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2], fill=(10, 12, 12, 255))
        for k in range(-w // 2 + 10, w // 2, 14):
            d.rectangle([cx + k, cy - h // 2 + 4, cx + k + 7, cy + h // 2 - 4], fill=(92, 98, 94, 255)); d.line([(cx + k, cy - h // 2 + 4), (cx + k, cy + h // 2 - 4)], fill=(170, 176, 168, 255), width=1)


    def chalk(scene, rng):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (0, 0, 0, 120), 5)
        sh = lay.filter(ImageFilter.GaussianBlur(3)); scene.alpha_composite(sh, (3, 4))
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (252, 252, 248, 255), 3)
        # worn-chalk gaps
        m = Image.new("L", scene.size, 255); md = ImageDraw.Draw(m)
        for _ in range(260):
            x, y = rng.integers(0, WW), rng.integers(0, HH); md.ellipse([x, y, x + rng.integers(4, 12), y + rng.integers(4, 12)], fill=int(rng.integers(0, 140)))
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), m)); scene.alpha_composite(lay)


    def cubism_scene(rng):
        base = bricks(rng) * (planes(rng) / 255.0) * 1.05 + 8
        # slight top-left to bottom-right painted gradient and wall grime
        yy, xx = np.mgrid[0:HH, 0:WW].astype("float32")
        base *= (1.06 - .14 * (xx / WW + yy / HH) / 2)[..., None]
        base *= (1 + fbm(HH, WW, rng, ((260, 1), (60, .5))) * .02)[..., None]
        scene = rgb(base)
        for c, pts, _ in TRIS: stone_tri(scene, c, pts)
        # bricks show faintly through the triangles too
        br = rgb(bricks(rng)); br.putalpha(34); scene.alpha_composite(br)
        for (x, y) in ((.62, .08), (.30, .94)): grate(scene, int(x * WW), int(y * HH))
        banana(scene, int(.30 * WW), int(.30 * HH) + 260)
        return scene


    def frame(bg, rng):
        header(bg, (66, 72, 70), (40, 44, 42))
        d = ImageDraw.Draw(bg)
        # the top band: the same wall, painted in angular colour blocks
        blocks = [(0, YEL), (170, ORA), (330, GRN), (520, BLU), (690, YEL), (840, GRN), (1010, ORA), (1150, BLU)]
        for i, (x, c) in enumerate(blocks):
            x1 = blocks[i + 1][0] if i + 1 < len(blocks) else PW
            d.polygon([(x, 0), (x1 + 40, 0), (x1, PY0 - 14), (x - 40, PY0 - 14)], fill=c)
            shade = tuple(int(v * .78) for v in c)
            d.polygon([(x - 40, PY0 - 14), (x1, PY0 - 14), (x1 + 6, PY0 - 6), (x - 34, PY0 - 6)], fill=shade)
        for y in range(0, PY0 - 14, 22):  # brick lines over the band
            d.line([(0, y), (PW, y)], fill=(0, 0, 0, 60), width=1)
            for x in range((y // 22 % 2) * 30, PW, 60): d.line([(x, y), (x, y + 22)], fill=(0, 0, 0, 60), width=1)
        d.rectangle([0, PY0 - 6, PW, PY0 - 1], fill=STONE_LO); d.rectangle([0, PY0 - 6, PW, PY0 - 4], fill=STONE_HI)
        # left and right walls: stone with a brick course
        for x0, x1 in ((0, PX0), (PX1, PW)):
            d.rectangle([x0, PY0, x1, PY1], fill=STONE)
            for y in range(PY0, PY1, 22):
                d.line([(x0, y), (x1, y)], fill=STONE_LO, width=1)
                d.line([(x0 + (12 if (y // 22) % 2 else 0) + 6, y), (x0 + (12 if (y // 22) % 2 else 0) + 6, y + 22)], fill=STONE_LO, width=1)
            d.line([(x1 if x0 == 0 else x0, PY0), (x1 if x0 == 0 else x0, PY1)], fill=STONE_HI, width=2)
        # bottom: low stone kerb with painted triangles
        d.rectangle([0, PY1, PW, PH], fill=STONE_LO)
        for x in range(0, PW, 64):
            c = (YEL, ORA, GRN, BLU)[(x // 64) % 4]
            d.polygon([(x + 4, PH - 3), (x + 32, PY1 + 5), (x + 60, PH - 3)], fill=c, outline=STONE_LO)
        d.rectangle([0, PY1, PW, PY1 + 3], fill=STONE_HI)


    def cubism_detail(bg):
        rng = np.random.default_rng(6)
        scene = cubism_scene(rng)
        chalk(scene, rng)
        vignette(scene, .28)
        frame(bg, rng)
        finish(bg, scene)
        flat_top(bg, (40, 44, 42))
        goals(bg, (200, 204, 196, 255), (240, 240, 236, 120), alpha=100, fill=(20, 22, 22))
        return bg

    return cubism_detail



# ====================================================================================================
def make_bergamo():
    """The Bergamo arena skin - nerazzurri blue/black striped pitch, floodlit, Venetian-wall arches and a blue/black stand. No crest, no words."""
    BLUE, BLUE_D, BLACK = (18, 96, 176), (12, 68, 134), (14, 16, 20)
    WHITE = (246, 248, 252)


    def turf(rng):
        n = 14
        m = stripes_mask(WW, HH, n)[..., None]
        base = tint((HH, WW), BLUE) * (1 - m) + tint((HH, WW), (20, 24, 30)) * m
        fib = np.asarray(Image.fromarray(rng.standard_normal((HH // 3, WW // 24)).astype("float32")).resize((WW, HH), Image.BICUBIC))
        base += fib[..., None] * np.array([2.6, 3.2, 4.0], dtype="float32") * 1.3
        base += rng.standard_normal((HH, WW, 1)).astype("float32") * 2.0
        base += fbm(HH, WW, rng, ((300, 1), (80, .5), (20, .3)))[..., None] * np.array([2, 3, 4], dtype="float32")
        # each stripe lit a little from one side, like a freshly mown pitch
        xx = (np.arange(WW) % (WW / n)) / (WW / n)
        base *= (.94 + .12 * np.abs(xx - .5))[None, :, None]
        img = rgb(base)
        # diamond mow pattern inside both penalty areas
        lay = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for side in (0, 1):
            x = PX0 if side == 0 else PX1; sg = 1 if side == 0 else -1
            ax0, ay0 = sc(min(x, x + sg * 120), CY - 152); ax1, ay1 = sc(max(x, x + sg * 120), CY + 152)
            for gx in range(int(ax0), int(ax1), 38):
                for gy in range(int(ay0), int(ay1), 38):
                    if ((gx - int(ax0)) // 38 + (gy - int(ay0)) // 38) % 2: d.rectangle([gx, gy, min(gx + 38, int(ax1)) - 2, min(gy + 38, int(ay1)) - 2], fill=(255, 255, 255, 24))  # clipped to the box
        img.alpha_composite(lay)
        return img


    def lighting(scene, rng):
        for fx in (.14, .5, .86):
            light_pool(scene, WW * fx, HH * .02, WW * .26, HH * .72, (190, 222, 255), .55, 1.5)
        light_pool(scene, WW * .5, HH * .5, WW * .5, HH * .55, (150, 200, 255), .14, 2)


    def chalk(scene, rng):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (0, 0, 0, 110), 5)
        scene.alpha_composite(lay.filter(ImageFilter.GaussianBlur(2)), (2, 3))
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, WHITE + (255,), 3)
        m = Image.new("L", scene.size, 255); md = ImageDraw.Draw(m)
        for _ in range(180):
            x, y = rng.integers(0, WW), rng.integers(0, HH); md.ellipse([x, y, x + rng.integers(3, 9), y + rng.integers(3, 9)], fill=int(rng.integers(40, 170)))
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), m)); scene.alpha_composite(lay)


    def medallion(scene):
        """The Clubs Dex logo (the user's own, wreath removed) in the centre circle."""
        cx, cy = sc(PW / 2, CY)
        logo = load_logo()
        dia = 74 * 2 * K
        logo = logo.resize((dia, dia), Image.LANCZOS)
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); lay.paste(logo, (int(cx - dia / 2), int(cy - dia / 2)), logo)
        sh = lay.filter(ImageFilter.GaussianBlur(9)); sh.putalpha(sh.getchannel("A").point(lambda v: int(v * .55)))
        scene.alpha_composite(sh, (0, 8)); scene.alpha_composite(lay)


    def crowd(bg, rng):
        d = ImageDraw.Draw(bg)
        for y in range(0, PY0):
            t = y / PY0; d.line([(0, y), (PW, y)], fill=(int(10 + 10 * t), int(16 + 20 * t), int(28 + 30 * t)))
        for row, y in enumerate(range(8, PY0 - 8, 12)):  # seated rows, blue / black / white
            for x in range(-6 + (row % 2) * 7, PW, 14):
                c = ((14, 16, 22), (18, 96, 176), (20, 22, 30), (12, 60, 120), (232, 238, 248))[int(rng.integers(0, 5)) if rng.random() < .8 else 1]
                d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(222, 178, 150) if rng.random() < .12 else c)
                d.rectangle([x - 5, y + 4, x + 5, y + 9], fill=c)
        # long scarves held up in the stand
        for base_y, ph in ((46, 0),):
            pts = [(x, base_y + math.sin(x / 90 + ph) * 3) for x in range(0, PW + 20, 20)]
            for off, col in ((0, BLACK), (5, (18, 96, 176)), (10, BLACK)):
                d.line([(x, y + off) for x, y in pts], fill=col, width=5)
        # wall-lamps shining down
        for x in range(80, PW, 240):
            d.rounded_rectangle([x - 40, 2, x + 40, 8], radius=3, fill=(230, 244, 255))
        glow = Image.new("RGBA", bg.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
        for x in range(80, PW, 240): gd.polygon([(x - 40, 6), (x + 40, 6), (x + 120, PY0), (x - 120, PY0)], fill=(200, 230, 255, 30))
        bg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(8)))
        d = ImageDraw.Draw(bg)
        d.rectangle([0, PY0 - 8, PW, PY0 - 1], fill=(8, 10, 14)); d.rectangle([0, PY0 - 8, PW, PY0 - 6], fill=BLUE)
        d.rectangle([0, PY0 - 5, PW, PY0 - 4], fill=WHITE)



    def skyline_mask(w, h, s, seed=2):
        """Citta Alta (original silhouette, units 0..1000 wide): hill, battlemented walls, a tall civic-style tower, a domed church, a chapel, an arcaded hall, houses and cypresses. Returns an L mask w x h, baseline at the bottom."""
        r = random.Random(seed)
        m = Image.new("L", (w, h), 0); d = ImageDraw.Draw(m)
        base = h - 1
        def X(u): return u * s
        def Y(u): return base - u * s
        def hill(u): return 8 * math.sin(math.pi * u / 1000) + 4
        # hill
        d.polygon([(X(u), Y(hill(u))) for u in range(0, 1001, 10)] + [(X(1000), base + 2), (X(0), base + 2)], fill=255)
        # houses in rows
        u = 0
        while u < 1000:
            bw = r.randint(18, 34); bh = r.randint(14, 34) + 8 * math.sin(math.pi * u / 1000)
            roof = r.choice((0, 1, 1, 2)); yb = hill(u) - 2
            d.rectangle([X(u), Y(yb + bh), X(u + bw), Y(yb)], fill=255)
            if roof == 1: d.polygon([(X(u - 2), Y(yb + bh)), (X(u + bw / 2), Y(yb + bh + bw * .35)), (X(u + bw + 2), Y(yb + bh))], fill=255)
            elif roof == 2: d.polygon([(X(u - 2), Y(yb + bh)), (X(u + bw * .3), Y(yb + bh + 8)), (X(u + bw * .7), Y(yb + bh + 8)), (X(u + bw + 2), Y(yb + bh))], fill=255)
            u += bw + r.randint(-3, 4)
        # battlemented wall along the front
        d.rectangle([X(0), Y(hill(500) + 20), X(1000), Y(0)], fill=0) if False else None
        for u in range(0, 1000, 11):
            d.rectangle([X(u), Y(hill(u) + 16), X(u + 6), Y(hill(u) + 10)], fill=255)
        d.polygon([(X(u), Y(hill(u) + 10)) for u in range(0, 1001, 10)] + [(X(1000), base + 2), (X(0), base + 2)], fill=255)
        # round bastions
        for u0 in (120, 760, 900):
            d.rectangle([X(u0), Y(hill(u0) + 34), X(u0 + 26), Y(hill(u0))], fill=255)
            for k in range(3): d.rectangle([X(u0 + k * 10), Y(hill(u0) + 40), X(u0 + k * 10 + 6), Y(hill(u0) + 34)], fill=255)
        # arcaded hall (low, wide, roof with a small turret)
        u0 = 200; yb = hill(u0)
        d.rectangle([X(u0), Y(yb + 44), X(u0 + 90), Y(yb)], fill=255); d.polygon([(X(u0 - 3), Y(yb + 44)), (X(u0 + 45), Y(yb + 62)), (X(u0 + 93), Y(yb + 44))], fill=255)
        d.rectangle([X(u0 + 40), Y(yb + 74), X(u0 + 50), Y(yb + 60)], fill=255)
        # the tall tower
        u0 = 310; yb = hill(u0)
        d.rectangle([X(u0), Y(yb + 100), X(u0 + 24), Y(yb)], fill=255)
        d.rectangle([X(u0 - 4), Y(yb + 108), X(u0 + 28), Y(yb + 100)], fill=255)
        for k in range(4): d.rectangle([X(u0 - 4 + k * 9), Y(yb + 114), X(u0 - 4 + k * 9 + 5), Y(yb + 108)], fill=255)
        d.polygon([(X(u0 + 2), Y(yb + 114)), (X(u0 + 12), Y(yb + 130)), (X(u0 + 22), Y(yb + 114))], fill=255)
        # domed church with a side bell tower
        u0 = 430; yb = hill(u0)
        d.rectangle([X(u0), Y(yb + 52), X(u0 + 120), Y(yb)], fill=255)
        d.polygon([(X(u0 - 4), Y(yb + 52)), (X(u0 + 60), Y(yb + 66)), (X(u0 + 124), Y(yb + 52))], fill=255)
        d.rectangle([X(u0 + 42), Y(yb + 78), X(u0 + 78), Y(yb + 60)], fill=255)  # drum
        d.pieslice([X(u0 + 40), Y(yb + 100), X(u0 + 80), Y(yb + 60)], 180, 360, fill=255)
        d.rectangle([X(u0 + 58), Y(yb + 116), X(u0 + 62), Y(yb + 98)], fill=255)  # lantern
        d.polygon([(X(u0 + 55), Y(yb + 116)), (X(u0 + 60), Y(yb + 126)), (X(u0 + 65), Y(yb + 116))], fill=255)
        d.rectangle([X(u0 + 126), Y(yb + 86), X(u0 + 144), Y(yb)], fill=255); d.polygon([(X(u0 + 124), Y(yb + 86)), (X(u0 + 135), Y(yb + 106)), (X(u0 + 146), Y(yb + 86))], fill=255)
        # small domed chapel
        u0 = 600; yb = hill(u0)
        d.rectangle([X(u0), Y(yb + 40), X(u0 + 50), Y(yb)], fill=255); d.pieslice([X(u0 + 12), Y(yb + 66), X(u0 + 38), Y(yb + 40)], 180, 360, fill=255)
        d.polygon([(X(u0 - 2), Y(yb + 40)), (X(u0 + 25), Y(yb + 48)), (X(u0 + 52), Y(yb + 40))], fill=255)
        # cypress trees
        for u0 in (60, 170, 380, 660, 700, 850, 940):
            yb = hill(u0); hh = r.randint(34, 52)
            d.ellipse([X(u0 - 5), Y(yb + hh), X(u0 + 5), Y(yb)], fill=255)
        return m


    def outline_of(mask, t=2):
        big = mask.filter(ImageFilter.MaxFilter(t * 2 + 1))
        return ImageChops.subtract(big, mask)


    def skyline_outline(scene):
        """A faint white outline of the old town across the bottom of the pitch."""
        w, h = WW, int(HH * .26)
        m = skyline_mask(w, h, w / 1000.0)
        ol = outline_of(m, 2)
        lay = Image.new("RGBA", (w, h), (235, 244, 255, 0)); lay.putalpha(ol.point(lambda v: int(v * .62)))
        tmp = Image.new("RGBA", scene.size, (0, 0, 0, 0)); tmp.paste(lay, (0, HH - h - 4)); scene.alpha_composite(tmp)


    def skyline_strip(bg, rng):
        """The strip under the pitch: night sky, the old town in silhouette with lit windows."""
        d = ImageDraw.Draw(bg)
        for y in range(PY1, PH):
            t = (y - PY1) / (PH - PY1); d.line([(0, y), (PW, y)], fill=(int(12 + 20 * t), int(24 + 26 * t), int(52 + 36 * t)))
        for _ in range(40): d.point((rng.randint(0, PW), rng.randint(PY1 + 2, PY1 + 14)), fill=(220, 232, 255))
        hh = PH - PY1 - 4; wd = 320
        m = skyline_mask(wd, hh, wd / 1000.0, seed=5)
        for k in range(4):
            layer = Image.new("RGBA", (wd, hh), (8, 12, 22, 255)); layer.putalpha(m)
            bg.alpha_composite(layer, (k * wd, PY1 + 4))
            ma = np.asarray(m)
            ys, xs = np.nonzero(ma > 200)
            for i in rng.sample(range(len(xs)), min(60, len(xs))):
                x, y = int(xs[i]), int(ys[i])
                if 3 < y < hh - 3: bg.putpixel((k * wd + x, PY1 + 4 + y), (255, 206, 120, 255))
        d.rectangle([0, PY1, PW, PY1 + 3], fill=WHITE)


    def walls_and_boards(bg, rng):
        d = ImageDraw.Draw(bg)
        # side advertising boards in blue / black chevrons (no text)
        for x0, x1 in ((0, PX0), (PX1, PW)):
            d.rectangle([x0, PY0, x1, PY1], fill=BLACK)
            for y in range(PY0, PY1, 28):
                c = BLUE if (y // 28) % 2 else (240, 244, 250)
                d.polygon([(x0 + 3, y + 4), (x1 - 3, y + 14), (x1 - 3, y + 24), (x0 + 3, y + 14)], fill=c)
        skyline_strip(bg, random.Random(4))


    def bergamo_detail(bg):
        rng = np.random.default_rng(3)
        scene = turf(rng)
        lighting(scene, rng)
        skyline_outline(scene)
        chalk(scene, rng)
        medallion(scene)
        vignette(scene, .38)
        crowd(bg, np.random.default_rng(9))
        finish(bg, scene)
        walls_and_boards(bg, rng)
        flat_top(bg, (10, 16, 28))
        goals(bg, (240, 244, 250, 255), (210, 224, 244, 130), alpha=110, fill=(6, 10, 18))
        return bg

    return bergamo_detail



# ====================================================================================================
def make_futsal():
    """The Futsal Court arena skin - varnished maple parquet under gym lights, painted boxes, worn lines, shoe scuffs, padded walls. No words."""
    BLUE_P, ORANGE_P = (22, 96, 204), (232, 116, 30)


    def parquet(rng):
        pw = 38  # plank width in scene px
        base = np.zeros((HH, WW, 3), dtype="float32")
        for r in range(0, HH // pw + 2):
            x = -int(rng.integers(0, 400))
            while x < WW:
                ln = int(rng.integers(380, 760)); shade = rng.normal(0, 9); warm = rng.normal(0, 4)
                c = np.array([212 + shade + warm, 154 + shade, 90 + shade * .7 - warm], dtype="float32")
                base[r * pw:(r + 1) * pw, max(0, x):min(WW, x + ln)] = c
                x += ln
        # long, fine grain running along the planks
        for cell, amp in ((10, 5.0), (3, 3.2)):
            g = np.asarray(Image.fromarray(rng.standard_normal((HH // cell + 1, WW // (cell * 28) + 2)).astype("float32")).resize((WW, HH), Image.BICUBIC))
            base += g[..., None] * amp * np.array([1.0, .85, .6], dtype="float32")
        base += fbm(HH, WW, rng, ((400, 1), (120, .5)))[..., None] * np.array([3.5, 2.8, 2.0], dtype="float32")
        img = rgb(base)
        d = ImageDraw.Draw(img)
        for r in range(0, HH // pw + 2):  # seams between planks
            d.line([(0, r * pw), (WW, r * pw)], fill=(96, 58, 28, 255), width=2)
            d.line([(0, r * pw + 2), (WW, r * pw + 2)], fill=(238, 190, 128, 120), width=1)
        # end joints
        rr = random.Random(7)
        for r in range(0, HH // pw + 2):
            x = -rr.randint(0, 400)
            while x < WW:
                ln = rr.randint(380, 760); x += ln
                if 0 < x < WW: d.line([(x, r * pw), (x, (r + 1) * pw)], fill=(96, 58, 28, 255), width=2)
        return img


    def paint(scene):
        """Painted zones: both penalty areas blue, the small boxes orange, a ring at the centre. The wood shows through the paint."""
        B = Blend(scene); d = B.d
        for side in (0, 1):
            x = PX0 if side == 0 else PX1; sg = 1 if side == 0 else -1
            a = [sc(min(x, x + sg * 120), CY - 152), sc(max(x, x + sg * 120), CY + 152)]
            b = [sc(min(x, x + sg * 44), CY - 72), sc(max(x, x + sg * 44), CY + 72)]
            d.rectangle(a, fill=BLUE_P + (205,))
            d.rectangle(b, fill=ORANGE_P + (215,))
        cx, cy = sc(PW / 2, CY)
        r = 76 * K
        d.ellipse([cx - r - 18, cy - r - 18, cx + r + 18, cy + r + 18], fill=BLUE_P + (140,))
        d.ellipse([cx - r + 10, cy - r + 10, cx + r - 10, cy + r - 10], fill=(0, 0, 0, 0))
        B.flush()
        # scuffed paint: wood speckles through
        sp = Image.new("L", scene.size, 0); sd = ImageDraw.Draw(sp)
        rng = np.random.default_rng(2)
        for _ in range(1500):
            x, y = int(rng.integers(0, WW)), int(rng.integers(0, HH)); l = int(rng.integers(6, 30)); a = rng.uniform(-.5, .5)
            sd.line([(x, y), (x + math.cos(a) * l, y + math.sin(a) * l)], fill=int(rng.integers(30, 110)), width=2)


    def gym_light(scene, rng):
        """Overhead gym lights: only soft warm pools of light on the varnish (no light bars)."""
        for fx in (.14, .38, .62, .86):
            for fy in (.22, .78):
                light_pool(scene, WW * fx, HH * fy, WW * .2, HH * .36, (255, 240, 200), .34, 1.6)
        for _ in range(12):  # broad glossy sheen
            x = int(rng.integers(0, WW)); w = int(rng.integers(30, 120)); a = int(rng.integers(6, 14))
            st = Image.new("RGBA", scene.size, (0, 0, 0, 0)); ImageDraw.Draw(st).rectangle([x, 0, x + w, HH], fill=(255, 255, 255, a)); scene.alpha_composite(st.filter(ImageFilter.GaussianBlur(24)))


    def skid(layer_d, x, y, ang, length, curve, width, a0, rng):
        """One black rubber skid: starts heavy, fades and thins as it goes, bending a little."""
        pts = []
        for i in range(int(length // 6)):
            pts.append((x, y)); ang += curve + rng.normal(0, .01); x += math.cos(ang) * 6; y += math.sin(ang) * 6
        n = len(pts)
        for i in range(n - 1):
            t = i / max(1, n - 1)
            layer_d.line([pts[i], pts[i + 1]], fill=(8, 6, 6, int(a0 * (1 - t) ** .7)), width=max(1, int(width * (1 - .55 * t))))


    def wear(scene, rng):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        # long black skid marks, in pairs like a trainer sliding or a turning trolley, plus single scuffs
        for _ in range(20):
            x, y = rng.uniform(80, WW - 80), rng.uniform(80, HH - 80); ang = rng.uniform(0, 6.28); L = rng.uniform(180, 520); cv = rng.normal(0, .004)
            w = int(rng.integers(8, 14)); a0 = int(rng.integers(150, 225)); off = rng.uniform(16, 24)
            nx, ny = -math.sin(ang), math.cos(ang)
            skid(d, x, y, ang, L, cv, w, a0, rng)
            if rng.random() < .6: skid(d, x + nx * off, y + ny * off, ang, L * rng.uniform(.8, 1.0), cv, w, a0 * .9, rng)
        for _ in range(40):  # short squeak marks and heel drags
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); skid(d, x, y, rng.uniform(0, 6.28), rng.uniform(40, 120), rng.normal(0, .03), int(rng.integers(4, 8)), int(rng.integers(90, 170)), rng)
        for _ in range(26):  # ball marks: dark smudges with a pale ring of dust
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); r = rng.uniform(10, 24)
            d.ellipse([x - r, y - r * .8, x + r, y + r * .8], fill=(30, 20, 14, int(rng.integers(40, 90))))
        scene.alpha_composite(lay.filter(ImageFilter.GaussianBlur(1.4)))
        B = Blend(scene); bd = B.d
        # coloured gaffer tape laid across the floor (taped-down cable and old court marks)
        for (x0, y0, x1, y1, col) in ((.18, .03, .18, .30, (240, 220, 40)), (.70, .70, .70, .97, (240, 220, 40)), (.52, .06, .62, .06, (220, 60, 50))):
            bd.rectangle([x0 * WW - 7, y0 * HH, x1 * WW + 7, y1 * HH] if x0 == x1 else [x0 * WW, y0 * HH - 7, x1 * WW, y1 * HH + 7], fill=col + (235,))
            if x0 == x1: bd.line([(x0 * WW - 4, y0 * HH), (x0 * WW - 4, y1 * HH)], fill=(255, 255, 255, 110), width=2)
        # a patched board, a water-stain and sticky residue rings
        for _ in range(7):
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); r = rng.uniform(26, 60)
            bd.ellipse([x - r, y - r * .8, x + r, y + r * .8], outline=(120, 80, 40, 60), width=3); bd.ellipse([x - r * .6, y - r * .5, x + r * .6, y + r * .5], fill=(150, 100, 50, 28))
        for _ in range(18):  # chipped paint flakes near the painted boxes and lines are done by the line wear; here: dents
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); bd.ellipse([x - 4, y - 3, x + 4, y + 3], fill=(70, 40, 18, 150)); bd.ellipse([x - 3, y - 3, x, y], fill=(255, 220, 170, 110))
        for _ in range(340):  # fine dust and scratches in the varnish
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); l = rng.uniform(10, 50); a = rng.uniform(-.25, .25)
            bd.line([(x, y), (x + math.cos(a) * l, y + math.sin(a) * l)], fill=(255, 238, 205, int(rng.integers(26, 60))), width=1)
        B.flush()


    def lines(scene, rng):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (0, 0, 0, 120), 8)
        scene.alpha_composite(lay.filter(ImageFilter.GaussianBlur(3)), (3, 4))
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, (250, 250, 246, 255), 4)
        # dark inner trim so the white reads on the blue paint
        m = Image.new("L", scene.size, 255); md = ImageDraw.Draw(m)
        for _ in range(220):
            x, y = int(rng.integers(0, WW)), int(rng.integers(0, HH)); md.ellipse([x, y, x + int(rng.integers(5, 14)), y + int(rng.integers(5, 14))], fill=int(rng.integers(60, 170)))
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), m)); scene.alpha_composite(lay)


    def frame(bg, rng):
        d = ImageDraw.Draw(bg)
        flat_top(bg, (30, 22, 18))
        d.rectangle([0, PY0 - 8, PW, PY0 - 1], fill=(92, 58, 30)); d.rectangle([0, PY0 - 8, PW, PY0 - 6], fill=(236, 190, 120))
        # padded walls at the sides: blue panels, white seams and a top rail
        for x0, x1 in ((0, PX0), (PX1, PW)):
            d.rectangle([x0, PY0, x1, PY1], fill=(20, 52, 108))
            for y in range(PY0, PY1, 46):
                d.rounded_rectangle([x0 + 2, y + 3, x1 - 2, y + 43], radius=5, fill=(30, 78, 156), outline=(10, 28, 64))
                d.line([(x0 + 4, y + 8), (x1 - 4, y + 8)], fill=(80, 132, 210), width=2)
            d.line([(x0, PY0), (x0, PY1)] if x0 else [(x1, PY0), (x1, PY1)], fill=(240, 240, 236), width=2)
        # bottom: the padded wall with a pale rail and benches' dark shadow
        d.rectangle([0, PY1, PW, PH], fill=(20, 52, 108))
        for x in range(0, PW, 80):
            d.rounded_rectangle([x + 3, PY1 + 6, x + 77, PH - 3], radius=5, fill=(30, 78, 156), outline=(10, 28, 64))
        d.rectangle([0, PY1, PW, PY1 + 4], fill=(240, 240, 236))


    def futsal_detail(bg):
        rng = np.random.default_rng(14)
        scene = parquet(rng)
        paint(scene)
        wear(scene, rng)
        gym_light(scene, rng)
        lines(scene, rng)
        vignette(scene, .34)
        finish(bg, scene)
        frame(bg, rng)
        goals(bg, (246, 246, 240, 255), (250, 250, 246, 130), alpha=90, fill=(30, 22, 18))
        return bg

    return futsal_detail



# ====================================================================================================
def make_aurora():
    """The Aurora Cave arena skin - a frozen cave floor of deep blue ice with fractures, aurora light spilling on it, frost and glowing crystals. No words."""
    GREEN, VIOLET, CYAN = (70, 255, 170), (170, 90, 255), (120, 230, 255)


    def ice(rng):
        n1 = fbm(HH, WW, rng, ((420, 1), (160, .6), (60, .25)))
        base = tint((HH, WW), (16, 62, 104))
        base += n1[..., None] * np.array([4, 8, 10], dtype="float32")
        # thick ice plates: a coarse Voronoi, each plate a touch lighter or darker, with bright bevelled edges
        h, w = HH // 6, WW // 6
        pts = np.stack([rng.uniform(0, w, 70), rng.uniform(0, h, 70)], 1)
        yy, xx = np.mgrid[0:h, 0:w].astype("float32")
        d2 = (xx[..., None] - pts[:, 0]) ** 2 + (yy[..., None] - pts[:, 1]) ** 2
        idx = d2.argmin(-1); srt = np.sort(d2, -1); edge = np.sqrt(srt[..., 1]) - np.sqrt(srt[..., 0])
        shade = rng.normal(0, 7, 70).astype("float32")[idx]
        shade = np.asarray(Image.fromarray(shade).resize((WW, HH), Image.BILINEAR))
        edge = np.asarray(Image.fromarray(edge.astype("float32")).resize((WW, HH), Image.BICUBIC))
        base += shade[..., None] * np.array([.8, 1.2, 1.4], dtype="float32")
        rim = np.clip(1 - edge / 1.5, 0, 1)
        base += rim[..., None] * np.array([16, 30, 38], dtype="float32")
        img = rgb(base)
        # cloudy white ice, soft
        cl = np.clip(fbm(HH // 4, WW // 4, rng, ((60, 1), (20, .5))), .2, None) - .2
        cm = Image.fromarray(np.clip(cl * 90, 0, 110).astype("uint8"), "L").resize((WW, HH), Image.BICUBIC).filter(ImageFilter.GaussianBlur(8))
        lay = Image.new("RGBA", img.size, (220, 244, 255, 0)); lay.putalpha(cm)
        img.alpha_composite(lay)
        return img


    def crack(d, x, y, ang, length, depth, rng, w):
        pts = [(x, y)]
        steps = int(length // 18)
        for i in range(steps):
            ang += rng.normal(0, .22); x += math.cos(ang) * 18; y += math.sin(ang) * 18; pts.append((x, y))
            if depth > 0 and rng.random() < .07:
                crack(d, x, y, ang + rng.choice((-1, 1)) * rng.uniform(.5, 1.1), length * rng.uniform(.25, .55), depth - 1, rng, max(1, w - 1))
        d.line(pts, fill=(4, 24, 50, 120), width=w + 2, joint="curve")
        d.line(pts, fill=(190, 240, 255, 150), width=max(1, w - 1), joint="curve")
        d.line([(px - 2, py - 2) for px, py in pts], fill=(255, 255, 255, 120), width=1, joint="curve")


    def fractures(scene, rng):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for _ in range(5):
            crack(d, rng.uniform(0, WW), rng.uniform(0, HH), rng.uniform(0, 6.28), rng.uniform(500, 1000), 2, rng, 3)
        for _ in range(12):
            crack(d, rng.uniform(0, WW), rng.uniform(0, HH), rng.uniform(0, 6.28), rng.uniform(120, 300), 1, rng, 2)
        scene.alpha_composite(lay)


    def bubbles(scene, rng):
        B = Blend(scene); d = B.d
        for _ in range(170):
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); r = rng.uniform(4, 22)
            d.ellipse([x - r, y - r, x + r, y + r], outline=(170, 235, 255, int(rng.integers(40, 110))), width=2)
            d.ellipse([x - r * .45, y - r * .55, x - r * .1, y - r * .2], fill=(255, 255, 255, int(rng.integers(60, 140))))
        B.flush()


    def aurora(scene, rng):
        """Ribbons of light across the floor: a full rainbow set (red to violet) plus fainter green and violet curtains."""
        RAIN = ((255, 70, 110), (255, 150, 60), (250, 235, 80), (80, 255, 150), (70, 220, 255), (90, 130, 255), (190, 100, 255), (255, 110, 220))
        lam = 620; ph = rng.uniform(0, 6.28); A = 170
        for i, col in enumerate(RAIN):
            lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
            y0 = HH * .04 + i * 118
            pts = [(x, y0 + math.sin(x / lam + ph + i * .12) * A + (x / WW) * 200) for x in range(-40, WW + 80, 24)]
            d.line(pts, fill=col + (84,), width=120, joint="curve")
            scene.alpha_composite(lay.filter(ImageFilter.GaussianBlur(40)))
        for k, (col, a) in enumerate(((GREEN, 90), (VIOLET, 76))):
            lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
            y0 = HH * (.55 + k * .28); l2 = rng.uniform(380, 700); p2 = rng.uniform(0, 6.28)
            d.line([(x, y0 + math.sin(x / l2 + p2) * 130) for x in range(-40, WW + 80, 24)], fill=col + (a,), width=150, joint="curve")
            scene.alpha_composite(lay.filter(ImageFilter.GaussianBlur(60)))
        # light rays standing up along the rainbow
        rl = Image.new("RGBA", scene.size, (0, 0, 0, 0)); rd = ImageDraw.Draw(rl)
        for x in range(0, WW, 12):
            for i in (1, 4, 6):
                col = RAIN[i]; yy = HH * .04 + i * 118 + math.sin(x / lam + ph + i * .12) * A + (x / WW) * 200
                h = rng.uniform(40, 170); rd.line([(x, yy - h), (x, yy + h * .25)], fill=col + (int(rng.integers(10, 26)),), width=int(rng.integers(3, 8)))
        scene.alpha_composite(rl.filter(ImageFilter.GaussianBlur(4)))


    def frost(scene, rng):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        # snow drifts hugging the edges and corners
        for _ in range(90):
            side = rng.integers(0, 4)
            if side == 0: x, y = rng.uniform(0, WW), rng.uniform(0, 60)
            elif side == 1: x, y = rng.uniform(0, WW), HH - rng.uniform(0, 60)
            elif side == 2: x, y = rng.uniform(0, 60), rng.uniform(0, HH)
            else: x, y = WW - rng.uniform(0, 60), rng.uniform(0, HH)
            r = rng.uniform(30, 110); d.ellipse([x - r, y - r * .6, x + r, y + r * .6], fill=(226, 244, 255, int(rng.integers(20, 60))))
        scene.alpha_composite(lay.filter(ImageFilter.GaussianBlur(26)))
        # frost ferns: little branching feather shapes
        B = Blend(scene); d = B.d
        def fern(x, y, ang, L, depth):
            x2, y2 = x + math.cos(ang) * L, y + math.sin(ang) * L
            d.line([(x, y), (x2, y2)], fill=(220, 244, 255, 150), width=2)
            if depth > 0:
                for t in (.35, .6, .85):
                    bx, by = x + (x2 - x) * t, y + (y2 - y) * t
                    for s in (-1, 1): fern(bx, by, ang + s * .85, L * .38, depth - 1)
        for _ in range(26):
            corner = rng.integers(0, 4); x = rng.uniform(0, 200) + (WW - 200 if corner % 2 else 0); y = rng.uniform(0, 160) + (HH - 160 if corner > 1 else 0)
            fern(x, y, rng.uniform(0, 6.28), rng.uniform(50, 100), 3)
        B.flush()


    def sparkles(scene, rng):
        B = Blend(scene); d = B.d
        for _ in range(60):
            x, y = rng.uniform(0, WW), rng.uniform(0, HH); r = rng.uniform(4, 14); a = int(rng.integers(100, 230))
            d.line([(x - r, y), (x + r, y)], fill=(255, 255, 255, a), width=2); d.line([(x, y - r), (x, y + r)], fill=(255, 255, 255, a), width=2)
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255, 255))
        B.flush()


    def crystal_cluster(img, x, y, size, rng, flip=False, col=CYAN, n=None):
        """Hexagonal ice crystals growing from a point: three shaded faces, a bright edge, a pointed tip and a glow."""
        sg = -1 if flip else 1
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
        lay = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        n = n or int(rng.integers(5, 8))
        order = sorted(range(n), key=lambda i: -abs(i - n / 2))
        for i in order:
            k = 1 - abs(i - n / 2) / n
            h = size * (.45 + .6 * k) * rng.uniform(.85, 1.1); w = h * rng.uniform(.11, .15)
            ang = (i - n / 2) * .16; ca, sa = math.sin(ang), math.cos(ang)
            bx = x + (i - n / 2) * size * .13; by = y
            def Q(u, v): return (bx + u * math.cos(ang) + math.sin(ang) * v * sg * -1, by + sg * v * math.cos(ang) - sg * 0)
            base_l, base_r = Q(-w / 2, 0), Q(w / 2, 0)
            sh_l, sh_r = Q(-w / 2, -h * .78), Q(w / 2, -h * .78)
            tip = Q(0, -h); mid_l, mid_r = Q(-w / 6, -h * .78), Q(w / 6, -h * .78)
            # (v negative = up for sg=+1) mirror about the base for hanging crystals
            gd.polygon([base_l, sh_l, tip, sh_r, base_r], fill=col + (230,))
            d.polygon([base_l, sh_l, mid_l, (mid_l[0], base_l[1])], fill=(int(col[0] * .5 + 30), int(col[1] * .5 + 80), 235, 245))
            d.polygon([(mid_l[0], base_l[1]), mid_l, mid_r, (mid_r[0], base_r[1])], fill=(int(col[0] * .6 + 70), int(col[1] * .5 + 110), 255, 245))
            d.polygon([(mid_r[0], base_r[1]), mid_r, sh_r, base_r], fill=(int(col[0] * .3 + 10), int(col[1] * .4 + 50), 200, 245))
            d.polygon([sh_l, tip, mid_l], fill=(200, 240, 255, 255)); d.polygon([mid_l, tip, mid_r], fill=(250, 255, 255, 255)); d.polygon([mid_r, tip, sh_r], fill=(120, 190, 240, 255))
            d.line([mid_l, (mid_l[0], base_l[1])], fill=(245, 252, 255, 255), width=2); d.line([mid_r, (mid_r[0], base_r[1])], fill=(245, 252, 255, 200), width=2)
            d.polygon([base_l, sh_l, tip, sh_r, base_r], outline=(235, 250, 255, 255))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0)); sh.putalpha(lay.getchannel("A").point(lambda v: int(v * .5)))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(22))); img.alpha_composite(drop_shadow(lay, 10, 14, 10, 150)); img.alpha_composite(lay)


    def markings(scene):
        lay = Image.new("RGBA", scene.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        lines_scene(d, CYAN + (255,), 5)
        for g, k in ((lay.filter(ImageFilter.GaussianBlur(14)), 1.0), (lay.filter(ImageFilter.GaussianBlur(5)), .9)):
            g = g.copy(); g.putalpha(g.getchannel("A").point(lambda v: min(255, int(v * k)))); scene.alpha_composite(g)
        core = Image.new("RGBA", scene.size, (0, 0, 0, 0)); cd = ImageDraw.Draw(core); lines_scene(cd, (240, 252, 255, 255), 2); scene.alpha_composite(core)


    def frame(bg, rng):
        flat_top(bg, (8, 20, 36))
        d = ImageDraw.Draw(bg)
        d.rectangle([0, PY0 - 8, PW, PY0 - 1], fill=(30, 70, 110)); d.rectangle([0, PY0 - 8, PW, PY0 - 6], fill=(170, 230, 255))
        # rock and ice walls on the sides
        for x0, x1 in ((0, PX0), (PX1, PW)):
            for y in range(PY0, PY1):
                t = (y - PY0) / (PY1 - PY0)
                d.line([(x0, y), (x1, y)], fill=(int(14 + 10 * t), int(34 + 14 * t), int(58 + 16 * t)))
            for y in range(PY0, PY1, 17):
                w = rng.integers(6, x1 - x0)
                d.polygon([(x0 if x0 == 0 else x1, y), ((x0 + w) if x0 == 0 else (x1 - w), y + 8), (x0 if x0 == 0 else x1, y + 16)], fill=(170, 230, 255))
        # the cave wall under the pitch: dark rock with icicles hanging from the pitch edge
        d.rectangle([0, PY1, PW, PH], fill=(10, 24, 42))
        for x in range(0, PW, 7):
            h = int(rng.integers(3, 26)) if rng.random() < .7 else 0
            if h: d.polygon([(x, PY1), (x + 6, PY1), (x + 3, PY1 + h)], fill=(190, 238, 255))
        d.rectangle([0, PY1, PW, PY1 + 2], fill=(220, 248, 255))
        for x in range(30, PW, 130):
            d.polygon([(x, PH), (x + 18, PH - 14 - int(rng.integers(0, 10))), (x + 36, PH)], fill=(24, 56, 92))


    def aurora_detail(bg):
        rng = np.random.default_rng(5); pr = random.Random(2)
        scene = ice(rng)
        fractures(scene, rng)
        bubbles(scene, rng)
        aurora(scene, rng)
        frost(scene, rng)
        sparkles(scene, rng)
        markings(scene)
        vignette(scene, .46)
        finish(bg, scene)
        frame(bg, np.random.default_rng(8))
        goals(bg, (190, 240, 255, 255), (220, 248, 255, 120), alpha=90, fill=(8, 24, 44))
        return bg

    return aurora_detail



DETAIL = {
    "colosseum": make_colosseum(),
    "autumn": make_autumn(),
    "space": make_space(),
    "retro": make_retro(),
    "cubism": make_cubism(),
    "bergamo": make_bergamo(),
    "futsal": make_futsal(),
    "aurora": make_aurora(),
}
