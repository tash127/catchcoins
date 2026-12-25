"""/bingo: Collection Bingo. A 5x5 card of clubs that ticks by itself when you get them.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE. Every number is a constant below.
The card is kept in the BingoCard table (one row per player), not in Player.extra_data, because a club can be gained in the
middle of almost anything and several places save the whole extra_data of a player.

How it works
- 24 different clubs picked completely at random from every family (secret and disabled clubs never), plus the middle square: ANY prismatic or cosmic club.
  Every tile is a legacy club with the same chance as in spawns and packs (LEGACY_SPAWN_CHANCE), otherwise a base club.
  1 to 3 tiles are shiny tiles (a 💎 on the card): they need a SHINY copy of that club. Every other tile needs a normal copy.
  A normal copy never ticks a shiny tile, a shiny copy never ticks a normal one, and only a prismatic or cosmic copy that was CAUGHT ticks the middle (packs, lottery, picks and so on never do).
  Clubs won at an auction never tick anything.
- Any club that goes through record_find ticks a tile (catches, guess games, packs, scouting, picks, rewards ...), except copies from
  a trade or an auction and copies that are only given back.
- Each tick pays 100 coins. Each full row or column pays 1,000 coins and a club pack (diagonals don't count). A full card pays
  5,000 coins, an attack chest and a prismatic pack, and a new card starts at once. Everything waits for /bingo claim.
- Rerolls: replace one unticked tile (not the middle) with another club of the same kind. 1 free a week, then 2 more at 500 coins
  (the week starts on Monday, UK time).
- A private message tells you when a row, a column or the whole card is done (it is sent the next time the bot talks to you).
"""

import asyncio
import io
import logging
import random
from datetime import date, timedelta

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw

from bd_models.models import Player
from catchcoins.models import BingoCard, Club
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

BINGO_GROUP = "bingo"
GRID = 5
TILES = GRID * GRID
CENTRE = 12
CARD_VERSION = 3  # cards of an older version are redrawn once (1: family limit, 2: no legacy weighting)
SHINY_TILES = 3  # shiny tiles on every card (always exactly this many, at random places)
TILE_COINS = 100  # per ticked tile
LINE_COINS = 1000  # per full row or column
LINE_PACKS = 1  # club packs per full row or column
FULL_COINS = 5000  # for the whole card
FULL_CHESTS = 1  # attack chests for the whole card
FULL_PRISMATIC_PACKS = 1  # prismatic packs for the whole card
REROLL_FREE = 1  # free rerolls a week
REROLL_PAID = 2  # extra rerolls a week you can pay for
REROLL_PRICE = 500  # coins for each paid reroll
LINES = tuple([tuple(range(r * GRID, r * GRID + GRID)) for r in range(GRID)] + [tuple(range(c, TILES, GRID)) for c in range(GRID)])  # 5 rows, then 5 columns
LINE_NAMES = tuple([f"row {r + 1}" for r in range(GRID)] + [f"column {c + 1}" for c in range(GRID)])
SHINY_MARK = "💎"

_LOCKS: dict = {}
_NO_CARD: set = set()  # players known to have no card yet (so a club gain costs them no database query)


def _lock(user_id: int) -> asyncio.Lock:
    return _LOCKS.setdefault(user_id, asyncio.Lock())


# ---- the card itself (plain data, no database) --------------------------------------------------------------------------


def draw_clubs(rng: random.Random, legacy_ids: list, base_ids: list, count: int, chance: float) -> list:
    """`count` different clubs: each one is a legacy club with probability `chance` (while both kinds are left), otherwise a base club."""
    legacy_ids, base_ids = list(legacy_ids), list(base_ids)
    rng.shuffle(legacy_ids)
    rng.shuffle(base_ids)
    out = []
    while len(out) < count and (legacy_ids or base_ids):
        use_legacy = bool(legacy_ids) and (not base_ids or rng.random() < chance)
        out.append((legacy_ids if use_legacy else base_ids).pop())
    return out


def build_card(families: dict, rng: random.Random, number: int = 1, avoid: set | None = None, legacy: set | None = None) -> dict:
    """A fresh card: 24 clubs picked completely at random from every family, each one a legacy club with the spawn chance.
    `families` is {family id (or None): [club ids]}. `legacy`: ids of the legacy clubs (none given: no legacy weighting).
    `avoid`: club ids to keep off the card if possible."""
    avoid = avoid or set()
    legacy = legacy or set()
    chance = CORE.LEGACY_SPAWN_CHANCE
    everything = list(dict.fromkeys(c for ids in families.values() for c in ids))
    fresh_clubs = [c for c in everything if c not in avoid]
    picked = draw_clubs(rng, [c for c in fresh_clubs if c in legacy], [c for c in fresh_clubs if c not in legacy], TILES - 1, chance)
    if len(picked) < TILES - 1:  # a small game: use clubs from the avoid list too
        rest = [c for c in everything if c in avoid]
        picked += draw_clubs(rng, [c for c in rest if c in legacy], [c for c in rest if c not in legacy], TILES - 1 - len(picked), chance)
    shiny = pick_shiny_positions(rng, SHINY_TILES)
    tiles = []
    it = iter(picked)
    for index in range(TILES):
        if index == CENTRE:
            tiles.append({"club": None, "kind": "prismatic", "done": False})
            continue
        club = next(it, None)
        tiles.append({"club": club, "kind": "shiny" if index in shiny else "normal", "done": False})
    return {"v": CARD_VERSION, "n": number, "tiles": tiles, "lines_paid": [], "pending": {"tiles": 0, "lines": 0, "full": 0}, "notices": []}


def pick_shiny_positions(rng: random.Random, count: int) -> set:
    """Spread out: no two shiny tiles in the same row or column, never the middle."""
    count = max(0, min(count, GRID))
    for _ in range(200):
        rows = rng.sample(range(GRID), count)
        cols = rng.sample(range(GRID), count)
        spots = {r * GRID + c for r, c in zip(rows, cols)}
        if CENTRE not in spots:
            return spots
    return {0}


CENTRE_TIERS = ("prismatic", "cosmic")  # what the middle square takes (and only from a catch)
NO_TICK_SOURCES = ("auction",)  # clubs from these sources tick nothing at all


def tile_matches(tile: dict, club_id: int, tier: str, catch: bool = True) -> bool:
    if tile["done"]:
        return False
    if tile["kind"] == "prismatic":
        return catch and tier in CENTRE_TIERS
    if tile["club"] != club_id:
        return False
    return tier == ("shiny" if tile["kind"] == "shiny" else "normal")


def done_lines(card: dict) -> list:
    return [i for i, line in enumerate(LINES) if all(card["tiles"][t]["done"] for t in line)]


def card_full(card: dict) -> bool:
    return all(t["done"] for t in card["tiles"])


def apply_gain(card: dict, club_id: int, tier: str, catch: bool = True):
    """Tick what this copy ticks. Returns (True when a tile was ticked, notice texts for finished lines and the full card ("FULL" first)).
    Prizes are added to card["pending"]; a full card is NOT replaced here."""
    ticked = False
    for tile in card["tiles"]:
        if tile_matches(tile, club_id, tier, catch):
            tile["done"] = True
            card["pending"]["tiles"] += 1
            ticked = True
            break
    if not ticked:
        return False, []
    events = []
    paid = set(card["lines_paid"])
    for index in done_lines(card):
        if index in paid:
            continue
        card["lines_paid"].append(index)
        card["pending"]["lines"] += 1
        events.append(f"🎯 **Bingo!** You finished **{LINE_NAMES[index]}**: +{LINE_COINS:,} coins and {LINE_PACKS} club pack are waiting in /{BINGO_GROUP} claim.")
    if card_full(card):
        card["pending"]["full"] += 1
        events.append(f"🏆 **Full card!** +{FULL_COINS:,} coins, {FULL_CHESTS} attack chest and {FULL_PRISMATIC_PACKS} prismatic pack are waiting in /{BINGO_GROUP} claim. A new card has started.")
        events.insert(0, "FULL")
    return True, events


def prize_totals(pending: dict) -> dict:
    tiles, lines, full = (int(pending.get(k, 0) or 0) for k in ("tiles", "lines", "full"))
    return {
        "coins": tiles * TILE_COINS + lines * LINE_COINS + full * FULL_COINS,
        "club_pack": lines * LINE_PACKS,
        "attack_chest": full * FULL_CHESTS,
        "prismatic_pack": full * FULL_PRISMATIC_PACKS,
    }


def has_prizes(pending: dict) -> bool:
    return any(prize_totals(pending).values())


def uk_monday() -> str:
    today = date.fromisoformat(CORE.uk_today())
    return (today - timedelta(days=today.weekday())).isoformat()


def reroll_state(card: dict) -> dict:
    """{"used": rerolls used this week, "left": rerolls still available, "free": True when the next one is free, "price": coins for the next}."""
    raw = card.get("rerolls") or {}
    used = int(raw.get("used", 0) or 0) if raw.get("week") == uk_monday() else 0
    total = REROLL_FREE + REROLL_PAID
    left = max(0, total - used)
    free = used < REROLL_FREE
    return {"used": used, "left": left, "free": free and left > 0, "price": 0 if free else REROLL_PRICE}


def reroll_text(card: dict) -> str:
    state = reroll_state(card)
    if state["left"] <= 0:
        return "No rerolls left this week (they come back Monday)"
    nxt = "the next one is free" if state["free"] else f"the next one costs {state['price']} coins"
    return f"Rerolls left this week: {state['left']} ({nxt})"


def tile_name(index: int, card: dict, clubs: dict) -> str:
    tile = card["tiles"][index]
    r, c = divmod(index, GRID)
    if tile["kind"] == "prismatic":
        return f"Row {r + 1}, column {c + 1}: any prismatic or cosmic club (caught)"
    club = clubs.get(tile["club"])
    name = club.name if club else "a club"
    return f"Row {r + 1}, column {c + 1}: {name}" + (f" {SHINY_MARK}" if tile["kind"] == "shiny" else "")


# ---- the database -------------------------------------------------------------------------------------------------------


async def legacy_club_ids() -> set:
    """Ids of the legacy clubs a card can use."""
    return {club_id async for club_id in Club.objects.filter(enabled=True, is_secret=False, is_legacy=True).values_list("id", flat=True)}


async def family_pools() -> dict:
    """{family id or None: [club ids]} of every club a card can use."""
    pools: dict = {}
    async for club_id, family_id in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "family_id"):
        pools.setdefault(family_id, []).append(club_id)
    return pools


async def upgrade_card(row) -> bool:
    """Redraw a card made by the old rule (clubs from up to 3 families, which usually meant one family) once. The tiles are new, so the
    ticks and rows of the old card are gone, but prizes waiting for /bingo claim, this week's rerolls and the finished-cards count stay.
    Caller holds the bingo lock."""
    card = row.data
    if int(card.get("v", 1) or 1) >= CARD_VERSION:
        return False
    pools = await family_pools()
    if not pools:
        return False
    old = {t["club"] for t in card["tiles"] if t["club"]}
    fresh = build_card(pools, random.Random(), int(card.get("n", 1) or 1), avoid=old, legacy=await legacy_club_ids())
    fresh["pending"] = card.get("pending") or fresh["pending"]
    fresh["notices"] = list(card.get("notices") or []) + ["🔄 Your bingo card was redrawn with new clubs. Prizes already waiting in /bingo claim are kept."]
    if card.get("rerolls") is not None:
        fresh["rerolls"] = card["rerolls"]
    if card.get("stats") is not None:
        fresh["stats"] = card["stats"]
    row.data = fresh
    await row.asave(update_fields=["data", "updated"])
    return True


async def get_card(user_id: int, create: bool = True):
    """The player's BingoCard row (made on the first look). Caller holds the bingo lock."""
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    row = await BingoCard.objects.filter(player=player).afirst()
    if row is not None:
        await upgrade_card(row)
    if row is None and create:
        pools = await family_pools()
        if not pools:
            return None
        row = await BingoCard.objects.acreate(player=player, data=build_card(pools, random.Random(), 1, legacy=await legacy_club_ids()))
        _NO_CARD.discard(user_id)
    return row


_QUEST_EVENTS: dict = {}  # user id -> [{"kind": "bingo", "ticks": n, "lines": n}] waiting for the next fire_quest


def pop_quest_events(user_id: int) -> list:
    """The bingo quest events (tiles ticked, lines finished) collected since the last call."""
    return _QUEST_EVENTS.pop(user_id, [])


async def has_card(player) -> bool:
    """True when the player has opened their bingo card at least once (only they get the bingo quests)."""
    if player.discord_id in _NO_CARD:
        return False
    return await BingoCard.objects.filter(player_id=player.pk).aexists()


async def on_gain(player, club_id: int, tier: str, source: str = ""):
    """Called for every club a player gets (record_find). Never raises: a bingo problem must not break a game."""
    try:
        user_id = player.discord_id
        if source in NO_TICK_SOURCES or user_id in _NO_CARD:
            return
        async with _lock(user_id):
            row = await BingoCard.objects.filter(player_id=player.pk).afirst()
            if row is None:
                _NO_CARD.add(user_id)
                return
            await upgrade_card(row)
            card = row.data
            ticked, events = apply_gain(card, club_id, tier, catch=(source == "catch"))
            if not ticked:
                return
            lines = sum(1 for e in events if e.startswith("🎯"))
            _QUEST_EVENTS.setdefault(user_id, []).append({"kind": "bingo", "ticks": 1, "lines": lines})
            full = bool(events) and events[0] == "FULL"
            card["notices"] = (card.get("notices") or []) + [e for e in events if e != "FULL"]
            if full:
                old = {t["club"] for t in card["tiles"] if t["club"]}
                fresh = build_card(await family_pools(), random.Random(), int(card.get("n", 1)) + 1, avoid=old, legacy=await legacy_club_ids())
                fresh["pending"] = card["pending"]
                fresh["notices"] = card["notices"]
                fresh["rerolls"] = card.get("rerolls")
                fresh["stats"] = {"cards": int((card.get("stats") or {}).get("cards", 0)) + 1}
                card = fresh
            row.data = card
            await row.asave(update_fields=["data", "updated"])
    except Exception:
        log.exception("Could not update the bingo card")


async def send_notices(user_id: int, interaction: discord.Interaction):
    """Tell the player (privately) about rows, columns and full cards finished since they last heard. Never raises."""
    try:
        if user_id in _NO_CARD:
            return
        async with _lock(user_id):
            row = await BingoCard.objects.filter(player__discord_id=user_id).afirst()
            if row is None:
                _NO_CARD.add(user_id)
                return
            if not row.data.get("notices"):
                return
            notices = list(row.data["notices"])
            row.data["notices"] = []
            await row.asave(update_fields=["data", "updated"])
        embed = discord.Embed(title="🎯 Collection Bingo", description="\n".join(notices)[:4000], color=CORE.GOLD)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception:
        log.exception("Could not send the bingo notices")


async def claim(user_id: int):
    """Pay out everything waiting. Returns (totals dict, coins really paid) or (None, 0) when nothing is waiting."""
    async with _lock(user_id):
        row = await get_card(user_id, create=False)
        if row is None or not has_prizes(row.data["pending"]):
            return None, 0
        pending = dict(row.data["pending"])
        row.data["pending"] = {"tiles": 0, "lines": 0, "full": 0}
        await row.asave(update_fields=["data", "updated"])
    totals = prize_totals(pending)
    paid = 0
    started = False  # once something was paid, putting the prizes back would pay them twice
    try:
        if totals["coins"] and settings.currency_name:
            async with CORE.user_lock(user_id):
                player, _ = await Player.objects.aget_or_create(discord_id=user_id)
                await player.add_money(totals["coins"])
            paid = totals["coins"]
            started = True
        for key in ("club_pack", "attack_chest", "prismatic_pack"):
            if totals[key]:
                await CORE.give_item(user_id, key, totals[key])
                started = True
    except Exception:
        log.exception("Could not pay out the bingo prizes")
        if not started:
            async with _lock(user_id):  # nothing was paid: put it all back
                row = await get_card(user_id, create=False)
                if row is not None:
                    back = row.data["pending"]
                    for key in ("tiles", "lines", "full"):
                        back[key] = int(back.get(key, 0) or 0) + int(pending.get(key, 0) or 0)
                    await row.asave(update_fields=["data", "updated"])
            return None, -1
    return totals, paid


async def pick_replacement(card: dict, index: int) -> int | None:
    """A club for a rerolled tile: any club that is not on the card already (every family, never secret), legacy with the spawn chance."""
    pools = await family_pools()
    legacy = await legacy_club_ids()
    on_card = {t["club"] for t in card["tiles"] if t["club"]}
    options = [c for ids in pools.values() for c in ids if c not in on_card]
    return (draw_clubs(random, [c for c in options if c in legacy], [c for c in options if c not in legacy], 1, CORE.LEGACY_SPAWN_CHANCE) or [None])[0]


async def reroll(user_id: int, index: int):
    """Reroll one tile. Returns (error text or None, old club id, new club id, price paid)."""
    async with _lock(user_id):
        row = await get_card(user_id, create=False)
        if row is None:
            return "You don't have a bingo card yet. Open it with /bingo card.", None, None, 0
        card = row.data
        tile = card["tiles"][index] if 0 <= index < TILES else None
        if tile is None or tile["done"] or tile["kind"] == "prismatic":
            return "That tile can't be rerolled (only unticked clubs can).", None, None, 0
        state = reroll_state(card)
        if state["left"] <= 0:
            return "You've used all your rerolls this week. They come back on Monday (UK time).", None, None, 0
        price = state["price"]
        number = card.get("n", 1)
    if price:
        if not settings.currency_name:
            return "Currency is not enabled, so paid rerolls aren't available.", None, None, 0
        async with CORE.user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            try:
                await player.remove_money(price)
            except ValueError:
                return f"A reroll costs {price} {settings.currency_name} and you have {player.money}.", None, None, 0
    async with _lock(user_id):
        row = await get_card(user_id, create=False)
        card = row.data if row is not None else None
        tile = card["tiles"][index] if card is not None else None
        problem = None
        if card is None or card.get("n", 1) != number or tile["done"]:
            problem = "The card changed while you were deciding, so nothing was rerolled."
        else:
            new_club = await pick_replacement(card, index)
            if new_club is None:
                problem = "There is no other club to swap in."
        if problem:
            if price:
                async with CORE.user_lock(user_id):
                    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
                    await player.add_money(price)
            return problem, None, None, 0
        old = tile["club"]
        tile["club"] = new_club
        raw = card.get("rerolls") or {}
        week = uk_monday()
        used = int(raw.get("used", 0) or 0) if raw.get("week") == week else 0
        card["rerolls"] = {"week": week, "used": used + 1}
        await row.asave(update_fields=["data", "updated"])
    return None, old, new_club, price


# ---- the picture ------------------------------------------------------------------------------------------------------


TILE = 160
GAP = 10
PAD = 30
TOP = 120
BOTTOM = 0  # no text under the grid: the clubs get the room
LOGO = 142  # the biggest a club logo is drawn (square box); there is no name under it


def render_card(card: dict, clubs: dict, images: dict, name: str = "") -> bytes:
    """The card as a picture. clubs: {id: Club}, images: {id: bytes of the club logo}."""
    width = PAD * 2 + GRID * TILE + (GRID - 1) * GAP
    height = TOP + GRID * TILE + (GRID - 1) * GAP + BOTTOM + PAD
    im = Image.new("RGB", (width, height), (28, 31, 38))
    d = ImageDraw.Draw(im)
    d.text((PAD, 24), "Collection Bingo", font=CORE.get_font(44), fill=(255, 255, 255))
    sub = f"Card #{card.get('n', 1)}" + (f"  ·  {name}" if name else "")
    d.text((PAD, 78), sub, font=CORE.get_font(20), fill=(160, 168, 182))
    for index, tile in enumerate(card["tiles"]):
        r, c = divmod(index, GRID)
        x = PAD + c * (TILE + GAP)
        y = TOP + r * (TILE + GAP)
        kind = tile["kind"]
        if kind == "prismatic":
            art = CORE.slot_art("prismatic", TILE, TILE, 16)
            im.paste(art, (x, y), art)
        elif kind == "shiny":
            art = CORE.slot_art("shiny", TILE, TILE, 16)
            im.paste(art, (x, y), art)
        else:
            d.rounded_rectangle([x, y, x + TILE, y + TILE], 16, fill=(40, 44, 54))
        d = ImageDraw.Draw(im)
        border = (125, 214, 245) if kind == "shiny" else (255, 255, 255) if kind == "prismatic" else (70, 76, 90)
        d.rounded_rectangle([x, y, x + TILE, y + TILE], 16, outline=border, width=4 if kind != "normal" else 3)
        if kind == "prismatic":
            cx, cy = x + TILE // 2, y + 68
            d.ellipse([cx - 46, cy - 46, cx + 46, cy + 46], fill=(20, 20, 34), outline=(255, 255, 255), width=3)
            d.text((cx, cy), "?", font=CORE.get_font(62), fill=(255, 255, 255), anchor="mm")
            d.text((x + TILE // 2, y + TILE - 16), "Wildcard", font=CORE.get_font(21), fill=(255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(20, 20, 34))
        else:
            data = images.get(tile["club"])
            if data:
                try:
                    logo = Image.open(io.BytesIO(data)).convert("RGBA")
                    logo.thumbnail((LOGO, LOGO), Image.LANCZOS)
                    im.paste(logo, (x + (TILE - logo.width) // 2, y + (TILE - logo.height) // 2), logo)
                except Exception:
                    pass
            if kind == "shiny":
                px, py = x + TILE - 22, y + 22
                d.polygon([(px, py - 13), (px + 14, py), (px, py + 15), (px - 14, py)], fill=(125, 214, 245), outline=(255, 255, 255))
        if tile["done"]:
            ov = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle([0, 0, TILE, TILE], 16, fill=(20, 80, 40, 130))
            im.paste(ov, (x, y), ov)
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([x, y, x + TILE, y + TILE], 16, outline=(80, 200, 120), width=4)
            d.ellipse([x + 8, y + 8, x + 40, y + 40], fill=(70, 190, 110))
            d.line([(x + 16, y + 25), (x + 22, y + 32), (x + 33, y + 17)], fill=(255, 255, 255), width=4)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


async def load_card_art(card: dict, name: str = ""):
    """(png bytes, {club id: Club}) for a card."""
    ids = [t["club"] for t in card["tiles"] if t["club"]]
    clubs = {c.id: c async for c in Club.objects.filter(id__in=ids)}
    images = {}
    for club_id, club in clubs.items():
        try:
            images[club_id] = await asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.warning("Could not read a club image for the bingo card", exc_info=True)
    data = await asyncio.to_thread(render_card, card, clubs, images, name)
    return data, clubs


def card_embed(card: dict, clubs: dict) -> discord.Embed:
    ticked = sum(1 for t in card["tiles"] if t["done"])
    embed = discord.Embed(title="🎯 Collection Bingo", color=CORE.GOLD)
    shiny = [(i, t) for i, t in enumerate(card["tiles"]) if t["kind"] == "shiny"]
    lines = [f"**{ticked}/{TILES}** tiles · **{len(done_lines(card))}/{len(LINES)}** rows and columns done"]
    if shiny:
        lines.append(f"{SHINY_MARK} Shiny tiles: " + ", ".join(f"{'~~' if t['done'] else ''}{clubs[t['club']].name if t['club'] in clubs else '?'}{'~~' if t['done'] else ''}" for _, t in shiny) + " (they need a **shiny** copy)")
    lines.append(f"🌈 Wildcard (the middle): any prismatic or cosmic club you catch{' ✅' if card['tiles'][CENTRE]['done'] else ''}")
    lines.append(f"Each tile +{TILE_COINS} coins · each row or column +{LINE_COINS:,} coins and a club pack · full card +{FULL_COINS:,} coins, an attack chest and a prismatic pack")
    pending = card.get("pending") or {}
    if has_prizes(pending):
        totals = prize_totals(pending)
        bits = [f"{totals['coins']:,} {settings.currency_name or 'coins'}"] if totals["coins"] else []
        for key, label in (("club_pack", "club pack"), ("attack_chest", "attack chest"), ("prismatic_pack", "prismatic pack")):
            if totals[key]:
                bits.append(f"{totals[key]} {label}{'s' if totals[key] != 1 else ''}")
        lines.append(f"🎁 **Waiting for you:** {', '.join(bits)}. Press **Claim** or use /{BINGO_GROUP} claim.")
    lines.append(f"🔄 {reroll_text(card)}")
    embed.description = "\n".join(lines)
    embed.set_image(url="attachment://bingo_card.png")
    return embed


# ---- the commands ------------------------------------------------------------------------------------------------------


async def card_payload(user_id: int, name: str = ""):
    """Everything /bingo card shows: (embed, file, card dict, clubs)."""
    async with _lock(user_id):
        row = await get_card(user_id)
        if row is None:
            return None
        card = row.data
        notices = card.get("notices")
        if notices:  # they are on the card now, no need to send them again
            card["notices"] = []
            await row.asave(update_fields=["data", "updated"])
    data, clubs = await load_card_art(card, name)
    return card_embed(card, clubs), discord.File(io.BytesIO(data), filename="bingo_card.png"), card, clubs


class BingoCardView(discord.ui.View):
    """Under /bingo card: reroll a club, claim the prizes. Only the owner can use it."""

    def __init__(self, user_id: int, card: dict, interaction: discord.Interaction):
        super().__init__(timeout=900)
        self.user_id = user_id
        self.card_interaction = interaction
        self.sync(card)

    def sync(self, card: dict):
        self.clear_items()
        state = reroll_state(card)
        label = "Reroll a club (free)" if state["free"] else f"Reroll a club ({state['price']})" if state["left"] else "No rerolls left"
        reroll_button = discord.ui.Button(label=label, emoji="🔄", style=discord.ButtonStyle.primary, disabled=state["left"] <= 0)
        reroll_button.callback = self.on_reroll
        self.add_item(reroll_button)
        pending = card.get("pending") or {}
        claim_button = discord.ui.Button(label="Claim rewards", emoji="🎁", style=discord.ButtonStyle.success, disabled=not has_prizes(pending))
        claim_button.callback = self.on_claim
        self.add_item(claim_button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This is somebody else's card. Open yours with /{BINGO_GROUP} card.", ephemeral=True)
            return False
        return True

    async def refresh_card(self):
        """Redraw the card message after a reroll or a claim."""
        payload = await card_payload(self.user_id, self.card_interaction.user.display_name)
        if payload is None:
            return
        embed, file, card, _clubs = payload
        self.sync(card)
        try:
            await self.card_interaction.edit_original_response(embed=embed, attachments=[file], view=self)
        except discord.HTTPException:
            log.warning("Could not redraw the bingo card", exc_info=True)

    async def on_claim(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await do_claim(interaction)
        await self.refresh_card()

    async def on_reroll(self, interaction: discord.Interaction):
        async with _lock(self.user_id):
            row = await get_card(self.user_id, create=False)
            card = row.data if row is not None else None
        if card is None:
            await interaction.response.send_message("Open your card first.", ephemeral=True)
            return
        ids = [t["club"] for t in card["tiles"] if t["club"]]
        clubs = {c.id: c async for c in Club.objects.filter(id__in=ids)}
        options = [
            discord.SelectOption(label=tile_name(i, card, clubs)[:100], value=str(i))
            for i, t in enumerate(card["tiles"]) if not t["done"] and t["kind"] != "prismatic"
        ]
        if not options:
            await interaction.response.send_message("Every club on your card is ticked, there's nothing to reroll.", ephemeral=True)
            return
        view = RerollPickView(self, card, options[:25], clubs)
        await interaction.response.send_message(content=f"Which club do you want to replace?\n{reroll_text(card)}", view=view, ephemeral=True)


class RerollPickView(discord.ui.View):
    def __init__(self, parent: BingoCardView, card: dict, options: list, clubs: dict):
        super().__init__(timeout=120)
        self.parent, self.clubs = parent, clubs
        self.state = reroll_state(card)
        select = discord.ui.Select(placeholder="Pick an unticked club", options=options)
        select.callback = self.picked
        self.select = select
        self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.parent.user_id:
            await interaction.response.send_message("This isn't your card.", ephemeral=True)
            return False
        return True

    async def picked(self, interaction: discord.Interaction):
        index = int(self.select.values[0])
        price = self.state["price"]
        question = "Use your **free** reroll on this tile?" if not price else f"Pay **{price} {settings.currency_name}** to reroll this tile?"
        view = RerollConfirmView(self.parent, index, price)
        await interaction.response.edit_message(content=f"{question}\n**{self.select.options[[o.value for o in self.select.options].index(str(index))].label}**", view=view)


class RerollConfirmView(discord.ui.View):
    def __init__(self, parent: BingoCardView, index: int, price: int):
        super().__init__(timeout=60)
        self.parent, self.index, self.price = parent, index, price
        yes = discord.ui.Button(label="Reroll" if not price else f"Pay {price} and reroll", emoji="🔄", style=discord.ButtonStyle.success)
        yes.callback = self.confirm
        no = discord.ui.Button(label="Cancel", style=discord.ButtonStyle.secondary)
        no.callback = self.cancel
        self.add_item(yes)
        self.add_item(no)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.parent.user_id:
            await interaction.response.send_message("This isn't your card.", ephemeral=True)
            return False
        return True

    async def cancel(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(content="Cancelled. Nothing was charged.", view=None)

    async def confirm(self, interaction: discord.Interaction):
        self.stop()
        error, old, new, paid = await reroll(self.parent.user_id, self.index)
        if error:
            await interaction.response.edit_message(content=f"❌ {error}", view=None)
            return
        rows = {cid: name async for cid, name in Club.objects.filter(id__in=[old, new]).values_list("id", "name")}
        await interaction.response.edit_message(content=f"🔄 **{rows.get(old, 'The club')}** was replaced by **{rows.get(new, 'a new club')}**." + (f" ({paid} {settings.currency_name} paid)" if paid else ""), view=None)
        await self.parent.refresh_card()


async def do_claim(interaction: discord.Interaction):
    """Pay what is waiting and tell the player (privately). The interaction must already be deferred or answered."""
    totals, paid = await claim(interaction.user.id)
    if totals is None:
        text = "Something went wrong paying your prizes. They are still waiting, try again in a moment." if paid == -1 else f"Nothing to claim yet. Tick tiles on your card with /{BINGO_GROUP} card."
        await interaction.followup.send(text, ephemeral=True)
        return
    bits = []
    if totals["coins"]:
        bits.append(f"**{totals['coins']:,}** {settings.currency_name or 'coins'}")
    for key, label in (("club_pack", "club pack"), ("attack_chest", "attack chest"), ("prismatic_pack", "prismatic pack")):
        if totals[key]:
            bits.append(f"**{totals[key]}** {label}{'s' if totals[key] != 1 else ''}")
    embed = discord.Embed(title="🎁 Bingo prizes claimed", description="You got " + ", ".join(bits) + f".\nOpen packs and chests from /{CORE.CLUB_GROUP} inventory.", color=CORE.GOLD)
    await interaction.followup.send(embed=embed, ephemeral=True)


class BingoGroup(commands.GroupCog, name=BINGO_GROUP):
    """Collection Bingo: tick clubs on a 5x5 card by getting them."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="card", description="See your Collection Bingo card (clubs tick by themselves when you get them)")
    async def card(self, interaction: discord.Interaction):
        await interaction.response.defer()
        payload = await card_payload(interaction.user.id, interaction.user.display_name)
        if payload is None:
            await interaction.followup.send("There are no clubs to build a bingo card from yet.", ephemeral=True)
            return
        embed, file, card, _clubs = payload
        view = BingoCardView(interaction.user.id, card, interaction)
        await interaction.followup.send(embed=embed, file=file, view=view)

    @app_commands.command(name="claim", description="Collect your bingo prizes: coins for ticks, rows and columns, and the full-card prizes")
    async def claim(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await do_claim(interaction)


async def setup(bot):
    await bot.add_cog(BingoGroup(bot))
