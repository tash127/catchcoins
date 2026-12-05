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
from PIL import Image, ImageDraw, ImageFont, ImageOps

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
GUESS_REWARD_LEGACY = 6
FEATURED_REWARD = 100  # coins for guessing a featured club (beats the legacy reward)
GUESS_TIME = 60  # seconds a round stays open
GUESS_COOLDOWN = 10  # seconds before the same person can start another round
LEGACY_WEIGHT = 0.3  # legacy clubs come up this many times as often in /guesstheclub (1.0 = same)
FEATURED_WEIGHT = 5.0  # featured clubs come up this many times as often in /guesstheclub

PACK_PRICE = 100
PACK_SIZE = 5
PACK_LEGACY_WEIGHT = 0.2  # legacy clubs come up this many times as often in packs
DUPLICATE_REFUND = 0  # coins given back for each club in a pack that you already own

LEGACY_PACK_PRICE = 200  # price of /club legacypack (always gives one legacy club)

COLLECTION_PER_PAGE = 15  # clubs shown per page in /club collection (family headers don't count)
SHOW_MISSING_NAMES = False  # True = show the names of clubs you haven't found (spoils the quiz!)
LEGACY_MARK = "(⭐)"  # shown in front of legacy clubs
FEATURED_MARK = "(🔥)"  # shown in front of featured clubs in /club collection
NO_FAMILY_TITLE = "Other clubs"  # heading for clubs without a family

FAVOURITES_KEY = "catchcoins_favourites"
FAVOURITE_SLOTS = 3
SHOWCASE_TILE = 420  # size of each club picture in /club showcase
SHOWCASE_PAD = 30
SHOWCASE_TEXT = 70

CLUB_GROUP = "club"  # the /club command group
GUESS_COMMAND = "guesstheclub"

GREEN = discord.Color.green()
RED = discord.Color.red()

UID = "catchcoins_give_coin"

log = logging.getLogger("catchcoins")

USER_LOCKS: dict[int, asyncio.Lock] = {}


def user_lock(user_id: int) -> asyncio.Lock:
    return USER_LOCKS.setdefault(user_id, asyncio.Lock())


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


def make_hint(name: str) -> str:
    positions = [index for index, char in enumerate(name) if char.isalnum()]
    if not positions:
        return name
    revealed = {positions[0], positions[-1]}
    middle = positions[1:-1]
    if middle:
        revealed.add(random.choice(middle))
    tokens = []
    for index, char in enumerate(name):
        if char == " ":
            tokens.append(" ")
        elif char.isalnum():
            tokens.append(char if index in revealed else "_")
        else:
            tokens.append(char)
    return " ".join(tokens)


def read_image(club: Club) -> bytes:
    with club.image.open("rb") as f:
        return f.read()


def get_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def fit_text(draw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "...", font=font) > max_width:
        text = text[:-1]
    return text + "..."


def build_showcase(slots) -> bytes:
    tile, pad, text_height = SHOWCASE_TILE, SHOWCASE_PAD, SHOWCASE_TEXT
    width = FAVOURITE_SLOTS * tile + (FAVOURITE_SLOTS + 1) * pad
    height = tile + text_height + 2 * pad
    canvas = Image.new("RGBA", (width, height), (24, 26, 31, 255))
    draw = ImageDraw.Draw(canvas)
    font = get_font(34)

    for index in range(FAVOURITE_SLOTS):
        x = pad + index * (tile + pad)
        y = pad
        draw.rounded_rectangle([x, y, x + tile, y + tile], radius=28, fill=(38, 41, 48, 255))

        slot = slots[index] if index < len(slots) else None
        if slot is None:
            label, data = "Empty slot", None
        else:
            label, data = slot

        if data:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    logo = ImageOps.contain(source.convert("RGBA"), (tile - 40, tile - 40))
                canvas.paste(logo, (x + (tile - logo.width) // 2, y + (tile - logo.height) // 2), logo)
            except Exception:
                log.exception("Could not draw a showcase image")

        text = fit_text(draw, label, font, tile)
        text_width = draw.textlength(text, font=font)
        draw.text((x + (tile - text_width) / 2, y + tile + 18), text, font=font, fill=(235, 235, 240, 255))

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def weighted_sample(items, weights, k):
    items = list(items)
    weights = list(weights)
    chosen = []
    for _ in range(min(k, len(items))):
        if sum(weights) <= 0:
            weights = [1.0] * len(items)
        index = random.choices(range(len(items)), weights=weights, k=1)[0]
        chosen.append(items.pop(index))
        weights.pop(index)
    return chosen


async def pick_club() -> Club | None:
    rows = [row async for row in Club.objects.filter(enabled=True).values_list("id", "is_legacy", "featured")]
    if not rows:
        return None
    ids = [row[0] for row in rows]
    weights = [(LEGACY_WEIGHT if row[1] else 1.0) * (FEATURED_WEIGHT if row[2] else 1.0) for row in rows]
    chosen = weighted_sample(ids, weights, 1)[0]
    return await Club.objects.aget(id=chosen)


def paginate(groups):
    """groups: list of (title or None, lines, owned, total).

    Returns (pages, family_pages). Each page is a list of text lines holding up to
    COLLECTION_PER_PAGE clubs (family headers and blank lines don't count).
    family_pages maps a family title to the index of the first page it appears on.
    """
    pages: list[list[str]] = [[]]
    family_pages: dict[str, int] = {}
    count = 0
    for title, lines, owned, total in groups:
        if title is not None:
            if count >= COLLECTION_PER_PAGE:
                pages.append([])
                count = 0
            if pages[-1]:
                pages[-1].append("")
            pages[-1].append(f"**{title}** - {owned}/{total}")
            pages[-1].append("")
            family_pages[title] = len(pages) - 1
        for line in lines:
            if count >= COLLECTION_PER_PAGE:
                pages.append([])
                count = 0
                if title is not None:
                    pages[-1].append(f"**{title}** (continued) - {owned}/{total}")
                    pages[-1].append("")
            pages[-1].append(line)
            count += 1
    return pages, family_pages


class AnswerModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, quiz: "QuizView"):
        super().__init__()
        self.quiz = quiz

    async def on_submit(self, interaction: discord.Interaction):
        quiz = self.quiz
        user = interaction.user

        if quiz.finished:
            await quiz.too_late(interaction)
            return
        if user.id in quiz.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return

        guess = normalise(self.answer.value)
        if guess and guess in quiz.answers:
            quiz.finished = True
            quiz.winner = user.mention
            quiz.stop()
            await interaction.response.defer()
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            is_new = False
            try:
                _, is_new = await ClubOwnership.objects.aget_or_create(player=player, club=quiz.club)
                if not is_new:
                    await ClubOwnership.objects.filter(player=player, club=quiz.club).aupdate(count=F("count") + 1)
            except Exception:
                log.exception("Could not save club ownership")
            text = f"🎉 {user.mention} got it! It was **{quiz.club.name}**."
            if is_new:
                text += " (New)"
            if quiz.club.featured:
                text += " (You caught today's featured club)"
            if settings.currency_name:
                await player.add_money(quiz.reward)
                text += f" +{quiz.reward} {settings.currency_name}."
            await interaction.followup.send(text)
            quiz.embed.color = GREEN
            await quiz.close(quiz.embed)
        else:
            quiz.wrong_users.add(user.id)
            await interaction.response.send_message(
                f"❌ {user.mention} guessed wrong and is out for this round.",
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in club guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class QuizView(discord.ui.View):
    def __init__(self, club: Club, answers: set[str], embed: discord.Embed, starter_id: int, reward: int):
        super().__init__(timeout=GUESS_TIME)
        self.club = club
        self.answers = answers
        self.embed = embed
        self.starter_id = starter_id
        self.reward = reward
        self.finished = False
        self.hint_used = False
        self.winner: str | None = None
        self.wrong_users: set[int] = set()
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    async def too_late(self, interaction: discord.Interaction):
        if self.winner:
            text = f"⏱️ {interaction.user.mention}, too late! {self.winner} already got it."
        else:
            text = f"⏱️ {interaction.user.mention}, this round is already over."
        await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions.none())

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
        self.embed.color = RED
        await self.close(self.embed)

    @discord.ui.button(label="Answer", style=discord.ButtonStyle.primary)
    async def answer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id in self.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return
        await interaction.response.send_modal(AnswerModal(self))

    @discord.ui.button(label="Hint", style=discord.ButtonStyle.secondary)
    async def hint_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if self.hint_used:
            await interaction.response.send_message("The hint has already been shown.", ephemeral=True)
            return
        self.hint_used = True
        button.disabled = True
        self.embed.add_field(name="Hint", value=f"`{make_hint(self.club.name)}`", inline=False)
        await interaction.response.edit_message(embed=self.embed, view=self)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.danger)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id != self.starter_id:
            await interaction.response.send_message("Only the person who started this round can skip it.", ephemeral=True)
            return
        self.finished = True
        self.stop()
        self.embed.color = RED
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=self.embed, view=self)


class PageModal(discord.ui.Modal, title="Jump to"):
    page = discord.ui.TextInput(label="Page number", placeholder="e.g. 3", required=False, max_length=5)

    def __init__(self, collection: "CollectionView"):
        super().__init__()
        self.collection = collection
        self.family = None
        if collection.family_pages:
            self.family = discord.ui.TextInput(
                label="OR family name", placeholder="e.g. Italy", required=False, max_length=100
            )
            self.add_item(self.family)

    async def on_submit(self, interaction: discord.Interaction):
        collection = self.collection
        family_text = self.family.value.strip() if self.family is not None else ""
        page_text = self.page.value.strip()

        if family_text:
            wanted = normalise(family_text)
            titles = list(collection.family_pages)
            matches = [title for title in titles if normalise(title) == wanted]
            if not matches and wanted:
                matches = [title for title in titles if wanted in normalise(title)]
            if not matches:
                names = ", ".join(titles)[:1500]
                await interaction.response.send_message(
                    f"I couldn't find that family. Families: {names}", ephemeral=True
                )
                return
            collection.page = collection.family_pages[matches[0]]
        elif page_text:
            try:
                number = int(page_text)
            except ValueError:
                await interaction.response.send_message("Please enter a number.", ephemeral=True)
                return
            if number < 1 or number > collection.pages:
                await interaction.response.send_message(
                    f"Pick a page between 1 and {collection.pages}.", ephemeral=True
                )
                return
            collection.page = number - 1
        else:
            await interaction.response.send_message("Fill in a page number or a family name.", ephemeral=True)
            return

        collection.update_buttons()
        await interaction.response.edit_message(embed=collection.make_embed(), view=collection)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in page jump", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class CollectionView(discord.ui.View):
    def __init__(
        self,
        user_id: int,
        page_lines: list[list[str]],
        family_pages: dict[str, int],
        owned: int,
        total: int,
        legacy_owned: int,
        legacy_total: int,
    ):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.page_lines = page_lines
        self.family_pages = family_pages
        self.owned = owned
        self.total = total
        self.legacy_owned = legacy_owned
        self.legacy_total = legacy_total
        self.page = 0
        self.pages = max(1, len(page_lines))
        self.message = None
        self.update_buttons()

    def make_embed(self) -> discord.Embed:
        chunk = self.page_lines[self.page] if self.page_lines else []
        percent = round(self.owned / self.total * 100, 1) if self.total else 0
        description = f"**{self.owned}/{self.total}** clubs found ({percent}%)"
        if self.legacy_total:
            legacy_percent = round(self.legacy_owned / self.legacy_total * 100, 1)
            description += f"\nLegacy completion: {legacy_percent}%"
        description += "\n\n" + "\n".join(chunk)
        embed = discord.Embed(title="Club collection", description=description)
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages}")
        return embed

    def update_buttons(self):
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.pages - 1
        self.goto_button.disabled = self.pages <= 1
        self.last_button.disabled = self.page >= self.pages - 1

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

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.pages - 1, self.page + 1)
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Jump to", style=discord.ButtonStyle.primary)
    async def goto_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PageModal(self))

    @discord.ui.button(label="»", style=discord.ButtonStyle.secondary)
    async def last_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = self.pages - 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


class Scudettini(commands.GroupCog, name="earn-coins"):
    """Currency commands."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command()
    async def daily(self, interaction: discord.Interaction):
        """Claim your free daily reward."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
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


class ClubGroup(commands.GroupCog, name=CLUB_GROUP):
    """Club commands."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="collection")
    async def collection(self, interaction: discord.Interaction):
        """See which clubs you've found."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)

        clubs = [club async for club in Club.objects.filter(enabled=True).select_related("family").order_by("id")]
        if not clubs:
            await interaction.followup.send("There are no clubs yet.")
            return

        owned_ids = {
            club_id
            async for club_id in ClubOwnership.objects.filter(player=player).values_list("club_id", flat=True)
        }
        club_ids = {club.id for club in clubs}
        legacy_ids = {club.id for club in clubs if club.is_legacy}

        def make_line(club: Club) -> str:
            marks = ""
            if club.is_legacy:
                marks += f"{LEGACY_MARK} "
            if club.featured:
                marks += f"{FEATURED_MARK} "
            if club.id in owned_ids:
                return f"{marks}✅ {club.name}"
            if SHOW_MISSING_NAMES:
                return f"{marks}❌ {club.name}"
            return f"{marks}❓ ???"

        grouped: dict[int | None, list[Club]] = {}
        families = {}
        for club in clubs:
            grouped.setdefault(club.family_id, []).append(club)
            if club.family is not None:
                families[club.family_id] = club.family

        keys = sorted(
            (key for key in grouped if key is not None),
            key=lambda key: (families[key].position, families[key].name.lower()),
        )
        if None in grouped:
            keys.append(None)
        has_families = bool(families)

        groups = []
        for key in keys:
            # normal clubs first, legacy clubs at the back of the family (order otherwise unchanged)
            members = sorted(grouped[key], key=lambda club: club.is_legacy)
            if has_families:
                title = families[key].name if key is not None else NO_FAMILY_TITLE
            else:
                title = None
            owned = sum(1 for club in members if club.id in owned_ids)
            groups.append((title, [make_line(club) for club in members], owned, len(members)))

        pages, family_pages = paginate(groups)
        view = CollectionView(
            interaction.user.id,
            pages,
            family_pages,
            len(owned_ids & club_ids),
            len(clubs),
            len(owned_ids & legacy_ids),
            len(legacy_ids),
        )
        view.message = await interaction.followup.send(embed=view.make_embed(), view=view, wait=True)

    @app_commands.command(name="pack")
    async def pack(self, interaction: discord.Interaction):
        """Buy a club pack with random clubs."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        if player.money < PACK_PRICE:
            await interaction.response.send_message(
                f"A club pack costs {PACK_PRICE} {settings.currency_name}. You have {player.money}.",
                ephemeral=True,
            )
            return

        rows = [row async for row in Club.objects.filter(enabled=True).values_list("id", "is_legacy")]
        if not rows:
            await interaction.response.send_message("There are no clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        try:
            await player.remove_money(PACK_PRICE)
        except ValueError:
            await interaction.followup.send(f"You need {PACK_PRICE} {settings.currency_name} for a club pack.")
            return

        try:
            ids = [row[0] for row in rows]
            weights = [PACK_LEGACY_WEIGHT if row[1] else 1.0 for row in rows]
            chosen_ids = weighted_sample(ids, weights, PACK_SIZE)
            found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids)}
            clubs = [found[club_id] for club_id in chosen_ids]

            featured = next((club for club in clubs if club.is_legacy), clubs[0])
            data = await asyncio.to_thread(read_image, featured)

            owned_before = {
                club_id
                async for club_id in ClubOwnership.objects.filter(player=player, club_id__in=chosen_ids).values_list(
                    "club_id", flat=True
                )
            }
            lines = []
            duplicates = 0
            for club in clubs:
                star = f"{LEGACY_MARK} " if club.is_legacy else ""
                if club.id in owned_before:
                    duplicates += 1
                    await ClubOwnership.objects.filter(player=player, club=club).aupdate(count=F("count") + 1)
                    lines.append(f"{star}**{club.name}** (Duplicate)")
                else:
                    await ClubOwnership.objects.aget_or_create(player=player, club=club)
                    lines.append(f"{star}**{club.name}** (New)")

            refund = duplicates * DUPLICATE_REFUND
            if refund:
                await player.add_money(refund)
        except Exception:
            log.exception("Club pack failed")
            await player.add_money(PACK_PRICE)
            await interaction.followup.send("Something went wrong opening your pack, so you were refunded.")
            return

        ext = os.path.splitext(featured.image.name)[1] or ".png"
        filename = f"club{ext}"
        embed = discord.Embed(title="Club pack opened!", description="\n".join(lines))
        embed.set_image(url=f"attachment://{filename}")
        footer = f"Pictured: {featured.name} • Spent {PACK_PRICE} {settings.currency_name}"
        if refund:
            footer += f" • Refunded {refund} for duplicates"
        footer += f" • Balance: {player.money}"
        embed.set_footer(text=footer)
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=filename))

    @app_commands.command(name="legacypack")
    async def legacypack(self, interaction: discord.Interaction):
        """Buy a legacy pack with one random legacy club."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        if player.money < LEGACY_PACK_PRICE:
            await interaction.response.send_message(
                f"A legacy pack costs {LEGACY_PACK_PRICE} {settings.currency_name}. You have {player.money}.",
                ephemeral=True,
            )
            return

        ids = [
            club_id
            async for club_id in Club.objects.filter(enabled=True, is_legacy=True).values_list("id", flat=True)
        ]
        if not ids:
            await interaction.response.send_message("There are no legacy clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        try:
            await player.remove_money(LEGACY_PACK_PRICE)
        except ValueError:
            await interaction.followup.send(f"You need {LEGACY_PACK_PRICE} {settings.currency_name} for a legacy pack.")
            return

        try:
            club = await Club.objects.aget(id=random.choice(ids))
            data = await asyncio.to_thread(read_image, club)
            _, is_new = await ClubOwnership.objects.aget_or_create(player=player, club=club)
            if not is_new:
                await ClubOwnership.objects.filter(player=player, club=club).aupdate(count=F("count") + 1)
        except Exception:
            log.exception("Legacy pack failed")
            await player.add_money(LEGACY_PACK_PRICE)
            await interaction.followup.send("Something went wrong opening your pack, so you were refunded.")
            return

        ext = os.path.splitext(club.image.name)[1] or ".png"
        filename = f"club{ext}"
        status = "(New)" if is_new else "(Duplicate)"
        embed = discord.Embed(
            title="Legacy pack opened!",
            description=f"{LEGACY_MARK} **{club.name}** {status}",
        )
        embed.set_image(url=f"attachment://{filename}")
        embed.set_footer(text=f"Spent {LEGACY_PACK_PRICE} {settings.currency_name} • Balance: {player.money}")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=filename))

    @app_commands.command(name="leaderboard")
    async def leaderboard(self, interaction: discord.Interaction):
        """See which clubs you have caught the most."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
        rows = [row async for row in owned.select_related("club").order_by("-count", "club__name")[:10]]
        if not rows:
            await interaction.followup.send("You haven't found any clubs yet.")
            return

        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for index, row in enumerate(rows):
            marker = medals[index] if index < 3 else f"**{index + 1}.**"
            star = f"{LEGACY_MARK} " if row.club.is_legacy else ""
            lines.append(f"{marker} {star}{row.club.name} - x{row.count}")

        embed = discord.Embed(title="Your top 10 most caught clubs", description="\n".join(lines))
        embed.set_footer(text=f"{await owned.acount()} different clubs found")
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="favourite")
    @app_commands.describe(slot="Which favourite slot to fill (1-3)", club="One of the clubs you have found")
    async def favourite(self, interaction: discord.Interaction, slot: app_commands.Range[int, 1, 3], club: str):
        """Pick one of your found clubs as a favourite."""
        try:
            club_id = int(club)
        except ValueError:
            await interaction.response.send_message(
                "Please pick a club from the list that appears as you type.", ephemeral=True
            )
            return

        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            owned = (
                await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True)
                .select_related("club")
                .afirst()
            )
            if owned is None:
                await interaction.response.send_message("You haven't found that club yet.", ephemeral=True)
                return

            data = dict(player.extra_data or {})
            raw = data.get(FAVOURITES_KEY, [])
            stored = list(raw) if isinstance(raw, list) else []
            stored = stored[:FAVOURITE_SLOTS]
            stored += [None] * (FAVOURITE_SLOTS - len(stored))

            if club_id in stored and stored.index(club_id) != slot - 1:
                await interaction.response.send_message(
                    f"**{owned.club.name}** is already in slot {stored.index(club_id) + 1}.", ephemeral=True
                )
                return

            stored[slot - 1] = club_id
            data[FAVOURITES_KEY] = stored
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])

        await interaction.response.send_message(
            f"Slot {slot} is now **{owned.club.name}**. Use /{CLUB_GROUP} showcase to show it off!", ephemeral=True
        )

    @favourite.autocomplete("club")
    async def favourite_autocomplete(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
        if current:
            owned = owned.filter(club__name__icontains=current)
        rows = [row async for row in owned.select_related("club").order_by("club__name")[:25]]
        return [app_commands.Choice(name=row.club.name[:100], value=str(row.club_id)) for row in rows]

    @app_commands.command(name="showcase")
    async def showcase(self, interaction: discord.Interaction):
        """Show off your favourite clubs."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        raw = (player.extra_data or {}).get(FAVOURITES_KEY, [])
        stored = list(raw) if isinstance(raw, list) else []
        stored = stored[:FAVOURITE_SLOTS]
        stored += [None] * (FAVOURITE_SLOTS - len(stored))
        ids = [value for value in stored if isinstance(value, int)]
        if not ids:
            await interaction.followup.send(
                f"You haven't picked any favourites yet. Use /{CLUB_GROUP} favourite to choose up to {FAVOURITE_SLOTS}."
            )
            return

        found = {
            row.club_id: row.club
            async for row in ClubOwnership.objects.filter(
                player=player, club_id__in=ids, club__enabled=True
            ).select_related("club")
        }

        slots = []
        lines = []
        for position, value in enumerate(stored):
            club = found.get(value) if isinstance(value, int) else None
            if club is None:
                slots.append(None)
                lines.append(f"**{position + 1}.** Empty slot")
                continue
            try:
                data = await asyncio.to_thread(read_image, club)
            except Exception:
                log.exception("Could not load the image for club %s", club.name)
                data = None
            slots.append((club.name, data))
            star = f"{LEGACY_MARK} " if club.is_legacy else ""
            lines.append(f"**{position + 1}.** {star}{club.name}")

        image = await asyncio.to_thread(build_showcase, slots)
        embed = discord.Embed(
            title=f"{interaction.user.display_name}'s favourite clubs",
            description="\n".join(lines),
        )
        embed.set_image(url="attachment://showcase.png")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(image), filename="showcase.png"))


class ClubGame(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns: dict[int, float] = {}
        self.rounds: dict[int, QuizView] = {}

    @app_commands.command(name=GUESS_COMMAND)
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
        if club.featured:
            reward_amount = FEATURED_REWARD
        elif club.is_legacy:
            reward_amount = GUESS_REWARD_LEGACY
        else:
            reward_amount = GUESS_REWARD
        reward = (
            f" The first correct answer wins {reward_amount} {settings.currency_name}."
            if settings.currency_name
            else ""
        )
        featured_line = "🔥 **Featured club!**\n" if club.featured else ""
        embed = discord.Embed(
            title="Guess the club!",
            description=(
                f"{featured_line}Which club is this? You have {GUESS_TIME} seconds.{reward}\n"
                "One wrong guess and you're out for this round."
            ),
        )
        embed.set_image(url=f"attachment://{filename}")

        view = QuizView(club, accepted_answers(club), embed, interaction.user.id, reward_amount)
        message = await interaction.followup.send(
            embed=embed,
            file=discord.File(io.BytesIO(data), filename=filename),
            view=view,
            wait=True,
        )
        view.message = message
        self.rounds[interaction.channel_id] = view


async def setup(bot):
    post_save.connect(give_coin, sender=BallInstance, dispatch_uid=UID)
    await bot.add_cog(Scudettini(bot))
    await bot.add_cog(ClubGroup(bot))
    await bot.add_cog(ClubGame(bot))


async def teardown(bot):
    post_save.disconnect(sender=BallInstance, dispatch_uid=UID)
