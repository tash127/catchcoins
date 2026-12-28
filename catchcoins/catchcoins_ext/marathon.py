"""/guess marathon: 10 clubs in a row in ONE message. 9 normal clubs, then a shiny (or better) as the last one.

This file sits next to __init__.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE (the main file).
- One public message that is edited after every club. Only the player who started it can answer (Answer button, then type the club).
- Every club has 30 seconds. A wrong answer or running out of time ends the run; you keep every club you got right.
- The last club is shiny (67%), prismatic (1 in 5), cosmic (1 in 10), eclipse (1 in 50) or supernova (1 in 100). Every club pays like in /guess club (club_reward), so a shiny pays what a shiny pays.
- The 1 hour wait starts when you start a marathon (it is kept in the player's extra_data, so a restart doesn't reset it).
- Every correct answer is a catch like in /guess club: it ticks the bingo tiles and the catch quests. The marathon quests count the runs.
"""

import asyncio
import io
import logging
import random
import time
from datetime import datetime, timedelta

import discord
from django.utils import timezone

from bd_models.models import Player

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

ROUNDS = 10  # clubs in a run (the last one is the shiny)
SECONDS = 30  # time for each club
COOLDOWN = timedelta(hours=1)  # counted from when a marathon starts
PRISMATIC_CHANCE = 1 / 5  # the last club is prismatic...
COSMIC_CHANCE = 1 / 10  # ...or cosmic...
ECLIPSE_CHANCE = 1 / 50  # ...or eclipse...
SUPERNOVA_CHANCE = 1 / 100  # ...or supernova (only one of them, a roll like these: otherwise it is shiny)
COOLDOWN_KEY = "marathon_started"  # inside the player's extra_data

SLOT_WON, SLOT_NOW, SLOT_LATER, SLOT_LOST = "✅", "🟦", "⬜", "❌"
FINAL_LATER, FINAL_WON = "⭐", "🌟"


def roll_final_tier(rng=random) -> str:
    roll = rng.random()
    edge = SUPERNOVA_CHANCE
    if roll < edge:
        return "supernova"
    edge += ECLIPSE_CHANCE
    if roll < edge:
        return "eclipse"
    edge += COSMIC_CHANCE
    if roll < edge:
        return "cosmic"
    edge += PRISMATIC_CHANCE
    if roll < edge:
        return "prismatic"
    return "shiny"


async def make_picks(rng=random) -> list | None:
    """[(club, tier), ...]: ROUNDS different clubs picked like a normal guess round, 9 normal ones and a shiny (or better) at the end. None if there aren't enough clubs."""
    picks = await CORE.pick_clubs(ROUNDS, secret=True)
    if len(picks) < ROUNDS:
        return None
    clubs = [club for club, _tier in picks]
    return [(club, "normal") for club in clubs[:-1]] + [(clubs[-1], roll_final_tier(rng))]


def tracker(won: int, current: int | None, lost: int | None = None, perfect: bool = False) -> str:
    """The row above the picture: a box for each club (✅ got it, 🟦 this one, ❌ missed it) and the star for the last one."""
    boxes = []
    for index in range(ROUNDS - 1):
        if index < won:
            boxes.append(SLOT_WON)
        elif lost == index:
            boxes.append(SLOT_LOST)
        elif current == index:
            boxes.append(SLOT_NOW)
        else:
            boxes.append(SLOT_LATER)
    last = ROUNDS - 1
    if perfect or won > last:
        final = FINAL_WON
    elif lost == last:
        final = SLOT_LOST
    elif current == last:
        final = SLOT_NOW
    else:
        final = FINAL_LATER
    return " ".join(boxes) + " │ " + final


def caught_line(items: list) -> str:
    """'Juventus, Roma 💎' for what has been won so far."""
    return ", ".join(f"{club.name}{'' if tier == 'normal' else ' ' + CORE.TIER_EMOJI[tier]}" for club, tier in items)


class MarathonRun:
    """One marathon: the clubs, where it is up to, and the message it is shown in."""

    def __init__(self, user, channel, picks: list):
        self.user = user
        self.channel = channel
        self.picks = picks
        self.index = 0
        self.won: list = []  # [(club, tier)] answered correctly so far
        self.coins = 0
        self.finished = False
        self.deadline = 0.0
        self.deadline_at = None  # the same moment as a datetime (for the countdown shown in the message)
        self.message = None
        self.timer = None
        self.images: dict = {}
        self.lock = asyncio.Lock()
        self.last_interaction = None

    # ---- pictures ---------------------------------------------------------------------------------------------------

    async def image(self, index: int) -> bytes:
        task = self.images.get(index)
        if task is None:
            club, tier = self.picks[index]

            async def build():
                data = await asyncio.to_thread(CORE.read_image, club)
                return await asyncio.to_thread(CORE.build_spawn_image, data, CORE.club_kind(club, tier), tier, 0)

            task = self.images[index] = asyncio.ensure_future(build())
        return await task

    def file(self, png: bytes, index: int) -> discord.File:
        return discord.File(io.BytesIO(png), filename=f"marathon{index}.png")

    # ---- the message ------------------------------------------------------------------------------------------------

    def round_embed(self) -> discord.Embed:
        club, tier = self.picks[self.index]
        last = self.index == ROUNDS - 1
        title = "🌟 FINAL CLUB!" if last else f"Guess the club! Marathon {self.index + 1}/{ROUNDS}"
        lines = [tracker(len(self.won), self.index)]
        if last:
            lines.append(f"{CORE.TIER_EMOJI[tier]} **{CORE.TIER_NAME[tier]} club!** Get it right and it's yours.")
        if club.featured:
            lines.append("🔥 **Featured club!**")
        if club.is_secret:
            lines.append("🟣 **Secret club!**")
        lines.append(f"Which club is this? You have {SECONDS} seconds (ends <t:{int(self.deadline_at.timestamp())}:R>).")
        lines.append("One wrong answer ends the marathon, and you keep every club you got right.")
        embed = discord.Embed(title=title, description="\n".join(lines))
        if last:
            embed.color = CORE.TIER_COLOR[tier]
        elif club.is_secret:
            embed.color = CORE.SECRET_COLOR
        if self.won:
            embed.add_field(name=f"Won so far ({len(self.won)})", value=caught_line(self.won)[:1000], inline=False)
        if CORE.settings.currency_name:
            embed.set_footer(text=f"This club pays {CORE.club_reward(club, tier)} {CORE.settings.currency_name}. Earned so far: {self.coins}.")
        embed.set_image(url=f"attachment://marathon{self.index}.png")
        return embed

    def end_embed(self, kind: str, missed=None) -> discord.Embed:
        """kind: 'perfect', 'wrong' or 'time'."""
        count = len(self.won)
        if kind == "perfect":
            embed = discord.Embed(title="🏆 PERFECT MARATHON!", description=f"{tracker(count, None, perfect=True)}\n\nAll {ROUNDS} clubs, and the last one is yours!", color=CORE.GOLD)
        else:
            why = "Time's up!" if kind == "time" else "Wrong answer!"
            description = f"{tracker(count, None, lost=self.index)}\n\n{'⏱️' if kind == 'time' else '❌'} **{why}** It was **{missed.name}**.\nYou got **{count}** of {ROUNDS}."
            embed = discord.Embed(title="Marathon over", description=description, color=CORE.RED)
        if self.won:
            embed.add_field(name="Clubs you won", value=caught_line(self.won)[:1000], inline=False)
        if CORE.settings.currency_name:
            embed.set_footer(text=f"Coins earned: {self.coins} {CORE.settings.currency_name}")
        embed.set_image(url=f"attachment://marathon{min(self.index, ROUNDS - 1)}.png")
        return embed

    async def show_round(self):
        """Edit the message to the club we are on and start its clock."""
        self.deadline = time.monotonic() + SECONDS
        self.deadline_at = timezone.now() + timedelta(seconds=SECONDS)
        png = await self.image(self.index)
        embed = self.round_embed()
        view = MarathonView(self)
        if self.index + 1 < ROUNDS:
            asyncio.ensure_future(self.image(self.index + 1))  # get the next picture ready while they think
        if self.message is None:
            return embed, self.file(png, self.index), view
        try:
            await self.message.edit(embed=embed, attachments=[self.file(png, self.index)], view=view)
        except discord.HTTPException:
            log.exception("Could not show the next marathon club")
        self.start_timer()
        return None

    def start_timer(self):
        if self.timer is not None:
            self.timer.cancel()
        self.timer = asyncio.ensure_future(self.watch(self.index))

    async def watch(self, index: int):
        try:
            await asyncio.sleep(SECONDS + 0.5)
            async with self.lock:  # an answer that is being handled right now finishes first
                if not self.finished and self.index == index:
                    await self.end("time")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("The marathon timer failed")

    # ---- answers ----------------------------------------------------------------------------------------------------

    async def answer(self, interaction: discord.Interaction, index: int, text: str):
        """A submitted answer for club number `index`."""
        async with self.lock:
            if self.finished or self.index != index:
                await interaction.response.send_message("That club is already over.", ephemeral=True)
                return
            await interaction.response.defer()
            self.last_interaction = interaction
            if time.monotonic() > self.deadline:
                await self.end("time", interaction)
                return
            club, tier = self.picks[index]
            guess = CORE.normalise(text)
            if not guess or guess not in CORE.accepted_answers(club):
                await self.end("wrong", interaction)
                return
            if self.timer is not None:
                self.timer.cancel()
            await self.catch(interaction, club, tier)
            self.index += 1
            if self.index >= ROUNDS:
                self.index = ROUNDS - 1
                await self.end("perfect", interaction)
                return
            await self.show_round()

    async def catch(self, interaction: discord.Interaction, club, tier: str):
        """The club is theirs: the copy, the coins and the quest event, exactly like a /guess club win."""
        player, _ = await Player.objects.aget_or_create(discord_id=self.user.id)
        is_new = False
        try:
            is_new = await CORE.record_find(player, club, tier, source="catch")
        except Exception:
            log.exception("Could not save club ownership")
        self.won.append((club, tier))
        if CORE.settings.currency_name:
            prize = CORE.club_reward(club, tier)
            try:
                await player.add_money(prize)
                self.coins += prize
            except Exception:
                log.exception("Could not pay the marathon coins")
        await CORE.fire_quest(self.user.id, CORE.catch_event(club, tier, is_new, False, None, mode="marathon"), interaction)

    async def end(self, kind: str, interaction: discord.Interaction | None = None):
        """Finish the run: 'perfect', 'wrong' or 'time'."""
        if self.finished:
            return
        self.finished = True
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        club, _tier = self.picks[self.index]
        embed = self.end_embed(kind, missed=club)
        try:
            await self.message.edit(embed=embed, view=None)
        except discord.HTTPException:
            log.exception("Could not close the marathon message")
        perfect = kind == "perfect"
        count = len(self.won)
        if perfect:  # a perfect run is worth a public shout (the message itself is only edited, so nobody is pinged by it)
            try:
                text = f"🏆 {self.user.mention} got a **perfect marathon** and won the last club!"
                if CORE.settings.currency_name and self.coins:
                    text += f" +{self.coins} {CORE.settings.currency_name}."
                await self.channel.send(content=text, allowed_mentions=discord.AllowedMentions(users=[self.user], roles=False, everyone=False))
            except Exception:
                log.exception("Could not post the marathon result")
        await CORE.fire_quest(self.user.id, {"kind": "marathon", "correct": count, "perfect": perfect}, interaction, channel=self.channel)


class MarathonModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, run: MarathonRun, index: int):
        super().__init__()
        self.run = run
        self.index = index

    async def on_submit(self, interaction: discord.Interaction):
        await self.run.answer(interaction, self.index, self.answer.value)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in the marathon", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class MarathonView(discord.ui.View):
    def __init__(self, run: MarathonRun):
        super().__init__(timeout=SECONDS * 3)  # the real clock is the run's own timer (pressing Answer would only restart this one)
        self.run = run
        self.index = run.index

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.run.user.id:
            await interaction.response.send_message("This is someone else's marathon. Start your own with /guess marathon.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Answer", style=discord.ButtonStyle.primary)
    async def answer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        run = self.run
        if run.finished or run.index != self.index:
            await interaction.response.send_message("That club is already over.", ephemeral=True)
            return
        await interaction.response.send_modal(MarathonModal(run, self.index))


# ---- /guess marathon --------------------------------------------------------------------------------------------------


async def start(interaction: discord.Interaction):
    uid = interaction.user.id
    now = timezone.now()
    async with CORE.user_lock(uid):
        player, _ = await Player.objects.aget_or_create(discord_id=uid)
        data = dict(player.extra_data or {})
        last = None
        if data.get(COOLDOWN_KEY):
            try:
                last = datetime.fromisoformat(data[COOLDOWN_KEY])
            except ValueError:
                last = None
        if last is not None and last.tzinfo is None:
            last = timezone.make_aware(last)
        if last is not None and now - last < COOLDOWN:
            ready = int((last + COOLDOWN).timestamp())
            await interaction.response.send_message(f"You can start another marathon <t:{ready}:R>.", ephemeral=True)
            return
        picks = await make_picks()
        if picks is None:
            await interaction.response.send_message(f"A marathon needs at least {ROUNDS} clubs in the game.", ephemeral=True)
            return
        data[COOLDOWN_KEY] = now.isoformat()
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
    await interaction.response.defer()
    run = MarathonRun(interaction.user, interaction.channel, picks)
    try:
        embed, file, view = await run.show_round()
        run.message = await interaction.followup.send(embed=embed, file=file, view=view, wait=True)
    except Exception:
        log.exception("Could not start the marathon")
        async with CORE.user_lock(uid):  # nothing was played: give the wait back
            player, _ = await Player.objects.aget_or_create(discord_id=uid)
            data = dict(player.extra_data or {})
            data.pop(COOLDOWN_KEY, None)
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
        await interaction.followup.send("Couldn't start the marathon, try again.", ephemeral=True)
        return
    run.start_timer()
