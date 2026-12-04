import asyncio
import io
import logging
import os
import random
import re
import time
import unicodedata
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands
from django.db.models import F
from django.db.models.signals import post_save
from django.utils import timezone

from bd_models.models import BallInstance, Player
from catchcoins.models import Club, ClubOwnership
from settings.models import settings

CATCH_REWARD = 1

DAILY_MIN = 10
DAILY_MAX = 30
DAILY_COOLDOWN = timedelta(hours=24)
STREAK_GRACE = timedelta(hours=48)  # claim within this long to keep your streak
WEEK_BONUS = 10  # extra bonus added for every 7 days of streak
DAILY_KEY = "catchcoins_last_daily"
STREAK_KEY = "catchcoins_daily_streak"

GUESS_REWARD = 3
GUESS_TIME = 60  # seconds a round stays open
GUESS_COOLDOWN = 10  # seconds before the same person can start another round
LEGACY_WEIGHT = 0.3  # legacy clubs come up this many times as often as normal ones (1.0 = same)

COLLECTION_PER_PAGE = 15  # clubs shown per page in /club-collection
SHOW_MISSING_NAMES = False  # True = show the names of clubs you haven't found (spoils the quiz!)
LEGACY_MARK = "(⭐)"  # shown in front of legacy clubs in /club-collection

UID = "catchcoins_give_coin"

log = logging.getLogger("catchcoins")


def give_coin(sender, instance, created, **kwargs):
    try:
        if not created or instance.spawned_time is None:
            return
        if not settings.currency_name:
            return
        Player.objects.filter(pk=instance.player_id).update(money=F("money") + CATCH_REWARD)
    except Exception:
        log.exception("Could not give catch reward")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def accepted_answers(club: Club) -> set[str]:
    answers = {normalise(club.name)}
    for part in re.split(r"[,\n]", club.alternative_names):
        answers.add(normalise(part))
    answers.discard("")
    return answers


def read_image(club: Club) -> bytes:
    with club.image.open("rb") as f:
        return f.read()


async def pick_club() -> Club | None:
    rows = [row async for row in Club.objects.values_list("id", "is_legacy")]
    if not rows:
        return None
    ids = [club_id for club_id, _ in rows]
    weights = [LEGACY_WEIGHT if legacy else 1.0 for _, legacy in rows]
    if sum(weights) <= 0:
        weights = [1.0] * len(ids)
    chosen = random.choices(ids, weights=weights, k=1)[0]
    return await Club.objects.aget(id=chosen)


class AnswerModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, quiz: "QuizView"):
        super().__init__()
        self.quiz = quiz

    async def on_submit(self, interaction: discord.Interaction):
        quiz = self.quiz
        user = interaction.user

        if quiz.finished:
            await interaction.response.send_message("Too late, this round is already over.", ephemeral=True)
            return
        if user.id in quiz.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return

        guess = normalise(self.answer.value)
        if guess and guess in quiz.answers:
            quiz.finished = True
            quiz.stop()
            await interaction.response.defer()
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            is_new = False
            try:
                _, is_new = await ClubOwnership.objects.aget_or_create(player=player, club=quiz.club)
            except Exception:
                log.exception("Could not save club ownership")
            text = f"🎉 {user.mention} got it! It was **{quiz.club.name}**."
            if is_new:
                text += " (New)"
            if settings.currency_name:
                await player.add_money(GUESS_REWARD)
                text += f" +{GUESS_REWARD} {settings.currency_name}"
            await interaction.followup.send(text)
            await quiz.close()
        else:
            quiz.wrong_users.add(user.id)
            await interaction.response.send_message("❌ Wrong! You can't guess again on this one.", ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in club guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class QuizView(discord.ui.View):
    def __init__(self, club: Club, answers: set[str], embed: discord.Embed):
        super().__init__(timeout=GUESS_TIME)
        self.club = club
        self.answers = answers
        self.embed = embed
        self.finished = False
        self.wrong_users: set[int] = set()
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    async def close(self, embed: discord.Embed | None = None):
        for child in self.children:
            child.disabled = True
        if self.message is None:
            return
        try:
            if embed is None:
                await self.message.edit(view=self)
            else:
                await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass

    async def on_timeout(self):
        if self.finished:
            return
        self.finished = True
        self.embed.title = "The Club Got Away!"
        self.embed.description = f"Nobody got it in time. It was **{self.club.name}**."
        await self.close(self.embed)

    @discord.ui.button(label="Answer", style=discord.ButtonStyle.primary)
    async def answer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await interaction.response.send_message("This round is already over.", ephemeral=True)
            return
        if interaction.user.id in self.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return
        await interaction.response.send_modal(AnswerModal(self))


class PageModal(discord.ui.Modal, title="Go to page"):
    page = discord.ui.TextInput(label="Page number", placeholder="e.g. 3", max_length=5)

    def __init__(self, collection: "CollectionView"):
        super().__init__()
        self.collection = collection

    async def on_submit(self, interaction: discord.Interaction):
        collection = self.collection
        try:
            number = int(self.page.value.strip())
        except ValueError:
            await interaction.response.send_message("Please enter a number.", ephemeral=True)
            return
        if number < 1 or number > collection.pages:
            await interaction.response.send_message(
                f"Pick a page between 1 and {collection.pages}.", ephemeral=True
            )
            return
        collection.page = number - 1
        collection.update_buttons()
        await interaction.response.edit_message(embed=collection.make_embed(), view=collection)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in page jump", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class CollectionView(discord.ui.View):
    def __init__(self, user_id: int, lines: list[str], owned: int, total: int):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.lines = lines
        self.owned = owned
        self.total = total
        self.page = 0
        self.pages = max(1, (len(lines) + COLLECTION_PER_PAGE - 1) // COLLECTION_PER_PAGE)
        self.message = None
        self.update_buttons()

    def make_embed(self) -> discord.Embed:
        start = self.page * COLLECTION_PER_PAGE
        chunk = self.lines[start : start + COLLECTION_PER_PAGE]
        percent = round(self.owned / self.total * 100, 1) if self.total else 0
        embed = discord.Embed(
            title="Club collection",
            description=f"**{self.owned}/{self.total}** clubs found ({percent}%)\n\n" + "\n".join(chunk),
        )
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages}")
        return embed

    def update_buttons(self):
        self.prev_button.disabled = self.page <= 0
        self.goto_button.disabled = self.pages <= 1
        self.next_button.disabled = self.page >= self.pages - 1

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your collection. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Go to page", style=discord.ButtonStyle.primary)
    async def goto_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PageModal(self))

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.pages - 1, self.page + 1)
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


class Scudettini(commands.GroupCog, name="earn-coins"):
    """Currency commands."""

    def __init__(self, bot):
        self.bot = bot
        self.locks: dict[int, asyncio.Lock] = {}

    @app_commands.command()
    async def daily(self, interaction: discord.Interaction):
        """Claim your free daily reward."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        lock = self.locks.setdefault(interaction.user.id, asyncio.Lock())
        async with lock:
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = player.extra_data or {}
            now = timezone.now()

            last = None
            if data.get(DAILY_KEY):
                try:
                    last = datetime.fromisoformat(data[DAILY_KEY])
                except ValueError:
                    last = None

            if last is not None and now - last < DAILY_COOLDOWN:
                ready = int((last + DAILY_COOLDOWN).timestamp())
                await interaction.response.send_message(
                    f"You already claimed your daily reward. Come back <t:{ready}:R>.",
                    ephemeral=True,
                )
                return

            previous = data.get(STREAK_KEY, 0)
            if not isinstance(previous, int):
                previous = 0
            if last is not None and now - last < STREAK_GRACE:
                streak = previous + 1
            else:
                streak = 1

            bonus = streak + WEEK_BONUS * (streak // 7)
            reward = random.randint(DAILY_MIN, DAILY_MAX) + bonus

            data[DAILY_KEY] = now.isoformat()
            data[STREAK_KEY] = streak
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
            await player.add_money(reward)

        await interaction.response.send_message(
            f"You claimed {reward} {settings.currency_name}!\n"
            f"You are currently on a streak of {streak}! (+{bonus} {settings.currency_name}!)"
        )


class ClubGame(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns: dict[int, float] = {}
        self.rounds: dict[int, QuizView] = {}

    @app_commands.command(name="guess-the-club")
    async def guess_the_club(self, interaction: discord.Interaction):
        """Guess the club from its picture."""
        current = self.rounds.get(interaction.channel_id)
        if current is not None and not current.finished:
            await interaction.response.send_message("There's already a round running in this channel!", ephemeral=True)
            return

        now = time.monotonic()
        wait = self.cooldowns.get(interaction.user.id, 0) - now
        if wait > 0:
            await interaction.response.send_message(f"Slow down! Try again in {int(wait) + 1} seconds.", ephemeral=True)
            return

        club = await pick_club()
        if club is None:
            await interaction.response.send_message("There are no clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        try:
            data = await asyncio.to_thread(read_image, club)
        except Exception:
            log.exception("Could not load the image for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.cooldowns[interaction.user.id] = now + GUESS_COOLDOWN

        ext = os.path.splitext(club.image.name)[1] or ".png"
        filename = f"club{ext}"
        reward = (
            f" The first correct answer wins {GUESS_REWARD} {settings.currency_name}."
            if settings.currency_name
            else ""
        )
        embed = discord.Embed(
            title="Guess the club!",
            description=(
                f"Which club is this? You have {GUESS_TIME} seconds.{reward}\n"
                "One wrong guess and you're out for this round."
            ),
        )
        embed.set_image(url=f"attachment://{filename}")

        view = QuizView(club, accepted_answers(club), embed)
        message = await interaction.followup.send(
            embed=embed,
            file=discord.File(io.BytesIO(data), filename=filename),
            view=view,
            wait=True,
        )
        view.message = message
        self.rounds[interaction.channel_id] = view

    @app_commands.command(name="club-collection")
    async def club_collection(self, interaction: discord.Interaction):
        """See which clubs you've found."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)

        clubs = [club async for club in Club.objects.order_by("id")]
        if not clubs:
            await interaction.followup.send("There are no clubs yet.")
            return

        owned_ids = {
            club_id
            async for club_id in ClubOwnership.objects.filter(player=player).values_list("club_id", flat=True)
        }

        lines = []
        for club in clubs:
            star = f"{LEGACY_MARK} " if club.is_legacy else ""
            if club.id in owned_ids:
                lines.append(f"{star}✅ {club.name}")
            elif SHOW_MISSING_NAMES:
                lines.append(f"{star}❌ {club.name}")
            else:
                lines.append(f"{star}❓ ???")

        view = CollectionView(interaction.user.id, lines, len(owned_ids), len(clubs))
        view.message = await interaction.followup.send(embed=view.make_embed(), view=view, wait=True)


async def setup(bot):
    post_save.connect(give_coin, sender=BallInstance, dispatch_uid=UID)
    await bot.add_cog(Scudettini(bot))
    await bot.add_cog(ClubGame(bot))


async def teardown(bot):
    post_save.disconnect(sender=BallInstance, dispatch_uid=UID)
