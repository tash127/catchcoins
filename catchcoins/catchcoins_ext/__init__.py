import asyncio
import io
import logging
import math
import os
import random
import re
import time
import unicodedata
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands
from django.db.models import F
from django.db.models.signals import post_save
from django.utils import timezone
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from bd_models.models import BallInstance, Player
from catchcoins.models import Club, ClubOwnership
from settings.models import settings

CATCH_REWARD = 5  # coins for catching a ball

DAILY_MIN = 10
DAILY_MAX = 30
DAILY_COOLDOWN = timedelta(hours=24)
STREAK_GRACE = timedelta(hours=48)  # claim within this long to keep your streak
WEEK_BONUS = 10  # extra bonus added for every 7 days of streak
DAILY_KEY = "catchcoins_last_daily"
STREAK_KEY = "catchcoins_daily_streak"

GUESS_REWARD = 3
GUESS_REWARD_LEGACY = 6
FEATURED_REWARD = 100  # coins for guessing a featured club
SHINY_REWARD = 20  # coins for guessing a shiny club (a featured shiny pays both added together)
GUESS_TIME = 60  # seconds a single round stays open
TWIN_TIME = 90  # seconds a twin round stays open
TWIN_CHANCE = 0.10  # chance that /guesstheclub shows two clubs (0.10 = 10%)
GUESS_COOLDOWN = 10  # seconds before the same person can start another round
LEGACY_WEIGHT = 0.3  # legacy clubs come up this many times as often in /guesstheclub (1.0 = same)
FEATURED_WEIGHT = 3.0  # featured clubs come up this many times as often in /guesstheclub
SHINY_CHANCE = 1 / 15  # chance that a spawned club is shiny (about 1 in 15)
SHINY_STRENGTH = 0.22  # how strong the rainbow tint on shiny logos is (0 = none, 1 = full)

PACK_PRICE = 100
PACK_SIZE = 5
PACK_LEGACY_WEIGHT = 0.2  # legacy clubs come up this many times as often in packs
DUPLICATE_REFUND = 0  # coins given back for each club in a pack that you already own

LEGACY_PACK_PRICE = 200  # price of /club legacypack (always gives one legacy club)

COLLECTION_PER_PAGE = 15  # clubs shown per page in /club collection (family headers don't count)
SHOW_MISSING_NAMES = False  # True = show the names of clubs you haven't found (spoils the quiz!)
LEGACY_MARK = "(⭐)"  # shown in front of legacy clubs
FEATURED_MARK = "(🔥)"  # shown in front of featured clubs in /club collection
SHINY_MARK = "(💎)"  # shown in front of clubs you own a shiny of
NO_FAMILY_TITLE = "Other clubs"  # heading for clubs without a family

GALLERY_COLS = 5
GALLERY_ROWS = 3
GALLERY_PER_PAGE = GALLERY_COLS * GALLERY_ROWS
GALLERY_SLOT_W = 230
GALLERY_SLOT_H = 250
GALLERY_PAD = 24
GALLERY_HEADER = 110

FAVOURITES_KEY = "catchcoins_favourites"
FAVOURITE_SLOTS = 3
THEME_KEY = "catchcoins_theme"
DEFAULT_THEME = "dark"
SHOWCASE_TILE = 420  # size of each club picture in /club showcase
SHOWCASE_PAD = 30
SHOWCASE_TEXT = 70

THEMES = {
    "cream": {
        "bg": (243, 233, 212),
        "slot": (252, 247, 234),
        "line": (190, 170, 130),
        "text": (60, 48, 30),
        "accent": (150, 60, 40),
    },
    "dark": {
        "bg": (24, 26, 31),
        "slot": (38, 41, 48),
        "line": (70, 74, 86),
        "text": (235, 235, 240),
        "accent": (120, 170, 255),
    },
    "gold": {
        "bg": (46, 36, 14),
        "slot": (70, 56, 24),
        "line": (150, 120, 50),
        "text": (252, 236, 190),
        "accent": (255, 205, 70),
    },
    "pitch": {
        "bg": (18, 64, 32),
        "slot": (28, 92, 48),
        "line": (80, 150, 100),
        "text": (240, 250, 240),
        "accent": (250, 240, 120),
    },
    "night": {
        "bg": (14, 18, 44),
        "slot": (24, 32, 72),
        "line": (60, 80, 150),
        "text": (225, 232, 255),
        "accent": (140, 190, 255),
    },
}

KIND_COLORS = {
    "normal": ((28, 31, 40), (48, 53, 68)),
    "legacy": ((72, 54, 14), (168, 126, 36)),
    "featured": ((64, 16, 8), (226, 88, 18)),
}

CLUB_GROUP = "club"  # the /club command group
GUESS_COMMAND = "guesstheclub"
SIDES = ("Left", "Right")

GREEN = discord.Color.green()
RED = discord.Color.red()
ORANGE = discord.Color.orange()
GOLD = discord.Color.gold()

UID = "catchcoins_give_coin"

log = logging.getLogger("catchcoins")

USER_LOCKS: dict[int, asyncio.Lock] = {}


def user_lock(user_id: int) -> asyncio.Lock:
    return USER_LOCKS.setdefault(user_id, asyncio.Lock())


def give_coin(sender, instance, created, **kwargs):
    try:
        if not created or instance.spawned_time is None:
            return
        if not settings.currency_name:
            return
        Player.objects.filter(pk=instance.player_id).update(money=F("money") + CATCH_REWARD)
    except Exception:
        log.exception("Could not give catch reward")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def accepted_answers(club: Club) -> set[str]:
    answers = {normalise(club.name)}
    for part in re.split(r"[,\n]", club.alternative_names):
        answers.add(normalise(part))
    answers.discard("")
    return answers


def club_reward(club: Club, shiny: bool = False) -> int:
    total = 0
    if club.featured:
        total += FEATURED_REWARD
    if shiny:
        total += SHINY_REWARD
    if total:
        return total
    return GUESS_REWARD_LEGACY if club.is_legacy else GUESS_REWARD


def club_kind(club: Club, shiny: bool) -> str:
    if shiny:
        return "shiny"
    if club.featured:
        return "featured"
    if club.is_legacy:
        return "legacy"
    return "normal"


def make_hint(name: str) -> str:
    positions = [index for index, char in enumerate(name) if char.isalnum()]
    if not positions:
        return name
    revealed = {positions[0], positions[-1]}
    middle = positions[1:-1]
    if middle:
        revealed.add(random.choice(middle))
    tokens = []
    for index, char in enumerate(name):
        if char == " ":
            tokens.append(" ")
        elif char.isalnum():
            tokens.append(char if index in revealed else "_")
        else:
            tokens.append(char)
    return " ".join(tokens)


def read_image(club: Club) -> bytes:
    with club.image.open("rb") as f:
        return f.read()


def get_theme(extra_data) -> dict:
    name = (extra_data or {}).get(THEME_KEY)
    return THEMES.get(name, THEMES[DEFAULT_THEME])


async def record_find(player: Player, club: Club, shiny: bool = False) -> bool:
    ownership, is_new = await ClubOwnership.objects.aget_or_create(player=player, club=club)
    updates = {}
    if not is_new:
        updates["count"] = F("count") + 1
    if shiny:
        updates["shiny_count"] = F("shiny_count") + 1
    if updates:
        await ClubOwnership.objects.filter(pk=ownership.pk).aupdate(**updates)
    return is_new


def get_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def fit_text(draw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "...", font=font) > max_width:
        text = text[:-1]
    return text + "..."


def rainbow(size, saturation: int = 110, value: int = 255, span: int = 200) -> Image.Image:
    w, h = size
    base = Image.linear_gradient("L")
    diagonal = base.transform(
        (w, h),
        Image.Transform.AFFINE,
        (0, 0, 0, 255 / (2 * w), 255 / (2 * h), 0),
        resample=Image.Resampling.BILINEAR,
    )
    hue = diagonal.point(lambda v: v * span // 255)
    return Image.merge(
        "HSV", (hue, Image.new("L", (w, h), saturation), Image.new("L", (w, h), value))
    ).convert("RGB")


def apply_shiny(logo: Image.Image) -> Image.Image:
    logo = logo.convert("RGBA")
    w, h = logo.size
    alpha = logo.getchannel("A")
    tinted = Image.blend(logo.convert("RGB"), rainbow((w, h)), SHINY_STRENGTH)
    glare = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glare).polygon(
        [(int(w * 0.15), h), (int(w * 0.40), h), (int(w * 0.85), 0), (int(w * 0.60), 0)], fill=120
    )
    glare = glare.filter(ImageFilter.GaussianBlur(max(2, w // 18)))
    glare = ImageChops.multiply(glare, alpha)
    result = tinted.convert("RGBA")
    result.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), glare)
    result.putalpha(alpha)
    return result


def draw_sparkle(draw, cx, cy, r, fill):
    k = r * 0.22
    draw.polygon(
        [
            (cx, cy - r),
            (cx + k, cy - k),
            (cx + r, cy),
            (cx + k, cy + k),
            (cx, cy + r),
            (cx - k, cy + k),
            (cx - r, cy),
            (cx - k, cy - k),
        ],
        fill=fill,
    )


def add_sparkles(draw, box, count: int, small: int, large: int):
    x0, y0, x1, y1 = box
    for _ in range(count):
        cx = random.randint(int(x0), int(x1))
        cy = random.randint(int(y0), int(y1))
        r = random.randint(small, large)
        colour = random.choice([(255, 255, 255, 220), (255, 240, 170, 210), (190, 235, 255, 210)])
        draw_sparkle(draw, cx, cy, r, colour)


def draw_star(draw, cx, cy, r, fill):
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        radius = r if i % 2 == 0 else r * 0.45
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    draw.polygon(points, fill=fill)


def draw_diamond(draw, cx, cy, r, fill):
    draw.polygon([(cx, cy - r), (cx + r * 0.8, cy), (cx, cy + r), (cx - r * 0.8, cy)], fill=fill)


def draw_flame(draw, cx, cy, r, fill):
    shape = [(0, -1.0), (0.45, -0.35), (0.7, 0.2), (0.45, 0.85), (0, 1.0), (-0.45, 0.85), (-0.7, 0.2), (-0.4, -0.3)]
    draw.polygon([(cx + px * r, cy + py * r) for px, py in shape], fill=fill)


def make_background(size, kind: str) -> Image.Image:
    w, h = size
    if kind == "shiny":
        dark = Image.new("RGB", size, (22, 24, 40))
        return Image.blend(dark, rainbow(size, saturation=140, value=235, span=215), 0.42).convert("RGBA")
    top, bottom = KIND_COLORS.get(kind, KIND_COLORS["normal"])
    gradient = Image.linear_gradient("L").resize((w, h))
    return ImageOps.colorize(gradient, black=top, white=bottom).convert("RGBA")


def make_tile(data: bytes, size, kind: str, shiny: bool, radius: int = 28) -> Image.Image:
    w, h = size
    tile = make_background(size, kind)
    try:
        with Image.open(io.BytesIO(data)) as source:
            logo = ImageOps.contain(source.convert("RGBA"), (int(w * 0.84), int(h * 0.84)))
        if shiny:
            logo = apply_shiny(logo)
        tile.paste(logo, ((w - logo.width) // 2, (h - logo.height) // 2), logo)
    except Exception:
        log.exception("Could not draw a club image")
    if shiny:
        add_sparkles(
            ImageDraw.Draw(tile, "RGBA"),
            (w * 0.05, h * 0.05, w * 0.95, h * 0.95),
            8,
            max(6, w // 70),
            max(12, w // 24),
        )
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    tile.putalpha(mask)
    return
