"""Player Levels: every 50 clubs you win is one level, up to level 500.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

How it works
- What counts: every "catch" the quest system sees (/guess wins and /guess marathon clubs) AND every other club won
  through record_find (puzzles, the lucky wheel, the club pass / Find a club / Red Card Run prizes, the lottery, scouting, picks, Sangue, the season).
  Clubs from packs (inventory or shop), shop purchases, trades, auctions, the Dark Void Market, the Transfer Agent, spotlight tokens and copies
  that are only given back do NOT count. Everyone starts at level 0 when this goes live (nothing is counted back).
- A club won without a menu to show it on (a wheel spin, a prize) still pays the level rewards at once; the level-up is then shown the next time the
  player uses /club level.
- Every level gives 1,000 coins and 1 Club Pack. On top of that (they stack, so level 50 gives all of them):
    every 5th level   + 1 Shiny Pack
    every 10th level  + 1 Prismatic Pack
    every 25th level  + 1 Attack Chest Plus
    every 50th level  + 1 Cosmic Pack
- The rewards are paid straight away when the level is reached, and the player gets a private (only they see it) level-up embed.
- /club level shows your level, a progress bar and the next rewards.
- Saved in the player's extra_data under catchcoins_levels: {"catches": clubs counted so far}.
"""

import logging
import types

import discord
from django.db.models import F

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

KEY = "catchcoins_levels"
PER_LEVEL = 50  # clubs caught for one level
MAX_LEVEL = 500
LEVEL_COINS = 1000
LEVEL_PACK = "club_pack"
EVERY = (  # (every N levels, the item)
    (5, "shiny_pack"),
    (10, "prismatic_pack"),
    (25, "attack_chest_plus"),
    (50, "cosmic_pack"),
)


def catches_of(extra_data) -> int:
    raw = (extra_data or {}).get(KEY)
    value = raw.get("catches") if isinstance(raw, dict) else 0
    return value if isinstance(value, int) and value > 0 else 0


def level_of(catches: int) -> int:
    return min(MAX_LEVEL, catches // PER_LEVEL)


def rewards_for(level: int) -> tuple:
    """(coins, [(item key, amount)]) for reaching one level."""
    items = [(LEVEL_PACK, 1)]
    for every, key in EVERY:
        if level % every == 0:
            items.append((key, 1))
    return LEVEL_COINS, items


def totals(max_level: int = MAX_LEVEL) -> tuple:
    """(coins, {item: amount}) for every level up to max_level."""
    coins = 0
    items: dict = {}
    for level in range(1, max_level + 1):
        c, its = rewards_for(level)
        coins += c
        for key, amount in its:
            items[key] = items.get(key, 0) + amount
    return coins, items


def reward_text(level: int) -> str:
    coins, items = rewards_for(level)
    return CORE.bonus_text(coins, items) if CORE.settings.currency_name else CORE.items_text(items)


SKIP_SOURCES = ("", "catch", "pack", "shop", "spotlight token", "trade", "auction", "market", "agent")  # "catch" is counted by the quest hook instead


def counts(source: str) -> bool:
    """Does a club won from this source (record_find's source) count for Player Levels here? Catches are counted by fire_quest."""
    return source not in SKIP_SOURCES


def news_of(extra_data) -> list:
    raw = (extra_data or {}).get(KEY)
    news = raw.get("news") if isinstance(raw, dict) else None
    return [n for n in news if isinstance(n, int)] if isinstance(news, list) else []


def count_catch(player) -> list:
    """Count one caught club for this player, in memory (the caller saves and holds the player's lock).

    Returns the levels reached by it (empty most of the time). Their items are put in the inventory here; the coins are returned by pay() for the caller to add."""
    data = dict(player.extra_data or {})
    before = catches_of(data)
    after = before + 1
    data[KEY] = {**(data.get(KEY) if isinstance(data.get(KEY), dict) else {}), "catches": after}
    player.extra_data = data
    reached = []
    if level_of(after) > level_of(before):
        reached = list(range(level_of(before) + 1, level_of(after) + 1))
        for level in reached:
            CORE.add_items_in_memory(player, rewards_for(level)[1])
    return reached


async def count_find(player):
    """A club was won outside the quest hook (record_find calls this). Counts it straight in the database, because the caller may or may not save
    the player afterwards, and keeps the caller's copy of the player in step. Never raises past record_find (it catches everything)."""
    fresh = await CORE.Player.objects.filter(pk=player.pk).values_list("extra_data", flat=True).afirst()
    shim = types.SimpleNamespace(extra_data=dict(fresh or {}))
    reached = count_catch(shim)
    coins = pay(reached) if reached and CORE.settings.currency_name else 0
    data = dict(shim.extra_data)
    if reached:
        state = dict(data[KEY])
        state["news"] = (news_of(data) + reached)[-20:]
        data[KEY] = state
    changes = {"extra_data": data}
    if coins:
        changes["money"] = F("money") + coins
    await CORE.Player.objects.filter(pk=player.pk).aupdate(**changes)
    mine = dict(player.extra_data or {})  # the caller's copy: the new count and the new items (its own other changes stay)
    mine[KEY] = data[KEY]
    player.extra_data = mine
    for level in reached:
        CORE.add_items_in_memory(player, rewards_for(level)[1])
    if coins:
        player.money = (player.money or 0) + coins


def pay(levels: list) -> int:
    """The coins for a list of levels reached."""
    return sum(rewards_for(level)[0] for level in levels)


def bar(catches: int, length: int = 12) -> str:
    level = level_of(catches)
    if level >= MAX_LEVEL:
        return "▰" * length
    done = catches - level * PER_LEVEL
    filled = min(length, int(length * done / PER_LEVEL))
    return "▰" * filled + "▱" * (length - filled)


def level_line(extra_data) -> str:
    catches = catches_of(extra_data)
    return f"⭐ Level **{level_of(catches)}**" + (" (max)" if level_of(catches) >= MAX_LEVEL else f" · {catches % PER_LEVEL}/{PER_LEVEL} clubs to level {level_of(catches) + 1}")


def level_plain(extra_data) -> str:
    """Just "Level 12" (the gallery line)."""
    return f"Level {level_of(catches_of(extra_data))}"


def levelup_embed(levels: list, catches: int) -> discord.Embed:
    top = max(levels)
    lines = []
    for level in levels:
        lines.append(f"**Level {level}**: {reward_text(level)}")
    embed = discord.Embed(
        title=f"⭐ Level {top}!" if len(levels) == 1 else f"⭐ Levels {min(levels)}-{top}!",
        description="\n".join(lines) + "\n\nThe rewards are already in your inventory. See /" + CORE.CLUB_GROUP + " level for your progress.",
        color=CORE.GOLD,
    )
    embed.set_footer(text=("Max level reached!" if level_of(catches) >= MAX_LEVEL else f"{(level_of(catches) + 1) * PER_LEVEL - catches} more clubs to level {level_of(catches) + 1}"))
    return embed


async def send_levelup(interaction, levels: list, catches: int):
    """The private level-up embed. Never raises."""
    if interaction is None or not levels:
        return
    try:
        embed = levelup_embed(levels, catches)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception:
        log.exception("Could not send the level-up embed")


def next_reward_lines(level: int, count: int = 3) -> list:
    lines = []
    for nxt in range(level + 1, min(MAX_LEVEL, level + count) + 1):
        lines.append(f"Level {nxt}: {reward_text(nxt)}")
    return lines


def next_big_levels(level: int) -> list:
    """The next level that gives each of the extra items, e.g. 'Next Prismatic Pack: level 40'."""
    lines = []
    for every, key in EVERY:
        target = (level // every + 1) * every
        if target <= MAX_LEVEL:
            item = CORE.SHOP_ITEMS[key]
            lines.append(f"{item['emoji']} {item['name']}: level {target}")
    return lines


async def level_embed(user, extra_data) -> discord.Embed:
    catches = catches_of(extra_data)
    level = level_of(catches)
    if level >= MAX_LEVEL:
        progress = f"{bar(catches)} **Max level!**"
    else:
        progress = f"{bar(catches)} {catches % PER_LEVEL}/{PER_LEVEL} clubs to level {level + 1}"
    embed = discord.Embed(title=f"⭐ {user.display_name}: Level {level}", description=progress, color=CORE.GOLD)
    embed.add_field(name="Clubs won", value=f"{catches:,}", inline=True)
    if level < MAX_LEVEL:
        embed.add_field(name="Next levels", value="\n".join(next_reward_lines(level)), inline=False)
        embed.add_field(name="Coming up", value="\n".join(next_big_levels(level)), inline=False)
    embed.set_footer(text=f"Every {PER_LEVEL} clubs you win is one level, up to level {MAX_LEVEL}. Packs, the shop, trades, auctions and the market don't count.")
    return embed


async def show_level(interaction: discord.Interaction):
    """/club level"""
    await interaction.response.defer(ephemeral=True)
    player, _ = await CORE.Player.objects.aget_or_create(discord_id=interaction.user.id)
    embed = await level_embed(interaction.user, player.extra_data)
    news = news_of(player.extra_data)
    if news:  # levels reached from a wheel spin, a prize... since the last time: the rewards were paid then
        lines = [f"**Level {level}**: {reward_text(level)}" for level in news[-10:]]
        embed.add_field(name="🎉 New since last time (already paid)", value="\n".join(lines)[:1000], inline=False)
        data = dict(player.extra_data or {})
        data[KEY] = {k: v for k, v in data[KEY].items() if k != "news"}
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
    await interaction.followup.send(embed=embed, ephemeral=True)
