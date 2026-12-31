"""The Transfer Agent: twice a day, at random times between 13:00 and 23:00 UK (by default), he visits one channel for 2 hours with 3 clubs for sale (every visit is over by 23:00, and there are at least 3 hours between the end of one and the start of the next).

This file sits next to __init__.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE (the main file).
- Every card is shiny or better (no normal copies at all). A visit has at most 1 shiny card. Legacy and secret clubs can be cards too.
- The clubs are picked like a spawn picks them; the version of each card is rolled from the weights in the admin panel.
- Prices, odds and stock are in the admin panel (Transfer Agent settings) and are copied into each visit when it is posted.
- Stock is shared by everyone: the shiny card has 3 copies, every other card 1. Every player can buy each card once.
- Buying a club here ticks the Collection Bingo shiny tile like any other copy, but not the wildcard tile (that one is for catches).
"""

import asyncio
import io
import logging
import math
import random
from datetime import datetime, time as dt_time, timedelta, timezone as dt_timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks
from django.utils import timezone
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from bd_models.models import Player
from catchcoins.models import AgentSettings, Club

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

GROUP = "transferagent"
TIERS = ("shiny", "prismatic", "cosmic", "eclipse", "supernova")  # every card is one of these (never normal)
CARDS = 3
CHECK_SECONDS = 30
BUTTON_ID = "catchcoins_agent_{}"
LOCK = asyncio.Lock()  # one buy (or visit change) at a time, so the shared stock can't be oversold

# ---- the settings and the odds ----------------------------------------------------------------------------------------


OLD_PRICES = {"shiny": 1000, "prismatic": 2000, "cosmic": 3000, "eclipse": 5000, "supernova": 10000}  # what the settings row was made with at first
NEW_PRICES = {"shiny": 1000, "prismatic": 2500, "cosmic": 3500, "eclipse": 10000, "supernova": 25000}  # the prices now (a row that still has the old ones is moved up once)
PREVIOUS_PRICES = {"shiny": 1000, "prismatic": 2500, "cosmic": 3500, "eclipse": 10000, "supernova": 20000}  # the prices of the last update (a row that still has these is moved to the new supernova price once)
PRISMATIC_STOCK = 2  # copies of a prismatic card per visit (shiny and the rest come from the admin settings)
ROLE_KEY = "_role"  # the ping role is kept in the offers list as {"_role": id} (so it needs no database change)


async def load_settings() -> AgentSettings:
    row = await AgentSettings.objects.afirst()
    if row is None:
        row = await AgentSettings.objects.acreate()
    if all(int(getattr(row, f"price_{t}")) == OLD_PRICES[t] for t in TIERS) or all(int(getattr(row, f"price_{t}")) == PREVIOUS_PRICES[t] for t in TIERS):  # nobody changed the prices: use the new ones
        for tier, price in NEW_PRICES.items():
            setattr(row, f"price_{tier}", price)
        await row.asave(update_fields=[f"price_{t}" for t in TIERS])
    return row


def cards_of(row) -> list:
    """The cards of the visit (the saved list without the role entry)."""
    return [o for o in (row.offers or []) if isinstance(o, dict) and "club" in o]


def role_of(row) -> int | None:
    for o in row.offers or []:
        if isinstance(o, dict) and isinstance(o.get(ROLE_KEY), int):
            return o[ROLE_KEY]
    return None


def with_role(row, cards: list, role: int | None = None, keep: bool = True) -> list:
    """The offers list to save: the cards plus the ping role (kept from the row unless `role` is given or keep is False)."""
    wanted = role_of(row) if keep and role is None else role
    others = [o for o in (row.offers or []) if isinstance(o, dict) and "club" not in o and ROLE_KEY not in o]  # entries of other files (like the club income settings) stay
    return list(cards) + ([{ROLE_KEY: wanted}] if wanted else []) + others


async def is_active() -> bool:
    """True when the Transfer Agent has a channel (the quest 'Buy 1 item from the Transfer Agent' only comes up then)."""
    row = await AgentSettings.objects.afirst()
    return row is not None and row.channel_id is not None


def price_of(row, tier: str) -> int:
    return int(getattr(row, f"price_{tier}"))


def stock_of(row, tier: str) -> int:
    if tier == "prismatic":
        return PRISMATIC_STOCK
    return int(row.stock_shiny if tier == "shiny" else row.stock_other)


def roll_tiers(row, count: int, rng: random.Random | None = None) -> list:
    """The version of each card. A visit has at most 1 shiny: once one is rolled, shiny is out of the next rolls."""
    rng = rng or random
    tiers: list = []
    for _ in range(count):
        pool = [(t, int(getattr(row, f"odds_{t}"))) for t in TIERS if not (t == "shiny" and "shiny" in tiers)]
        pool = [(t, w) for t, w in pool if w > 0] or [(t, 1) for t, _ in pool]
        tiers.append(rng.choices([t for t, _ in pool], weights=[w for _, w in pool], k=1)[0])
    rng.shuffle(tiers)
    return tiers


async def roll_offers(row, rng: random.Random | None = None) -> list:
    """The 3 cards of a visit: [{"club", "name", "tier", "price", "stock", "left", "buyers"}]. Clubs are picked like a spawn (legacy and secret clubs too)."""
    picks = await CORE.pick_clubs(CARDS, secret=True)
    clubs, seen = [], set()
    for club, _tier in picks:
        if club.id not in seen:
            seen.add(club.id)
            clubs.append(club)
    tiers = roll_tiers(row, len(clubs), rng)
    return [
        {"club": club.id, "name": club.name, "tier": tier, "price": price_of(row, tier), "stock": stock_of(row, tier), "left": stock_of(row, tier), "buyers": []}
        for club, tier in zip(clubs, tiers)
    ]


# ---- when he comes ----------------------------------------------------------------------------------------------------


def window_for(row, day, now: datetime) -> tuple:
    """(start, end) of the arrival window on a UK calendar day, as UTC times."""
    start_h = int(row.earliest_hour)
    end_h = max(int(row.latest_hour), start_h + 1)

    def at(hours: int) -> datetime:
        local = datetime.combine(day, dt_time(0), tzinfo=dt_timezone.utc) + timedelta(hours=hours)
        return local - CORE.uk_offset(local)

    return at(start_h), at(end_h)


def plan_day(row, day, rng: random.Random | None = None) -> list:
    """The start times (UTC) of the visits on one UK calendar day: `visits_per_day` of them (fewer if they do not fit), all inside the hours window, each
    visit over by the latest hour, and at least `min_gap_minutes` between the end of one visit and the start of the next. The same day always gives the
    same plan (unless the settings change), so nothing has to be stored."""
    if rng is None:
        rng = random.Random(f"agent-{day.isoformat()}")
    start, end = window_for(row, day, None)
    open_s = max(1, int(row.open_minutes)) * 60
    gap_s = max(0, int(getattr(row, "min_gap_minutes", 180) or 0)) * 60
    span = (end - start).total_seconds()
    wanted = max(1, int(getattr(row, "visits_per_day", 2) or 1))
    count = wanted
    while count > 1 and count * open_s + (count - 1) * gap_s > span:
        count -= 1
    slack = max(0.0, span - (count * open_s + (count - 1) * gap_s))
    offsets = sorted(rng.uniform(0, slack) for _ in range(count))
    return [start + timedelta(seconds=offsets[n] + n * (open_s + gap_s)) for n in range(count)]


def pick_time(row, now: datetime, rng: random.Random | None = None, allow_today: bool = True, after_visit: bool = False) -> datetime:
    """The next visit time: the first planned start after now (today's plan if `allow_today`, otherwise from tomorrow).
    `after_visit`: a visit has just started, so the next one is at least a full visit plus the gap later (even if the plan said sooner)."""
    local_day = (now + CORE.uk_offset(now)).date()
    earliest = now + timedelta(minutes=1)
    if after_visit:
        earliest = now + timedelta(minutes=int(row.open_minutes) + int(getattr(row, "min_gap_minutes", 180) or 0))
    first = 0 if allow_today else 1
    for offset in range(first, first + 3):
        for start in plan_day(row, local_day + timedelta(days=offset), rng):
            if start >= earliest:
                return start
    return earliest


# ---- the picture ------------------------------------------------------------------------------------------------------

W, H = 1280, 720
SS = 2  # drawn twice as big, then shrunk, so edges are smooth
GOLD_RGB, GOLD_DARK = (222, 176, 78), (120, 84, 24)
TIER_LABEL_RGB = {"shiny": (190, 225, 255), "prismatic": (255, 150, 215), "cosmic": (160, 130, 255), "eclipse": (255, 190, 90), "supernova": (255, 120, 120)}
_BG_CACHE: dict = {}


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _p(x, y):
    return (int(x * SS), int(y * SS))


def _glow(img, cx, cy, r, colour, alpha):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([_p(cx - r, cy - r), _p(cx + r, cy + r)], fill=colour + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.45 * SS))
    img.paste(layer, (0, 0), layer)


def _football(img, x, y, r):
    d = ImageDraw.Draw(img)
    d.ellipse([_p(x - r, y - r), _p(x + r, y + r)], fill=(246, 246, 248), outline=(30, 30, 40), width=max(2, int(r / 9)) * SS)
    pr = r * 0.4
    pent = [(x + pr * math.cos(math.radians(-90 + 72 * k)), y + pr * math.sin(math.radians(-90 + 72 * k))) for k in range(5)]
    d.polygon([_p(*q) for q in pent], fill=(30, 30, 40))
    for k in range(5):
        a = math.radians(-90 + 72 * k)
        ox, oy = x + r * 0.78 * math.cos(a), y + r * 0.78 * math.sin(a)
        d.line([_p(*pent[k]), _p(ox, oy)], fill=(30, 30, 40), width=max(1, int(r / 12)) * SS)
        d.ellipse([_p(ox - r * .2, oy - r * .2), _p(ox + r * .2, oy + r * .2)], fill=(30, 30, 40))


def _backdrop() -> Image.Image:
    """The stadium behind the booth (the same every time, so it is made once)."""
    if "bg" in _BG_CACHE:
        return _BG_CACHE["bg"].copy()
    rng = random.Random(11)
    img = Image.new("RGB", (W * SS, H * SS))
    d = ImageDraw.Draw(img)
    for y in range(H * SS):
        d.line([(0, y), (W * SS, y)], fill=_lerp((6, 10, 28), (22, 38, 78), min(1, y / (H * SS) * 1.3)))
    crowd = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(crowd)
    for tier in range(6):
        y0 = 150 + tier * 46
        cd.rectangle([_p(0, y0), _p(W, y0 + 40)], fill=(10, 16, 36, 255))
        for _ in range(70):
            x, y = rng.randint(0, W), y0 + rng.randint(4, 36)
            colour = rng.choice([(210, 50, 60), (240, 240, 245), (60, 100, 220), (250, 200, 60), (120, 130, 160)])
            cd.ellipse([_p(x - 6, y - 6), _p(x + 6, y + 6)], fill=colour + (rng.randint(110, 200),))
    crowd = crowd.filter(ImageFilter.GaussianBlur(2.2 * SS))
    img.paste(crowd, (0, 0), crowd)
    d = ImageDraw.Draw(img)
    d.rectangle([_p(0, 0), _p(W, 70)], fill=(8, 12, 30))
    d.line([_p(0, 70), _p(W, 70)], fill=(70, 84, 130), width=3 * SS)
    for fx in (110, 330, 640, 950, 1170):
        _glow(img, fx, 52, 90, (255, 246, 215), 120)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([_p(fx - 46, 34), _p(fx + 46, 66)], radius=5 * SS, fill=(34, 40, 62), outline=(100, 110, 150), width=2 * SS)
        for c in range(6):
            d.ellipse([_p(fx - 40 + c * 15, 40), _p(fx - 28 + c * 15, 60)], fill=(255, 252, 232))
    for i in range(-1, 30):
        d.rectangle([_p(i * 48, 600), _p(i * 48 + 48, H)], fill=(20, 76, 42) if i % 2 else (26, 90, 50))
    d.rectangle([_p(0, 600), _p(W, 604)], fill=(210, 226, 212))
    _BG_CACHE["bg"] = img
    return img.copy()


def render_agent(cards: list, closed: bool = False) -> bytes:
    """The booth picture (runs in a thread). cards: [{"data": club picture bytes, "kind", "tier", "price", "left", "stock"}]."""
    font = CORE.get_font
    img = _backdrop()
    d = ImageDraw.Draw(img)
    px0, px1, py0, py1 = 90, 1190, 96, 616
    d.rounded_rectangle([_p(px0 + 8, py0 + 10), _p(px1 + 8, py1 + 10)], radius=20 * SS, fill=(0, 0, 0))
    panel = Image.new("RGB", img.size)
    pd = ImageDraw.Draw(panel)
    for y in range(py0 * SS, py1 * SS):
        pd.line([(px0 * SS, y), (px1 * SS, y)], fill=_lerp((16, 26, 54), (10, 16, 36), (y - py0 * SS) / ((py1 - py0) * SS)))
    for k in range(-12, 40):
        pd.line([_p(px0 + k * 40, py0), _p(px0 + k * 40 - 260, py1)], fill=(20, 32, 64), width=2 * SS)
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([_p(px0, py0), _p(px1, py1)], radius=20 * SS, fill=255)
    img.paste(panel, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([_p(px0, py0), _p(px1, py1)], radius=20 * SS, outline=GOLD_RGB, width=3 * SS)
    d.rounded_rectangle([_p(px0 + 10, py0 + 10), _p(px1 - 10, py1 - 10)], radius=14 * SS, outline=(60, 76, 120), width=1 * SS)
    # the title plaque
    d.rounded_rectangle([_p(350, 112), _p(930, 178)], radius=14 * SS, fill=(8, 12, 30), outline=GOLD_RGB, width=3 * SS)
    d.rounded_rectangle([_p(358, 120), _p(922, 170)], radius=9 * SS, outline=GOLD_DARK, width=1 * SS)
    _football(img, 394, 145, 19)
    _football(img, 886, 145, 19)
    d = ImageDraw.Draw(img)
    d.text(_p(640, 146), "THE TRANSFER AGENT", font=font(38 * SS), fill=(255, 255, 255), anchor="mm", stroke_width=1 * SS, stroke_fill=(30, 40, 80))
    # the cards in glass cases
    n = max(1, len(cards))
    tw, gap = 230, 50
    x0 = int(640 - (n * tw + (n - 1) * gap) / 2)
    for number, card in enumerate(cards):
        x = x0 + number * (tw + gap)
        sold_out = card["left"] <= 0
        cone = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(cone).polygon([_p(x + tw / 2 - 24, 186), _p(x + tw / 2 + 24, 186), _p(x + tw + 30, 470), _p(x - 30, 470)], fill=(255, 244, 214, 30))
        cone = cone.filter(ImageFilter.GaussianBlur(9 * SS))
        img.paste(cone, (0, 0), cone)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([_p(x - 12, 204), _p(x + tw + 12, 204 + tw + 26)], radius=16 * SS, fill=(5, 8, 20), outline=GOLD_RGB, width=3 * SS)
        tile = CORE.make_tile(card["data"], (tw * SS, tw * SS), card["kind"], card["tier"], radius=20 * SS)
        if sold_out:  # a sold out card is greyed out (the see-through corners stay see-through)
            alpha = tile.convert("RGBA").split()[3]
            grey = ImageEnhance.Brightness(ImageEnhance.Color(tile.convert("RGB")).enhance(0.15)).enhance(0.55).convert("RGBA")
            grey.putalpha(alpha)
            tile = grey
        img.paste(tile, _p(x, 216), tile)
        glass = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(glass).polygon([_p(x - 6, 210), _p(x + 80, 210), _p(x + 10, 456), _p(x - 6, 456)], fill=(255, 255, 255, 20))
        img.paste(glass, (0, 0), glass)
        d = ImageDraw.Draw(img)
        d.ellipse([_p(x - 26, 190), _p(x + 18, 234)], fill=GOLD_RGB, outline=GOLD_DARK, width=3 * SS)
        d.text(_p(x - 4, 212), str(number + 1), font=font(28 * SS), fill=(40, 26, 6), anchor="mm")
        tag = "SOLD OUT" if sold_out else f"{card['left']} LEFT"
        d.rounded_rectangle([_p(x + tw - 92, 190), _p(x + tw + 14, 220)], radius=10 * SS, fill=(90, 96, 112) if sold_out else (210, 40, 50), outline=(255, 220, 220), width=2 * SS)
        d.text(_p(x + tw - 39, 205), tag, font=font(17 * SS), fill=(255, 255, 255), anchor="mm")
        d.rounded_rectangle([_p(x - 6, 478), _p(x + tw + 6, 544)], radius=10 * SS, fill=(8, 12, 28), outline=GOLD_RGB, width=2 * SS)
        d.text(_p(x + tw / 2, 492), CORE.TIER_NAME[card["tier"]].upper(), font=font(15 * SS), fill=TIER_LABEL_RGB[card["tier"]], anchor="mm")
        d.line([_p(x + 22, 503), _p(x + tw - 22, 503)], fill=(60, 76, 120), width=1 * SS)
        d.text(_p(x + 54, 525), "FEE", font=font(16 * SS), fill=(150, 166, 210), anchor="mm")
        d.ellipse([_p(x + 78, 513), _p(x + 102, 537)], fill=(255, 204, 60), outline=(150, 100, 10), width=2 * SS)
        d.text(_p(x + 90, 525), "$", font=font(16 * SS), fill=(130, 84, 8), anchor="mm")
        d.text(_p(x + 162, 525), f"{card['price']:,}", font=font(28 * SS), fill=(255, 255, 255), anchor="mm")
    # the desk
    d.polygon([_p(70, 560), _p(1210, 560), _p(1230, 628), _p(50, 628)], fill=(30, 20, 18), outline=(10, 6, 6))
    d.polygon([_p(70, 556), _p(1210, 556), _p(1226, 580), _p(54, 580)], fill=(118, 76, 46), outline=(60, 38, 22))
    d.polygon([_p(90, 560), _p(1190, 560), _p(1202, 576), _p(78, 576)], fill=(28, 36, 52))
    d.line([_p(80, 584), _p(1200, 584)], fill=GOLD_RGB, width=2 * SS)
    for i in range(7):
        d.line([_p(120 + i * 170, 590), _p(120 + i * 170, 622)], fill=(48, 32, 26), width=2 * SS)
    d.polygon([_p(618, 588), _p(662, 588), _p(662, 610), _p(640, 626), _p(618, 610)], fill=(8, 12, 28), outline=GOLD_RGB, width=2 * SS)
    _football(img, 640, 604, 11)
    # the ticker
    d = ImageDraw.Draw(img)
    d.rectangle([_p(0, 656), _p(W, 706)], fill=(8, 12, 28))
    d.line([_p(0, 656), _p(W, 656)], fill=GOLD_RGB, width=3 * SS)
    tag = "CLOSED" if closed else "BREAKING"
    d.rectangle([_p(0, 656), _p(190, 706)], fill=(90, 96, 112) if closed else (210, 40, 50))
    d.text(_p(95, 681), tag, font=font(26 * SS), fill=(255, 255, 255), anchor="mm")
    d.polygon([_p(190, 656), _p(214, 656), _p(190, 706)], fill=(90, 96, 112) if closed else (210, 40, 50))
    text = "The Transfer Agent has left. See you tomorrow!" if closed else "Signings on the table  ·  pick a card below before the window closes"
    d.text(_p(240, 681), text, font=font(24 * SS), fill=(235, 240, 255), anchor="lm")
    out = img.resize((W, H), Image.LANCZOS)
    if closed:
        out = ImageEnhance.Brightness(ImageEnhance.Color(out).enhance(0.25)).enhance(0.7)
    buffer = io.BytesIO()
    out.save(buffer, format="PNG")
    return buffer.getvalue()


async def make_picture(offers: list, closed: bool = False) -> bytes:
    clubs = {club.id: club async for club in Club.objects.filter(id__in=[o["club"] for o in offers]).select_related("family")}
    cards = []
    for offer in offers:
        club = clubs.get(offer["club"])
        if club is None:
            continue
        data = await asyncio.to_thread(CORE.read_image, club)
        cards.append({"data": data, "kind": CORE.club_kind(club, offer["tier"]), "tier": offer["tier"], "price": offer["price"], "left": offer["left"], "stock": offer["stock"]})
    return await asyncio.to_thread(render_agent, cards, closed)


# ---- the message ------------------------------------------------------------------------------------------------------


def offer_lines(offers: list, marks: dict | None = None) -> list:
    marks = marks or {}
    lines = []
    for number, offer in enumerate(offers, 1):
        left = "sold out" if offer["left"] <= 0 else f"{offer['left']} left"
        lines.append(f"**{number}.** {CORE.TIER_EMOJI[offer['tier']]} {marks.get(offer['club'], '')}**{offer['name']}** ({CORE.TIER_NAME[offer['tier']]}) · {offer['price']:,} {CORE.settings.currency_name} · {left}")
    return lines


async def marks_for(offers: list) -> dict:
    clubs = {club.id: club async for club in Club.objects.filter(id__in=[o["club"] for o in offers])}
    return {cid: CORE.club_mark(club) for cid, club in clubs.items()}


def make_embed(offers: list, expires_at: datetime | None, closed: bool, marks: dict | None = None) -> discord.Embed:
    lines = offer_lines(offers, marks)
    if closed:
        text = "**The Transfer Agent has left.** He'll be back later, at a random time.\n\n" + "\n".join(lines)
        embed = discord.Embed(title="🧳 The Transfer Agent", description=text, color=discord.Color.dark_grey())
    else:
        until = f"<t:{int(expires_at.timestamp())}:R>" if expires_at else "soon"
        text = f"He's in town and every club he sells is **shiny or better**. He leaves {until}.\nPress a button to sign a club.\n\n" + "\n".join(lines)
        embed = discord.Embed(title="🧳 The Transfer Agent", description=text, color=CORE.GOLD)
        embed.set_footer(text="You can sign each club once. Once the stock is gone, it's gone for everyone.")
    embed.set_image(url="attachment://agent.png")
    return embed


class AgentView(discord.ui.View):
    """The buy buttons. Their ids are fixed, so after a restart the same buttons keep working (the state is read from the database on every press)."""

    def __init__(self, offers: list | None = None, closed: bool = False):
        super().__init__(timeout=None)
        count = CARDS if offers is None else len(offers)
        for index in range(count):
            offer = offers[index] if offers is not None else None
            if offer is None:
                label, emoji, disabled = "Sign", None, False
            else:
                label = f"#{index + 1} · {offer['price']:,}"
                emoji = CORE.TIER_EMOJI[offer["tier"]]
                disabled = closed or offer["left"] <= 0
            button = discord.ui.Button(
                label=label[:80], emoji=emoji, style=discord.ButtonStyle.secondary if (closed or disabled) else discord.ButtonStyle.success,
                custom_id=BUTTON_ID.format(index), disabled=disabled, row=0,
            )
            button.callback = self.make_callback(index)
            self.add_item(button)

    def make_callback(self, index: int):
        async def callback(interaction: discord.Interaction):
            await buy(interaction, index)

        return callback


async def edit_visit(message, row, closed: bool = False):
    """Redraw the visit's message (the picture, the list, the buttons) after a sale or when he leaves."""
    offers = cards_of(row)
    picture = await make_picture(offers, closed)
    embed = make_embed(offers, row.expires_at, closed, await marks_for(offers))
    await message.edit(embed=embed, attachments=[discord.File(io.BytesIO(picture), filename="agent.png")], view=AgentView(offers, closed))


# ---- buying -----------------------------------------------------------------------------------------------------------


async def announce_sale(message, uid: int, club, tier: str, price: int, left: int):
    """Tell the channel who signed what (pings the buyer, nobody else). A failure is logged and ignored."""
    text = f"{CORE.TIER_EMOJI[tier]} {CORE.club_mark(club)}**{club.name}** ({CORE.TIER_NAME[tier]}) for {price:,} {CORE.settings.currency_name}!" + (" **That was the last copy!**" if left <= 0 else "")
    embed = discord.Embed(description=f"🤝 <@{uid}> signed {text}", color=CORE.GOLD)
    files = []
    try:
        data = await asyncio.to_thread(CORE.read_image, club)
        files.append(discord.File(io.BytesIO(data), filename="signed.png"))
        embed.set_thumbnail(url="attachment://signed.png")
    except Exception:
        log.warning("Could not read the signed club's picture", exc_info=True)
    try:
        await message.channel.send(content=f"<@{uid}>", embed=embed, files=files, allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=uid)], roles=False, everyone=False))
    except Exception:
        log.warning("Could not announce a Transfer Agent sale", exc_info=True)


async def buy(interaction: discord.Interaction, index: int):
    """A press on button `index` of the visit's message."""
    await interaction.response.defer(ephemeral=True)
    uid = interaction.user.id
    message = interaction.message
    done = None  # (club, tier, is_new, price)
    error = None
    async with LOCK:
        row = await load_settings()
        now = timezone.now()
        offers = cards_of(row)
        if not row.message_id or message is None or message.id != row.message_id or row.expires_at is None or now >= row.expires_at:
            error = "The Transfer Agent has left. He'll be back tomorrow!"
        elif index >= len(offers):
            error = "There's no such card."
        else:
            offer = offers[index]
            if uid in offer["buyers"]:
                error = "You already signed this club."
            elif offer["left"] <= 0:
                error = "That one is sold out."
        if error is None:
            offer = offers[index]
            async with CORE.user_lock(uid):
                player, _ = await Player.objects.aget_or_create(discord_id=uid)
                price = int(offer["price"])
                if player.money < price:
                    error = f"That costs {price:,} {CORE.settings.currency_name} and you have {player.money:,}."
                else:
                    club = await Club.objects.filter(id=offer["club"]).select_related("family").afirst()
                    if club is None:
                        error = "That club isn't available any more."
                    else:
                        await player.remove_money(price)
                        try:
                            is_new = await CORE.record_find(player, club, offer["tier"], source="agent")
                        except Exception:
                            log.exception("The Transfer Agent could not give a club")
                            await player.add_money(price)
                            error = "Something went wrong, so you weren't charged."
                        else:
                            offer["left"] -= 1
                            offer["buyers"].append(uid)
                            row.offers = with_role(row, offers)
                            await row.asave(update_fields=["offers"])
                            done = (club, offer["tier"], is_new, price, offer["left"])
        if done is not None:
            try:
                await edit_visit(message, row)
            except Exception:
                log.exception("Could not redraw the Transfer Agent's message")
    if error is not None:
        await interaction.followup.send(error, ephemeral=True)
        return
    club, tier, is_new, price, left = done
    await interaction.followup.send(
        f"✅ You signed {CORE.TIER_EMOJI[tier]} {CORE.club_mark(club)}**{club.name}** ({CORE.TIER_NAME[tier]}) for {price:,} {CORE.settings.currency_name}! {'(New)' if is_new else '(Duplicate)'}",
        ephemeral=True,
    )
    await announce_sale(message, uid, club, tier, price, left)
    await CORE.fire_quest(uid, {"kind": "agent_buy", "tier": tier}, interaction)
    await CORE.fire_quest(uid, {"kind": "pack_open"}, interaction)  # so frames that need clubs are checked


# ---- the visits -------------------------------------------------------------------------------------------------------


class AgentCog(commands.GroupCog, name=GROUP):
    """The Transfer Agent: a daily visitor with 3 shiny-or-better clubs for sale."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(AgentView())  # the buttons of a visit that was posted before a restart keep working
        self.agent_tick.start()

    async def cog_unload(self):
        self.agent_tick.cancel()

    @tasks.loop(seconds=CHECK_SECONDS)
    async def agent_tick(self):
        try:
            await self.tick()
        except Exception:
            log.exception("The Transfer Agent check failed")

    @agent_tick.before_loop
    async def before_tick(self):
        await self.bot.wait_until_ready()

    async def get_channel(self, channel_id: int):
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except discord.HTTPException:
                channel = None
        return channel

    async def close_visit(self, row, channel=None):
        """He leaves: the message is redrawn in grey, the buttons go grey and stop working."""
        if row.message_id and row.channel_id:
            channel = channel or await self.get_channel(row.channel_id)
            if channel is not None:
                try:
                    message = await channel.fetch_message(row.message_id)
                    await edit_visit(message, row, closed=True)
                except discord.HTTPException:
                    log.warning("Could not close the Transfer Agent's message", exc_info=True)
                except Exception:
                    log.exception("Could not close the Transfer Agent's message")
        row.message_id = None
        row.expires_at = None
        row.offers = with_role(row, [])
        await row.asave(update_fields=["message_id", "expires_at", "offers"])

    async def post_visit(self, row, ping: bool = True) -> bool:
        """Post a new visit now (pinging the role, if there is one and `ping`). False when it could not be posted."""
        if not row.channel_id:
            return False
        channel = await self.get_channel(row.channel_id)
        if channel is None:
            log.warning("Could not find the Transfer Agent channel %s", row.channel_id)
            return False
        if row.message_id:
            await self.close_visit(row, channel)
        offers = await roll_offers(row)
        if not offers:
            log.warning("The Transfer Agent has no clubs to sell")
            return False
        expires = timezone.now() + timedelta(minutes=int(row.open_minutes))
        role = role_of(row)
        row.offers, row.expires_at = with_role(row, offers), expires
        picture = await make_picture(offers)
        embed = make_embed(offers, expires, False, await marks_for(offers))
        try:
            ping_role = role if (ping and role) else None
            message = await channel.send(
                content=f"<@&{ping_role}> 🕴️ The Transfer Agent has arrived!" if ping_role else None,
                embed=embed,
                file=discord.File(io.BytesIO(picture), filename="agent.png"),
                view=AgentView(offers),
                allowed_mentions=discord.AllowedMentions(roles=[discord.Object(id=ping_role)] if ping_role else False, users=False, everyone=False),
            )
        except (discord.HTTPException, OSError):
            log.exception("Could not post the Transfer Agent")
            row.offers, row.expires_at = with_role(row, [], role), None
            return False
        row.message_id = message.id
        await row.asave(update_fields=["offers", "expires_at", "message_id"])
        return True

    @staticmethod
    def outside_hours(row) -> bool:
        """The planned visit falls outside the Transfer Agent's hours (UK time), for example one planned before the hours were changed."""
        due = row.next_due
        if due is None:
            return False
        if due.tzinfo is None:
            due = due.replace(tzinfo=dt_timezone.utc)
        hour = (due + CORE.uk_offset(due)).hour
        start_h = int(row.earliest_hour)
        return not (start_h <= hour < max(int(row.latest_hour), start_h + 1))

    async def tick(self):
        async with LOCK:
            row = await load_settings()
            if row.channel_id is None:
                return
            now = timezone.now()
            if row.message_id and (row.expires_at is None or now >= row.expires_at):
                await self.close_visit(row)
            if row.next_due is None or self.outside_hours(row):  # a visit planned under the old morning hours is planned again
                row.next_due = pick_time(row, now)
                await row.asave(update_fields=["next_due"])
                return
            if now >= row.next_due:
                row.next_due = pick_time(row, now, after_visit=True)  # the next planned visit (2 a day by default, at least the gap after this one ends)
                await row.asave(update_fields=["next_due"])
                await self.post_visit(row)

    async def set_channel(self, channel_id: int | None):
        async with LOCK:
            row = await load_settings()
            if row.message_id:
                await self.close_visit(row)
            row.channel_id = channel_id
            row.next_due = pick_time(row, timezone.now()) if channel_id else None
            await row.asave(update_fields=["channel_id", "next_due"])
            return row.next_due

    # ---- the commands (admins only) -----------------------------------------------------------------------------------
    @staticmethod
    async def allowed(interaction: discord.Interaction, what: str) -> bool:
        ok = await CORE.is_admin(interaction)
        if not ok and interaction.guild is not None:
            ok = bool(getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.manage_guild)
        if not ok:
            await interaction.response.send_message(f"Only admins (Manage Server) can {what}.", ephemeral=True)
        return ok

    @app_commands.command(name="channel", description="Admins: the channel the Transfer Agent visits twice a day (no channel = off)")
    @app_commands.describe(channel="Where he sets up his stall. Leave empty to turn him off")
    async def channel_command(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        if not await self.allowed(interaction, "set the Transfer Agent's channel"):
            return
        if channel is None:
            await self.set_channel(None)
            await interaction.response.send_message("✅ The Transfer Agent won't visit any more.", ephemeral=True)
            return
        me = channel.guild.me if channel.guild is not None else None
        if me is not None:
            perms = channel.permissions_for(me)
            missing = [label for label, ok in (("View Channel", perms.view_channel), ("Send Messages", perms.send_messages), ("Embed Links", perms.embed_links), ("Attach Files", perms.attach_files)) if not ok]
            if missing:
                await interaction.response.send_message(f"I need these permissions in {channel.mention} first: {', '.join(missing)}.", ephemeral=True)
                return
        due = await self.set_channel(channel.id)
        await interaction.response.send_message(f"✅ The Transfer Agent will visit {channel.mention} twice a day (random times, 1pm to 11pm UK time). His first visit is <t:{int(due.timestamp())}:R>.", ephemeral=True)

    @app_commands.command(name="role", description="Admins: the role pinged when the Transfer Agent arrives (no role = no ping)")
    @app_commands.describe(role="The role to ping. Leave empty to stop pinging")
    async def role_command(self, interaction: discord.Interaction, role: discord.Role | None = None):
        if not await self.allowed(interaction, "set the Transfer Agent's ping role"):
            return
        async with LOCK:
            row = await load_settings()
            row.offers = with_role(row, cards_of(row), role.id if role else None, keep=role is not None)
            await row.asave(update_fields=["offers"])
        if role is None:
            await interaction.response.send_message("✅ The Transfer Agent won't ping a role any more.", ephemeral=True)
            return
        note = ""
        channel = interaction.guild.get_channel(row.channel_id) if (interaction.guild is not None and row.channel_id) else None
        me = interaction.guild.me if interaction.guild is not None else None
        if not role.mentionable and not (channel is not None and me is not None and channel.permissions_for(me).mention_everyone):
            note = f"\n⚠️ {role.mention} isn't mentionable and I don't have the Mention All Roles permission in his channel, so the ping won't notify anyone. Make the role mentionable or give me that permission."
        await interaction.response.send_message(f"✅ {role.mention} will be pinged when the Transfer Agent arrives (not by /{GROUP} postnow).{note}", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(name="postnow", description="Admins: send the Transfer Agent to the channel right now (for testing)")
    async def postnow(self, interaction: discord.Interaction):
        if not await self.allowed(interaction, "send the Transfer Agent"):
            return
        await interaction.response.defer(ephemeral=True)
        async with LOCK:
            row = await load_settings()
            if not row.channel_id:
                await interaction.followup.send(f"Set his channel first with /{GROUP} channel.", ephemeral=True)
                return
            posted = await self.post_visit(row, ping=False)
        await interaction.followup.send("✅ He's here." if posted else "I couldn't post him. Check the channel and the logs.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(AgentCog(bot))
