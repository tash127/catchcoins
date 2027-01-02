"""
/sacrifice market (the Dark Void Market): buy Dark Void copies of the clubs that players sacrificed to the bounties.

- A sacrificed club gets a listing of 3 copies shared by everyone (a sacrifice tops it up to 3, never above). It is on sale once that club is off the bounty list.
- Every copy is a Dark Void ⛓️ copy and costs 5,000 coins (CORE.MARKET_PRICE), a legacy club 7,500 (CORE.LEGACY_MARKET_PRICE, see price_of). You can buy one copy per listing: after you bought it the club is hidden
  for you until it sold out and is listed again. A sold out listing stays 24 hours (owners see OWNED, everyone else SOLD OUT), then it is removed.
- The picture shows 3 clubs per page on a dark red background (the same for everyone), with the stock and the price. The buttons
  Buy 1 / 2 / 3 ask for a confirmation, Previous / Next change the page.
- A page with fewer than 3 clubs fills the empty slots with background art (market_art.py: a storm over a castle, a sigil and a hazard sign).
- A bought club goes through record_find (source "market"), so it gives club pass XP and ticks the bingo card (not the Wildcard).
- Announcements: when a club ENTERS the market (its listing has copies and the club is off the altar) the bot posts a message in the market channel
  (/sacrifice marketchannel) with the club's picture, the price and the stock, pings the market role (/sacrifice marketpingrole) and puts a Buy button
  under it that keeps working after restarts. Each listing is announced once (BountyListing.announced); a club that sells out and is sacrificed again
  gets a fresh listing and a new message. Nothing is posted when a club goes onto the altar or is sacrificed.
"""

import asyncio
import io
import logging
import math
import random
from datetime import timedelta

import discord
from django.utils import timezone
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from bd_models.models import Player
from catchcoins.models import Bounty, BountyListing, Club, MarketSettings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

PAGE_SIZE = 3
SOLD_OUT_HOURS = 24  # a sold-out listing stays in the market this long (owners see OWNED, everyone else SOLD OUT)
VIEW_SECONDS = 300
SW, SH, PAD, HEAD, FOOT = 392, 600, 28, 150, 84  # slot width/height, gap, header and footer height
WIDTH = PAGE_SIZE * SW + (PAGE_SIZE + 1) * PAD
HEIGHT = HEAD + SH + FOOT + PAD
TIER_WORD = {"darkvoid": "Dark Void"}
TIER_MARK = {"darkvoid": " ⛓️"}
MARKET_LOCK = asyncio.Lock()  # one purchase at a time
_BACKDROP: Image.Image | None = None


# ------------------------------------------------------------------ the background (the same for everybody)
def _vertical(w: int, h: int, top, bottom, power: float = 1.0) -> Image.Image:
    gradient = Image.linear_gradient("L").resize((w, h))
    if power != 1.0:
        gradient = gradient.point(lambda v: int(255 * (v / 255) ** power))
    return ImageOps.colorize(gradient, top, bottom)


def _radial(w: int, h: int, cx: int, cy: int, rx: int, ry: int, strength: float = 1.0) -> Image.Image:
    """A soft white blob (an L mask the size of the picture)."""
    blob = ImageOps.invert(Image.radial_gradient("L").resize((2 * rx, 2 * ry)))
    blob = blob.point(lambda v: int(strength * v * v / 255))
    full = Image.new("L", (w, h), 0)
    full.paste(blob, (cx - rx, cy - ry))
    return full


def _skyline(base_y: int, color, step: int, tall: int, seed: int, spiky: float) -> Image.Image:
    r = random.Random(seed)
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    xx = -20
    while xx < WIDTH + 40:
        w = r.randint(step, step * 2)
        h = r.randint(tall // 3, tall)
        if r.random() < spiky:  # a spire
            d.polygon([(xx, base_y), (xx + w * 0.15, base_y - h * 0.55), (xx + w * 0.5, base_y - h), (xx + w * 0.85, base_y - h * 0.55), (xx + w, base_y)], fill=color)
            d.rectangle([xx + w * 0.3, base_y - h * 0.6, xx + w * 0.7, base_y], fill=color)
        else:  # a ruined wall with a broken top and a glowing pointed window
            d.rectangle([xx, base_y - h * 0.5, xx + w, base_y], fill=color)
            for k in range(r.randint(2, 4)):
                bx = xx + k * w / 3.2
                d.polygon([(bx, base_y - h * 0.5), (bx + 8, base_y - h * 0.5 - r.randint(6, 26)), (bx + 18, base_y - h * 0.5)], fill=color)
            wx = xx + w * 0.5
            d.polygon([(wx - 9, base_y - h * 0.2), (wx - 9, base_y - h * 0.38), (wx, base_y - h * 0.5), (wx + 9, base_y - h * 0.38), (wx + 9, base_y - h * 0.2)], fill=(210, 60, 30, 70))
        xx += w - r.randint(0, step // 2)
    return layer


def build_backdrop() -> Image.Image:
    """A scary red place: blood moon, ruined spires, fog, hanging chains, a faint sigil, cracked lava ground and embers."""
    rng = random.Random(11)
    W, H = WIDTH, HEIGHT
    img = _vertical(W, H, (126, 16, 24), (9, 3, 6), 0.62).convert("RGBA")
    mx, my, mr = W - 250, 92, 92
    halo = _radial(W, H, mx, my, 330, 330, 0.8)
    img = Image.composite(Image.new("RGBA", (W, H), (176, 26, 20, 255)), img, halo)
    glow_h = 200
    lava = Image.linear_gradient("L").resize((W, glow_h)).point(lambda v: int(0.6 * v * v / 255))
    lava_mask = Image.new("L", (W, H), 0)
    lava_mask.paste(lava, (0, H - glow_h))
    img = Image.composite(Image.new("RGBA", (W, H), (150, 40, 12, 255)), img, lava_mask)

    # the moon
    size = 2 * mr
    noise = CORE.noise_field((size, size), 5)
    face = ImageOps.colorize(noise, (112, 12, 14), (226, 54, 38)).convert("RGBA")
    ring = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(ring).ellipse([0, 0, size * 4 - 1, size * 4 - 1], fill=255)
    img.paste(face, (mx - mr, my - mr), ring.resize((size, size), Image.Resampling.LANCZOS))

    # far ruins, fog, near ruins
    img = Image.alpha_composite(img, _skyline(HEAD + 40, (46, 8, 14, 255), 60, 150, 3, 0.7).filter(ImageFilter.GaussianBlur(1.4)))
    fog = CORE.noise_field((W // 4, H // 4), 4).resize((W, H), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(10))
    fog = fog.point(lambda v: max(0, min(255, (v - 107) * 2)))
    band = Image.linear_gradient("L").resize((W, H)).point(lambda v: int(255 * math.exp(-(((v / 255 * H) - (HEAD + 20)) / 90.0) ** 2)))
    fog_mask = ImageChops.multiply(fog, band).point(lambda v: int(v * 0.6))
    img = Image.composite(Image.new("RGBA", (W, H), (150, 30, 38, 255)), img, fog_mask)
    img = Image.alpha_composite(img, _skyline(HEAD + 52, (14, 3, 6, 255), 70, 110, 9, 0.5))

    # chains in the gaps between the slots
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for k in range(PAGE_SIZE + 1):
        cx = PAD // 2 + k * (SW + PAD)
        yy = 0
        while yy < H - FOOT - 10:
            d.ellipse([cx - 6, yy, cx + 6, yy + 22], outline=(120, 118, 124, 220), width=3)
            d.ellipse([cx - 3, yy + 14, cx + 3, yy + 34], outline=(80, 78, 84, 200), width=3)
            yy += 30
    img = Image.alpha_composite(img, layer)

    # a faint sigil in the middle
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy, r = W // 2, HEAD + SH // 2 + 20, 270
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(230, 50, 50, 120), width=5)
    d.ellipse([cx - r + 24, cy - r + 24, cx + r - 24, cy + r - 24], outline=(230, 50, 50, 70), width=3)
    points = [(cx + r * math.cos(math.radians(-90 + 144 * k)), cy + r * math.sin(math.radians(-90 + 144 * k))) for k in range(6)]
    d.line(points, fill=(230, 50, 50, 110), width=5)
    img = Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(1.5)))

    # cracked ground with lava
    ground = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(ground)
    gy = H - FOOT
    g.rectangle([0, gy, W, H], fill=(10, 3, 5, 255))
    for _ in range(16):
        px, py = rng.randint(0, W), gy + rng.randint(4, 20)
        points = [(px, py)]
        for _ in range(rng.randint(4, 8)):
            px += rng.randint(-50, 50)
            py = min(H, py + rng.randint(6, 18))
            points.append((px, py))
        g.line(points, fill=(255, 90, 30, 255), width=3)
        g.line(points, fill=(255, 190, 80, 255), width=1)
    img = Image.alpha_composite(img, ground.filter(ImageFilter.GaussianBlur(7)))
    img = Image.alpha_composite(img, ground)

    # embers
    embers = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    e = ImageDraw.Draw(embers)
    for _ in range(150):
        ex, ey = rng.randint(0, W), int(H - (rng.random() ** 1.7) * H)
        s = rng.choice([2, 2, 3, 4])
        e.ellipse([ex - s, ey - s, ex + s, ey + s], fill=rng.choice([(255, 150, 60), (255, 110, 40), (255, 200, 100)]) + (rng.randint(130, 245),))
    img = Image.alpha_composite(img, embers.filter(ImageFilter.GaussianBlur(5)))
    img = Image.alpha_composite(img, embers)

    # dark corners
    vignette = Image.radial_gradient("L").resize((W, H)).point(lambda v: int(0.62 * v * v / 255))
    img = Image.composite(Image.new("RGBA", (W, H), (0, 0, 0, 255)), img, vignette)
    return img


def backdrop() -> Image.Image:
    global _BACKDROP
    if _BACKDROP is None:
        _BACKDROP = build_backdrop()
    return _BACKDROP.copy()


# ------------------------------------------------------------------ the picture
_EMPTY_ART: dict = {}


def empty_art(variant: int) -> Image.Image:
    """The art of a slot without a club (2 versions, drawn once)."""
    variant %= 2
    if variant not in _EMPTY_ART:
        _EMPTY_ART[variant] = CORE.load_sibling("market_art").empty_slot_art(SW, SH, variant)
    return _EMPTY_ART[variant]


def grey_out_owned(canvas: Image.Image, x: int, y: int, w: int, h: int, radius: int = 26, word: str = "OWNED") -> None:
    """Grey a finished slot out and lay a slanted OWNED (or SOLD OUT) band over it (in place)."""
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    region = canvas.crop((x, y, x + w, y + h)).convert("RGB")
    grey = ImageEnhance.Brightness(ImageEnhance.Color(region).enhance(0.08)).enhance(0.5).convert("RGBA")
    layer = grey.copy()
    ImageDraw.Draw(layer).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, outline=(110, 110, 118, 255), width=4)
    band = Image.new("RGBA", (w + 240, 96), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rectangle([0, 0, w + 240, 96], fill=(12, 12, 16, 215))
    bd.line([(0, 3), (w + 240, 3)], fill=(150, 150, 160, 255), width=3)
    bd.line([(0, 92), (w + 240, 92)], fill=(150, 150, 160, 255), width=3)
    bd.text(((w + 240) / 2, 48), word, font=CORE.get_font(62 if len(word) < 7 else 52), fill=(225, 225, 232, 255), anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0, 255))
    band = band.rotate(14, expand=True, resample=Image.Resampling.BICUBIC)
    layer.alpha_composite(band, ((w - band.width) // 2, (h - band.height) // 2 - 20))
    canvas.paste(layer, (x, y), mask)


def render_market(items: list, images: dict, page: int, pages: int, total: int) -> bytes:
    """items: [(club, tier, copies on sale, price[, owned])] for this page (up to 3). images: {club id: image bytes}.
    An owned club (this player already bought it) stays in its slot, greyed out with an OWNED band."""
    canvas = backdrop()
    dr = ImageDraw.Draw(canvas, "RGBA")
    title_font, small_font, name_font, price_font, stock_font, note_font = (CORE.get_font(n) for n in (62, 28, 36, 40, 28, 24))
    dr.text((PAD, 44), "DARK VOID MARKET", font=title_font, fill=(240, 228, 210, 255), stroke_width=3, stroke_fill=(30, 0, 4, 255))
    dr.text((WIDTH - PAD - 6, 120), (f"Page {page + 1}/{pages} · {total} for sale" if items else "0 for sale"), font=small_font, fill=(255, 190, 170, 255), anchor="rs", stroke_width=2, stroke_fill=(30, 0, 4, 255))
    for index, row in enumerate(items):
        club, tier, stock, price = row[:4]
        owned = len(row) > 4 and bool(row[4])
        sx = PAD + index * (SW + PAD)
        sy = HEAD + PAD // 2
        special = tier != "normal"
        outline, line_width = (150, 40, 46, 255), 3
        if special:
            outline, line_width = CORE.TIER_OUTLINE[tier], 6
        elif club.is_legacy:
            outline, line_width = (255, 200, 60, 255), 6
        panel = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle([0, 0, SW - 1, SH - 1], radius=26, fill=(18, 8, 12, 214))
        canvas.alpha_composite(panel, (sx, sy))
        on_art = tier in CORE.ART_TIERS
        if on_art:
            art = CORE.slot_art(tier, SW + 1, SH + 1, 26, (SW - 60, 330), 40 + 165, True)
            canvas.paste(art, (sx, sy), art)
        dr.rounded_rectangle([sx, sy, sx + SW, sy + SH], radius=26, outline=outline, width=line_width)
        data = images.get(club.id)
        if data:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    logo = ImageOps.contain(source.convert("RGBA"), (SW - 70, 330))
                logo = CORE.apply_tier(logo, tier)
                canvas.paste(logo, (sx + (SW - logo.width) // 2, sy + 56 + (330 - logo.height) // 2), logo)
            except Exception:
                log.exception("Could not draw a Dark Void Market image")
        if special:
            CORE.add_sparkles(dr, (sx + 20, sy + 60, sx + SW - 20, sy + 380), 6, 8, 16, CORE.TIER_SPARKS[tier])
        name = CORE.fit_text(dr, club.name, name_font, SW - 30)
        name_width = dr.textlength(name, font=name_font)
        dr.text((sx + (SW - name_width) / 2, sy + 398), name, font=name_font, fill=(250, 244, 236, 255), stroke_width=3 if on_art else 1, stroke_fill=(0, 0, 0, 230))
        left = f"{stock} of {CORE.MARKET_STOCK} left" if stock > 0 else "Sold out"
        left_width = dr.textlength(left, font=stock_font)
        dr.rounded_rectangle([sx + 14, sy + 14, sx + 14 + left_width + 26, sy + 54], radius=14, fill=(0, 0, 0, 175))
        dr.text((sx + 27, sy + 34), left, font=stock_font, fill=(255, 255, 255, 255), anchor="lm")
        if special:
            CORE.draw_tier_symbols(canvas, dr, sx + SW - 14, sy + 14, (tier,))
        if club.is_legacy:
            CORE.draw_star(dr, sx + SW - (74 if special else 40), sy + 34, 16, (255, 200, 60, 255))
        dr.line([(sx + 30, sy + 458), (sx + SW - 30, sy + 458)], fill=(150, 40, 46, 255), width=2)
        price_text = f"{price:,} coins"
        price_width = dr.textlength(price_text, font=price_font)
        dr.rounded_rectangle([sx + SW / 2 - price_width / 2 - 26, sy + 476, sx + SW / 2 + price_width / 2 + 26, sy + 530], radius=18, fill=(86, 14, 22, 245), outline=(214, 60, 64, 255), width=3)
        dr.text((sx + SW / 2, sy + 504), price_text, font=price_font, fill=(255, 214, 130, 255), anchor="mm")
        limit_text = "Limit 1 per player"
        dr.text((sx + SW / 2, sy + 542 + 1), limit_text, font=CORE.get_font(21), fill=(255, 190, 170, 255), anchor="mm", stroke_width=2, stroke_fill=(20, 0, 4, 255))
        label = TIER_WORD.get(tier, tier.title())
        icon = CORE.tier_icon(tier, 30) if tier in TIER_WORD else None
        label_width = dr.textlength(label, font=note_font) + (38 if icon else 0)
        label_x = sx + SW / 2 - label_width / 2
        if icon:
            canvas.paste(icon, (int(label_x), sy + 566 - 15), icon)  # the ⛓️ symbol, drawn (the font has no emoji)
            label_x += 38
        dr.text((label_x, sy + 566), label, font=note_font, fill=(235, 205, 205, 255), anchor="lm", stroke_width=3 if on_art else 0, stroke_fill=(0, 0, 0, 230))
        if owned:
            grey_out_owned(canvas, sx, sy, SW, SH)
        elif stock <= 0:
            grey_out_owned(canvas, sx, sy, SW, SH, word="SOLD OUT")
    for index in range(len(items), PAGE_SIZE):  # the slots without a club get the empty-slot art
        sx = PAD + index * (SW + PAD)
        sy = HEAD + PAD // 2
        try:
            art = empty_art(index - len(items))
            canvas.alpha_composite(art, (sx, sy))
            dr.rounded_rectangle([sx, sy, sx + SW, sy + SH], radius=26, outline=(150, 40, 46, 255), width=3)
        except Exception:
            log.exception("Could not draw the empty Dark Void Market slot")
    all_owned = bool(items) and all((len(row) > 4 and row[4]) or row[2] <= 0 for row in items)
    hint = ("Nothing left to buy on this page · 1 copy per club for each player" if all_owned else "Pick a club below to buy it · 1 copy per club for each player") if items else "Nothing for sale right now · check back after the next bounty ends"
    dr.text((WIDTH // 2, HEIGHT - 40), hint, font=CORE.get_font(26), fill=(255, 200, 180, 255), anchor="mm", stroke_width=2, stroke_fill=(20, 0, 4, 255))
    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    return out.getvalue()


# ------------------------------------------------------------------ what is on sale
async def market_entries(user_id: int) -> list:
    """[(club, "darkvoid", copies, price)] this player can buy, newest first. A club on a running bounty is not for sale yet, and a club
    this player already bought from its current listing is hidden for them."""
    blocked = {cid async for cid in Bounty.objects.filter(active=True).values_list("club_id", flat=True)}
    query = BountyListing.objects.filter(club__enabled=True, stock__gt=0)
    if blocked:
        query = query.exclude(club_id__in=blocked)
    rows = [(listing.club_id, listing.stock, listing.updated, listing.buyers or []) async for listing in query]
    rows = [row for row in rows if user_id not in row[3]]
    if not rows:
        return []
    clubs = {club.id: club async for club in Club.objects.filter(id__in={row[0] for row in rows})}
    rows.sort(key=lambda row: (-row[2].timestamp(), row[0]))
    return [(clubs[club_id], "darkvoid", stock, price_of(clubs[club_id])) for club_id, stock, _updated, _buyers in rows if club_id in clubs]


def price_of(club) -> int:
    """What one Dark Void copy of this club costs: 7,500 for a legacy club, 5,000 for every other club."""
    return CORE.LEGACY_MARKET_PRICE if club.is_legacy else CORE.MARKET_PRICE


async def market_listing(user_id: int) -> list:
    """Like market_entries, but the clubs this player already bought from their current listing stay in as owned, and a listing that sold out
    stays for SOLD_OUT_HOURS hours: [(club, "darkvoid", copies left, price, owned)]. Owned ones are greyed out with an OWNED band, sold out ones
    with SOLD OUT, and neither can be bought. Old sold-out listings are removed here."""
    cutoff = timezone.now() - timedelta(hours=SOLD_OUT_HOURS)
    try:
        await BountyListing.objects.filter(stock__lte=0, updated__lt=cutoff).adelete()
    except Exception:
        log.warning("Could not remove the old sold-out listings", exc_info=True)
    blocked = {cid async for cid in Bounty.objects.filter(active=True).values_list("club_id", flat=True)}
    query = BountyListing.objects.filter(club__enabled=True)
    if blocked:
        query = query.exclude(club_id__in=blocked)
    rows = [(listing.club_id, listing.stock, listing.updated, user_id in (listing.buyers or [])) async for listing in query]
    if not rows:
        return []
    clubs = {club.id: club async for club in Club.objects.filter(id__in={row[0] for row in rows})}
    rows.sort(key=lambda row: (row[1] <= 0, -row[2].timestamp(), row[0]))  # sold out ones go last
    return [(clubs[club_id], "darkvoid", stock, price_of(clubs[club_id]), owned) for club_id, stock, _updated, owned in rows if club_id in clubs]


async def buy_one(user_id: int, club_id: int, tier: str = "darkvoid"):
    """Buy one Dark Void copy. Returns (error text or None, info). You are only charged when you really get the copy."""
    async with MARKET_LOCK:
        if await Bounty.objects.filter(active=True, club_id=club_id).aexists():
            return "That club is back on the altar, so it left the Dark Void Market.", None
        club = await Club.objects.filter(pk=club_id, enabled=True).afirst()
        if club is None:
            return "That club isn't available.", None
        price = price_of(club)
        listing = await BountyListing.objects.filter(club_id=club_id).afirst()
        if listing is None or listing.stock <= 0:
            return "Someone just bought the last one. You were not charged.", None
        if user_id in (listing.buyers or []):
            return "You already bought a copy of this club from this listing (limit 1 per player). It comes back when the club is sacrificed again.", None
        if not await CORE.charge_coins(user_id, price):
            return f"You need **{price:,}** {CORE.money_name()} for that.", None
        listing.stock -= 1
        listing.buyers = list(listing.buyers or []) + [user_id]
        try:
            await listing.asave(update_fields=["stock", "buyers", "updated"])  # at 0 it stays 24 hours as sold out, then it is removed
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            is_new = await CORE.record_find(player, club, "darkvoid", source="market")
        except Exception:
            log.exception("Could not give a Dark Void Market copy")
            try:
                await BountyListing.objects.aupdate_or_create(club_id=club_id, defaults={"stock": min(CORE.MARKET_STOCK, listing.stock + 1), "buyers": [b for b in listing.buyers if b != user_id]})
            except Exception:
                log.exception("Could not give the market copy back")
            await CORE.pay_coins(user_id, price)
            return "Something went wrong, so nothing was bought and you were not charged.", None
    if CORE.MARKET_BOT[0] is not None:
        schedule_refresh(CORE.MARKET_BOT[0], club_id)
    return None, {"club": club, "tier": "darkvoid", "price": price, "new": bool(is_new)}


async def market_files(entries: list, page: int, total: int):
    """(picture file, number of pages, items on this page)."""
    pages = max(1, math.ceil(len(entries) / PAGE_SIZE))
    page = max(0, min(page, pages - 1))
    items = entries[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    images = {}
    for club, *_rest in items:
        try:
            images[club.id] = await asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.warning("Could not read a club image for the Dark Void Market", exc_info=True)
    data = await asyncio.to_thread(render_market, items, images, page, pages, total)
    return discord.File(io.BytesIO(data), filename="market.png"), pages, items, page


def market_embed(items: list, page: int, pages: int, balance: int | None) -> discord.Embed:
    lines = []
    for number, row in enumerate(items, start=1):
        club, tier, stock, price = row[:4]
        if len(row) > 4 and row[4]:
            lines.append(f"**{number}.** **{club.name}**{TIER_MARK[tier]} · ✅ Owned")
        else:
            if stock <= 0:
                lines.append(f"**{number}.** **{club.name}**{TIER_MARK[tier]} · ❌ Sold out")
            else:
                lines.append(f"**{number}.** **{club.name}**{TIER_MARK[tier]} · {price:,} {CORE.money_name()} · {stock} of {CORE.MARKET_STOCK} left · limit 1 per player")
    text = "\n".join(lines)
    if balance is not None:
        text += ("\n\n" if text else "") + f"💰 Your balance: **{balance:,}** {CORE.money_name()}"
    embed = discord.Embed(title="🩸 Dark Void Market", description=text or None, color=discord.Color.from_rgb(150, 20, 30))
    embed.set_image(url="attachment://market.png")
    if items:
        embed.set_footer(text=f"Page {page + 1}/{pages} · Sacrificed clubs go on sale here as Dark Void ⛓️ when they leave the altar")
    else:
        embed.set_footer(text="The Dark Void Market is empty right now. Clubs appear here as Dark Void ⛓️ copies after players sacrifice them to a bounty and that bounty is over. Each listing has 3 copies for everyone and you can buy 1 copy of each.")
    return embed


class MarketView(discord.ui.View):
    """The buttons under the market picture: Buy 1 / 2 / 3 and Previous / Next."""

    def __init__(self, user_id: int, entries: list, page: int = 0):
        super().__init__(timeout=VIEW_SECONDS)
        self.user_id = user_id
        self.entries = entries
        self.page = page
        self.items: list = []
        self.pages = 1
        self.balance: int | None = None
        self.origin: discord.Interaction | None = None
        self.bought: set = set()  # clubs bought in this view: they stay on screen as owned even when that was the last copy

    def sync(self):
        shown = len(self.items)
        for number, button in enumerate((self.buy1, self.buy2, self.buy3)):
            button.disabled = number >= shown or bool(len(self.items[number]) > 4 and self.items[number][4]) or self.items[number][2] <= 0
        self.previous.disabled = self.page <= 0
        self.next.disabled = self.page >= self.pages - 1
        for button in (self.buy1, self.buy2, self.buy3, self.previous, self.next):  # an empty market shows no buttons at all
            if shown == 0 and button in self.children:
                self.remove_item(button)
            elif shown > 0 and button not in self.children:
                self.add_item(button)

    async def payload(self) -> dict:
        try:
            me, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            self.balance = int(me.money)
        except Exception:
            log.warning("Could not read the balance for the market", exc_info=True)
        total = sum(entry[2] for entry in self.entries if not (len(entry) > 4 and entry[4]))
        file, self.pages, self.items, self.page = await market_files(self.entries, self.page, total)
        self.sync()
        return {"embed": market_embed(self.items, self.page, self.pages, self.balance), "attachments": [file], "view": self}

    async def reload(self):
        old = list(self.entries)
        fresh = await market_listing(self.user_id)
        shown = {row[0].id for row in fresh}
        for index, row in enumerate(old):  # a club bought here whose listing sold out is gone from the database: keep it, greyed out, where it was
            if row[0].id in self.bought and row[0].id not in shown:
                fresh.insert(min(index, len(fresh)), (row[0], row[1], 0, row[3], True))
            elif row[0].id in self.bought:
                fresh = [(r[0], r[1], r[2], r[3], True) if r[0].id == row[0].id else r for r in fresh]
        self.entries = fresh

    async def refresh(self):
        """After a purchase: show what is left."""
        if self.origin is None:
            return
        try:
            await self.reload()
            await self.origin.edit_original_response(**await self.payload())
        except Exception:
            log.warning("Could not refresh the Dark Void Market", exc_info=True)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your market view. Run /sacrifice market yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    async def buy(self, interaction: discord.Interaction, slot: int):
        if slot >= len(self.items):
            await interaction.response.send_message("There's nothing in that slot.", ephemeral=True)
            return
        club, tier, stock, price = self.items[slot][:4]
        if len(self.items[slot]) > 4 and self.items[slot][4]:
            await interaction.response.send_message("You already own this one from its current listing (limit 1 per player). It comes back when the club is sacrificed again.", ephemeral=True)
            return
        if stock <= 0:
            await interaction.response.send_message("That club is sold out. It comes back when it is sacrificed again.", ephemeral=True)
            return
        version = f" {CORE.TIER_EMOJI[tier]} {CORE.TIER_NAME[tier]}"
        try:
            me, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            balance = int(me.money)
        except Exception:
            balance = None
        text = f"Buy a **{club.name}**{version} copy for **{price:,}** {CORE.money_name()}?\n{stock} of {CORE.MARKET_STOCK} left · limit 1 per player."
        if balance is not None:
            text += f"\nYou have **{balance:,}** {CORE.money_name()}."
            if balance < price:
                await interaction.response.send_message(text + f"\nYou need **{price - balance:,}** more.", ephemeral=True)
                return
        view_ref = self

        async def do_it(button_interaction: discord.Interaction):
            error, info = await buy_one(interaction.user.id, club.id, tier)
            if error:
                await button_interaction.edit_original_response(content=error)
                await view_ref.refresh()
                return
            new = " ✨ **New club!**" if info["new"] else ""
            await button_interaction.edit_original_response(content=f"🩸 You bought **{club.name}**{version} for **{info['price']:,}** {CORE.money_name()}.{new}")
            view_ref.bought.add(club.id)
            await view_ref.refresh()
            await CORE.fire_quest(interaction.user.id, {"kind": "market_buy", "tier": tier}, button_interaction)

        await interaction.response.send_message(text, view=CORE.AuctionConfirmView(interaction.user.id, do_it, "Buy"), ephemeral=True)

    @discord.ui.button(label="Buy 1", style=discord.ButtonStyle.danger, row=0)
    async def buy1(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.buy(interaction, 0)

    @discord.ui.button(label="Buy 2", style=discord.ButtonStyle.danger, row=0)
    async def buy2(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.buy(interaction, 1)

    @discord.ui.button(label="Buy 3", style=discord.ButtonStyle.danger, row=0)
    async def buy3(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.buy(interaction, 2)

    @discord.ui.button(label="Previous", emoji="◀️", style=discord.ButtonStyle.secondary, row=1)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.reload()
        self.page = max(0, self.page - 1)
        await interaction.edit_original_response(**await self.payload())

    @discord.ui.button(label="Next", emoji="▶️", style=discord.ButtonStyle.secondary, row=1)
    async def next(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await self.reload()
        self.page += 1
        await interaction.edit_original_response(**await self.payload())


async def run_market(interaction: discord.Interaction):
    await interaction.response.defer()
    entries = await market_listing(interaction.user.id)
    view = MarketView(interaction.user.id, entries)
    view.origin = interaction
    payload = await view.payload()
    await interaction.followup.send(embed=payload["embed"], files=payload["attachments"], view=view)


# ------------------------------------------------------------------ announcements: a new club in the market
ANNOUNCE_LOCK = asyncio.Lock()  # one announcement run at a time (so a club is never announced twice)
_TASKS: set = set()


async def load_settings() -> MarketSettings:
    row = await MarketSettings.objects.afirst()
    if row is None:
        row = await MarketSettings.objects.acreate()
    return row


async def market_channel(bot, channel_id: int | None):
    if not channel_id or bot is None:
        return None
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except Exception:
            return None
    return channel


def announce_embed(club, stock: int, sold_out: bool = False) -> discord.Embed:
    marks = CORE.club_mark(club)
    if sold_out:
        text = f"{marks}**{club.name}** ⛓️ Dark Void copy\n❌ **Sold out.** It comes back when the club is sacrificed again."
    else:
        text = (
            f"{marks}**{club.name}** ⛓️ Dark Void copy\n"
            f"**{price_of(club):,}** {CORE.money_name()} · **{stock}** of {CORE.MARKET_STOCK} left · limit 1 per player"
        )
    embed = discord.Embed(title="🩸 New in the Dark Void Market", description=text, color=discord.Color.from_rgb(150, 20, 30))
    embed.set_image(url="attachment://market_club.png")
    embed.set_footer(text="Press Buy below, or use /sacrifice market")
    return embed


def announce_view(club_id: int, sold_out: bool = False) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(MarketBuyButton(club_id, sold_out))
    return view


class MarketBuyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"catchcoins:market:buy:(?P<id>[0-9]+)"):
    """The Buy button under a market announcement. It keeps working after the bot restarts."""

    def __init__(self, club_id: int, sold_out: bool = False):
        super().__init__(
            discord.ui.Button(label="Sold out" if sold_out else "Buy", emoji="🩸", style=discord.ButtonStyle.danger, custom_id=f"catchcoins:market:buy:{club_id}", disabled=sold_out)
        )
        self.club_id = club_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["id"]))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        check = getattr(interaction.client, "blacklist_check", None)
        return await check(interaction) if check is not None else True

    async def callback(self, interaction: discord.Interaction):
        await press_buy(interaction, self.club_id)


async def press_buy(interaction: discord.Interaction, club_id: int):
    """Someone pressed Buy under an announcement: check, ask to confirm (privately), buy, then bring the message up to date."""
    if not CORE.settings.currency_name:
        await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
        return
    club = await Club.objects.filter(pk=club_id, enabled=True).afirst()
    listing = await BountyListing.objects.filter(club_id=club_id).afirst()
    if club is None or listing is None or listing.stock <= 0:
        await interaction.response.send_message("That club is sold out. It comes back when it is sacrificed again.", ephemeral=True)
        await refresh_announcement(interaction.client, club_id)
        return
    if await Bounty.objects.filter(active=True, club_id=club_id).aexists():
        await interaction.response.send_message("That club is back on the altar, so it left the Dark Void Market for now.", ephemeral=True)
        return
    if interaction.user.id in (listing.buyers or []):
        await interaction.response.send_message("You already bought a copy of this club from this listing (limit 1 per player). It comes back when the club is sacrificed again.", ephemeral=True)
        return
    price = price_of(club)
    try:
        me, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        balance = int(me.money)
    except Exception:
        balance = None
    text = f"Buy a **{club.name}** ⛓️ Dark Void copy for **{price:,}** {CORE.money_name()}?\n{listing.stock} of {CORE.MARKET_STOCK} left · limit 1 per player."
    if balance is not None:
        text += f"\nYou have **{balance:,}** {CORE.money_name()}."
        if balance < price:
            await interaction.response.send_message(text + f"\nYou need **{price - balance:,}** more.", ephemeral=True)
            return

    async def do_it(button_interaction: discord.Interaction):
        error, info = await buy_one(interaction.user.id, club.id, "darkvoid")
        if error:
            await button_interaction.edit_original_response(content=error)
            await refresh_announcement(interaction.client, club.id)
            return
        new = " ✨ **New club!**" if info["new"] else ""
        await button_interaction.edit_original_response(content=f"🩸 You bought **{club.name}** ⛓️ Dark Void for **{info['price']:,}** {CORE.money_name()}.{new}")
        await CORE.fire_quest(interaction.user.id, {"kind": "market_buy", "tier": "darkvoid"}, button_interaction)

    await interaction.response.send_message(text, view=CORE.AuctionConfirmView(interaction.user.id, do_it, "Buy"), ephemeral=True)


async def refresh_announcement(bot, club_id: int):
    """Bring the announcement message of this club up to date (copies left, or sold out). Never raises."""
    try:
        listing = await BountyListing.objects.select_related("club").filter(club_id=club_id).afirst()
        if listing is None or not listing.message_id or not listing.message_channel_id:
            return
        channel = await market_channel(bot, listing.message_channel_id)
        if channel is None:
            return
        sold_out = listing.stock <= 0
        await channel.get_partial_message(listing.message_id).edit(embed=announce_embed(listing.club, listing.stock, sold_out), view=announce_view(club_id, sold_out))
    except Exception:
        log.warning("Could not update a market announcement", exc_info=True)


async def announce_listing(bot, channel, role_id, listing) -> int | None:
    """Post the announcement of one listing. Returns the message id."""
    club = listing.club
    data = await asyncio.to_thread(CORE.read_image, club)
    image = await asyncio.to_thread(CORE.build_spawn_image, data, CORE.club_kind(club, "darkvoid"), "darkvoid")
    content = f"🩸 **{club.name}** just entered the Dark Void Market!"
    mentions = discord.AllowedMentions.none()
    if role_id:
        content = f"<@&{role_id}> {content}"
        mentions = discord.AllowedMentions(users=False, roles=[discord.Object(id=role_id)])
    message = await channel.send(
        content=content,
        embed=announce_embed(club, listing.stock),
        file=discord.File(io.BytesIO(image), filename="market_club.png"),
        view=announce_view(club.id),
        allowed_mentions=mentions,
    )
    return message.id


async def announce_new(bot) -> int:
    """Post a message for every listing that has just entered the market: it has copies, its club is off the altar and it was not announced yet.
    Returns how many were posted. Never raises. Nothing happens while no market channel is set."""
    if bot is None:
        return 0
    posted = 0
    try:
        async with ANNOUNCE_LOCK:
            config = await load_settings()
            if not config.channel_id:
                return 0
            await BountyListing.objects.filter(announced=False, stock__lte=0).aupdate(announced=True)  # sold out before it was ever announced: nothing to say
            blocked = {cid async for cid in Bounty.objects.filter(active=True).values_list("club_id", flat=True)}
            if blocked:  # a listing whose club is on the altar is hidden from the market: it gets a new message the moment it is back
                await BountyListing.objects.filter(club_id__in=blocked, announced=True).aupdate(announced=False)
            query = BountyListing.objects.select_related("club").filter(announced=False, stock__gt=0, club__enabled=True)
            if blocked:
                query = query.exclude(club_id__in=blocked)
            listings = [row async for row in query.order_by("updated", "id")]
            if not listings:
                return 0
            channel = await market_channel(bot, config.channel_id)
            for listing in listings:
                message_id = None
                if channel is not None:
                    try:
                        message_id = await announce_listing(bot, channel, config.ping_role_id, listing)
                        posted += 1
                    except Exception:
                        log.warning("Could not post the market announcement of %s", listing.club.name, exc_info=True)
                else:
                    log.warning("The market channel %s can't be used, so %s was not announced", config.channel_id, listing.club.name)
                updates = {"announced": True}
                if message_id:
                    updates.update(message_channel_id=channel.id, message_id=message_id)
                await BountyListing.objects.filter(pk=listing.pk).aupdate(**updates)  # announced once, even if posting failed (no retry loop)
    except Exception:
        log.exception("The market announcements failed")
    return posted


def schedule_announce(bot) -> None:
    """Run announce_new() in the background (ensure_bounties() calls this, so a sacrifice is never held up by Discord)."""
    if bot is None or not hasattr(asyncio, "get_running_loop"):
        return
    try:
        task = asyncio.get_running_loop().create_task(announce_new(bot))
    except RuntimeError:
        return
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


def schedule_refresh(bot, club_id: int) -> None:
    try:
        task = asyncio.get_running_loop().create_task(refresh_announcement(bot, club_id))
    except RuntimeError:
        return
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
