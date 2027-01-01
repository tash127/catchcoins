"""Passive club income: equip one club and it earns coins by the hour, even while you are away.

This file sits next to __init__.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE (the main file).
- /earncoins club picks the club (and optionally a version; no version = your best version of it, always).
- /earncoins income shows what has built up and has the Claim button.
- /earncoins admin (admins only) changes the rates, the legacy/secret bonus, the cap, the swap wait and the on/off switch.
- Nothing here needs a database change: a player's income is kept in their extra_data and the settings are kept in the
  Transfer Agent settings row's JSON list as an {"_income": {...}} entry (the agent file leaves that entry alone).
- Income does not count towards quests or the pass.
- The Income Token (club shop) is used from /club inventory on the equipped income club: +250 coins per hour for good, up to 2 per
  club. Tokens are kept per club in the player's extra_data and only count while that club is the equipped one.
"""

import io
import logging
from datetime import datetime

import discord
from django.utils import timezone

from bd_models.models import Player
from catchcoins.models import AgentSettings, ClubOwnership

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

KEY = "club_income"  # inside the player's extra_data
SETTINGS_KEY = "_income"  # inside the Transfer Agent settings row's list
TOKEN = "income_token"  # the shop / inventory item
TOKEN_KEY = "club_income_tokens"  # inside the player's extra_data: {club id: tokens used on it}
TOKEN_BONUS = 250  # extra coins per hour for every token on the equipped club
TOKENS_PER_CLUB = 2
TIERS = ("normal", "shiny", "prismatic", "cosmic", "eclipse", "supernova")
DEFAULTS = {
    "rates": {"normal": 10, "shiny": 50, "prismatic": 100, "cosmic": 150, "eclipse": 300, "supernova": 500},  # coins per hour
    "bonus": 25,  # extra coins per hour for a legacy or secret club (stacks on top)
    "cap": 50000,  # most coins that can be stored
    "cooldown": 24,  # hours before the equipped club can be changed again
    "enabled": True,
}
MAX_RATE = 1_000_000
MAX_CAP = 100_000_000
MAX_COOLDOWN = 720

# ---- settings ---------------------------------------------------------------------------------------------------------


def _int(value, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return fallback


def merged(saved) -> dict:
    """The settings: the defaults with whatever was saved on top (bad or missing values fall back to the defaults)."""
    saved = saved if isinstance(saved, dict) else {}
    rates = saved.get("rates") if isinstance(saved.get("rates"), dict) else {}
    result = {
        "rates": {t: _int(rates.get(t, DEFAULTS["rates"][t]), 0, MAX_RATE, DEFAULTS["rates"][t]) for t in TIERS},
        "bonus": _int(saved.get("bonus", DEFAULTS["bonus"]), 0, MAX_RATE, DEFAULTS["bonus"]),
        "cap": _int(saved.get("cap", DEFAULTS["cap"]), 1, MAX_CAP, DEFAULTS["cap"]),
        "cooldown": _int(saved.get("cooldown", DEFAULTS["cooldown"]), 0, MAX_COOLDOWN, DEFAULTS["cooldown"]),
        "enabled": bool(saved.get("enabled", DEFAULTS["enabled"])),
    }
    for name in ("off_at", "on_at"):  # when the switch was last turned off / on again (nothing builds in between)
        if isinstance(saved.get(name), str):
            result[name] = saved[name]
    return result


def entry_of(row) -> dict:
    for o in row.offers or []:
        if isinstance(o, dict) and isinstance(o.get(SETTINGS_KEY), dict):
            return o[SETTINGS_KEY]
    return {}


async def load_settings() -> dict:
    row = await AgentSettings.objects.afirst()
    return merged(entry_of(row)) if row is not None else merged({})


async def save_settings(st: dict) -> dict:
    """Save the settings (only what differs from the defaults is kept). Returns the cleaned settings."""
    row = await AgentSettings.objects.afirst()
    if row is None:
        row = await AgentSettings.objects.acreate()
    clean = merged(st)
    keep = {"rates": clean["rates"], "bonus": clean["bonus"], "cap": clean["cap"], "cooldown": clean["cooldown"], "enabled": clean["enabled"]}
    for name in ("off_at", "on_at"):
        if name in clean:
            keep[name] = clean[name]
    others = [o for o in (row.offers or []) if not (isinstance(o, dict) and SETTINGS_KEY in o)]
    row.offers = others + [{SETTINGS_KEY: keep}]
    await row.asave(update_fields=["offers"])
    return clean


def settings_lines(st: dict) -> str:
    rates = "\n".join(f"{CORE.TIER_EMOJI[t] + ' ' + CORE.TIER_NAME[t] if t != 'normal' else '⚪ Normal'}: **{st['rates'][t]:,}** per hour" for t in TIERS)
    return (
        f"{rates}\n"
        f"⭐ Legacy / 🟣 secret bonus: **+{st['bonus']:,}** per hour\n"
        f"📦 Cap: **{st['cap']:,}**\n"
        "⏱️ Swap wait: **none** (you can change your club any time)\n"
        f"Switch: **{'on' if st['enabled'] else 'off'}**"
    )


# ---- the numbers ------------------------------------------------------------------------------------------------------


def parse(value):
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else timezone.make_aware(when)


def tokens_on(extra_data, club_id) -> int:
    """How many Income Tokens have been used on this club."""
    raw = (extra_data or {}).get(TOKEN_KEY)
    if not isinstance(raw, dict):
        return 0
    try:
        return max(0, min(TOKENS_PER_CLUB, int(raw.get(str(club_id), 0))))
    except (TypeError, ValueError):
        return 0


def rate_for(club, tier: str, st: dict, tokens: int = 0) -> int:
    """Coins per hour of this version of this club (tokens used on the club add to it)."""
    return st["rates"].get(tier, 0) + (st["bonus"] if (club.is_legacy or club.is_secret) else 0) + TOKEN_BONUS * max(0, int(tokens))


def best_owned(row) -> str:
    tier = CORE.best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count)
    return "cosmic" if tier == "darkvoid" else tier  # a Dark Void club earns the cosmic rate


def tier_for(row, choice: str) -> str:
    """The version that earns: the chosen one while the player still has a copy of it, else their best."""
    if choice in TIERS and choice != "best" and CORE.copies_of(row, choice) > 0:
        return choice
    return best_owned(row)


def seconds_between(start: datetime, end: datetime, st: dict) -> float:
    """Seconds that count between two moments (the time the switch was off does not)."""
    total = (end - start).total_seconds()
    if total <= 0:
        return 0.0
    off = parse(st.get("off_at"))
    if off is not None:
        on = parse(st.get("on_at"))
        if on is not None and on < off:
            on = None
        gap_start = max(start, off)
        gap_end = min(end, on) if on is not None else end
        if gap_end > gap_start:
            total -= (gap_end - gap_start).total_seconds()
    return max(0.0, total)


def built_up(data: dict, now: datetime, st: dict) -> float:
    """What the equipped club has earned so far (capped)."""
    stored = float(data.get("stored") or 0)
    at = parse(data.get("at"))
    rate = int(data.get("rate") or 0)
    if at is None or rate <= 0:
        return min(stored, st["cap"])
    return min(float(st["cap"]), stored + rate * seconds_between(at, now, st) / 3600.0)


def settle(data: dict, now: datetime, st: dict, upto: datetime | None = None) -> dict:
    """Put what has built up into 'stored' (at the old rate) and restart the clock."""
    when = min(upto, now) if upto is not None else now
    at = parse(data.get("at"))
    if at is not None and when < at:
        when = at
    data = dict(data)
    data["stored"] = round(built_up(data, when, st), 4)
    data["at"] = when.isoformat()
    return data


async def refresh(player: Player, now: datetime, st: dict):
    """Bring the saved income up to date with what the player owns now. Returns (data, club, tier, rate, still_owned).

    - Club gone: what had built up is kept, income stops (no wait to equip another).
    - A better copy was gained: the new rate starts from the moment it was gained.
    - A version that was chosen and is no longer owned falls back to the best version.
    """
    data = dict((player.extra_data or {}).get(KEY) or {})
    club_id = data.get("club")
    if not isinstance(club_id, int):
        return data, None, None, 0, False
    row = await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True).select_related("club").afirst()
    if row is None:
        if int(data.get("rate") or 0) != 0:
            data = settle(data, now, st)
            data["rate"] = 0
            data["tier_now"] = ""
        return data, None, None, 0, False
    tier = tier_for(row, data.get("tier", "best"))
    tokens = tokens_on(player.extra_data, club_id)
    rate = rate_for(row.club, tier, st, tokens)
    old = int(data.get("rate") or 0)
    if rate != old or data.get("tier_now") != tier:
        switch = None
        if rate > old and row.last_gained_at is not None:
            gained = row.last_gained_at
            at = parse(data.get("at"))
            if at is not None and at < gained <= now:
                switch = gained
        data = settle(data, now, st, upto=switch)
        data["rate"] = rate
        data["tier_now"] = tier
        if switch is not None:
            data = settle(data, now, st)  # from the moment it was gained to now, at the new rate
    return data, row.club, tier, rate, True


async def save_data(player: Player, data: dict):
    extra = dict(player.extra_data or {})
    extra[KEY] = data
    player.extra_data = extra
    await player.asave(update_fields=["extra_data"])


# ---- pictures and text ------------------------------------------------------------------------------------------------


def bar(amount: float, cap: int, width: int = 14) -> str:
    full = max(0, min(width, int(round(width * amount / cap)))) if cap else 0
    return "█" * full + "░" * (width - full)


def version_text(tier: str) -> str:
    return "Normal" if tier == "normal" else f"{CORE.TIER_EMOJI[tier]} {CORE.TIER_NAME[tier]}"


def income_embed(name: str, club, tier, rate: int, owned: bool, data: dict, now: datetime, st: dict, tokens: int = 0) -> discord.Embed:
    coins = CORE.money_name()
    amount = built_up(data, now, st)
    embed = discord.Embed(title="💰 Club income", colour=discord.Colour.gold())
    if club is None:
        if data.get("club"):
            embed.description = (
                "You no longer own your income club, so it has stopped earning.\n"
                "Pick another one with **/earncoins club** (no wait this time)."
            )
        else:
            embed.description = "You haven't picked an income club yet.\nUse **/earncoins club** to choose one of your clubs. It earns coins every hour while you're away."
    else:
        marks = CORE.club_mark(club)
        embed.description = f"{marks}**{club.name}** ({version_text(tier)})"
        earning = f"**{rate:,}** {coins} per hour"
        if tokens:
            earning += f"\n🪙 {tokens} Income Token{'s' if tokens != 1 else ''} (+{TOKEN_BONUS * tokens:,})"
        embed.add_field(name="Earning", value=earning, inline=True)
        left = max(0.0, st["cap"] - amount)
        if left <= 0:
            full = "Full! Claim it so it can keep earning."
        else:
            hours = left / rate if rate > 0 else 0
            full = f"Full in about **{hours:.1f}** hours" if rate > 0 else "Not earning"
        embed.add_field(name="Cap", value=full, inline=True)
    stored_text = f"{int(amount):,} / {st['cap']:,}"
    embed.add_field(name="Built up", value=f"`{bar(amount, st['cap'])}`\n**{stored_text}** {coins}", inline=False)
    if not st["enabled"]:
        embed.set_footer(text="Club income is switched off right now.")
    return embed


class ClaimView(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your income. Use /earncoins income.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass

    @discord.ui.button(label="Claim", emoji="💰", style=discord.ButtonStyle.success)
    async def claim_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await claim(interaction)


async def build_view(user_id: int):
    """(embed, view) for the income screen, plus a picture of the club when it has one."""
    st = await load_settings()
    now = timezone.now()
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data, club, tier, rate, owned = await refresh(player, now, st)
        if data != dict((player.extra_data or {}).get(KEY) or {}):
            await save_data(player, data)
    embed = income_embed("", club, tier, rate, owned, data, now, st, tokens_on(player.extra_data, data.get("club")))
    picture = None
    if club is not None:
        try:
            picture = await CORE.asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.exception("Could not load the picture for income club %s", getattr(club, "name", "?"))
    return embed, picture, amount_ready(data, now, st)


def amount_ready(data: dict, now: datetime, st: dict) -> int:
    return int(built_up(data, now, st))


async def show(interaction: discord.Interaction):
    if not CORE.settings.currency_name:
        await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
        return
    await interaction.response.defer()  # public: everyone sees it, only the owner can press the buttons
    embed, picture, ready = await build_view(interaction.user.id)
    view = ClaimView(interaction.user.id)
    kw = {"embed": embed, "view": view}
    if picture:
        embed.set_thumbnail(url="attachment://club.png")
        kw["file"] = discord.File(io.BytesIO(picture), filename="club.png")
    view.message = await interaction.followup.send(wait=True, **kw)


async def claim(interaction: discord.Interaction):
    st = await load_settings()
    if not st["enabled"]:
        await interaction.response.send_message("Club income is switched off right now.", ephemeral=True)
        return
    now = timezone.now()
    async with CORE.user_lock(interaction.user.id):
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        data, club, tier, rate, owned = await refresh(player, now, st)
        amount = int(built_up(data, now, st))
        if amount < 1:
            await interaction.response.send_message("Nothing to claim yet. Come back in a little while!", ephemeral=True)
            return
        data = settle(data, now, st)
        data["stored"] = round(max(0.0, float(data["stored"]) - amount), 4)
        await save_data(player, data)
        await player.add_money(amount)
    embed = income_embed("", club, tier, rate, owned, data, now, st, tokens_on(player.extra_data, data.get("club")))
    if club is not None:
        embed.set_thumbnail(url="attachment://club.png")
    note = f"💰 You claimed **{amount:,}** {CORE.money_name()}!"
    try:
        await interaction.response.edit_message(content=note, embed=embed)
    except Exception:
        await interaction.response.send_message(note, ephemeral=True)


# ---- the Income Token (used from /club inventory) ------------------------------------------------------------------------


async def use_token(interaction: discord.Interaction, view):
    """Use one Income Token on the club that is earning for you right now: +250 per hour for good."""
    st = await load_settings()
    now = timezone.now()
    problem = None
    note = ""
    async with CORE.user_lock(interaction.user.id):
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        data = dict(player.extra_data or {})
        inventory = CORE.get_inventory(data)
        if not inventory.get(TOKEN):
            problem = "You don't have an Income Token."
        else:
            income, club, tier, rate, owned = await refresh(player, now, st)
            if club is None or not owned:
                problem = "You haven't got an income club right now. Pick one with **/earncoins club** first, then use the token. It stays in your inventory."
            elif tokens_on(data, club.id) >= TOKENS_PER_CLUB:
                problem = f"**{club.name}** already has {TOKENS_PER_CLUB} Income Tokens (the most one club can carry). Switch your income club with **/earncoins club** to use it on another one."
            else:
                try:
                    tokens = tokens_on(data, club.id) + 1
                    income = settle(income, now, st)  # what built up at the old rate is kept
                    rate = rate_for(club, tier, st, tokens)
                    income["rate"] = rate
                    income["tier_now"] = tier
                    saved = dict(data.get(TOKEN_KEY) or {}) if isinstance(data.get(TOKEN_KEY), dict) else {}
                    saved[str(club.id)] = tokens
                    data[TOKEN_KEY] = saved
                    data[KEY] = income
                    inventory[TOKEN] -= 1
                    data[CORE.INVENTORY_KEY] = inventory
                    player.extra_data = data
                    await player.asave(update_fields=["extra_data"])
                    note = f"🪙 **{club.name}** now carries {tokens} Income Token{'s' if tokens != 1 else ''} and earns **{rate:,}** {CORE.money_name()} per hour. It stays on this club for good."
                except Exception:
                    log.exception("Could not use an Income Token")
                    problem = "Something went wrong, so your token is still in your inventory."
    await view.reload()
    view.sync()
    await interaction.response.edit_message(embed=await view.make_embed(), view=view)
    await interaction.followup.send(problem or note, ephemeral=True)


# ---- /earncoins club --------------------------------------------------------------------------------------------------


async def equip(interaction: discord.Interaction, club_value: str, version: str):
    st = await load_settings()
    if not st["enabled"]:
        await interaction.response.send_message("Club income is switched off right now.", ephemeral=True)
        return
    if not CORE.settings.currency_name:
        await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
        return
    try:
        club_id = int(club_value)
    except (TypeError, ValueError):
        await interaction.response.send_message("Please pick a club from the list that appears as you type.", ephemeral=True)
        return
    version = version if version in TIERS else "best"
    now = timezone.now()
    async with CORE.user_lock(interaction.user.id):
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        row = await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True).select_related("club").afirst()
        if row is None:
            await interaction.response.send_message("You haven't found that club yet.", ephemeral=True)
            return
        if version != "best" and CORE.copies_of(row, version) <= 0:
            await interaction.response.send_message(f"You don't own a {CORE.tier_label(version)} copy of **{row.club.name}**.", ephemeral=True)
            return
        data, old_club, old_tier, old_rate, was_owned = await refresh(player, now, st)
        same = was_owned and data.get("club") == club_id and data.get("tier", "best") == version
        if same:
            await interaction.response.send_message(f"**{row.club.name}** is already earning for you. See /earncoins income.", ephemeral=True)
            return
        data = settle(data, now, st)  # what built up at the old rate is kept
        tier = tier_for(row, version)
        tokens = tokens_on(player.extra_data, club_id)
        rate = rate_for(row.club, tier, st, tokens)
        data.update({"club": club_id, "tier": version, "tier_now": tier, "rate": rate, "changed": now.isoformat(), "at": now.isoformat()})
        data.setdefault("stored", 0)
        await save_data(player, data)
    mode = "your best version" if version == "best" else CORE.tier_label(version)
    kept = int(data["stored"])
    money = CORE.money_name()
    text = f"💰 **{row.club.name}** ({mode}: {version_text(tier)}) now earns **{rate:,}** {money} per hour."
    if tokens:
        text += f" (+{TOKEN_BONUS * tokens:,} from {tokens} Income Token{'s' if tokens != 1 else ''})"
    if kept >= 1:
        text += f"\n{kept:,} {money} from before are still waiting. Claim them with /earncoins income."
    await interaction.response.send_message(text, ephemeral=True)


async def club_choices(interaction: discord.Interaction, current: str):
    player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
    if player is None:
        return []
    owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
    if current:
        owned = owned.filter(club__name__icontains=current)
    rows = [row async for row in owned.select_related("club").order_by("club__name")[:25]]
    return [discord.app_commands.Choice(name=row.club.name[:100], value=str(row.club_id)) for row in rows]


# ---- /earncoins admin -------------------------------------------------------------------------------------------------


async def admin(interaction: discord.Interaction, values: dict):
    """values: rate_<tier> numbers, bonus, cap, cooldown, enabled (None = leave alone). Nothing given = show the settings."""
    if not await CORE.is_admin(interaction):
        await interaction.response.send_message("Only admins can use this.", ephemeral=True)
        return
    st = await load_settings()
    given = {k: v for k, v in values.items() if v is not None}
    if given:
        now = timezone.now()
        for tier in TIERS:
            if f"rate_{tier}" in given:
                st["rates"][tier] = _int(given[f"rate_{tier}"], 0, MAX_RATE, st["rates"][tier])
        if "bonus" in given:
            st["bonus"] = _int(given["bonus"], 0, MAX_RATE, st["bonus"])
        if "cap" in given:
            st["cap"] = _int(given["cap"], 1, MAX_CAP, st["cap"])
        if "cooldown" in given:
            st["cooldown"] = _int(given["cooldown"], 0, MAX_COOLDOWN, st["cooldown"])
        if "enabled" in given:
            turned = bool(given["enabled"])
            if turned and not st["enabled"]:
                st["on_at"] = now.isoformat()
            elif not turned and st["enabled"]:
                st["off_at"] = now.isoformat()
                st.pop("on_at", None)
            st["enabled"] = turned
        st = await save_settings(st)
        head = "✅ Club income settings saved. A new rate is used from the next time a player looks at or claims their income."
    else:
        head = "Club income settings (fill in an option to change it):"
    await interaction.response.send_message(f"{head}\n\n{settings_lines(st)}", ephemeral=True)
