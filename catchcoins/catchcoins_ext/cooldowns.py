"""The Cooldown Token (Club shop, 2,500 coins, 1 a day): use it from /club inventory to end one cooldown right now.

This file sits next to __init__.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE (the main file).

The menu only lists the cooldowns you are actually waiting on, so a token is never wasted on one that is already over. It can end:
- Derby Clash matches: Easy, Medium, Hard, Extreme, against a friend, Roulette (bot and friend) and /sangue play. (Not the 24 hour Odyssey.)
- /penalty: bot, long, endless, goalkeeper (the tries are filled up again) and friend.
- Quick match, the logo puzzle, the hard puzzle and the guess marathon.
- Scouting: the trip that is out is over at once (the scouts report back within a minute).
Not included: the daily and weekly claims, packs from /picks, the bank, the Transfer Agent and the Red Card Run (extra runs are sold in the shop).
"""

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

import discord
from django.utils import timezone

from bd_models.models import Player

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

TOKEN = "cooldown_token"
DAILY_KEY = "catchcoins_daily_buys"  # {"day": UK date, "counts": {item key: bought today}} for shop items with a "daily_limit"
DERBY_MODES = (
    ("easy", "Derby Clash: Easy", "🟢"),
    ("medium", "Derby Clash: Medium", "🟡"),
    ("hard", "Derby Clash: Hard", "🟠"),
    ("extreme", "Derby Clash: Extreme", "🔴"),
    ("friend", "Derby Clash: against a friend", "🤝"),
    ("roulette", "Derby Clash: Roulette", "🎰"),
    ("roulette_friend", "Derby Clash: Roulette against a friend", "🎰"),
    ("sangue", "/sangue play", "🩸"),
)
PENALTY_BUCKETS = (("bot", "/penalty bot", "⚽"), ("long", "/penalty bot (long game)", "⚽"), ("endless", "/penalty endless", "♾️"), ("keeper", "/penalty goalkeeper", "🧤"))
SCOUT_NAMES = {"normal": "Scouting trip", "gold": "Gold scouting trip", "interstellar": "Interstellar scouting trip"}


def daily_bought(extra_data, key: str) -> int:
    """How many of this shop item the player has bought today (UK day)."""
    raw = (extra_data or {}).get(DAILY_KEY)
    if isinstance(raw, dict) and raw.get("day") == CORE.uk_today() and isinstance(raw.get("counts"), dict):
        value = raw["counts"].get(key, 0)
        return value if isinstance(value, int) and value > 0 else 0
    return 0


def daily_left(extra_data, key: str, limit: int) -> int:
    return max(0, int(limit) - daily_bought(extra_data, key))


def with_daily_buy(extra_data, key: str, amount: int = 1) -> dict:
    """The player's data with `amount` more of this item counted for today."""
    data = dict(extra_data or {})
    raw = data.get(DAILY_KEY)
    counts = dict(raw["counts"]) if isinstance(raw, dict) and raw.get("day") == CORE.uk_today() and isinstance(raw.get("counts"), dict) else {}
    counts[key] = daily_bought(extra_data, key) + amount
    data[DAILY_KEY] = {"day": CORE.uk_today(), "counts": counts}
    return data


def _iso(text):
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=dt_timezone.utc)


async def active_cooldowns(extra_data, now=None) -> dict:
    """{menu key: (label, emoji, when it ends)} for every cooldown this player is waiting on right now."""
    now = now or timezone.now()
    out: dict = {}
    D = CORE.load_sibling("derby")
    modes = CORE.load_sibling("modes")
    try:
        _enabled, normal_minutes, _seconds, _rewards = await D.load_settings()
        minutes = {
            "easy": normal_minutes, "medium": normal_minutes, "hard": normal_minutes, "extreme": normal_minutes, "friend": normal_minutes,
            "roulette": await modes.roulette_minutes(), "roulette_friend": await modes.roulette_friend_minutes(), "sangue": D.SANGUE_COOLDOWN_MINUTES,
        }
        derby = D.get_derby(extra_data)
        for mode, label, emoji in DERBY_MODES:
            until = D.cooldown_left(derby, minutes[mode], mode)
            if until is not None:
                out[f"derby:{mode}"] = (label, emoji, until)
    except Exception:
        log.exception("Could not read the Derby Clash cooldowns")
    for bucket, label, emoji in PENALTY_BUCKETS:
        left, _limit, refill = CORE.penalty_tries(extra_data, bucket)
        if left <= 0 and refill is not None and refill > now:
            out[f"penalty:{bucket}"] = (label, emoji, refill)
    ready = CORE.penalty_wait(extra_data, "friend")
    if ready is not None:
        out["penalty:friend"] = ("/penalty friend", "🤝", ready)
    ready = _iso((extra_data or {}).get(CORE.QM_KEY))
    if ready is not None and ready > now:
        out["quickmatch"] = ("Quick match", "⚔️", ready)
    for key, label, cooldown, state_key in (("puzzle", "Logo puzzle", CORE.PUZZLE_COOLDOWN, CORE.PUZZLE_KEY), ("hardpuzzle", "Hard logo puzzle", CORE.HARDPUZZLE_COOLDOWN, CORE.HARDPUZZLE_KEY)):
        found = CORE.read_puzzle_state(extra_data, state_key)
        if found is not None and found[0]["status"] != "active":
            started = found[1] if found[1].tzinfo else found[1].replace(tzinfo=dt_timezone.utc)
            if now - started < cooldown:
                out[key] = (label, "🧩", started + cooldown)
    marathon = CORE.load_sibling("marathon")
    started = _iso((extra_data or {}).get(marathon.COOLDOWN_KEY))
    if started is not None and now - started < marathon.COOLDOWN:
        out["marathon"] = ("Guess marathon", "🏃", started + marathon.COOLDOWN)
    scout = CORE.get_scout(extra_data)
    for kind in CORE.SCOUT_MODES:
        mission = scout.get(kind)
        ends = CORE.scout_time(mission.get("ends")) if mission else None
        if mission and mission.get("result") is None and ends is not None and ends > now:
            out[f"scout:{kind}"] = (SCOUT_NAMES[kind], "🔭", ends)
    return out


def reset_cooldown(extra_data, key: str, now=None) -> dict:
    """The player's data with that cooldown ended (a new dict; nothing is saved here)."""
    now = now or timezone.now()
    data = dict(extra_data or {})
    kind, _, name = key.partition(":")
    if kind == "derby":
        D = CORE.load_sibling("derby")
        derby = D.get_derby(data)
        derby["last"] = {mode: stamp for mode, stamp in derby["last"].items() if mode != name}
        data[D.DERBY_KEY] = derby
    elif kind == "penalty" and name == "friend":
        data.pop(f"{CORE.PENALTY_KEY}_friend", None)
    elif kind == "penalty":
        windows = data.get(CORE.PENALTY_WINDOW_KEY)
        if isinstance(windows, dict):
            data[CORE.PENALTY_WINDOW_KEY] = {bucket: entry for bucket, entry in windows.items() if bucket != name}
        data.pop(f"{CORE.PENALTY_KEY}_{name}", None)  # a cooldown that was running from before the tries were added
    elif key == "quickmatch":
        data.pop(CORE.QM_KEY, None)
    elif key in ("puzzle", "hardpuzzle"):
        state_key, cooldown = (CORE.PUZZLE_KEY, CORE.PUZZLE_COOLDOWN) if key == "puzzle" else (CORE.HARDPUZZLE_KEY, CORE.HARDPUZZLE_COOLDOWN)
        raw = data.get(state_key)
        if isinstance(raw, dict):
            raw = dict(raw)
            raw["started"] = (now - cooldown - timedelta(seconds=1)).isoformat()
            data[state_key] = raw
    elif key == "marathon":
        data.pop(CORE.load_sibling("marathon").COOLDOWN_KEY, None)
    elif kind == "scout":
        scout = data.get(CORE.SCOUT_KEY)
        if isinstance(scout, dict) and isinstance(scout.get(name), dict):
            scout = dict(scout)
            mission = dict(scout[name])
            mission["ends"] = (now - timedelta(seconds=1)).isoformat()  # the check that runs every minute then brings the scouts back
            scout[name] = mission
            data[CORE.SCOUT_KEY] = scout
            data[CORE.SCOUT_ACTIVE_KEY] = True
    return data


class PickView(discord.ui.View):
    """The menu of cooldowns you are waiting on. Picking one uses up a token and ends it."""

    def __init__(self, user_id: int, rows: dict, parent=None, parent_interaction=None):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.parent = parent
        self.parent_interaction = parent_interaction
        options = [
            discord.SelectOption(label=label[:100], value=key, emoji=emoji, description=f"Ready again {until.strftime('%H:%M')} UTC"[:100])
            for key, (label, emoji, until) in sorted(rows.items(), key=lambda item: item[1][2])
        ][:25]
        self.menu.options = options

    @discord.ui.select(placeholder="Which cooldown do you want to end?", options=[discord.SelectOption(label="-", value="none")])
    async def menu(self, interaction: discord.Interaction, select: discord.ui.Select):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your token.", ephemeral=True)
            return
        key = select.values[0]
        self.stop()
        async with CORE.user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            data = dict(player.extra_data or {})
            inventory = CORE.get_inventory(data)
            if not inventory.get(TOKEN):
                await interaction.response.edit_message(content="You don't have a Cooldown Token any more.", embed=None, view=None)
                return
            rows = await active_cooldowns(data)
            if key not in rows:
                await interaction.response.edit_message(content="That cooldown is already over, so your token is still in your inventory.", embed=None, view=None)
                return
            label = rows[key][0]
            try:
                data = reset_cooldown(data, key)
                inventory[TOKEN] -= 1
                data[CORE.INVENTORY_KEY] = inventory
                player.extra_data = data
                await player.asave(update_fields=["extra_data"])
            except Exception:
                log.exception("Could not use a Cooldown Token")
                await interaction.response.edit_message(content="Something went wrong, so your token is still in your inventory.", embed=None, view=None)
                return
        extra = " Your scouts will be back within a minute." if key.startswith("scout:") else ""
        await interaction.response.edit_message(content=f"⏩ **{label}** is ready again now.{extra}", embed=None, view=None)
        if self.parent is not None and self.parent_interaction is not None:
            try:
                await self.parent.reload()
                self.parent.sync()
                await self.parent_interaction.edit_original_response(embed=await self.parent.make_embed(), view=self.parent)
            except discord.HTTPException:
                pass


async def use_token(interaction: discord.Interaction, view):
    """From /club inventory: show the cooldowns you are waiting on."""
    player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
    if not CORE.get_inventory(player.extra_data).get(TOKEN):
        await view.reload()
        view.sync()
        await interaction.response.edit_message(embed=await view.make_embed(), view=view)
        await interaction.followup.send("You don't have a Cooldown Token.", ephemeral=True)
        return
    rows = await active_cooldowns(player.extra_data)
    if not rows:
        await interaction.response.send_message("You're not waiting on any cooldown right now, so your token stays in your inventory.", ephemeral=True)
        return
    embed = discord.Embed(title="⏩ Cooldown Token", description="Pick the cooldown to end. It's ready again straight away, and the token is used up.", color=CORE.GOLD)
    await interaction.response.send_message(embed=embed, view=PickView(interaction.user.id, rows, view, interaction), ephemeral=True)
