"""/club wheel: one free spin of the lucky wheel every UK day (it resets at UK midnight).

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

How it works
- 10 slices with exactly the same odds (1 in 10 each):
    1,000 coins · 2 Club Packs · 1 Shiny Pack · 2 Gold Lottery Tickets · 1 Legacy Pack · 1 Streak Revive Token  (about 1,000 each)
    the special slice (a gold glowing border): 2 Shiny Packs, worth 2,500
    the jackpot slice: a Prismatic Pack or a Cosmic Pack (50/50), drawn half and half in the prismatic and cosmic art
    a NORMAL copy of a random club and a SHINY copy of another random club: the two clubs are picked for every player and every UK day (seeded by both),
    from the enabled clubs that are not secret and not legacy, and their logos are drawn on the slices (the shiny one in the shiny card look)
- The spin is an animated GIF shown only to the player (an ephemeral message). When it has stopped the result is shown to them and a public line
  "won X" is posted for everyone. The prize is paid the moment the spin starts, so nothing is lost if the GIF can't be sent.
- A Streak Revive Token can only be held once: if you already have one, that slice pays 1,000 coins instead.
- Saved in the player's extra_data under catchcoins_wheel: {"day": UK date of the last spin, "won": what it gave}.
"""

import asyncio
import io
import logging
import math
import random

import discord
from PIL import Image, ImageDraw, ImageFilter

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

KEY = "catchcoins_wheel"
SIZE = 440  # the wheel's width in the GIF
STEPS = 46  # frames of the spin
BACKGROUND = (26, 28, 36, 255)

# (key, text on the slice, colour)
SLICES = (
    ("coins", "1,000\ncoins", (60, 120, 200)),
    ("club_pack", "2x Club\nPack", (55, 150, 110)),
    ("club_normal", "", (40, 70, 50)),
    ("shiny_pack", "Shiny\nPack", (200, 150, 40)),
    ("gold_ticket", "2x Gold\nTicket", (200, 90, 70)),
    ("special", "2x SHINY\nPACK", (120, 20, 40)),
    ("legacy_pack", "Legacy\nPack", (150, 90, 170)),
    ("club_shiny", "", (30, 50, 100)),
    ("streak_revive", "Streak\nRevive", (60, 140, 160)),
    ("jackpot", "PRISMATIC\n/ COSMIC\nPACK", None),
)
COUNT = len(SLICES)
PRIZES = {  # slice key -> (coins, [(item, amount)])
    "coins": (1000, []),
    "club_pack": (0, [("club_pack", 2)]),
    "shiny_pack": (0, [("shiny_pack", 1)]),
    "gold_ticket": (0, [("gold_ticket", 2)]),
    "special": (0, [("shiny_pack", 2)]),
    "legacy_pack": (0, [("legacy_pack", 1)]),
    "streak_revive": (0, [("streak_revive", 1)]),
}
FALLBACK_COINS = 1000  # when a prize can't be given (a second Streak Revive Token, or no clubs to pick from)


def get_state(extra_data) -> dict:
    raw = (extra_data or {}).get(KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def next_spin() -> int:
    return CORE.load_sibling("bank").next_midnight()


def spun_today(extra_data) -> bool:
    return get_state(extra_data).get("day") == CORE.uk_today()


async def pick_clubs(user_id: int, day: str) -> tuple:
    """(the normal club, the shiny club) of this player's wheel today: two different random clubs, the same all day for the same player."""
    clubs = [club async for club in CORE.Club.objects.filter(enabled=True, is_secret=False, is_legacy=False).order_by("id")]
    if not clubs:
        return None, None
    rng = random.Random(f"{user_id}:{day}:wheel")
    if len(clubs) == 1:
        return clubs[0], clubs[0]
    first, second = rng.sample(clubs, 2)
    return first, second


def prize_name(key: str, club=None, pack: str = "") -> str:
    """What the player sees for a won slice."""
    if key == "coins":
        return CORE.coins_text(1000) if CORE.settings.currency_name else "1,000 coins"
    if key == "club_normal":
        return f"a normal copy of **{club.name}**" if club else "a club"
    if key == "club_shiny":
        return f"a 💎 shiny copy of **{club.name}**" if club else "a club"
    if key == "jackpot":
        item = CORE.SHOP_ITEMS[pack or "prismatic_pack"]
        return f"the jackpot: 1x {item['emoji']} {item['name']}"
    coins, items = PRIZES[key]
    return CORE.items_text(items)


async def claim(user_id: int) -> dict:
    """Use today's free spin: choose the slice, pay the prize and remember the day. Returns {"already": state} when the spin was used,
    else {"index", "key", "text", "normal", "shiny", "club", "new"}."""
    today = CORE.uk_today()
    async with CORE.user_lock(user_id):
        player, _ = await CORE.Player.objects.aget_or_create(discord_id=user_id)
        state = get_state(player.extra_data)
        if state.get("day") == today:
            return {"already": state}
        normal, shiny = await pick_clubs(user_id, today)
        index = random.randrange(COUNT)
        key = SLICES[index][0]
        coins, items = 0, []
        pack = ""
        club = None
        is_new = False
        if key == "jackpot":
            pack = random.choice(("prismatic_pack", "cosmic_pack"))
            items = [(pack, 1)]
        elif key in ("club_normal", "club_shiny"):
            club = normal if key == "club_normal" else shiny
            if club is None:
                key, coins = "coins", FALLBACK_COINS  # no clubs to give
        else:
            coins, items = PRIZES[key]
            items = list(items)
        fallback = False
        if any(name == "streak_revive" for name, _n in items) and CORE.get_inventory(player.extra_data).get("streak_revive", 0) >= 1:
            items, coins, fallback = [], FALLBACK_COINS, True  # you can only hold one
        text = prize_name(key, club, pack) if not fallback else (CORE.coins_text(FALLBACK_COINS) or "1,000 coins") + " (you already have a Streak Revive Token)"
        data = dict(player.extra_data or {})
        data[KEY] = {"day": today, "won": text}
        player.extra_data = data
        if items:
            CORE.add_items_in_memory(player, items)
        await player.asave(update_fields=["extra_data"])  # the spin is used up from here on
        if coins and CORE.settings.currency_name:
            await player.add_money(coins)
        if club is not None:
            try:
                is_new = await CORE.record_find(player, club, "shiny" if key == "club_shiny" else "normal", source="wheel")
            except Exception:
                log.exception("Could not give the club from the wheel")
                text = "1,000 coins (the club could not be added)"
                if CORE.settings.currency_name:
                    await player.add_money(FALLBACK_COINS)
                club = None
        return {"index": index, "key": key, "text": text, "normal": normal, "shiny": shiny, "club": club, "new": is_new}


# ------------------------------------------------------------------ the picture

def shield_logo(data, key: str, size: int):
    """A club's picture as a card (the shiny one in the shiny card look), or None."""
    try:
        return CORE.make_tile(data, (size, size), "shiny" if key == "club_shiny" else "normal", "shiny" if key == "club_shiny" else "normal", radius=size // 6)
    except Exception:
        log.exception("Could not draw a club for the wheel")
        return None


def render_wheel(logos: dict) -> Image.Image:
    """The wheel (no pointer), slice 0 at the top, drawn twice as big and shrunk for smooth edges."""
    S = SIZE * 2
    cx = cy = S // 2
    R = int(S * 0.45)
    step = 360 / COUNT
    bbox = [cx - R, cy - R, cx + R, cy + R]
    wheel = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(wheel)
    pris = CORE.make_background((S, S), "prismatic").convert("RGBA")
    cosm = CORE.make_background((S, S), "cosmic").convert("RGBA")
    for i, (key, _text, color) in enumerate(SLICES):
        a0 = -90 - step / 2 + i * step
        a1 = a0 + step
        if key == "jackpot":
            mask = Image.new("L", (S, S), 0)
            ImageDraw.Draw(mask).pieslice(bbox, a0, a1, fill=255)
            wheel.paste(cosm, (0, 0), mask)
            half = Image.new("L", (S, S), 0)
            ImageDraw.Draw(half).pieslice(bbox, a0, (a0 + a1) / 2, fill=255)
            wheel.paste(pris, (0, 0), half)
        else:
            shade = tuple(int(c * (0.82 if i % 2 else 1.0)) for c in color)
            d.pieslice(bbox, a0, a1, fill=shade + (255,))
        d.pieslice(bbox, a0, a1, outline=(255, 255, 255, 255), width=8)
        if key == "special":  # a thick glowing gold border
            glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            ImageDraw.Draw(glow).pieslice(bbox, a0 + 1.5, a1 - 1.5, outline=(255, 215, 90, 255), width=26)
            wheel.alpha_composite(glow.filter(ImageFilter.GaussianBlur(11)))
            wheel.alpha_composite(glow)
    d.ellipse([cx - R - 24, cy - R - 24, cx + R + 24, cy + R + 24], outline=(255, 215, 120, 255), width=28)
    font = CORE.get_font(50)
    small = CORE.get_font(40)
    lw, lh = 620, 440
    for i, (key, text, _color) in enumerate(SLICES):
        ang = math.radians(-90 + i * step)
        tx, ty = cx + math.cos(ang) * R * (0.66 if key in ("club_normal", "club_shiny") else 0.63), cy + math.sin(ang) * R * (0.66 if key in ("club_normal", "club_shiny") else 0.63)
        layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        if key in ("club_normal", "club_shiny"):
            tile = logos.get(key)
            if tile is not None:
                layer.alpha_composite(tile, ((lw - tile.width) // 2, (lh - tile.height) // 2))
            else:
                ld.text((lw // 2, lh // 2), "CLUB", font=font, fill=(255, 255, 255, 255), anchor="mm", stroke_width=7, stroke_fill=(0, 0, 0, 255))
        else:
            ld.multiline_text(
                (lw // 2, lh // 2), text, font=small if key in ("jackpot", "special") else font, fill=(255, 255, 255, 255), anchor="mm", align="center",
                stroke_width=7, stroke_fill=(0, 0, 0, 255), spacing=6,
            )
        if key in ("club_normal", "club_shiny"):
            layer = layer.rotate(-(i * step), resample=Image.BICUBIC, center=(lw // 2, lh // 2))  # the logo's top points out of the wheel
        else:
            layer = layer.rotate(90 - i * step, resample=Image.BICUBIC, center=(lw // 2, lh // 2))  # text reads from the middle outwards
        wheel.alpha_composite(layer, (int(tx - lw // 2), int(ty - lh // 2)))
    d.ellipse([cx - 90, cy - 90, cx + 90, cy + 90], fill=(255, 215, 120, 255), outline=(255, 255, 255, 255), width=10)
    return wheel.resize((SIZE, SIZE), Image.LANCZOS)


def render_gif(index: int, logos: dict) -> bytes:
    """The spin as a GIF that ends with slice `index` under the pointer."""
    wheel = render_wheel(logos)
    step = 360 / COUNT
    final = 360 * 4 + index * step + random.uniform(-0.3, 0.3) * step
    pad_top = 44
    frames = []
    durations = []
    for n in range(STEPS):
        t = n / (STEPS - 1)
        angle = final * (1 - (1 - t) ** 3)
        frame = Image.new("RGBA", (SIZE + 20, SIZE + pad_top + 10), BACKGROUND)
        frame.alpha_composite(wheel.rotate(angle, resample=Image.BICUBIC), (10, pad_top))
        pd = ImageDraw.Draw(frame)
        px = frame.width // 2
        pd.polygon([(px - 20, 4), (px + 20, 4), (px, pad_top + 24)], fill=(235, 60, 60, 255), outline=(255, 255, 255, 255))
        frames.append(frame.convert("RGB").quantize(colors=160, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
        durations.append(int(40 + 130 * t ** 2))
    durations[-1] = 4000
    out = io.BytesIO()
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=1, optimize=False, disposal=1)
    return out.getvalue()


def spin_seconds() -> float:
    return sum(int(40 + 130 * (n / (STEPS - 1)) ** 2) for n in range(STEPS - 1)) / 1000


async def load_logos(result: dict) -> dict:
    logos = {}
    for key, club in (("club_normal", result.get("normal")), ("club_shiny", result.get("shiny"))):
        if club is None:
            continue
        try:
            data = await asyncio.to_thread(CORE.read_image, club)
            tile = await asyncio.to_thread(shield_logo, data, key, 150)
            if tile is not None:
                logos[key] = tile
        except Exception:
            log.exception("Could not load a club picture for the wheel")
    return logos


def result_embed(user, result: dict, finished: bool) -> discord.Embed:
    embed = discord.Embed(title="🎡 Lucky wheel", color=CORE.GOLD)
    if finished:
        extra = ""
        if result.get("club") is not None:
            extra = " It is a new club for you!" if result.get("new") else " You already had this one, so it is another copy."
        embed.description = f"You won {result['text']}!{extra}\nThe prize is already yours. Next free spin: <t:{next_spin()}:R>."
    else:
        embed.description = "Spinning..."
    embed.set_image(url="attachment://wheel.gif")
    return embed


async def spin(interaction: discord.Interaction):
    """/club wheel"""
    await interaction.response.defer(ephemeral=True)
    user = interaction.user
    result = await claim(user.id)
    if "already" in result:
        won = result["already"].get("won")
        await interaction.followup.send(
            "You already used today's free spin" + (f" (you won {won})" if won else "") + f". The wheel is free again <t:{next_spin()}:R> (UK midnight).",
            ephemeral=True,
        )
        return
    shown = False
    try:
        logos = await load_logos(result)
        gif = await asyncio.to_thread(render_gif, result["index"], logos)
        await interaction.edit_original_response(embed=result_embed(user, result, False), attachments=[discord.File(io.BytesIO(gif), filename="wheel.gif")])
        shown = True
        await asyncio.sleep(spin_seconds() + 0.5)
    except Exception:
        log.exception("Could not show the wheel spin")
    try:
        if shown:
            await interaction.edit_original_response(embed=result_embed(user, result, True))
        else:
            embed = result_embed(user, result, True)
            embed.set_image(url=None)
            await interaction.edit_original_response(embed=embed)
    except Exception:
        log.exception("Could not show the wheel result")
    try:
        await interaction.followup.send(
            f"🎡 {user.mention} spun the lucky wheel and won {result['text']}!", allowed_mentions=discord.AllowedMentions.none()
        )
    except Exception:
        log.exception("Could not post the public wheel line")
