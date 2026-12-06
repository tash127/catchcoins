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

GUESS_REWARD = 3  # a normal club
LEGACY_REWARD = 25  # added when the club is legacy
FEATURED_REWARD = 100  # added when the club is featured
SHINY_REWARD = 15  # added when the club is shiny
GUESS_TIME = 60  # seconds a single round stays open
TWIN_TIME = 90  # seconds a twin round stays open
TWIN_CHANCE = 0.10  # chance that /guesstheclub shows two clubs (0.10 = 10%)
GUESS_COOLDOWN = 10  # seconds before the same person can start another round
LEGACY_WEIGHT = 0.3  # legacy clubs come up this many times as often in /guesstheclub (1.0 = same)
FEATURED_WEIGHT = 3.0  # featured clubs come up this many times as often in /guesstheclub
SHINY_CHANCE = 1 / 20  # chance that a spawned club is shiny (about 1 in 20)
SHINY_STRENGTH = 0.22  # how strong the rainbow tint on shiny logos is (0 = none, 1 = full)
RANKUP_COST = 5  # normal copies of a club needed to rank it up into a shiny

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
    "parchment": {
        "bg": (232, 216, 185),
        "slot": (244, 232, 205),
        "line": (170, 140, 95),
        "text": (70, 50, 28),
        "accent": (140, 70, 40),
    },
    "sand": {
        "bg": (236, 224, 204),
        "slot": (248, 240, 226),
        "line": (196, 176, 140),
        "text": (66, 56, 40),
        "accent": (176, 110, 60),
    },
    "mint": {
        "bg": (222, 240, 230),
        "slot": (240, 251, 245),
        "line": (150, 200, 175),
        "text": (30, 60, 48),
        "accent": (30, 130, 90),
    },
    "sky": {
        "bg": (218, 234, 248),
        "slot": (238, 246, 253),
        "line": (140, 180, 215),
        "text": (28, 50, 80),
        "accent": (40, 110, 190),
    },
    "blush": {
        "bg": (248, 226, 226),
        "slot": (253, 242, 242),
        "line": (214, 160, 160),
        "text": (80, 40, 44),
        "accent": (190, 60, 80),
    },
    "lavender": {
        "bg": (232, 226, 246),
        "slot": (245, 242, 252),
        "line": (180, 168, 214),
        "text": (50, 40, 80),
        "accent": (110, 80, 190),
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
    if club.is_legacy:
        total += LEGACY_REWARD
    if club.featured:
        total += FEATURED_REWARD
    if shiny:
        total += SHINY_REWARD
    return total or GUESS_REWARD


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
    return tile


def build_spawn_image(data: bytes, kind: str, shiny: bool) -> bytes:
    tile = make_tile(data, (900, 600), kind, shiny, radius=36)
    out = io.BytesIO()
    tile.save(out, format="PNG")
    return out.getvalue()


def build_twin_image(items) -> bytes:
    tile_size, pad, text_height = 460, 30, 80
    width = 2 * tile_size + 3 * pad
    height = tile_size + text_height + 2 * pad
    canvas = Image.new("RGB", (width, height), THEMES["dark"]["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    font = get_font(44)

    for index, (data, kind, shiny) in enumerate(items):
        x = pad + index * (tile_size + pad)
        y = pad
        tile = make_tile(data, (tile_size, tile_size), kind, shiny)
        canvas.paste(tile, (x, y), tile)

        label = f"{index + 1} - {SIDES[index]}"
        text_width = draw.textlength(label, font=font)
        draw.text((x + (tile_size - text_width) / 2, y + tile_size + 14), label, font=font, fill=(235, 235, 240))

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def build_showcase(slots, theme) -> bytes:
    tile, pad, text_height = SHOWCASE_TILE, SHOWCASE_PAD, SHOWCASE_TEXT
    width = FAVOURITE_SLOTS * tile + (FAVOURITE_SLOTS + 1) * pad
    height = tile + text_height + 2 * pad
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    font = get_font(34)

    for index in range(FAVOURITE_SLOTS):
        x = pad + index * (tile + pad)
        y = pad
        draw.rounded_rectangle([x, y, x + tile, y + tile], radius=28, fill=theme["slot"])

        slot = slots[index] if index < len(slots) else None
        if slot is None:
            label, data, shiny = "Empty slot", None, False
        else:
            label, data, shiny = slot

        if data:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    logo = ImageOps.contain(source.convert("RGBA"), (tile - 40, tile - 40))
                if shiny:
                    logo = apply_shiny(logo)
                canvas.paste(logo, (x + (tile - logo.width) // 2, y + (tile - logo.height) // 2), logo)
                if shiny:
                    add_sparkles(draw, (x + 20, y + 20, x + tile - 20, y + tile - 20), 6, 7, 16)
            except Exception:
                log.exception("Could not draw a showcase image")

        text = fit_text(draw, label, font, tile)
        text_width = draw.textlength(text, font=font)
        draw.text((x + (tile - text_width) / 2, y + tile + 18), text, font=font, fill=theme["text"])

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def build_gallery_page(page, images, theme) -> bytes:
    cols, rows = GALLERY_COLS, GALLERY_ROWS
    sw, sh, pad, header = GALLERY_SLOT_W, GALLERY_SLOT_H, GALLERY_PAD, GALLERY_HEADER
    width = cols * sw + (cols + 1) * pad
    height = header + rows * sh + (rows + 1) * pad
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    title_font = get_font(58)
    count_font = get_font(44)
    name_font = get_font(25)
    number_font = get_font(26)
    mark_font = get_font(84)

    count_text = f"{page['owned']}/{page['total']}"
    count_width = draw.textlength(count_text, font=count_font)
    title = fit_text(draw, page["title"].upper(), title_font, int(width - count_width - 3 * pad))
    draw.text((pad, 26), title, font=title_font, fill=theme["text"])
    draw.text((width - pad - count_width, 36), count_text, font=count_font, fill=theme["accent"])
    draw.line([(pad, header - 8), (width - pad, header - 8)], fill=theme["line"], width=4)

    for position, (club, owned, shiny, number) in enumerate(page["entries"]):
        col = position % cols
        row = position // cols
        x = pad + col * (sw + pad)
        y = header + pad + row * (sh + pad)

        outline, line_width = theme["line"], 2
        if owned and shiny:
            outline, line_width = (130, 225, 255), 6
        elif club.featured:
            outline, line_width = (255, 120, 40), 6
        elif club.is_legacy:
            outline, line_width = (255, 200, 60), 6
        draw.rounded_rectangle(
            [x, y, x + sw, y + sh], radius=22, fill=theme["slot"], outline=outline, width=line_width
        )

        if owned:
            data = images.get(club.id)
            if data:
                try:
                    with Image.open(io.BytesIO(data)) as source:
                        logo = ImageOps.contain(source.convert("RGBA"), (sw - 40, sh - 100))
                    if shiny:
                        logo = apply_shiny(logo)
                    canvas.paste(logo, (x + (sw - logo.width) // 2, y + 36 + (sh - 100 - logo.height) // 2), logo)
                except Exception:
                    log.exception("Could not draw a gallery image")
            name = fit_text(draw, club.name, name_font, sw - 24)
            name_width = draw.textlength(name, font=name_font)
            draw.text((x + (sw - name_width) / 2, y + sh - 44), name, font=name_font, fill=theme["text"])
            if shiny:
                add_sparkles(draw, (x + 14, y + 40, x + sw - 14, y + sh - 60), 4, 6, 12)
        else:
            mark_width = draw.textlength("?", font=mark_font)
            draw.text((x + (sw - mark_width) / 2, y + 62), "?", font=mark_font, fill=theme["line"])
            label = f"No. {number}"
            label_width = draw.textlength(label, font=number_font)
            draw.text((x + (sw - label_width) / 2, y + sh - 44), label, font=number_font, fill=theme["line"])

        mark_x = x + sw - 26
        mark_y = y + 26
        if club.is_legacy:
            draw_star(draw, mark_x, mark_y, 13, (255, 200, 60, 255))
            mark_x -= 32
        if club.featured:
            draw_flame(draw, mark_x, mark_y, 13, (255, 120, 40, 255))
            mark_x -= 32
        if owned and shiny:
            draw_diamond(draw, mark_x, mark_y, 13, (130, 225, 255, 255))

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def weighted_sample(items, weights, k):
    items = list(items)
    weights = list(weights)
    chosen = []
    for _ in range(min(k, len(items))):
        if sum(weights) <= 0:
            weights = [1.0] * len(items)
        index = random.choices(range(len(items)), weights=weights, k=1)[0]
        chosen.append(items.pop(index))
        weights.pop(index)
    return chosen


def spawn_weight(is_legacy: bool, featured: bool) -> float:
    return (LEGACY_WEIGHT if is_legacy else 1.0) * (FEATURED_WEIGHT if featured else 1.0)


async def pick_clubs(count: int):
    rows = [row async for row in Club.objects.filter(enabled=True).values_list("id", "is_legacy", "featured")]
    if not rows:
        return []
    ids = [row[0] for row in rows]
    weights = [spawn_weight(row[1], row[2]) for row in rows]
    chosen_ids = weighted_sample(ids, weights, count)
    found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids)}
    return [(found[club_id], random.random() < SHINY_CHANCE) for club_id in chosen_ids]


async def load_groups(player: Player):
    clubs = [club async for club in Club.objects.filter(enabled=True).select_related("family").order_by("id")]
    club_ids = {club.id for club in clubs}
    rows = [
        row async for row in ClubOwnership.objects.filter(player=player).values_list("club_id", "shiny_count")
    ]
    owned_ids = {club_id for club_id, _ in rows}
    shiny_ids = {club_id for club_id, shiny in rows if shiny > 0}
    shiny_total = sum(shiny for club_id, shiny in rows if club_id in club_ids)

    grouped: dict[int | None, list[Club]] = {}
    families = {}
    for club in clubs:
        grouped.setdefault(club.family_id, []).append(club)
        if club.family is not None:
            families[club.family_id] = club.family

    keys = sorted(
        (key for key in grouped if key is not None),
        key=lambda key: (families[key].position, families[key].name.lower()),
    )
    if None in grouped:
        keys.append(None)
    has_families = bool(families)

    groups = []
    for key in keys:
        # normal clubs first, legacy clubs at the back of the family (order otherwise unchanged)
        members = sorted(grouped[key], key=lambda club: club.is_legacy)
        if has_families:
            title = families[key].name if key is not None else NO_FAMILY_TITLE
        else:
            title = None
        owned = sum(1 for club in members if club.id in owned_ids)
        groups.append((title, members, owned, len(members)))

    numbers = {club.id: index + 1 for index, club in enumerate(clubs)}
    return clubs, owned_ids, shiny_ids, groups, numbers, shiny_total


def paginate(groups):
    """groups: list of (title or None, lines, owned, total).

    Returns (pages, family_pages). Each page is a list of text lines holding up to
    COLLECTION_PER_PAGE clubs (family headers and blank lines don't count).
    family_pages maps a family title to the index of the first page it appears on.
    """
    pages: list[list[str]] = [[]]
    family_pages: dict[str, int] = {}
    count = 0
    for title, lines, owned, total in groups:
        if title is not None:
            if count >= COLLECTION_PER_PAGE:
                pages.append([])
                count = 0
            if pages[-1]:
                pages[-1].append("")
            pages[-1].append(f"**{title}** - {owned}/{total}")
            pages[-1].append("")
            family_pages[title] = len(pages) - 1
        for line in lines:
            if count >= COLLECTION_PER_PAGE:
                pages.append([])
                count = 0
                if title is not None:
                    pages[-1].append(f"**{title}** - {owned}/{total}")
                    pages[-1].append("")
            pages[-1].append(line)
            count += 1
    return pages, family_pages


def build_gallery_pages(groups, owned_ids, shiny_ids, numbers):
    pages = []
    family_pages: dict[str, int] = {}
    for title, members, owned, total in groups:
        entries = [(club, club.id in owned_ids, club.id in shiny_ids, numbers[club.id]) for club in members]
        if title is not None:
            family_pages[title] = len(pages)
        for start in range(0, len(entries), GALLERY_PER_PAGE):
            pages.append(
                {
                    "title": title or "Club album",
                    "owned": owned,
                    "total": total,
                    "entries": entries[start : start + GALLERY_PER_PAGE],
                }
            )
    return pages, family_pages


def progress_text(owned: int, total: int, legacy_owned: int, legacy_total: int, shiny_total: int | None = None) -> str:
    percent = round(owned / total * 100, 1) if total else 0
    text = f"**{owned}/{total}** clubs found ({percent}%)"
    if shiny_total is not None:
        text += f" · 💎={shiny_total}"
    if legacy_total:
        legacy_percent = round(legacy_owned / legacy_total * 100, 1)
        text += f"\nLegacy completion: {legacy_percent}%"
    return text


def win_text(user, club: Club, shiny: bool, is_new: bool, label: str = "") -> str:
    if label:
        text = f"🎉 {user.mention} got {label}! It was **{club.name}**."
    else:
        text = f"🎉 {user.mention} got it! It was **{club.name}**."
    if is_new:
        text += " (New)"
    if club.featured:
        text += " (You caught today's featured club)"
    if shiny:
        text += " (Shiny💎)"
    return text


class AnswerModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, quiz: "QuizView"):
        super().__init__()
        self.quiz = quiz

    async def on_submit(self, interaction: discord.Interaction):
        quiz = self.quiz
        user = interaction.user

        if quiz.finished:
            await quiz.too_late(interaction)
            return
        if user.id in quiz.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return

        guess = normalise(self.answer.value)
        if guess and guess in quiz.answers:
            quiz.finished = True
            quiz.winner = user.mention
            quiz.stop()
            await interaction.response.defer()
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            is_new = False
            try:
                is_new = await record_find(player, quiz.club, quiz.shiny)
            except Exception:
                log.exception("Could not save club ownership")
            text = win_text(user, quiz.club, quiz.shiny, is_new)
            if settings.currency_name:
                await player.add_money(quiz.reward)
                text += f" +{quiz.reward} {settings.currency_name}."
            await interaction.followup.send(text)
            quiz.embed.color = GREEN
            await quiz.close(quiz.embed)
        else:
            quiz.wrong_users.add(user.id)
            await interaction.response.send_message(
                f"❌ {user.mention} guessed wrong and is out for this round.",
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in club guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class QuizView(discord.ui.View):
    def __init__(
        self, club: Club, shiny: bool, answers: set[str], embed: discord.Embed, starter_id: int, reward: int
    ):
        super().__init__(timeout=GUESS_TIME)
        self.club = club
        self.shiny = shiny
        self.answers = answers
        self.embed = embed
        self.starter_id = starter_id
        self.reward = reward
        self.finished = False
        self.hint_used = False
        self.winner: str | None = None
        self.wrong_users: set[int] = set()
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    async def too_late(self, interaction: discord.Interaction):
        if self.winner:
            text = f"⏱️ {interaction.user.mention}, too late! {self.winner} already got it."
        else:
            text = f"⏱️ {interaction.user.mention}, this round is already over."
        await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions.none())

    async def close(self, embed: discord.Embed | None = None):
        for child in self.children:
            child.disabled = True
        if self.message is None:
            return
        try:
            if embed is None:
                await self.message.edit(view=self)
            else:
                await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass

    async def on_timeout(self):
        if self.finished:
            return
        self.finished = True
        self.embed.title = "The Club Got Away!"
        self.embed.description = f"Nobody got it in time. It was **{self.club.name}**."
        self.embed.color = RED
        await self.close(self.embed)

    @discord.ui.button(label="Answer", style=discord.ButtonStyle.primary)
    async def answer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id in self.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return
        await interaction.response.send_modal(AnswerModal(self))

    @discord.ui.button(label="Hint", style=discord.ButtonStyle.secondary)
    async def hint_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if self.hint_used:
            await interaction.response.send_message("The hint has already been shown.", ephemeral=True)
            return
        self.hint_used = True
        button.disabled = True
        self.embed.add_field(name="Hint", value=f"`{make_hint(self.club.name)}`", inline=False)
        await interaction.response.edit_message(embed=self.embed, view=self)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.danger)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id != self.starter_id:
            await interaction.response.send_message("Only the person who started this round can skip it.", ephemeral=True)
            return
        self.finished = True
        self.stop()
        self.embed.color = RED
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=self.embed, view=self)


class TwinAnswerModal(discord.ui.Modal):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, quiz: "TwinQuizView", index: int):
        super().__init__(title=f"Which club is {index + 1} ({SIDES[index]})?")
        self.quiz = quiz
        self.index = index

    async def on_submit(self, interaction: discord.Interaction):
        quiz = self.quiz
        index = self.index
        user = interaction.user
        club = quiz.clubs[index]
        shiny = quiz.shinies[index]
        side = SIDES[index].lower()

        if quiz.finished or quiz.solved[index] is not None:
            await quiz.too_late(interaction, index)
            return
        if user.id in quiz.wrong_users[index]:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return

        guess = normalise(self.answer.value)
        if guess and guess in quiz.answers[index]:
            quiz.solved[index] = user.mention
            await interaction.response.defer()
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            is_new = False
            try:
                is_new = await record_find(player, club, shiny)
            except Exception:
                log.exception("Could not save club ownership")
            text = win_text(user, club, shiny, is_new, label=f"the {side} club ({index + 1})")
            if settings.currency_name:
                reward = club_reward(club, shiny)
                await player.add_money(reward)
                text += f" +{reward} {settings.currency_name}."
            await interaction.followup.send(text)
            await quiz.after_solve(index)
        else:
            quiz.wrong_users[index].add(user.id)
            other = 1 - index
            tail = ""
            if not quiz.finished and quiz.solved[other] is None and user.id not in quiz.wrong_users[other]:
                tail = " They can still try the other club."
            await interaction.response.send_message(
                f"❌ {user.mention} guessed wrong on the {side} club ({index + 1}) and is out for that one.{tail}",
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in twin guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class TwinQuizView(discord.ui.View):
    def __init__(self, clubs, shinies, answers, embed: discord.Embed, starter_id: int, intro: str):
        super().__init__(timeout=TWIN_TIME)
        self.clubs = clubs
        self.shinies = shinies
        self.answers = answers
        self.embed = embed
        self.starter_id = starter_id
        self.intro = intro
        self.finished = False
        self.solved: list[str | None] = [None, None]
        self.hints: list[str | None] = [None, None]
        self.wrong_users: list[set[int]] = [set(), set()]
        self.message = None
        self.answer_items = [self.answer_one, self.answer_two]
        self.hint_items = [self.hint_one, self.hint_two]

    def render(self, with_intro: bool = True, reveal: bool = False) -> str:
        lines = [self.intro, ""] if with_intro else []
        for index, club in enumerate(self.clubs):
            label = f"**{index + 1} ({SIDES[index]})**"
            extra = ""
            if club.featured:
                extra += " 🔥 Featured"
            if self.shinies[index]:
                extra += " 💎 Shiny"
            if self.solved[index]:
                lines.append(f"✅ {label}: **{club.name}** - {self.solved[index]}{extra}")
            elif reveal:
                lines.append(f"⏰ {label}: **{club.name}**{extra}")
            elif self.hints[index]:
                lines.append(f"❓ {label}: `{self.hints[index]}`{extra}")
            else:
                lines.append(f"❓ {label}: ???{extra}")
        return "\n".join(lines)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    async def too_late(self, interaction: discord.Interaction, index: int | None = None):
        if index is not None and self.solved[index]:
            text = (
                f"⏱️ {interaction.user.mention}, too late! "
                f"{self.solved[index]} already got the {SIDES[index].lower()} club."
            )
        else:
            text = f"⏱️ {interaction.user.mention}, this round is already over."
        await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions.none())

    async def close(self, embed: discord.Embed | None = None):
        for child in self.children:
            child.disabled = True
        if self.message is None:
            return
        try:
            if embed is None:
                await self.message.edit(view=self)
            else:
                await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass

    async def after_solve(self, index: int):
        self.answer_items[index].disabled = True
        self.hint_items[index].disabled = True
        if all(self.solved):
            self.finished = True
            self.stop()
            self.embed.title = "Both clubs found!"
            self.embed.color = GREEN
            self.embed.description = self.render(with_intro=False)
            await self.close(self.embed)
            return
        self.embed.description = self.render()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.embed, view=self)
            except discord.HTTPException:
                pass

    async def on_timeout(self):
        if self.finished:
            return
        self.finished = True
        if any(self.solved):
            self.embed.title = "Time's up!"
            self.embed.color = ORANGE
        else:
            self.embed.title = "The Clubs Got Away!"
            self.embed.color = RED
        self.embed.description = self.render(with_intro=False, reveal=True)
        await self.close(self.embed)

    async def answer_pressed(self, interaction: discord.Interaction, index: int):
        if self.finished or self.solved[index] is not None:
            await self.too_late(interaction, index)
            return
        if interaction.user.id in self.wrong_users[index]:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return
        await interaction.response.send_modal(TwinAnswerModal(self, index))

    async def hint_pressed(self, interaction: discord.Interaction, index: int):
        if self.finished or self.solved[index] is not None:
            await self.too_late(interaction, index)
            return
        if self.hints[index]:
            await interaction.response.send_message("That hint has already been shown.", ephemeral=True)
            return
        self.hints[index] = make_hint(self.clubs[index].name)
        self.hint_items[index].disabled = True
        self.embed.description = self.render()
        await interaction.response.edit_message(embed=self.embed, view=self)

    @discord.ui.button(label="Answer 1", style=discord.ButtonStyle.primary, row=0)
    async def answer_one(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.answer_pressed(interaction, 0)

    @discord.ui.button(label="Answer 2", style=discord.ButtonStyle.primary, row=0)
    async def answer_two(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.answer_pressed(interaction, 1)

    @discord.ui.button(label="Hint 1", style=discord.ButtonStyle.secondary, row=1)
    async def hint_one(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.hint_pressed(interaction, 0)

    @discord.ui.button(label="Hint 2", style=discord.ButtonStyle.secondary, row=1)
    async def hint_two(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.hint_pressed(interaction, 1)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.danger, row=1)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id != self.starter_id:
            await interaction.response.send_message("Only the person who started this round can skip it.", ephemeral=True)
            return
        self.finished = True
        self.stop()
        self.embed.color = ORANGE if any(self.solved) else RED
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=self.embed, view=self)


class PageModal(discord.ui.Modal, title="Jump to"):
    page = discord.ui.TextInput(label="Page number", placeholder="e.g. 3", required=False, max_length=5)

    def __init__(self, collection: "PagedView"):
        super().__init__()
        self.collection = collection
        self.family = None
        if collection.family_pages:
            self.family = discord.ui.TextInput(
                label="OR family name", placeholder="e.g. Italy", required=False, max_length=100
            )
            self.add_item(self.family)

    async def on_submit(self, interaction: discord.Interaction):
        collection = self.collection
        family_text = self.family.value.strip() if self.family is not None else ""
        page_text = self.page.value.strip()

        if family_text:
            wanted = normalise(family_text)
            titles = list(collection.family_pages)
            matches = [title for title in titles if normalise(title) == wanted]
            if not matches and wanted:
                matches = [title for title in titles if wanted in normalise(title)]
            if not matches:
                names = ", ".join(titles)[:1500]
                await interaction.response.send_message(
                    f"I couldn't find that family. Families: {names}", ephemeral=True
                )
                return
            collection.page = collection.family_pages[matches[0]]
        elif page_text:
            try:
                number = int(page_text)
            except ValueError:
                await interaction.response.send_message("Please enter a number.", ephemeral=True)
                return
            if number < 1 or number > collection.pages:
                await interaction.response.send_message(
                    f"Pick a page between 1 and {collection.pages}.", ephemeral=True
                )
                return
            collection.page = number - 1
        else:
            await interaction.response.send_message("Fill in a page number or a family name.", ephemeral=True)
            return

        await collection.show(interaction)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in page jump", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class PagedView(discord.ui.View):
    def __init__(self, user_id: int, pages: int, family_pages: dict[str, int]):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pages = max(1, pages)
        self.family_pages = family_pages
        self.page = 0
        self.message = None
        self.update_buttons()

    def update_buttons(self):
        self.first_button.disabled = self.page <= 0
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.pages - 1
        self.goto_button.disabled = self.pages <= 1
        self.last_button.disabled = self.page >= self.pages - 1

    async def show(self, interaction: discord.Interaction):
        raise NotImplementedError

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your collection. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="«", style=discord.ButtonStyle.secondary)
    async def first_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = 0
        await self.show(interaction)

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.show(interaction)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.pages - 1, self.page + 1)
        await self.show(interaction)

    @discord.ui.button(label="Jump to", style=discord.ButtonStyle.primary)
    async def goto_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PageModal(self))

    @discord.ui.button(label="»", style=discord.ButtonStyle.secondary)
    async def last_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = self.pages - 1
        await self.show(interaction)


class CollectionView(PagedView):
    def __init__(self, user_id, page_lines, family_pages, owned, total, legacy_owned, legacy_total):
        super().__init__(user_id, len(page_lines), family_pages)
        self.page_lines = page_lines
        self.progress = progress_text(owned, total, legacy_owned, legacy_total)

    def make_embed(self) -> discord.Embed:
        chunk = self.page_lines[self.page] if self.page_lines else []
        embed = discord.Embed(title="Club collection", description=self.progress + "\n\n" + "\n".join(chunk))
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages}")
        return embed

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


class GalleryView(PagedView):
    def __init__(
        self, user_id, pages_data, family_pages, theme, owned, total, legacy_owned, legacy_total, shiny_total
    ):
        super().__init__(user_id, len(pages_data), family_pages)
        self.pages_data = pages_data
        self.theme = theme
        self.progress = progress_text(owned, total, legacy_owned, legacy_total, shiny_total)

    async def render(self):
        page = self.pages_data[self.page]
        images = {}
        for club, owned, _, _ in page["entries"]:
            if owned:
                try:
                    images[club.id] = await asyncio.to_thread(read_image, club)
                except Exception:
                    log.exception("Could not load the image for club %s", club.name)
        png = await asyncio.to_thread(build_gallery_page, page, images, self.theme)
        embed = discord.Embed(title="Club gallery", description=self.progress)
        embed.set_image(url="attachment://gallery.png")
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages}")
        return embed, discord.File(io.BytesIO(png), filename="gallery.png")

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        await interaction.response.defer()
        embed, file = await self.render()
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)


class RankupView(discord.ui.View):
    def __init__(self, user_id: int, club_id: int):
        super().__init__(timeout=45)
        self.user_id = user_id
        self.club_id = club_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your rank up.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Rank up", style=discord.ButtonStyle.success)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.defer()
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            changed = await ClubOwnership.objects.filter(
                player=player,
                club_id=self.club_id,
                club__enabled=True,
                count__gte=F("shiny_count") + RANKUP_COST,
            ).aupdate(count=F("count") - (RANKUP_COST - 1), shiny_count=F("shiny_count") + 1)

        if not changed:
            await interaction.edit_original_response(
                content="You no longer have enough copies of that club.", view=None
            )
            return

        row = await ClubOwnership.objects.filter(player=player, club_id=self.club_id).select_related("club").afirst()
        club = row.club
        await interaction.edit_original_response(content="Ranked up! 💎", view=None)

        marks = f"{LEGACY_MARK} " if club.is_legacy else ""
        embed = discord.Embed(
            title="Rank up!",
            description=(
                f"{marks}**{club.name}** is now shiny! (Shiny💎)\n"
                f"Used {RANKUP_COST} copies. You now have x{row.count} in total, including x{row.shiny_count} 💎."
            ),
            color=GOLD,
        )
        file = None
        try:
            data = await asyncio.to_thread(read_image, club)
            image = await asyncio.to_thread(build_spawn_image, data, "shiny", True)
            embed.set_image(url="attachment://rankup.png")
            file = discord.File(io.BytesIO(image), filename="rankup.png")
        except Exception:
            log.exception("Could not draw the rank up image")

        if file is not None:
            await interaction.followup.send(embed=embed, file=file)
        else:
            await interaction.followup.send(embed=embed)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Cancelled.", view=None)


class Scudettini(commands.GroupCog, name="earn-coins"):
    """Currency commands."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command()
    async def daily(self, interaction: discord.Interaction):
        """Claim your free daily reward."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            now = timezone.now()

            last = None
            if data.get(DAILY_KEY):
                try:
                    last = datetime.fromisoformat(data[DAILY_KEY])
                except ValueError:
                    last = None

            if last is not None and now - last < DAILY_COOLDOWN:
                ready = int((last + DAILY_COOLDOWN).timestamp())
                await interaction.response.send_message(
                    f"You already claimed your daily reward. Come back <t:{ready}:R>.",
                    ephemeral=True,
                )
                return

            previous = data.get(STREAK_KEY, 0)
            if not isinstance(previous, int):
                previous = 0
            if last is not None and now - last < STREAK_GRACE:
                streak = previous + 1
            else:
                streak = 1

            bonus = streak + WEEK_BONUS * (streak // 7)
            reward = random.randint(DAILY_MIN, DAILY_MAX) + bonus

            data[DAILY_KEY] = now.isoformat()
            data[STREAK_KEY] = streak
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
            await player.add_money(reward)

        await interaction.response.send_message(
            f"You claimed {reward} {settings.currency_name}!\n"
            f"You are currently on a streak of {streak}! (+{bonus} {settings.currency_name}!)"
        )


class ClubGroup(commands.GroupCog, name=CLUB_GROUP):
    """Club commands."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="collection")
    async def collection(self, interaction: discord.Interaction):
        """See which clubs you've found."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        clubs, owned_ids, shiny_ids, groups, _, _ = await load_groups(player)
        if not clubs:
            await interaction.followup.send("There are no clubs yet.")
            return

        club_ids = {club.id for club in clubs}
        legacy_ids = {club.id for club in clubs if club.is_legacy}

        def make_line(club: Club) -> str:
            marks = ""
            if club.is_legacy:
                marks += f"{LEGACY_MARK} "
            if club.featured:
                marks += f"{FEATURED_MARK} "
            if club.id in shiny_ids:
                marks += f"{SHINY_MARK} "
            if club.id in owned_ids:
                return f"{marks}✅ {club.name}"
            if SHOW_MISSING_NAMES:
                return f"{marks}❌ {club.name}"
            return f"{marks}❓ ???"

        text_groups = [
            (title, [make_line(club) for club in members], owned, total) for title, members, owned, total in groups
        ]
        pages, family_pages = paginate(text_groups)
        view = CollectionView(
            interaction.user.id,
            pages,
            family_pages,
            len(owned_ids & club_ids),
            len(clubs),
            len(owned_ids & legacy_ids),
            len(legacy_ids),
        )
        view.message = await interaction.followup.send(embed=view.make_embed(), view=view, wait=True)

    @app_commands.command(name="gallery")
    async def gallery(self, interaction: discord.Interaction):
        """See your clubs as a sticker album."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        clubs, owned_ids, shiny_ids, groups, numbers, shiny_total = await load_groups(player)
        if not clubs:
            await interaction.followup.send("There are no clubs yet.")
            return

        club_ids = {club.id for club in clubs}
        legacy_ids = {club.id for club in clubs if club.is_legacy}
        pages, family_pages = build_gallery_pages(groups, owned_ids, shiny_ids, numbers)
        view = GalleryView(
            interaction.user.id,
            pages,
            family_pages,
            get_theme(player.extra_data),
            len(owned_ids & club_ids),
            len(clubs),
            len(owned_ids & legacy_ids),
            len(legacy_ids),
            shiny_total,
        )
        embed, file = await view.render()
        view.message = await interaction.followup.send(embed=embed, file=file, view=view, wait=True)

    @app_commands.command(name="theme")
    @app_commands.describe(style="The look of your gallery and showcase")
    @app_commands.choices(style=[app_commands.Choice(name=name.title(), value=name) for name in THEMES])
    async def theme(self, interaction: discord.Interaction, style: app_commands.Choice[str]):
        """Choose the look of your gallery and showcase."""
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            data[THEME_KEY] = style.value
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
        await interaction.response.send_message(
            f"Theme set to **{style.name}**. Try /{CLUB_GROUP} gallery or /{CLUB_GROUP} showcase!", ephemeral=True
        )

    @app_commands.command(name="rankup")
    @app_commands.describe(club=f"A club you have {RANKUP_COST} or more normal copies of")
    async def rankup(self, interaction: discord.Interaction, club: str):
        """Turn copies of a club into a shiny version."""
        try:
            club_id = int(club)
        except ValueError:
            await interaction.response.send_message(
                "Please pick a club from the list that appears as you type.", ephemeral=True
            )
            return

        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        owned = None
        if player is not None:
            owned = (
                await ClubOwnership.objects.filter(
                    player=player,
                    club_id=club_id,
                    club__enabled=True,
                    count__gte=F("shiny_count") + RANKUP_COST,
                )
                .select_related("club")
                .afirst()
            )
        if owned is None:
            await interaction.response.send_message(
                f"You need at least {RANKUP_COST} normal copies of a club to rank it up.", ephemeral=True
            )
            return

        copies = owned.count - owned.shiny_count
        view = RankupView(interaction.user.id, club_id)
        await interaction.response.send_message(
            f"Rank up **{owned.club.name}**? This uses {RANKUP_COST} of your {copies} normal copies "
            "and gives you a shiny 💎 version.",
            view=view,
            ephemeral=True,
        )

    @rankup.autocomplete("club")
    async def rankup_autocomplete(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        owned = ClubOwnership.objects.filter(
            player=player, club__enabled=True, count__gte=F("shiny_count") + RANKUP_COST
        )
        if current:
            owned = owned.filter(club__name__icontains=current)
        rows = [row async for row in owned.select_related("club").order_by("club__name")[:25]]
        return [
            app_commands.Choice(
                name=f"{row.club.name} ({row.count - row.shiny_count} copies)"[:100], value=str(row.club_id)
            )
            for row in rows
        ]

    @app_commands.command(name="pack")
    async def pack(self, interaction: discord.Interaction):
        """Buy a club pack with random clubs."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        if player.money < PACK_PRICE:
            await interaction.response.send_message(
                f"A club pack costs {PACK_PRICE} {settings.currency_name}. You have {player.money}.",
                ephemeral=True,
            )
            return

        rows = [row async for row in Club.objects.filter(enabled=True).values_list("id", "is_legacy")]
        if not rows:
            await interaction.response.send_message("There are no clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        try:
            await player.remove_money(PACK_PRICE)
        except ValueError:
            await interaction.followup.send(f"You need {PACK_PRICE} {settings.currency_name} for a club pack.")
            return

        try:
            ids = [row[0] for row in rows]
            weights = [PACK_LEGACY_WEIGHT if row[1] else 1.0 for row in rows]
            chosen_ids = weighted_sample(ids, weights, PACK_SIZE)
            found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids)}
            clubs = [found[club_id] for club_id in chosen_ids]

            featured = next((club for club in clubs if club.is_legacy), clubs[0])
            data = await asyncio.to_thread(read_image, featured)

            lines = []
            duplicates = 0
            for club in clubs:
                star = f"{LEGACY_MARK} " if club.is_legacy else ""
                if await record_find(player, club):
                    lines.append(f"{star}**{club.name}** (New)")
                else:
                    duplicates += 1
                    lines.append(f"{star}**{club.name}** (Duplicate)")

            refund = duplicates * DUPLICATE_REFUND
            if refund:
                await player.add_money(refund)
        except Exception:
            log.exception("Club pack failed")
            await player.add_money(PACK_PRICE)
            await interaction.followup.send("Something went wrong opening your pack, so you were refunded.")
            return

        ext = os.path.splitext(featured.image.name)[1] or ".png"
        filename = f"club{ext}"
        embed = discord.Embed(title="Club pack opened!", description="\n".join(lines))
        embed.set_image(url=f"attachment://{filename}")
        footer = f"Pictured: {featured.name} • Spent {PACK_PRICE} {settings.currency_name}"
        if refund:
            footer += f" • Refunded {refund} for duplicates"
        footer += f" • Balance: {player.money}"
        embed.set_footer(text=footer)
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=filename))

    @app_commands.command(name="legacypack")
    async def legacypack(self, interaction: discord.Interaction):
        """Buy a legacy pack with one random legacy club."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        if player.money < LEGACY_PACK_PRICE:
            await interaction.response.send_message(
                f"A legacy pack costs {LEGACY_PACK_PRICE} {settings.currency_name}. You have {player.money}.",
                ephemeral=True,
            )
            return

        ids = [
            club_id
            async for club_id in Club.objects.filter(enabled=True, is_legacy=True).values_list("id", flat=True)
        ]
        if not ids:
            await interaction.response.send_message("There are no legacy clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        try:
            await player.remove_money(LEGACY_PACK_PRICE)
        except ValueError:
            await interaction.followup.send(f"You need {LEGACY_PACK_PRICE} {settings.currency_name} for a legacy pack.")
            return

        try:
            club = await Club.objects.aget(id=random.choice(ids))
            data = await asyncio.to_thread(read_image, club)
            is_new = await record_find(player, club)
        except Exception:
            log.exception("Legacy pack failed")
            await player.add_money(LEGACY_PACK_PRICE)
            await interaction.followup.send("Something went wrong opening your pack, so you were refunded.")
            return

        ext = os.path.splitext(club.image.name)[1] or ".png"
        filename = f"club{ext}"
        status = "(New)" if is_new else "(Duplicate)"
        embed = discord.Embed(
            title="Legacy pack opened!",
            description=f"{LEGACY_MARK} **{club.name}** {status}",
        )
        embed.set_image(url=f"attachment://{filename}")
        embed.set_footer(text=f"Spent {LEGACY_PACK_PRICE} {settings.currency_name} • Balance: {player.money}")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=filename))

    @app_commands.command(name="leaderboard")
    async def leaderboard(self, interaction: discord.Interaction):
        """See which clubs you have caught the most."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
        rows = [row async for row in owned.select_related("club").order_by("-count", "club__name")[:10]]
        if not rows:
            await interaction.followup.send("You haven't found any clubs yet.")
            return

        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for index, row in enumerate(rows):
            marker = medals[index] if index < 3 else f"**{index + 1}.**"
            star = f"{LEGACY_MARK} " if row.club.is_legacy else ""
            shiny = f" (x{row.shiny_count} 💎)" if row.shiny_count else ""
            lines.append(f"{marker} {star}{row.club.name} - x{row.count}{shiny}")

        embed = discord.Embed(title="Your top 10 most caught clubs", description="\n".join(lines))
        embed.set_footer(text=f"{await owned.acount()} different clubs found")
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="favourite")
    @app_commands.describe(slot="Which favourite slot to fill (1-3)", club="One of the clubs you have found")
    async def favourite(self, interaction: discord.Interaction, slot: app_commands.Range[int, 1, 3], club: str):
        """Pick one of your found clubs as a favourite."""
        try:
            club_id = int(club)
        except ValueError:
            await interaction.response.send_message(
                "Please pick a club from the list that appears as you type.", ephemeral=True
            )
            return

        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            owned = (
                await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True)
                .select_related("club")
                .afirst()
            )
            if owned is None:
                await interaction.response.send_message("You haven't found that club yet.", ephemeral=True)
                return

            data = dict(player.extra_data or {})
            raw = data.get(FAVOURITES_KEY, [])
            stored = list(raw) if isinstance(raw, list) else []
            stored = stored[:FAVOURITE_SLOTS]
            stored += [None] * (FAVOURITE_SLOTS - len(stored))

            if club_id in stored and stored.index(club_id) != slot - 1:
                await interaction.response.send_message(
                    f"**{owned.club.name}** is already in slot {stored.index(club_id) + 1}.", ephemeral=True
                )
                return

            stored[slot - 1] = club_id
            data[FAVOURITES_KEY] = stored
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])

        await interaction.response.send_message(
            f"Slot {slot} is now **{owned.club.name}**. Use /{CLUB_GROUP} showcase to show it off!", ephemeral=True
        )

    @favourite.autocomplete("club")
    async def favourite_autocomplete(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
        if current:
            owned = owned.filter(club__name__icontains=current)
        rows = [row async for row in owned.select_related("club").order_by("club__name")[:25]]
        return [app_commands.Choice(name=row.club.name[:100], value=str(row.club_id)) for row in rows]

    @app_commands.command(name="showcase")
    async def showcase(self, interaction: discord.Interaction):
        """Show off your favourite clubs."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        raw = (player.extra_data or {}).get(FAVOURITES_KEY, [])
        stored = list(raw) if isinstance(raw, list) else []
        stored = stored[:FAVOURITE_SLOTS]
        stored += [None] * (FAVOURITE_SLOTS - len(stored))
        ids = [value for value in stored if isinstance(value, int)]
        if not ids:
            await interaction.followup.send(
                f"You haven't picked any favourites yet. Use /{CLUB_GROUP} favourite to choose up to {FAVOURITE_SLOTS}."
            )
            return

        found = {
            row.club_id: (row.club, row.shiny_count > 0)
            async for row in ClubOwnership.objects.filter(
                player=player, club_id__in=ids, club__enabled=True
            ).select_related("club")
        }

        slots = []
        lines = []
        for position, value in enumerate(stored):
            entry = found.get(value) if isinstance(value, int) else None
            if entry is None:
                slots.append(None)
                lines.append(f"**{position + 1}.** Empty slot")
                continue
            club, shiny = entry
            try:
                data = await asyncio.to_thread(read_image, club)
            except Exception:
                log.exception("Could not load the image for club %s", club.name)
                data = None
            slots.append((club.name, data, shiny))
            marks = f"{LEGACY_MARK} " if club.is_legacy else ""
            if shiny:
                marks += f"{SHINY_MARK} "
            lines.append(f"**{position + 1}.** {marks}{club.name}")

        image = await asyncio.to_thread(build_showcase, slots, get_theme(player.extra_data))
        embed = discord.Embed(
            title=f"{interaction.user.display_name}'s favourite clubs",
            description="\n".join(lines),
        )
        embed.set_image(url="attachment://showcase.png")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(image), filename="showcase.png"))


class ClubGame(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns: dict[int, float] = {}
        self.rounds: dict = {}

    @app_commands.command(name=GUESS_COMMAND)
    async def guess_the_club(self, interaction: discord.Interaction):
        """Guess the club from its picture."""
        current = self.rounds.get(interaction.channel_id)
        if current is not None and not current.finished:
            await interaction.response.send_message("There's already a round running in this channel!", ephemeral=True)
            return

        now = time.monotonic()
        wait = self.cooldowns.get(interaction.user.id, 0) - now
        if wait > 0:
            await interaction.response.send_message(f"Slow down! Try again in {int(wait) + 1} seconds.", ephemeral=True)
            return

        picks = await pick_clubs(2 if random.random() < TWIN_CHANCE else 1)
        if not picks:
            await interaction.response.send_message("There are no clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        if len(picks) == 2:
            await self.start_twin(interaction, picks, now)
        else:
            await self.start_single(interaction, picks[0][0], picks[0][1], now)

    async def start_single(self, interaction: discord.Interaction, club: Club, shiny: bool, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            image = await asyncio.to_thread(build_spawn_image, data, club_kind(club, shiny), shiny)
        except Exception:
            log.exception("Could not load the image for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.cooldowns[interaction.user.id] = now + GUESS_COOLDOWN

        reward_amount = club_reward(club, shiny)
        reward = (
            f" The first correct answer wins {reward_amount} {settings.currency_name}."
            if settings.currency_name
            else ""
        )
        lines = ""
        if shiny:
            lines += "💎 **Shiny club!**\n"
        if club.featured:
            lines += "🔥 **Featured club!**\n"
        embed = discord.Embed(
            title="Guess the club!",
            description=(
                f"{lines}Which club is this? You have {GUESS_TIME} seconds.{reward}\n"
                "One wrong guess and you're out for this round."
            ),
        )
        if shiny:
            embed.color = GOLD
        embed.set_image(url="attachment://club.png")

        view = QuizView(club, shiny, accepted_answers(club), embed, interaction.user.id, reward_amount)
        message = await interaction.followup.send(
            embed=embed,
            file=discord.File(io.BytesIO(image), filename="club.png"),
            view=view,
            wait=True,
        )
        view.message = message
        self.rounds[interaction.channel_id] = view

    async def start_twin(self, interaction: discord.Interaction, picks, now: float):
        clubs = [club for club, _ in picks]
        shinies = [shiny for _, shiny in picks]
        try:
            datas = [await asyncio.to_thread(read_image, club) for club in clubs]
            items = [(datas[i], club_kind(clubs[i], shinies[i]), shinies[i]) for i in range(2)]
            image = await asyncio.to_thread(build_twin_image, items)
        except Exception:
            log.exception("Could not build the twin image")
            await interaction.followup.send("Couldn't load the club images, try again.")
            return

        self.cooldowns[interaction.user.id] = now + GUESS_COOLDOWN

        reward_text = ""
        if settings.currency_name:
            left = club_reward(clubs[0], shinies[0])
            right = club_reward(clubs[1], shinies[1])
            reward_text = f" Left pays {left} and right pays {right} {settings.currency_name}."
        intro = (
            f"Two clubs appeared! You have {TWIN_TIME} seconds.{reward_text}\n"
            "Each club has its own buttons. A wrong guess only locks you out of that club."
        )
        embed = discord.Embed(title="Twin round! Guess the clubs")
        if any(shinies):
            embed.color = GOLD
        embed.set_image(url="attachment://twin.png")

        view = TwinQuizView(
            clubs, shinies, [accepted_answers(club) for club in clubs], embed, interaction.user.id, intro
        )
        embed.description = view.render()
        message = await interaction.followup.send(
            embed=embed,
            file=discord.File(io.BytesIO(image), filename="twin.png"),
            view=view,
            wait=True,
        )
        view.message = message
        self.rounds[interaction.channel_id] = view


async def setup(bot):
    post_save.connect(give_coin, sender=BallInstance, dispatch_uid=UID)
    await bot.add_cog(Scudettini(bot))
    await bot.add_cog(ClubGroup(bot))
    await bot.add_cog(ClubGame(bot))


async def teardown(bot):
    post_save.disconnect(sender=BallInstance, dispatch_uid=UID)
