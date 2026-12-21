"""/bank: keep coins in the bank and earn a little interest every day.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.
Everything is set by the constants below. The player's account lives in Player.extra_data, the channel for the daily
rate message in the BankSettings row (set with /bank channel).

How it works
- Every UK day has one interest rate from 0.0% to 2.0%, the same for everybody. It is worked out from the date, so it never changes.
- Interest is added at UK midnight. Nothing runs at midnight: the account catches up for every day it missed the next time
  anybody looks at it (/bank deposit, balance or withdraw), however many days that is. Each day's interest is rounded UP
  to a whole coin and compounds. Interest that would take the deposit over the cap is paid to the wallet instead.
- The whole deposit is locked for 24 hours after the latest deposit. Interest never restarts the lock.
- Bank coins can't be spent, and interest doesn't count as coins earned for quests or leaderboards.
"""

import hashlib
import logging
from datetime import date, datetime, timedelta, timezone as dt_timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks
from django.utils import timezone

from bd_models.models import Player
from catchcoins.models import BankSettings
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

BANK_GROUP = "bank"
STATE_KEY = "catchcoins_bank"  # {"dep": coins in the bank, "applied": UK date interest was added up to, "locked": epoch seconds the lock ends}
DEPOSIT_CAP = 75000  # the most the bank holds for one player
MAX_RATE_TENTHS = 20  # the daily rate is 0.0% to 2.0%, in steps of 0.1%
LOCK = timedelta(hours=24)  # how long a deposit stays locked after the latest deposit
RATE_CHECK_SECONDS = 60  # how often the bot checks whether the day's rate message is due
RATE_SALT = "clubsdex-bank"  # part of what the daily rate is worked out from


# ---- rates and interest ---------------------------------------------------------------------------------------------


def rate_tenths(day: str) -> int:
    """The interest rate of a UK day (an ISO date like 2026-12-20), in tenths of a percent: 0 to 20. The same every time you ask."""
    digest = hashlib.sha256(f"{RATE_SALT}:{day}".encode()).hexdigest()
    return int(digest, 16) % (MAX_RATE_TENTHS + 1)


def rate_text(tenths: int) -> str:
    return f"{tenths / 10:.1f}%"


def interest_for(deposit: int, tenths: int) -> int:
    """One day's interest on a deposit, rounded UP to a whole coin (nothing when the rate is 0.0% or the deposit is empty)."""
    if deposit <= 0 or tenths <= 0:
        return 0
    return -((-deposit * tenths) // 1000)


def get_state(extra_data) -> dict:
    raw = (extra_data or {}).get(STATE_KEY)
    state = {"dep": 0, "applied": "", "locked": 0.0}
    if isinstance(raw, dict):
        try:
            state["dep"] = max(0, int(raw.get("dep", 0) or 0))
        except (TypeError, ValueError):
            pass
        state["applied"] = str(raw.get("applied", "") or "")
        try:
            state["locked"] = float(raw.get("locked", 0) or 0)
        except (TypeError, ValueError):
            pass
    return state


def store_state(player: Player, state: dict):
    data = dict(player.extra_data or {})
    data[STATE_KEY] = {"dep": state["dep"], "applied": state["applied"], "locked": state["locked"]}
    player.extra_data = data


def catch_up(state: dict, today: str) -> dict:
    """Add the interest of every UK day since the account was last brought up to date, up to and including `today`.
    Changes `state` in place. Returns {"interest": all the interest earned, "spill": the part paid to the wallet because of the cap}."""
    earned = spill = 0
    try:
        day = date.fromisoformat(state["applied"]) + timedelta(days=1) if state["applied"] else date.fromisoformat(today)
    except ValueError:
        day = date.fromisoformat(today)
    last = date.fromisoformat(today)
    if state["dep"] > 0:
        while day <= last:
            gain = interest_for(state["dep"], rate_tenths(day.isoformat()))
            if gain:
                earned += gain
                total = state["dep"] + gain
                if total > DEPOSIT_CAP:
                    spill += total - DEPOSIT_CAP
                    total = DEPOSIT_CAP
                state["dep"] = total
            day += timedelta(days=1)
    state["applied"] = today
    return {"interest": earned, "spill": spill}


def next_midnight(now: datetime | None = None) -> int:
    """When the rate changes next (UK midnight), as a Discord timestamp."""
    now = now or timezone.now()
    tomorrow = date.fromisoformat(CORE.uk_today(now)) + timedelta(days=1)
    probe = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 12, tzinfo=dt_timezone.utc)
    midnight = datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=dt_timezone.utc) - CORE.uk_offset(probe)
    return int(midnight.timestamp())


def parse_amount(text: str, everything: int):
    """"all" gives `everything`; otherwise a number like 2,500 / 2500 / 5k. Returns an int, or None when it isn't one."""
    cleaned = str(text).strip().lower().replace(",", "").replace(" ", "").replace("_", "")
    if cleaned in ("all", "max", "everything"):
        return everything
    factor = 1
    if cleaned.endswith("k"):
        cleaned, factor = cleaned[:-1], 1000
    try:
        value = float(cleaned) * factor
    except ValueError:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return int(value)


# ---- the three actions ----------------------------------------------------------------------------------------------


async def _open(user_id: int):
    """The player with the account brought up to date. The caller holds the user lock. Returns (player, state, caught)."""
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    state = get_state(player.extra_data)
    before = (state["dep"], state["applied"])
    caught = catch_up(state, CORE.uk_today())
    if caught["spill"]:
        await player.add_money(caught["spill"])
    if (state["dep"], state["applied"]) != before:
        store_state(player, state)
    return player, state, caught


def _caught_line(caught: dict) -> str:
    if not caught["interest"]:
        return ""
    name = settings.currency_name
    line = f"📈 Interest added: **+{caught['interest']:,}** {name}"
    if caught["spill"]:
        line += f" (**{caught['spill']:,}** of it went to your wallet because the bank is full)"
    return line


async def do_balance(user_id: int) -> dict:
    if not settings.currency_name:
        return {"error": "Currency is not enabled."}
    async with CORE.user_lock(user_id):
        player, state, caught = await _open(user_id)
        await player.asave(update_fields=["money", "extra_data"])
        return {"player": player, "state": state, "caught": caught}


async def do_deposit(user_id: int, text: str) -> dict:
    if not settings.currency_name:
        return {"error": "Currency is not enabled."}
    async with CORE.user_lock(user_id):
        player, state, caught = await _open(user_id)
        room = DEPOSIT_CAP - state["dep"]
        if room <= 0:
            await player.asave(update_fields=["money", "extra_data"])
            return {"error": f"Your bank is full ({DEPOSIT_CAP:,} {settings.currency_name})."}
        amount = parse_amount(text, min(player.money, room))
        if amount is None:
            return {"error": "Type an amount like **2500**, **5k** or **all**."}
        if amount <= 0:
            if room <= 0:
                return {"error": f"Your bank is full ({DEPOSIT_CAP:,} {settings.currency_name})."}
            return {"error": "Type an amount above 0."}
        if amount > room:
            return {"error": f"The bank holds at most {DEPOSIT_CAP:,} {settings.currency_name}. You can deposit up to **{room:,}** more."}
        if amount > player.money:
            return {"error": f"You only have {player.money:,} {settings.currency_name} in your wallet."}
        await player.remove_money(amount)
        state["dep"] += amount
        state["locked"] = (timezone.now() + LOCK).timestamp()  # every deposit restarts the 24 hours
        store_state(player, state)
        await player.asave(update_fields=["money", "extra_data"])
        return {"player": player, "state": state, "caught": caught, "amount": amount}


async def do_withdraw(user_id: int, text: str) -> dict:
    if not settings.currency_name:
        return {"error": "Currency is not enabled."}
    async with CORE.user_lock(user_id):
        player, state, caught = await _open(user_id)
        if state["dep"] <= 0:
            await player.asave(update_fields=["money", "extra_data"])
            return {"error": "You have nothing in the bank."}
        if state["locked"] > timezone.now().timestamp():
            await player.asave(update_fields=["money", "extra_data"])
            return {"error": f"Your deposit is locked until <t:{int(state['locked'])}:f> (<t:{int(state['locked'])}:R>). It stays locked for 24 hours after your latest deposit."}
        amount = parse_amount(text, state["dep"])
        if amount is None:
            await player.asave(update_fields=["money", "extra_data"])
            return {"error": "Type an amount like **2500**, **5k** or **all**."}
        if amount <= 0:
            await player.asave(update_fields=["money", "extra_data"])
            return {"error": "Type an amount above 0."}
        if amount > state["dep"]:
            await player.asave(update_fields=["money", "extra_data"])
            return {"error": f"You only have {state['dep']:,} {settings.currency_name} in the bank."}
        state["dep"] -= amount
        await player.add_money(amount)
        store_state(player, state)
        await player.asave(update_fields=["money", "extra_data"])
        return {"player": player, "state": state, "caught": caught, "amount": amount}


# ---- the messages ---------------------------------------------------------------------------------------------------


def balance_embed(result: dict) -> discord.Embed:
    name = settings.currency_name
    player, state = result["player"], result["state"]
    today = CORE.uk_today()
    tenths = rate_tenths(today)
    now = timezone.now().timestamp()
    lines = [
        f"💰 Wallet: **{player.money:,}** {name}",
        f"🏦 In the bank: **{state['dep']:,}** / {DEPOSIT_CAP:,} {name}",
        f"📊 Today's interest rate: **{rate_text(tenths)}**",
        f"🔄 The rate changes <t:{next_midnight()}:R>",
    ]
    if state["dep"] > 0:
        if state["locked"] > now:
            lines.append(f"🔒 Withdraw unlocks <t:{int(state['locked'])}:R> (<t:{int(state['locked'])}:f>)")
        else:
            lines.append("🔓 You can withdraw any time")
    extra = _caught_line(result.get("caught") or {"interest": 0})
    if extra:
        lines += ["", extra]
    return discord.Embed(title="🏦 Your bank", description="\n".join(lines), color=discord.Color.gold())


def action_embed(result: dict, kind: str) -> discord.Embed:
    name = settings.currency_name
    player, state, amount = result["player"], result["state"], result["amount"]
    if kind == "deposit":
        title = "🏦 Deposited"
        lines = [
            f"You put **{amount:,}** {name} in the bank.",
            f"🏦 In the bank: **{state['dep']:,}** / {DEPOSIT_CAP:,}",
            f"💰 Wallet: **{player.money:,}** {name}",
            f"🔒 Your deposit is locked until <t:{int(state['locked'])}:f> (<t:{int(state['locked'])}:R>). Every new deposit restarts the 24 hours.",
        ]
    else:
        title = "🏦 Withdrawn"
        lines = [
            f"You took **{amount:,}** {name} out of the bank.",
            f"🏦 In the bank: **{state['dep']:,}** / {DEPOSIT_CAP:,}",
            f"💰 Wallet: **{player.money:,}** {name}",
        ]
    extra = _caught_line(result.get("caught") or {"interest": 0})
    if extra:
        lines += ["", extra]
    return discord.Embed(title=title, description="\n".join(lines), color=discord.Color.gold())


def rate_embed(day: str) -> discord.Embed:
    embed = discord.Embed(description=f"🏦 Today's bank interest rate is **{rate_text(rate_tenths(day))}**", color=discord.Color.gold())
    embed.set_footer(text="Use /bank deposit to put coins in. Interest is added at midnight (UK time).")
    return embed


# ---- the daily message ----------------------------------------------------------------------------------------------


async def load_settings() -> BankSettings:
    row = await BankSettings.objects.afirst()
    if row is None:
        row = await BankSettings.objects.acreate()
    return row


async def post_rate(bot, now: datetime | None = None) -> bool:
    """Post today's rate in the bank channel, once per UK day. True when a message was sent."""
    config = await load_settings()
    if not config.channel_id:
        return False
    today = CORE.uk_today(now)
    if config.last_post_date == today:
        return False
    channel = bot.get_channel(config.channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(config.channel_id)
        except discord.HTTPException:
            log.warning("Could not find the bank channel %s", config.channel_id)
            return False
    try:
        await channel.send(embed=rate_embed(today), allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.warning("Could not post the bank rate in channel %s", config.channel_id, exc_info=True)
        return False
    config.last_post_date = today
    await config.asave(update_fields=["last_post_date"])
    return True


# ---- the commands ---------------------------------------------------------------------------------------------------


class BankGroup(commands.GroupCog, name=BANK_GROUP):
    """The bank: keep coins safe and earn a little interest every day."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.rate_tick.start()

    async def cog_unload(self):
        self.rate_tick.cancel()

    @tasks.loop(seconds=RATE_CHECK_SECONDS)
    async def rate_tick(self):
        try:
            await post_rate(self.bot)
        except Exception:
            log.exception("The bank rate message failed")

    @rate_tick.before_loop
    async def before_rate_tick(self):
        await self.bot.wait_until_ready()

    async def _send(self, interaction: discord.Interaction, result: dict, kind: str):
        if result.get("error"):
            # the command was deferred in public, so drop that placeholder and show the error only to the player
            try:
                await interaction.delete_original_response()
            except discord.HTTPException:
                pass
            await interaction.followup.send(result["error"], ephemeral=True)
            return
        embed = balance_embed(result) if kind == "balance" else action_embed(result, kind)
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="deposit")
    @app_commands.describe(amount="How many coins to put in (a number like 2500 or 5k, or all). The bank holds up to 75,000")
    async def deposit(self, interaction: discord.Interaction, amount: str):
        """Put coins in the bank to earn daily interest. Locked for 24 hours after each deposit."""
        await interaction.response.defer()
        await self._send(interaction, await do_deposit(interaction.user.id, amount), "deposit")

    @app_commands.command(name="balance")
    async def balance(self, interaction: discord.Interaction):
        """See your wallet, your bank deposit, today's interest rate and when you can withdraw."""
        await interaction.response.defer()
        await self._send(interaction, await do_balance(interaction.user.id), "balance")

    @app_commands.command(name="withdraw")
    @app_commands.describe(amount="How many coins to take out (a number like 2500 or 5k, or all)")
    async def withdraw(self, interaction: discord.Interaction, amount: str):
        """Take coins out of the bank (once the 24-hour lock after your latest deposit is over)."""
        await interaction.response.defer()
        await self._send(interaction, await do_withdraw(interaction.user.id, amount), "withdraw")

    @app_commands.command(name="channel")
    @app_commands.describe(channel="Where the daily interest rate is posted at midnight (UK time)")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        """Admins: choose the channel for the daily interest rate message."""
        allowed = await CORE.is_admin(interaction)
        if not allowed and interaction.guild is not None:
            allowed = bool(getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.manage_guild)
        if not allowed:
            await interaction.response.send_message("Only admins (Manage Server) can set the bank channel.", ephemeral=True)
            return
        me = channel.guild.me if channel.guild is not None else None
        if me is not None:
            perms = channel.permissions_for(me)
            missing = [label for label, ok in (("Send Messages", perms.send_messages), ("Embed Links", perms.embed_links)) if not ok]
            if missing:
                await interaction.response.send_message(f"I need these permissions in {channel.mention} first: {', '.join(missing)}.", ephemeral=True)
                return
        config = await load_settings()
        config.channel_id = channel.id
        await config.asave(update_fields=["channel_id"])
        await interaction.response.send_message(f"✅ The bank will post the daily interest rate in {channel.mention}.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(BankGroup(bot))
