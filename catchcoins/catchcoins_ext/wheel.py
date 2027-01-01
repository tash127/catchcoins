"""/club wheel: one free spin of the lucky wheel every UK day (it resets at UK midnight).

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

How it works
- 8 slices with exactly the same odds (1 in 8 each), drawn with pictures only (the same little coin and pack icons as the club pass):
    1,000 coins · 2 Club Packs · 1 Shiny Pack · 1 Legacy Pack   (about 1,000 each; "2x" is drawn as two packs)
    the special slice (a gold glowing border): 2 Shiny Packs, worth 2,500
    the jackpot slice: a Prismatic Pack or a Cosmic Pack (50/50), drawn half and half in the prismatic and cosmic art
    a NORMAL copy of a random club and a SHINY copy of another random club: the two clubs are picked for every player and every UK day (seeded by both),
    from the enabled clubs that are not secret and not legacy. The logo is drawn plain (the shiny one on the blue shiny gradient with the shiny tint, glow and sparkles)
- The spin is an animated GIF shown only to the player (an ephemeral message). When it has stopped the result is shown to them (in words) and a public line
  "won X" is posted for everyone. The prize is paid the moment the spin starts, so nothing is lost if the GIF can't be sent.
- Saved in the player's extra_data under catchcoins_wheel: {"day": UK date of the last spin, "won": what it gave}.
"""

import asyncio
import io
import logging
import math
import random

import types

import discord
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

KEY = "catchcoins_wheel"
SIZE = 520  # the wheel's width in the GIF
STEPS = 46  # frames of the spin
BACKGROUND = (26, 28, 36, 255)

# (key, text on the slice, colour)
SLICES = (  # (key, label under the picture, colour, picture: (item, amount, coins))
    ("coins", "1,000 Coins", (60, 120, 200), ("", 0, 1000)),
    ("club_pack", "2x Club Pack", (55, 150, 110), ("club_pack", 2, 0)),
    ("club_normal", "", (40, 70, 50), None),
    ("shiny_pack", "Shiny Pack", (200, 150, 40), ("shiny_pack", 0, 0)),
    ("special", "2x Shiny Pack", (120, 20, 40), ("shiny_pack", 2, 0)),
    ("legacy_pack", "Legacy Pack", (150, 90, 170), ("legacy_pack", 0, 0)),
    ("club_shiny", "", None, None),
    ("jackpot", "JACKPOT", None, ("prismatic_pack|cosmic_pack", 0, 0)),
)
COUNT = len(SLICES)
PRIZES = {  # slice key -> (coins, [(item, amount)])
    "coins": (1000, []),
    "club_pack": (0, [("club_pack", 2)]),
    "shiny_pack": (0, [("shiny_pack", 1)]),
    "gold_ticket": (0, [("gold_ticket", 2)]),
    "special": (0, [("shiny_pack", 2)]),
    "legacy_pack": (0, [("legacy_pack", 1)]),
}
FALLBACK_COINS = 1000  # when a prize can't be given (no clubs to pick from)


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
        text = prize_name(key, club, pack)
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
    """A club's plain picture (no card behind it). The shiny one gets the blue shiny tint and glow. None if it can't be drawn."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            logo = ImageOps.contain(source.convert("RGBA"), (size, size))
        if key != "club_shiny":
            return logo
        logo = CORE.apply_tier(logo, "shiny")
        pad = size // 5
        out = Image.new("RGBA", (size + 2 * pad, size + 2 * pad), (0, 0, 0, 0))
        pos = (pad + (size - logo.width) // 2, pad + (size - logo.height) // 2)
        CORE.add_glow(out, logo, pos, CORE.TIER_GLOW["shiny"], max(6, size // 20), CORE.TIER_GLOW_STRENGTH["shiny"])
        out.alpha_composite(logo, pos)
        return out
    except Exception:
        log.exception("Could not draw a club for the wheel")
        return None


THEME = {"accent": (90, 160, 230), "slot": (40, 44, 60), "text": (255, 255, 255)}


def item_icon(item: str, quantity: int = 0, coins: int = 0, size: int = 220) -> Image.Image:
    """The same little built-in picture the club pass uses for coins and items."""
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tier = types.SimpleNamespace(reward_type="coins" if coins else "item", coins=coins, item=item, item_quantity=quantity, fragment_piece=0)
    CORE.draw_reward_icon(canvas, (0, 0, size, size), tier, THEME)
    canvas.paste((0, 0, 0, 0), (0, int(size * 0.72), size, size))  # the amount is in the label instead
    return canvas


def render_wheel(logos: dict) -> Image.Image:
    """The wheel (no pointer), slice 0 at the top, drawn twice as big and shrunk for smooth edges."""
    S = SIZE * 2
    cx = cy = S // 2
    R = int(S * 0.465)
    step = 360 / COUNT
    bbox = [cx - R, cy - R, cx + R, cy + R]
    wheel = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(wheel)
    pris = CORE.make_background((S, S), "prismatic").convert("RGBA")
    cosm = CORE.make_background((S, S), "cosmic").convert("RGBA")
    shiny_bg = CORE.make_background((S, S), "shiny").convert("RGBA")
    for i, (key, _label, color, _pic) in enumerate(SLICES):
        a0 = -90 - step / 2 + i * step
        a1 = a0 + step
        if key in ("jackpot", "club_shiny"):
            mask = Image.new("L", (S, S), 0)
            ImageDraw.Draw(mask).pieslice(bbox, a0, a1, fill=255)
            if key == "club_shiny":
                wheel.paste(shiny_bg, (0, 0), mask)  # the blue shiny gradient
            else:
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
    d.ellipse([cx - R - 24, cy - R - 24, cx + R + 24, cy + R + 24], outline=(255, 205, 100, 255), width=30)
    d.ellipse([cx - R - 40, cy - R - 40, cx + R + 40, cy + R + 40], outline=(150, 95, 20, 255), width=8)
    for n in range(COUNT * 3):  # little lights on the rim, a big one on every slice edge
        ang = math.radians(-90 - step / 2 + n * step / 3)
        big = n % 3 == 0
        rr = 11 if big else 7
        lx, ly = cx + math.cos(ang) * (R + 9), cy + math.sin(ang) * (R + 9)
        d.ellipse([lx - rr, ly - rr, lx + rr, ly + rr], fill=(255, 250, 225, 255) if big else (255, 236, 160, 255), outline=(150, 95, 20, 255), width=3)
    lw, lh = 460, 460
    for i, (key, label, _color, pic) in enumerate(SLICES):
        ang = math.radians(-90 + i * step)
        is_club = key in ("club_normal", "club_shiny")
        reach = 0.68 if is_club else 0.63
        tx, ty = cx + math.cos(ang) * R * reach, cy + math.sin(ang) * R * reach
        layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        if key in ("club_normal", "club_shiny"):
            art = logos.get(key)
            if art is not None:
                layer.alpha_composite(art, ((lw - art.width) // 2, (lh - art.height) // 2))
            if key == "club_shiny":
                CORE.add_sparkles(ImageDraw.Draw(layer, "RGBA"), (110, 110, lw - 110, lh - 110), 7, 7, 17, CORE.TIER_SPARKS["shiny"])
        else:
            if "|" in pic[0]:  # the jackpot: a prismatic and a cosmic pack side by side
                one, two = pic[0].split("|")
                for n, name in enumerate((one, two)):
                    icon = item_icon(name, 0, 0, 230)
                    layer.alpha_composite(icon, (lw // 2 - 115 + (n * 2 - 1) * 52, lh // 2 - 115))
            else:
                count = 2 if key in ("club_pack", "special") else 1  # two packs drawn for a "2x" prize
                for n in range(count):
                    side = 300 if pic[2] else 230
                    icon = item_icon(pic[0], 0, pic[2], side)
                    layer.alpha_composite(icon, (lw // 2 - side // 2 + (n * 2 - 1) * 38 * (count - 1), lh // 2 - side // 2))
        layer = layer.rotate(-(i * step), resample=Image.BICUBIC, center=(lw // 2, lh // 2))  # the top of the picture points out of the wheel
        if is_club:  # a club never leaves its own slice: draw it on a full-size layer and cut it to the slice's wedge
            full = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            full.alpha_composite(layer, (int(tx - lw // 2), int(ty - lh // 2)))
            wedge = Image.new("L", (S, S), 0)
            a0 = -90 - step / 2 + i * step
            ImageDraw.Draw(wedge).pieslice([cx - R + 6, cy - R + 6, cx + R - 6, cy + R - 6], a0 + 2.5, a0 + step - 2.5, fill=255)
            full.putalpha(ImageChops.multiply(full.getchannel("A"), wedge))
            wheel.alpha_composite(full)
        else:
            wheel.alpha_composite(layer, (int(tx - lw // 2), int(ty - lh // 2)))
    d.ellipse([cx - 96, cy - 96, cx + 96, cy + 96], fill=(150, 95, 20, 255))
    d.ellipse([cx - 84, cy - 84, cx + 84, cy + 84], fill=(255, 210, 100, 255), outline=(255, 245, 200, 255), width=8)
    d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=(255, 245, 200, 255), outline=(150, 95, 20, 255), width=6)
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
        frames.append(frame.convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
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
            tile = await asyncio.to_thread(shield_logo, data, key, 170)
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
            extra = " It is a new club for them!" if result.get("new") else " They already had this one, so it is another copy."
        embed.description = f"{user.mention} spun the lucky wheel and won **{result['text']}**!{extra}\nNext free spin: <t:{next_spin()}:R>."
    else:
        embed.description = f"{user.mention} is spinning the lucky wheel..."
    embed.set_image(url="attachment://wheel.gif")
    return embed


async def spin(interaction: discord.Interaction):
    """/club wheel: the whole spin is one public message (the GIF, then the result with the spinner's name), like /coindrop."""
    user = interaction.user
    result = await claim(user.id)
    if "already" in result:
        won = result["already"].get("won")
        await interaction.response.send_message(
            "You already used today's free spin" + (f" (you won {won})" if won else "") + f". The wheel is free again <t:{next_spin()}:R> (UK midnight).",
            ephemeral=True,
        )
        return
    await interaction.response.defer()
    none = discord.AllowedMentions.none()
    message = None
    try:
        logos = await load_logos(result)
        gif = await asyncio.to_thread(render_gif, result["index"], logos)
        message = await interaction.followup.send(
            embed=result_embed(user, result, False), file=discord.File(io.BytesIO(gif), filename="wheel.gif"), allowed_mentions=none, wait=True
        )
        await asyncio.sleep(spin_seconds() + 0.5)
    except Exception:
        log.exception("Could not show the wheel spin")
    try:
        embed = result_embed(user, result, True)
        if message is not None:
            await message.edit(embed=embed, allowed_mentions=none)
        else:
            embed.set_image(url=None)
            await interaction.followup.send(embed=embed, allowed_mentions=none)
    except Exception:
        log.exception("Could not show the wheel result")
