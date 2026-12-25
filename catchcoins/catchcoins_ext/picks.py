"""
/picks daily and /picks weekly: you are shown a few clubs and choose one to keep.

- /picks daily: 3 clubs (base or legacy, drawn like the spawns do), each with a 1 in 10 chance of being shiny. Every 24 hours.
- /picks weekly: 5 clubs, each a shiny or a secret club, each (non-secret one) with a 1 in 10 chance of being prismatic. Every 7 days.
- The picture shows every option (logo, name, tier background) with its number; under the name it says (New) if you don't own that
  version yet and nothing if you do. The buttons 1, 2, 3 ... choose.
- The offer is saved when you first run the command and stays the same until you choose, so running the command again can't re-roll it.
  The cooldown starts when you choose, not when you look.
- A picked club goes through record_find (source "picks"), so it gives club pass XP and ticks the bingo card like a pack does.
"""

import asyncio
import io
import logging
import random
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands
from django.utils import timezone
from PIL import Image, ImageDraw, ImageOps

from bd_models.models import Player
from catchcoins.models import Club, ClubOwnership

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

PICKS_GROUP = "picks"
PICKS_KEY = "catchcoins_picks"  # in Player.extra_data: {"daily": {"last": iso, "offer": [[club id, tier], ...]}, "weekly": {...}}
SPECIAL_CHANCE = 1 / 10  # daily: a slot is shiny. weekly: a non-secret slot is prismatic
WEEKLY_SECRET_CHANCE = 1 / 6  # weekly: a slot is a (normal) secret club instead of a shiny one (only when secret clubs exist)
VIEW_SECONDS = 300

KINDS = {
    "daily": {"count": 3, "cooldown": timedelta(hours=24), "title": "Daily pick", "embed_title": "Pick a club", "footer": "Your daily pick - choose wisely!", "again": "24 hours"},
    "weekly": {"count": 5, "cooldown": timedelta(days=7), "title": "Weekly pick", "embed_title": "Pick a shiny or secret club", "footer": "Your weekly pick - choose wisely!", "again": "7 days"},
}

SLOT_W, SLOT_H, GAP, PAD, TOP = 190, 232, 14, 20, 76
TIER_EMOJI_PICKS = {"shiny": "💎", "prismatic": "🌈"}


# ---------------------------------------------------------------------------------------------- the offer


async def make_offer(kind: str) -> list:
    """[[club id, tier], ...] for a new offer (never the same club twice)."""
    count = KINDS[kind]["count"]
    if kind == "daily":
        picked = await CORE.pick_clubs(count)
        return [[club.id, "shiny" if random.random() < SPECIAL_CHANCE else "normal"] for club, _tier in picked]
    secrets = [club_id async for club_id in Club.objects.filter(enabled=True, is_secret=True).values_list("id", flat=True)]
    random.shuffle(secrets)
    slots = []
    for _ in range(count):
        if len(secrets) > slots.count("secret") and random.random() < WEEKLY_SECRET_CHANCE:  # (never more secret slots than secret clubs)
            slots.append("secret")
        else:
            slots.append("prismatic" if random.random() < SPECIAL_CHANCE else "shiny")
    offer = []
    normal_slots = [s for s in slots if s != "secret"]
    picked = await CORE.pick_clubs(len(normal_slots)) if normal_slots else []
    picked_ids = [club.id for club, _tier in picked]
    for slot in slots:
        if slot == "secret":
            offer.append([secrets.pop(), "normal"])
        elif picked_ids:
            offer.append([picked_ids.pop(0), slot])
    random.shuffle(offer)
    return offer


async def offer_rows(player, offer: list):
    """({club id: Club}, [True when the player does not own that exact version]) for an offer."""
    ids = [row[0] for row in offer]
    clubs = {club.id: club async for club in Club.objects.filter(id__in=ids)}
    owned = {row.club_id: row async for row in ClubOwnership.objects.filter(player=player, club_id__in=ids)}
    is_new = []
    for club_id, tier in offer:
        row = owned.get(club_id)
        is_new.append(row is None or CORE.copies_of(row, tier) <= 0)
    return clubs, is_new


# ---------------------------------------------------------------------------------------------- the picture


def render_offer(kind: str, offer: list, clubs: dict, images: dict, is_new: list, chosen: int | None = None, name: str = "") -> bytes:
    count = len(offer)
    width = PAD * 2 + count * SLOT_W + (count - 1) * GAP
    height = TOP + SLOT_H + PAD + 10
    im = Image.new("RGB", (width, height), (28, 31, 38))
    d = ImageDraw.Draw(im)
    d.text((PAD, 14), KINDS[kind]["title"], font=CORE.get_font(36), fill=(255, 255, 255))
    d.text((PAD, 52), (name + "  ·  " if name else "") + ("Pick one to keep" if chosen is None else "Picked!"), font=CORE.get_font(16), fill=(160, 168, 182))
    font_small = CORE.get_font(16)
    font_tag = CORE.get_font(15)
    for index, (club_id, tier) in enumerate(offer):
        club = clubs.get(club_id)
        x = PAD + index * (SLOT_W + GAP)
        y = TOP
        slot = Image.new("RGBA", (SLOT_W, SLOT_H), (0, 0, 0, 0))
        if tier in ("shiny", "prismatic"):
            art = CORE.slot_art(tier, SLOT_W, SLOT_H, 16)
            slot.paste(art, (0, 0), art)
        else:
            ImageDraw.Draw(slot).rounded_rectangle([0, 0, SLOT_W, SLOT_H], 16, fill=(40, 44, 54))
        sd = ImageDraw.Draw(slot)
        data = images.get(club_id)
        if data:
            try:
                logo = Image.open(io.BytesIO(data)).convert("RGBA")
                logo.thumbnail((124, 124), Image.LANCZOS)
                slot.paste(logo, ((SLOT_W - logo.width) // 2, 34 + (124 - logo.height) // 2), logo)
            except Exception:
                pass
        label = CORE.fit_text(sd, club.name if club else "?", font_small, SLOT_W - 16)
        sd.text((SLOT_W // 2, SLOT_H - 46), label, font=font_small, fill=(240, 242, 248), anchor="mm", stroke_width=2, stroke_fill=(20, 22, 30))
        if is_new[index]:
            sd.text((SLOT_W // 2, SLOT_H - 24), "(New)", font=font_tag, fill=(120, 230, 150), anchor="mm", stroke_width=2, stroke_fill=(20, 22, 30))
        border = (125, 214, 245) if tier == "shiny" else (255, 255, 255) if tier == "prismatic" else (70, 76, 90)
        sd.rounded_rectangle([0, 0, SLOT_W - 1, SLOT_H - 1], 16, outline=border, width=4 if tier != "normal" else 3)
        # the number, top left
        sd.ellipse([8, 8, 44, 44], fill=(20, 22, 34), outline=(255, 255, 255), width=2)
        sd.text((26, 26), str(index + 1), font=CORE.get_font(24), fill=(255, 255, 255), anchor="mm")
        # the tier mark, top right
        if tier == "shiny":
            px, py = SLOT_W - 24, 26
            sd.polygon([(px, py - 14), (px + 15, py), (px, py + 16), (px - 15, py)], fill=(125, 214, 245), outline=(255, 255, 255))
        elif club is not None and getattr(club, "is_secret", False):
            sd.rounded_rectangle([SLOT_W - 82, 12, SLOT_W - 8, 38], 10, fill=(20, 22, 34), outline=(255, 255, 255), width=2)
            sd.text((SLOT_W - 45, 25), "SECRET", font=CORE.get_font(14), fill=(255, 255, 255), anchor="mm")
        if chosen is not None:
            if index != chosen:
                grey = ImageOps.grayscale(slot.convert("RGB")).convert("RGB")
                dim = Image.blend(grey, Image.new("RGB", grey.size, (28, 31, 38)), 0.45).convert("RGBA")
                dim.putalpha(slot.getchannel("A"))
                slot = dim
            else:
                cd = ImageDraw.Draw(slot)
                cd.rounded_rectangle([0, 0, SLOT_W - 1, SLOT_H - 1], 16, outline=(80, 200, 120), width=6)
                cd.ellipse([SLOT_W - 46, SLOT_H - 46 - 40, SLOT_W - 10, SLOT_H - 10 - 40], fill=(70, 190, 110))
                cd.line([(SLOT_W - 38, SLOT_H - 68), (SLOT_W - 31, SLOT_H - 60), (SLOT_W - 19, SLOT_H - 77)], fill=(255, 255, 255), width=4)
        im.paste(slot, (x, y), slot)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


async def offer_picture(kind: str, offer: list, clubs: dict, is_new: list, chosen: int | None, name: str):
    images = {}
    for club_id, club in clubs.items():
        try:
            images[club_id] = await asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.warning("Could not read a club image for /picks", exc_info=True)
    return await asyncio.to_thread(render_offer, kind, offer, clubs, images, is_new, chosen, name)


def tier_text(tier: str) -> str:
    return f" {TIER_EMOJI_PICKS[tier]}" if tier in TIER_EMOJI_PICKS else ""


def offer_embed(kind: str, offer: list, clubs: dict, is_new: list, chosen: int | None = None) -> discord.Embed:
    info = KINDS[kind]
    lines = []
    for index, (club_id, tier) in enumerate(offer):
        club = clubs.get(club_id)
        name = club.name if club else "?"
        secret = " 🔒" if club is not None and getattr(club, "is_secret", False) else ""
        new = " (New)" if is_new[index] else ""
        text = f"**{index + 1}.** **{name}**{tier_text(tier)}{secret}{new}"
        if chosen is not None:
            text = f"~~{text}~~" if index != chosen else f"✅ {text}"
        lines.append(text)
    if chosen is None:
        lines.append(f"\n{info['footer']}")
    else:
        lines.append(f"\nCome back in {info['again']} for another one.")
    embed = discord.Embed(title=info["embed_title"], description="\n".join(lines), color=CORE.GOLD if kind == "weekly" else discord.Color.blurple())
    embed.set_image(url="attachment://picks.png")
    return embed


# ---------------------------------------------------------------------------------------------- choosing


def read_state(player, kind: str) -> dict:
    raw = (player.extra_data or {}).get(PICKS_KEY)
    state = (raw or {}).get(kind) if isinstance(raw, dict) else None
    return dict(state) if isinstance(state, dict) else {}


async def write_state(player, kind: str, state: dict):
    data = dict(player.extra_data or {})
    picks = dict(data.get(PICKS_KEY) or {})
    if state:
        picks[kind] = state
    else:
        picks.pop(kind, None)
    data[PICKS_KEY] = picks
    player.extra_data = data
    await player.asave(update_fields=["extra_data"])


def ready_at(state: dict, kind: str):
    """When the next pick is possible (None: now)."""
    last = state.get("last")
    if not last:
        return None
    try:
        when = datetime.fromisoformat(last) + KINDS[kind]["cooldown"]
    except ValueError:
        return None
    return when if when > timezone.now() else None


async def claim_pick(user_id: int, kind: str, offer: list, index: int):
    """Take option `index` of the offer. Returns ("ok", club, tier, was_new) / ("stale", ...) when this offer is no longer the saved one."""
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state = read_state(player, kind)
        if state.get("offer") != offer or not (0 <= index < len(offer)):
            return "stale", None, None, False
        club_id, tier = offer[index]
        club = await Club.objects.filter(id=club_id).afirst()
        if club is None:
            return "stale", None, None, False
        before = await ClubOwnership.objects.filter(player=player, club=club).afirst()
        was_new = before is None or CORE.copies_of(before, tier) <= 0
        previous = dict(state)
        await write_state(player, kind, {"last": timezone.now().isoformat()})  # clears the offer and starts the cooldown
        try:
            await CORE.record_find(player, club, tier, source="picks")
        except Exception:
            log.exception("Could not give a picked club")
            fresh, _ = await Player.objects.aget_or_create(discord_id=user_id)
            await write_state(fresh, kind, previous)
            return "error", None, None, False
        return "ok", club, tier, was_new


class PicksView(discord.ui.View):
    def __init__(self, user_id: int, kind: str, offer: list, clubs: dict, is_new: list, name: str):
        super().__init__(timeout=VIEW_SECONDS)
        self.user_id, self.kind, self.offer, self.clubs, self.is_new, self.name = user_id, kind, offer, clubs, is_new, name
        self.message = None
        self.busy = False
        self.finished = False
        for index in range(len(offer)):
            button = discord.ui.Button(label=str(index + 1), style=discord.ButtonStyle.primary, custom_id=f"picks:{kind}:{index}")
            button.callback = self.make_callback(index)
            self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This is not your pick. Use /picks daily or /picks weekly for your own.", ephemeral=True)
            return False
        return True

    def make_callback(self, index: int):
        async def callback(interaction: discord.Interaction):
            if self.finished:
                await interaction.response.send_message("You already made this pick.", ephemeral=True)
                return
            if self.busy:
                await interaction.response.send_message("One moment...", ephemeral=True)
                return
            self.busy = True
            await interaction.response.defer()
            status, club, tier, was_new = await claim_pick(self.user_id, self.kind, self.offer, index)
            if status != "ok":
                self.busy = False
                text = "You already made this pick." if status == "stale" else "Something went wrong, so nothing was used up. Try again."
                await interaction.followup.send(text, ephemeral=True)
                if status == "stale":
                    self.stop()
                    await self.disable(interaction)
                return
            self.finished = True
            for child in self.children:
                child.disabled = True
            file = discord.File(io.BytesIO(await offer_picture(self.kind, self.offer, self.clubs, self.is_new, index, self.name)), filename="picks.png")
            embed = offer_embed(self.kind, self.offer, self.clubs, self.is_new, index)
            try:
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
            except Exception:
                log.exception("Could not update the picks message")
            self.stop()
            await CORE.fire_quest(self.user_id, {"kind": "pick", "pick": self.kind, "tier": tier, "xp": CORE.club_xp(bool(club.is_legacy), tier)}, interaction)

        return callback

    async def disable(self, interaction):
        for child in self.children:
            child.disabled = True
        try:
            await interaction.edit_original_response(view=self)
        except Exception:
            pass

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except Exception:
                pass


async def run_picks(interaction: discord.Interaction, kind: str):
    user_id = interaction.user.id
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state = read_state(player, kind)
        wait = ready_at(state, kind)
        offer = clubs = is_new = None
        if wait is None:
            offer = state.get("offer") or []
            if offer:
                clubs, is_new = await offer_rows(player, offer)
                if any(row[0] not in clubs for row in offer):  # a club was deleted since the offer was made: draw a new one
                    offer = []
            if not offer:
                offer = await make_offer(kind)
                if offer:
                    await write_state(player, kind, {"last": state.get("last"), "offer": offer})
                    clubs, is_new = await offer_rows(player, offer)
    if wait is not None:
        await interaction.response.send_message(f"You already made your {kind} pick. Come back <t:{int(wait.timestamp())}:R>.", ephemeral=True)
        return
    if not offer:
        await interaction.response.send_message("There are no clubs to pick from yet.", ephemeral=True)
        return
    await interaction.response.defer()
    name = interaction.user.display_name
    file = discord.File(io.BytesIO(await offer_picture(kind, offer, clubs, is_new, None, name)), filename="picks.png")
    view = PicksView(user_id, kind, offer, clubs, is_new, name)
    view.message = await interaction.followup.send(embed=offer_embed(kind, offer, clubs, is_new), file=file, view=view, wait=True)


class PicksGroup(commands.GroupCog, name=PICKS_GROUP):
    """Pick one club out of a few: a daily pick and a weekly pick."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="daily", description="Your daily pick: choose 1 of 3 clubs to keep")
    async def daily(self, interaction: discord.Interaction):
        await run_picks(interaction, "daily")

    @app_commands.command(name="weekly", description="Your weekly pick: choose 1 of 5 shiny or secret clubs to keep")
    async def weekly(self, interaction: discord.Interaction):
        await run_picks(interaction, "weekly")


async def setup(bot):
    await bot.add_cog(PicksGroup(bot))
