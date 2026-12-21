"""/bank: keep coins in the bank and earn a little interest every day.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.
Everything is set by the constants below. The player's account lives in Player.extra_data, the channel for the daily
rate message in the BankSettings row (set with /bank channel).

How it works
- Every UK day has one interest rate, the same for everybody: 0.0% to 20.0% (every 0.1% equally likely) from NEW_RATES_FROM on,
  0.0% to 2.0% before that. It is worked out from the date, so it never changes.
- Interest is added at UK midnight. Nothing runs at midnight: the account catches up for every day it missed the next time
  anybody looks at it (/bank deposit, balance or withdraw), however many days that is. Each day's interest is rounded UP
  to a whole coin and compounds. A full bank earns nothing more: interest that would go over the cap is dropped.
- The whole deposit is locked for 24 hours after the latest deposit. Interest never restarts the lock.
- Bank coins can't be spent, and interest doesn't count as coins earned for quests or leaderboards.
- /bank invest: once per UK day you can put 100 to 10,000 coins from your wallet into an investment. The result comes at the next
  UK midnight (-100% to +100% in steps of 20%, every step equally likely), is posted in the channel where you started it and pings you.
"""

import hashlib
import logging
import random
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
DEPOSIT_CAP = 100000  # the most the bank holds for one player
MAX_RATE_TENTHS = 200  # from NEW_RATES_FROM the daily rate is 0.0% to 20.0%, in steps of 0.1%
OLD_MAX_RATE_TENTHS = 20  # before that it was 0.0% to 2.0%
NEW_RATES_FROM = "2026-12-23"  # the first UK day with the 0-20% range (earlier days keep their old rates, so posted rates never change)
INVEST_KEY = "catchcoins_invest"  # {"last_day": UK date of the latest investment, "note": a result the player hasn't seen yet}
PENDING_KEY = "catchcoins_invest_pending"  # only present while an investment waits for midnight: {"amount", "settle_on", "channel_id"}
INVEST_MIN = 100
INVEST_MAX = 10000
INVEST_STEPS = tuple(range(-100, 101, 20))  # the possible results in percent, every one equally likely
LOCK = timedelta(hours=24)  # how long a deposit stays locked after the latest deposit
RATE_CHECK_SECONDS = 60  # how often the bot checks whether the day's rate message is due
RATE_SALT = "clubsdex-bank"  # part of what the daily rate is worked out from


# ---- rates and interest ---------------------------------------------------------------------------------------------


def rate_tenths(day: str) -> int:
    """The interest rate of a UK day (an ISO date like 2026-12-20), in tenths of a percent: 0 to 200 (0 to 20 before NEW_RATES_FROM).
    The same every time you ask."""
    digest = hashlib.sha256(f"{RATE_SALT}:{day}".encode()).hexdigest()
    top = MAX_RATE_TENTHS if day >= NEW_RATES_FROM else OLD_MAX_RATE_TENTHS
    return int(digest, 16) % (top + 1)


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
    Changes `state` in place. Returns {"interest": all the interest added, "lost": interest that didn't fit because the bank was full}."""
    earned = lost = 0
    try:
        day = date.fromisoformat(state["applied"]) + timedelta(days=1) if state["applied"] else date.fromisoformat(today)
    except ValueError:
        day = date.fromisoformat(today)
    last = date.fromisoformat(today)
    if state["dep"] > 0:
        while day <= last:
            gain = interest_for(state["dep"], rate_tenths(day.isoformat()))
            if gain:
                fits = max(0, min(gain, DEPOSIT_CAP - state["dep"]))  # a full bank earns nothing more
                earned += fits
                lost += gain - fits
                state["dep"] += fits
            day += timedelta(days=1)
    state["applied"] = today
    return {"interest": earned, "lost": lost}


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
    if (state["dep"], state["applied"]) != before:
        store_state(player, state)
    return player, state, caught


def _caught_line(caught: dict) -> str:
    name = settings.currency_name
    if not caught["interest"]:
        if caught.get("lost"):
            return "🏦 Your bank is full, so it earned no interest. Take some out to earn again."
        return ""
    line = f"📈 Interest added: **+{caught['interest']:,}** {name}"
    if caught.get("lost"):
        line += f" (**{caught['lost']:,}** more didn't fit because the bank is full)"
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


# ---- investing ------------------------------------------------------------------------------------------------------


def get_invest(extra_data) -> dict:
    """{"last_day": the UK day of the latest investment, "last": the latest result or None}."""
    raw = (extra_data or {}).get(INVEST_KEY)
    data = {"last_day": "", "last": None}
    if isinstance(raw, dict):
        data["last_day"] = str(raw.get("last_day", "") or "")
        if isinstance(raw.get("last"), dict):
            data["last"] = raw["last"]
    return data


def get_pending(extra_data):
    """The investment that is waiting for midnight, or None."""
    raw = (extra_data or {}).get(PENDING_KEY)
    if not isinstance(raw, dict):
        return None
    try:
        return {"amount": int(raw["amount"]), "settle_on": str(raw["settle_on"]), "channel_id": int(raw.get("channel_id") or 0)}
    except (KeyError, TypeError, ValueError):
        return None


def payout_for(amount: int, pct: int) -> int:
    """What comes back from an investment: -100% gives nothing, +100% doubles it. Rounded down to a whole coin."""
    return max(0, amount * (100 + pct) // 100)


def result_bar(pct: int) -> str:
    """One square for every possible result, red for losses, green for gains, with a pin where this result landed."""
    cells = []
    for step in INVEST_STEPS:
        if step == pct:
            cells.append("📍")
        elif step < 0:
            cells.append("🟥")
        elif step == 0:
            cells.append("⬜")
        else:
            cells.append("🟩")
    return "".join(cells)


async def do_invest(user_id: int, text: str, channel_id: int) -> dict:
    """Start today's investment: the coins leave the wallet now and the result comes at the next UK midnight."""
    if not settings.currency_name:
        return {"error": "Currency is not enabled."}
    name = settings.currency_name
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        today = CORE.uk_today()
        pending = get_pending(player.extra_data)
        if pending is not None:
            if pending["settle_on"] <= today:
                return {"error": "Your last investment is being settled right now. Try again in a minute."}
            return {"error": f"You already have an investment running. The result comes <t:{next_midnight()}:R>, and then you can invest again."}
        if get_invest(player.extra_data)["last_day"] == today:
            return {"error": f"You've already invested today. You can invest again <t:{next_midnight()}:R>."}
        amount = parse_amount(text, min(player.money, INVEST_MAX))
        if amount is None:
            return {"error": "Type an amount like **2500**, **5k** or **all**."}
        if amount < INVEST_MIN:
            return {"error": f"The smallest investment is **{INVEST_MIN:,}** {name}."}
        if amount > INVEST_MAX:
            return {"error": f"You can invest up to **{INVEST_MAX:,}** {name} a day."}
        if amount > player.money:
            return {"error": f"You only have {player.money:,} {name} in your wallet."}
        await player.remove_money(amount)
        data = dict(player.extra_data or {})
        tomorrow = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
        data[PENDING_KEY] = {"amount": amount, "settle_on": tomorrow, "channel_id": channel_id}
        invest = get_invest(data)
        data[INVEST_KEY] = {"last_day": today, "last": invest["last"]}
        player.extra_data = data
        await player.asave(update_fields=["money", "extra_data"])
        return {"player": player, "amount": amount, "midnight": next_midnight()}


async def settle_one(user_id: int, now: datetime | None = None, rng=random):
    """Settle a player's investment if its midnight has come. Returns the result, or None when there was nothing to settle."""
    async with CORE.user_lock(user_id):
        player = await Player.objects.filter(discord_id=user_id).afirst()
        pending = get_pending(player.extra_data) if player is not None else None
        today = CORE.uk_today(now)
        if pending is None or pending["settle_on"] > today:
            return None
        pct = rng.choice(INVEST_STEPS)
        payout = payout_for(pending["amount"], pct)
        if payout > 0:
            await player.add_money(payout)
        data = dict(player.extra_data or {})
        data.pop(PENDING_KEY, None)
        invest = get_invest(data)
        last = {"amount": pending["amount"], "pct": pct, "payout": payout}
        data[INVEST_KEY] = {"last_day": invest["last_day"], "last": last}
        player.extra_data = data
        await player.asave(update_fields=["money", "extra_data"])
        return {"user_id": user_id, "channel_id": pending["channel_id"], **last}


def started_embed(result: dict) -> discord.Embed:
    name = settings.currency_name
    lines = [
        f"You invested **{result['amount']:,}** {name}.",
        f"📈 The result comes <t:{result['midnight']}:R>, at midnight (UK time). I'll post it in this channel and ping you.",
        "It could be anything from **-100%** (you lose it all) to **+100%** (you double it), in steps of 20%.",
        f"💰 Wallet: **{result['player'].money:,}** {name}",
    ]
    return discord.Embed(title="📈 Investment started", description="\n".join(lines), color=discord.Color.gold())


def result_embed(result: dict) -> discord.Embed:
    name = settings.currency_name
    pct, amount, payout = result["pct"], result["amount"], result["payout"]
    if pct < 0:
        color, head = discord.Color.red(), "📉 Your investment lost value"
    elif pct == 0:
        color, head = discord.Color.light_grey(), "➖ Your investment stayed the same"
    else:
        color, head = discord.Color.green(), "📈 Your investment grew"
    lines = [
        f"<@{result['user_id']}> invested **{amount:,}** {name} and the result is **{pct:+d}%**.",
        "",
        result_bar(pct),
        "-100% ⟵ 0% ⟶ +100%",
        "",
    ]
    if payout <= 0:
        lines.append(f"💀 You lost all **{amount:,}** {name}.")
    elif payout > amount:
        lines.append(f"You get back **{payout:,}** {name} (**+{payout - amount:,}**).")
    elif payout == amount:
        lines.append(f"You get your **{payout:,}** {name} back.")
    else:
        lines.append(f"You get back **{payout:,}** {name} (**-{amount - payout:,}**).")
    return discord.Embed(title=head, description="\n".join(lines), color=color)


def invest_line(player, today: str) -> str:
    """The investing line of /bank balance."""
    pending = get_pending(player.extra_data)
    if pending is not None:
        if pending["settle_on"] <= today:
            return f"📈 Investment: **{pending['amount']:,}** {settings.currency_name} is being settled right now"
        return f"📈 Investment running: **{pending['amount']:,}** {settings.currency_name}, result <t:{next_midnight()}:R>"
    invest = get_invest(player.extra_data)
    lines = []
    last = invest["last"]
    if last:
        lines.append(f"📈 Last investment: **{last['amount']:,}** → **{last['payout']:,}** ({last['pct']:+d}%)")
    if invest["last_day"] != today:
        lines.append(f"📈 You can invest today with /bank invest (up to {INVEST_MAX:,})")
    return "\n".join(lines)


async def post_result(bot, result: dict) -> bool:
    """Say how the investment went, in the channel where it was started, pinging the player."""
    channel = bot.get_channel(result["channel_id"]) if result.get("channel_id") else None
    if channel is None and result.get("channel_id"):
        try:
            channel = await bot.fetch_channel(result["channel_id"])
        except discord.HTTPException:
            channel = None
    if channel is None:
        log.warning("Could not find channel %s to post an investment result", result.get("channel_id"))
        return False
    try:
        await channel.send(
            content=f"<@{result['user_id']}>",
            embed=result_embed(result),
            allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=result["user_id"])]),
        )
    except discord.HTTPException:
        log.warning("Could not post an investment result in channel %s", result["channel_id"], exc_info=True)
        return False
    return True


async def settle_due(bot, now: datetime | None = None, rng=random) -> int:
    """Settle every investment whose midnight has come. Returns how many were settled."""
    ids = [p.discord_id async for p in Player.objects.filter(extra_data__has_key=PENDING_KEY)]
    done = 0
    for user_id in ids:
        try:
            result = await settle_one(user_id, now, rng)
            if result is not None:
                done += 1
                await post_result(bot, result)
        except Exception:
            log.exception("Could not settle the investment of %s", user_id)
    return done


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
    if state["dep"] >= DEPOSIT_CAP:
        lines.append("🏦 **Your bank is full.** It earns no more interest until you take some out.")
    if state["dep"] > 0:
        if state["locked"] > now:
            lines.append(f"🔒 Withdraw unlocks <t:{int(state['locked'])}:R> (<t:{int(state['locked'])}:f>)")
        else:
            lines.append("🔓 You can withdraw any time")
    invest = invest_line(player, CORE.uk_today())
    if invest:
        lines.append(invest)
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
        try:
            await settle_due(self.bot)
        except Exception:
            log.exception("Settling investments failed")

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
    @app_commands.describe(amount="How many coins to put in (a number like 2500 or 5k, or all). The bank holds up to 100,000")
    async def deposit(self, interaction: discord.Interaction, amount: str):
        """Put coins in the bank to earn daily interest. Locked for 24 hours after each deposit."""
        await interaction.response.defer()
        result = await do_deposit(interaction.user.id, amount)
        await self._send(interaction, result, "deposit")
        if not result.get("error"):
            await CORE.fire_quest(interaction.user.id, {"kind": "bank_deposit", "amount": result["amount"]}, interaction)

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

    @app_commands.command(name="invest")
    @app_commands.describe(amount="How many coins to invest (100 to 10,000, like 2500 or 5k). The result comes at midnight")
    async def invest(self, interaction: discord.Interaction, amount: str):
        """Invest coins once a day. At UK midnight you get -100% to +100% back, in steps of 20%."""
        await interaction.response.defer()
        result = await do_invest(interaction.user.id, amount, interaction.channel_id or 0)
        if result.get("error"):
            await self._send(interaction, result, "invest")
            return
        await interaction.followup.send(embed=started_embed(result))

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
