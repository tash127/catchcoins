"""Natural club spawns: one channel where a club appears by itself every 30 minutes (if someone talked there).

This file sits next to __init__.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE (the main file).
A spawn is a normal /guesstheclub round (same odds, same logo, same prizes, same club pass XP), with no timer: it stays up until the
next spawn is due. Everyone gets one guess per spawn.
"""

import asyncio
import io
import logging
from datetime import timedelta

import discord
from discord.ext import commands, tasks
from django.utils import timezone

from catchcoins.models import SpawnSettings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

SPAWN_MINUTES = 30  # a club spawns this long after the last one (if there was a message in the channel since)
CHECK_SECONDS = 60


async def load_spawn_settings():
    row = await SpawnSettings.objects.afirst()
    if row is None:
        row = await SpawnSettings.objects.acreate()
    return row


class SpawnQuizView(CORE.QuizView):
    """A spawned club: the same round as /guesstheclub, but no hint, no skip and no timer."""

    def __init__(self, club, tier, answers, embed, reward):
        super().__init__(club, tier, answers, embed, 0, reward, timeout=None)
        self.remove_item(self.hint_button)
        self.remove_item(self.skip_button)

    async def despawn(self):
        """The next spawn is due and nobody got this one."""
        if self.finished:
            return
        self.finished = True
        self.stop()
        self.embed.title = "The Club Got Away!"
        self.embed.description = f"Nobody got it in time. It was **{self.club.name}**."
        self.embed.color = CORE.RED
        await self.close(self.embed)


async def build_spawn(club, tier, blood_moon: bool = False):
    """(embed, picture bytes, the quiz view) for one natural spawn. `blood_moon`: a plain-version altar club during the Blood Moon, drawn on a red background."""
    data = await asyncio.to_thread(CORE.read_image, club)
    kind = "bloodmoon" if blood_moon and tier == "normal" else CORE.club_kind(club, tier)
    image = await asyncio.to_thread(CORE.build_spawn_image, data, kind, tier, 0)
    reward_amount = CORE.club_reward(club, tier)
    settings = CORE.settings
    reward = f" The first correct answer wins {reward_amount} {settings.currency_name}." if settings.currency_name else ""
    lines = ""
    if tier != "normal":
        lines += f"{CORE.TIER_EMOJI[tier]} **{CORE.TIER_NAME[tier]} club!**\n"
    if club.featured:
        lines += "🔥 **Featured club!**\n"
    if club.is_secret:
        lines += "🟣 **Secret club!**\n"
    embed = discord.Embed(
        title="A club appeared!",
        description=f"{lines}Which club is this? Press Answer to guess.{reward}\nOne guess each: a wrong answer and you're out for this spawn.",
    )
    if tier != "normal":
        embed.color = CORE.TIER_COLOR[tier]
    elif club.is_secret:
        embed.color = CORE.SECRET_COLOR  # a secret club's card is purple
    embed.set_image(url="attachment://club.png")
    view = SpawnQuizView(club, tier, CORE.accepted_answers(club), embed, reward_amount)
    return embed, image, view


class SpawnCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.channel_id: int | None = None
        self.talked = False  # a message has been sent in the channel since the last spawn check
        self.current: SpawnQuizView | None = None
        self.checked_restart = False

    async def cog_load(self):
        self.spawn_tick.start()

    async def cog_unload(self):
        self.spawn_tick.cancel()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or self.channel_id is None or message.channel.id != self.channel_id:
            return
        self.talked = True

    async def set_channel(self, channel_id: int | None) -> None:
        """/adminclub spawnchannel: one channel, or None to turn spawns off. The first spawn comes 30 minutes later."""
        row = await load_spawn_settings()
        row.channel_id = channel_id
        row.next_due = timezone.now() + timedelta(minutes=SPAWN_MINUTES) if channel_id else None
        await row.asave(update_fields=["channel_id", "next_due"])
        self.channel_id = channel_id
        self.talked = False
        if channel_id is None and self.current is not None:
            await self.current.despawn()
            self.current = None

    @tasks.loop(seconds=CHECK_SECONDS)
    async def spawn_tick(self):
        try:
            await self.tick()
        except Exception:
            log.exception("The club spawn check failed")

    @spawn_tick.before_loop
    async def before_tick(self):
        await self.bot.wait_until_ready()

    async def close_old_message(self, row, channel):
        """After a restart the last spawn's buttons are dead: close that message."""
        if not row.message_id or channel is None:
            return
        try:
            message = await channel.fetch_message(row.message_id)
            embed = message.embeds[0] if message.embeds else discord.Embed()
            if embed.title == "A club appeared!":
                embed.title = "The Club Got Away!"
                embed.description = "Nobody got it in time."
                embed.color = CORE.RED
                await message.edit(embed=embed, view=None)
        except discord.HTTPException:
            pass
        row.message_id = None
        await row.asave(update_fields=["message_id"])

    async def tick(self):
        row = await load_spawn_settings()
        self.channel_id = row.channel_id
        if row.channel_id is None:
            return
        channel = self.bot.get_channel(row.channel_id)
        if not self.checked_restart:
            self.checked_restart = True
            if self.current is None:
                await self.close_old_message(row, channel)
        now = timezone.now()
        if row.next_due is None:
            row.next_due = now + timedelta(minutes=SPAWN_MINUTES)
            await row.asave(update_fields=["next_due"])
            return
        if now < row.next_due:
            return
        # the next spawn is due: the old one goes away either way
        if self.current is not None:
            await self.current.despawn()
            self.current = None
        talked = self.talked
        self.talked = False
        row.next_due = now + timedelta(minutes=SPAWN_MINUTES)  # a quiet window is skipped and checked again 30 minutes later
        await row.asave(update_fields=["next_due"])
        if not talked or channel is None:
            return
        moon = bool((await CORE.load_events())["blood_moon"])
        picks = await CORE.pick_clubs(1, secret=True, blood_moon=moon)
        if not picks:
            return
        club, tier = picks[0]
        try:
            red = moon and tier == "normal" and club.id in await CORE.altar_club_ids()
            embed, image, view = await build_spawn(club, tier, red)
            message = await channel.send(embed=embed, file=discord.File(io.BytesIO(image), filename="club.png"), view=view)
        except (discord.HTTPException, OSError):
            log.exception("Could not post a club spawn")
            return
        except Exception:
            log.exception("Could not build a club spawn for %s", club.name)
            return
        view.message = message
        self.current = view
        row.message_id = message.id
        await row.asave(update_fields=["message_id"])


async def setup(bot):
    await bot.add_cog(SpawnCog(bot))
