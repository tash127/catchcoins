"""/sangue: Derby Clash with your 3 Dark Void clubs against 3 Dark Void bot clubs, and the red 🔴 sangue attacks.

This file sits next to __init__.py and derby.py. It reaches the rest of the Clubs Dex through CORE, Derby Clash through D and the battle rules through A.

How it works
- /sangue play needs 3 Dark Void clubs (copies from the Dark Void Market). Once every 2 hours. There is no difficulty: the bot has 3 random Dark Void clubs,
  each with 1 starter and 3 random sangue attacks, and its clubs take half damage from every attack that isn't a sangue attack.
- /sangue setup is a separate loadout (4 slots per club) for your Dark Void clubs. Normal attacks and sangue attacks both fit, any number of sangue attacks.
  A club without a Sangue loadout uses its normal /derbyclash setup loadout (minus anything you no longer own). The normal loadouts are never touched.
- Sangue attacks come from the Blood Moon Chest (shop, 4,000 coins, all of them equally likely) and work only here: not in the normal loadouts, Season,
  Champions, Odyssey, Roulette or anywhere else.
- Winning pays 3 shiny packs and 1 normal copy of each of the 10 clubs on /sacrifice altar (pages 1 and 2, never the legacy page 3), shown in a public embed like the rank up one.
- Everything is saved in the player's Derby Clash data (extra_data), so there is no database change.
"""

import asyncio
import io
import logging
import random
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands
from django.utils import timezone

from bd_models.models import Player

CORE = globals()["CORE"]  # put in by the main file before this file runs
D = CORE.load_sibling("derby")
A = D.A
log = logging.getLogger("catchcoins")

GROUP = "sangue"
NEED = D.SANGUE_SQUAD
SANGUE_PAGE = ("sangue", "sangue", "🔴", ("sangue",))
SLOT_PAGES = tuple(D.ATTACK_PAGES) + (SANGUE_PAGE,)  # slots 1-3: starter, common, rare, legendary, sangue
SLOT4_PAGES = tuple(D.SLOT4_PAGES) + (SANGUE_PAGE,)  # slot 4: legendary, ultimate, sangue


# ---------------------------------------------------------------- the player's squad and loadouts
def dark_rows(owned: dict) -> list:
    """The ownership rows of the clubs the player has a Dark Void copy of, by name."""
    rows = [row for row in owned.values() if row.darkvoid_count > 0]
    rows.sort(key=lambda row: (row.club.name.lower(), row.club_id))
    return rows


def squad_ids(derby: dict, owned: dict) -> list:
    """The Sangue squad: the clubs chosen in /sangue setup that are still Dark Void clubs of the player, topped up with other Dark Void clubs. Fewer than 3 when the player owns fewer."""
    rows = dark_rows(owned)
    dark = {row.club_id for row in rows}
    ids = [cid for cid in derby["sangue"]["squad"] if cid in dark][:NEED]
    for row in rows:
        if len(ids) >= NEED:
            break
        if row.club_id not in ids:
            ids.append(row.club_id)
    return ids


def have_attacks(derby: dict) -> set:
    """Every attack the player can put in a Sangue loadout: starters, the ones they own and their sangue attacks."""
    return D.owned_attacks(derby) | set(derby["sangue"]["owned"])


def loadout_of(derby: dict, club_id: int) -> list:
    """The 4 slots a club plays with in Sangue: its Sangue loadout, or the normal one until a Sangue loadout is saved."""
    saved = derby["sangue"]["loadouts"].get(str(club_id))
    if saved:
        return A.sangue_loadout_fix(saved, have_attacks(derby))
    return D.own_clean_loadout(derby, club_id)


def squad_kits(derby: dict, ids: list) -> list:
    """The kits of the squad, with the 1-ultimate-per-squad rule (the first club keeps it)."""
    return A.limit_ultimates([loadout_of(derby, cid) for cid in ids])


def build_side(user, derby: dict, owned: dict, coach):
    ids = squad_ids(derby, owned)
    clubs = []
    for cid, kit in zip(ids, squad_kits(derby, ids)):
        row = owned[cid]
        clubs.append(
            A.BClub(
                club_id=cid,
                name=row.club.name,
                family=D.family_of(row.club),
                max_hp=A.base_hp(bool(row.club.is_legacy), "darkvoid") + coach.hp + D.token_hp(derby, cid, "darkvoid"),
                attacks=kit,
                tier="darkvoid",
                legacy=bool(row.club.is_legacy),
                kind=CORE.club_kind(row.club, "darkvoid"),
            )
        )
    have = D.owned_attacks(derby)
    return A.BSide(name=user.display_name, clubs=clubs, user_id=user.id, atk_boost=coach.atk, manager_name=coach.name, attack_tokens=tuple(k for k in derby["atk_tokens"] if k in have))


async def make_bot_side(rng=None):
    """The Dark Void bot: 3 random Dark Void clubs, 1 starter + 3 random sangue attacks each, half damage from everything but sangue attacks."""
    side, pictures = await D.make_bot_side("medium", rng, squad=("darkvoid",) * 3)
    side.name = A.SANGUE_BOT_NAME
    side.halve = True
    rng = rng or random.Random()
    for club in side.clubs:
        club.attacks = A.sangue_bot_kit(rng)
    return side, pictures


# ---------------------------------------------------------------- the match
def prize_text() -> str:
    return f"{D.SANGUE_PACKS} 💎 shiny packs + 1 normal copy of each of the 10 clubs on /sacrifice altar (pages 1 and 2)"


class SangueMatch(D.Match):
    """A Derby Clash match against the Dark Void bot. Its own title, arena, prize and cooldown."""

    def __init__(self, battle, user, images, infos, seconds, channel):
        super().__init__("bot", battle, [user, None], images, infos, "medium", D.SANGUE_COOLDOWN_MINUTES, seconds, {}, channel)
        self.skin = "sangue"
        self.user = user
        self.prize_lines: list = []

    def title(self) -> str:
        return f"Derby Clash Sangue - vs {self.battle.sides[1].name}"

    def snapshot(self) -> dict:
        snap = super().snapshot()
        snap["heading"] = "SANGUE"
        snap["skin"] = "sangue"
        return snap

    def reward_footer(self) -> str:
        return f"Win: {prize_text()}"

    async def pay_prize(self, uid: int) -> dict:
        """3 shiny packs and 1 normal copy of every one of the 10 clubs on the altar (pages 1 and 2, not the legacy page 3).
        Returns {"clubs": [(club, is_new)], "packs": n}."""
        done = {"clubs": [], "packs": 0}
        try:
            await D.pay_reward(uid, 0, [("shiny_pack", D.SANGUE_PACKS)])
            done["packs"] = D.SANGUE_PACKS
        except Exception:
            log.exception("Could not pay the Sangue shiny packs")
        try:
            bounties = [b for b in await CORE.ensure_bounties() if b.kind in CORE.SANGUE_BOUNTY_KINDS]
            player, _ = await Player.objects.aget_or_create(discord_id=uid)
            for bounty in bounties:
                try:
                    is_new = await CORE.record_find(player, bounty.club, "normal", source="sangue")
                    done["clubs"].append((bounty.club, bool(is_new)))
                except Exception:
                    log.exception("Could not give a Sangue prize club")
        except Exception:
            log.exception("Could not work out the Sangue prize clubs")
        return done

    def prize_embed(self, name: str, prize: dict):
        """The public prize message, in the style of the rank up one: the first club on its card, then the list."""
        lines = [f"{CORE.club_mark(club)}**{club.name}** {'(New)' if is_new else '(Duplicate)'}" for club, is_new in prize["clubs"]]
        text = f"Prize: **{prize['packs']}** 💎 shiny packs (open them in /{CORE.CLUB_GROUP} inventory)" + (" and 1 normal copy of each of the 10 clubs on /sacrifice altar:\n" + "\n".join(lines) if lines else "")
        embed = discord.Embed(title=f"{name} beat the Dark Void bot! {CORE.TIER_EMOJI['darkvoid']}", description=text, color=CORE.TIER_COLOR["darkvoid"])
        return embed

    async def finish(self):
        b = self.battle
        self.done = True
        self.cancel_timer()
        side = b.sides[0]
        uid = side.user_id
        if D.MATCHES.get(uid) is self:
            D.MATCHES.pop(uid, None)
        won = b.winner == 0
        now = timezone.now()
        next_time = now + timedelta(minutes=self.cooldown)

        def record(d, p, extra, dealt=b.dealt[0]):
            d["last"]["sangue"] = now.isoformat()
            d["sangue"]["plays"] += 1
            if won:
                d["sangue"]["wins"] += 1
            d["stats"]["damage"] = d["stats"].get("damage", 0) + int(dealt)

        try:
            await D.derby_edit(uid, record)
        except Exception:
            log.exception("Could not save a Sangue result")
        prize = await self.pay_prize(uid) if won else None
        if won:
            headline = f"🏆 {side.name} wins"
            lines = [f"🏆 **{side.name}** won: {prize_text()}"]
        elif b.result in ("resign", "timeout"):
            headline = f"😔 {b.sides[1].name} wins"
            lines = [f"**{side.name}** left the match and gets no prize."]
        else:
            headline = f"😔 {b.sides[1].name} wins"
            lines = [f"**{side.name}** lost. No prize this time."]
        self.final = {"headline": headline, "lines": lines, "next": f"Next Sangue match <t:{int(next_time.timestamp())}:R>"}
        data = await asyncio.to_thread(D.render_pitch, self.snapshot(), self.cache)
        embed = discord.Embed(
            title=self.title(),
            description="\n".join([f"**{headline}!**", ""] + [*self.log[-2:], ""] + lines + ["", self.final["next"]])[:4000],
            color=CORE.GOLD,
        )
        embed.set_image(url="attachment://pitch.png")
        file = discord.File(io.BytesIO(data), filename="pitch.png")
        try:
            if self.message is None:
                self.message = await self.channel.send(embed=embed, file=file)
            else:
                await self.message.edit(embed=embed, attachments=[file], view=None)
        except discord.HTTPException:
            log.exception("Could not show the end of a Sangue match")
        if prize is not None:
            await self.post_prize(side.name, prize)

    async def post_prize(self, name: str, prize: dict):
        embed = self.prize_embed(name, prize)
        file = None
        try:
            if prize["clubs"]:
                first = prize["clubs"][0][0]
                raw = await asyncio.to_thread(CORE.read_image, first)
                picture = await asyncio.to_thread(CORE.tier_card, raw, first, "normal")
                filename = CORE.card_filename(first, picture, raw)
                embed.set_image(url=f"attachment://{filename}")
                embed.set_footer(text=f"Pictured: {first.name}")
                file = discord.File(io.BytesIO(picture), filename=filename)
        except Exception:
            log.exception("Could not draw the Sangue prize picture")
            embed.set_image(url=None)
            file = None
        for sender in (self.channel, self.fallback):
            if sender is None:
                continue
            try:
                kwargs = {"embed": embed, "content": self.user.mention}
                if file is not None:
                    file.reset()
                    kwargs["file"] = file
                await sender.send(**kwargs)
                return
            except (discord.HTTPException, AttributeError):
                continue
        log.warning("Could not post the Sangue prize message")


# ---------------------------------------------------------------- /sangue setup
class SetupView(discord.ui.View):
    """Pick one of your 3 Dark Void clubs, then its 4 attacks (normal ones and sangue ones). Every change is saved at once."""

    def __init__(self, user_id: int, derby: dict, owned: dict):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.derby = derby
        self.owned = owned
        self.index = 0
        self.pages: list = [None] * A.SLOTS
        self.origin: discord.Interaction | None = None
        self.club_buttons = []
        for i in range(NEED):
            button = discord.ui.Button(label="-", row=0)
            button.callback = self.club_callback(i)
            self.club_buttons.append(button)
            self.add_item(button)
        self.change_button = discord.ui.Button(label="Change clubs", emoji="⛓️", style=discord.ButtonStyle.secondary, row=0)
        self.change_button.callback = self.change_pressed
        self.add_item(self.change_button)
        self.copy_button = discord.ui.Button(label="Copy attacks", emoji="📋", style=discord.ButtonStyle.success, row=0)
        self.copy_button.callback = self.copy_pressed
        self.add_item(self.copy_button)
        self.slot_selects = []
        for slot in range(A.SLOTS):
            select = discord.ui.Select(placeholder=f"Slot {slot + 1}", options=[discord.SelectOption(label="-", value="-")], row=slot + 1)
            select.callback = self.slot_callback(slot)
            self.slot_selects.append(select)
            self.add_item(select)
        self.sync()

    def ids(self) -> list:
        return squad_ids(self.derby, self.owned)

    @property
    def club_id(self) -> int:
        return self.ids()[self.index]

    def slots(self) -> list:
        return loadout_of(self.derby, self.club_id)

    def sync(self):
        ids = self.ids()
        self.index = min(self.index, len(ids) - 1)
        for i, button in enumerate(self.club_buttons):
            cid = ids[i] if i < len(ids) else None
            button.label = (self.owned[cid].club.name if cid in self.owned else "Empty")[:78]
            button.style = discord.ButtonStyle.primary if i == self.index else discord.ButtonStyle.secondary
        self.change_button.disabled = len(dark_rows(self.owned)) <= NEED
        have = have_attacks(self.derby)
        ordered = [a for a in (*A.ATTACK_LIST, *A.SANGUE_LIST) if a.key in have]
        slots = self.slots()
        for slot, select in enumerate(self.slot_selects):
            if slot == A.ULTIMATE_SLOT:
                pages = D.attack_pages(SLOT4_PAGES, ordered)
                empty = [discord.SelectOption(label="Empty (locked)", value="none", emoji="🔒", description="No 4th attack", default=slots[slot] is None)]
                select.placeholder = f"Slot {slot + 1} (legendary, ultimate or sangue)"
                if not pages:
                    select.options = empty
                    continue
                shown = self.pages[slot] if self.pages[slot] in [p[0] for p in pages] else D.first_page(pages, slots[slot])
                select.options = D.page_options(pages, shown, slots, slot, keep=empty)
                continue
            pages = D.attack_pages(SLOT_PAGES, ordered)
            shown = self.pages[slot] if self.pages[slot] in [p[0] for p in pages] else D.first_page(pages, slots[slot])
            page = next(p for p in pages if p[0] == shown)
            select.options = D.page_options(pages, shown, slots, slot)
            select.placeholder = f"Slot {slot + 1} - {page[1]} attacks{page[4]}"

    def make_embed(self) -> discord.Embed:
        row = self.owned[self.club_id]
        slots = self.slots()
        tier = "darkvoid"
        header = f"{D.TIER_TEXT[tier]} version · **{A.base_hp(bool(row.club.is_legacy), tier) + D.token_hp(self.derby, self.club_id, tier)} HP** (plus your manager's boost)\n\n"
        saved = str(self.club_id) in self.derby["sangue"]["loadouts"]
        if not saved:
            header += "_No Sangue loadout yet: this club uses its normal /derbyclash setup attacks until you change a slot._\n\n"
        embed = discord.Embed(title=f"🔴 Sangue attacks: {row.club.name}", description=header + D.slot_text(slots), color=discord.Color.from_rgb(*A.TIER_RGB["sangue"]))
        owned_sangue = len(self.derby["sangue"]["owned"])
        embed.set_footer(
            text=f"Only for /sangue play. Normal and sangue attacks fit in any slot (an ultimate only in slot 4, 1 per squad). Max {A.MAX_LEGENDARY} legendaries and at least 1 starter or common per club. "
            f"Saved automatically. You own {owned_sangue}/{len(A.SANGUE_KEYS)} sangue attacks."
        )
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your menu. Run /sangue setup yourself!", ephemeral=True)
            return False
        if self.user_id in D.MATCHES:
            await interaction.response.send_message("You can't change attacks during a match.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    def club_callback(self, i: int):
        async def callback(interaction: discord.Interaction):
            self.index = i
            self.pages = [None] * A.SLOTS
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback

    def other_ultimate(self):
        """The id of another squad club that has an ultimate in its Sangue loadout, or None."""
        for cid in self.ids():
            if cid != self.club_id and A.has_ultimate(loadout_of(self.derby, cid)):
                return cid
        return None

    def slot_callback(self, slot: int):
        async def callback(interaction: discord.Interaction):
            value = self.slot_selects[slot].values[0]
            if value.startswith("page:"):  # just show another page of attacks, nothing is saved
                self.pages[slot] = value[5:]
                self.sync()
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
                return
            self.pages[slot] = None
            new = list(self.slots())
            chosen = None if value == "none" else value
            if chosen is not None and chosen in new and new.index(chosen) != slot:
                other = new.index(chosen)
                new[other], new[slot] = new[slot], chosen  # picking an attack that is in another slot swaps the two
            else:
                new[slot] = chosen
            problem = A.validate_loadout(new, have_attacks(self.derby), sangue=True)
            if not problem and A.has_ultimate(new):
                holder = self.other_ultimate()
                if holder is not None:
                    name = self.owned[holder].club.name if holder in self.owned else "another club"
                    problem = f"Your whole squad can only have 1 ultimate attack, and {name} already has one. Take it off {name} first."
            if problem:
                self.sync()
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
                await interaction.followup.send(problem, ephemeral=True)
                return
            cid = self.club_id

            def save(d, p, extra):
                d["sangue"]["loadouts"][str(cid)] = new
                d["sangue"]["squad"] = [c for c in self.ids()]  # the 3 clubs shown now are the squad
                return d

            self.derby = await D.derby_edit(self.user_id, save)
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback

    async def copy_pressed(self, interaction: discord.Interaction):
        """Copy the normal /derbyclash attacks of all 3 squad clubs into their Sangue loadouts (asks first when some are already saved)."""
        ids = self.ids()
        saved = [cid for cid in ids if str(cid) in self.derby["sangue"]["loadouts"]]
        if saved:
            names = ", ".join(f"**{self.owned[cid].club.name}**" for cid in saved if cid in self.owned)
            await interaction.response.send_message(
                f"📋 This copies your normal squad's attacks over your Sangue clubs' attacks, by position (1st to 1st, 2nd to 2nd, 3rd to 3rd). {names} already {'has' if len(saved) == 1 else 'have'} a saved Sangue loadout that will be replaced. Your normal loadouts stay as they are.",
                view=CopyConfirm(self),
                ephemeral=True,
            )
            return
        text = await apply_copy(self, interaction)
        await interaction.response.edit_message(embed=self.make_embed(), view=self)
        await interaction.followup.send(text, ephemeral=True)

    async def change_pressed(self, interaction: discord.Interaction):
        """Pick which 3 of your Dark Void clubs play Sangue."""
        view = ClubPick(self)
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)


def copy_plan(derby: dict, ids: list) -> tuple:
    """(the new Sangue loadouts of the squad clubs, how many clubs lost their ultimate).
    By position: the normal /derbyclash squad's 1st club loadout goes to the 1st Sangue club, the 2nd to the 2nd, the 3rd to the 3rd.
    A Sangue club that is itself in the normal squad, or a position the normal squad has no club for, keeps that club's own normal loadout.
    Then the squad's 1-ultimate rule (the first club keeps its ultimate)."""
    normal = D.squad_ids(derby)
    kits = []
    for position, cid in enumerate(ids):
        if cid not in normal and position < len(normal):
            kits.append(D.own_clean_loadout(derby, normal[position]))
        else:
            kits.append(D.own_clean_loadout(derby, cid))
    limited = A.limit_ultimates(kits)
    dropped = sum(1 for before, after in zip(kits, limited) if before != after)
    return limited, dropped


async def apply_copy(view: "SetupView", interaction: discord.Interaction):
    """Save the copied loadouts of the squad and refresh the setup menu."""
    ids = view.ids()
    kits, dropped = copy_plan(view.derby, ids)

    def save(d, p, extra):
        for cid, kit in zip(ids, kits):
            d["sangue"]["loadouts"][str(cid)] = list(kit)
        d["sangue"]["squad"] = list(ids)
        return d

    view.derby = await D.derby_edit(view.user_id, save)
    view.pages = [None] * A.SLOTS
    view.sync()
    text = "✅ Copied your normal squad's attacks into your Sangue clubs, by position: 1st club to 1st, 2nd to 2nd, 3rd to 3rd."
    if dropped:
        text += f"\nYour squad can only have 1 ultimate attack, so {dropped} club{'s' if dropped != 1 else ''} lost theirs (the first club keeps it)."
    return text


class CopyConfirm(discord.ui.View):
    """Asks before the copy overwrites Sangue loadouts that were already saved."""

    def __init__(self, parent: "SetupView"):
        super().__init__(timeout=120)
        self.parent = parent

    @discord.ui.button(label="Overwrite", emoji="📋", style=discord.ButtonStyle.danger)
    async def overwrite(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.parent.user_id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return
        if self.parent.user_id in D.MATCHES:
            await interaction.response.send_message("You can't change attacks during a match.", ephemeral=True)
            return
        text = await apply_copy(self.parent, interaction)
        await interaction.response.edit_message(content=text, embed=None, view=None)
        if self.parent.origin is not None:
            try:
                await self.parent.origin.edit_original_response(embed=self.parent.make_embed(), view=self.parent)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Nothing was changed.", embed=None, view=None)


class ClubPick(discord.ui.View):
    """Choose exactly 3 of your Dark Void clubs for Sangue."""

    def __init__(self, parent: SetupView):
        super().__init__(timeout=180)
        self.parent = parent
        rows = dark_rows(parent.owned)[:25]
        chosen = set(parent.ids())
        self.select = discord.ui.Select(
            placeholder="Pick 3 Dark Void clubs",
            min_values=NEED,
            max_values=NEED,
            options=[discord.SelectOption(label=row.club.name[:100], value=str(row.club_id), default=row.club_id in chosen) for row in rows],
        )
        self.select.callback = self.picked
        self.add_item(self.select)

    def make_embed(self) -> discord.Embed:
        total = len(dark_rows(self.parent.owned))
        return discord.Embed(title="⛓️ Your Sangue squad", description=f"You have **{total}** Dark Void clubs. Pick the **3** that play /sangue play." + ("\nOnly the first 25 (A to Z) are listed." if total > 25 else ""), color=CORE.TIER_COLOR["darkvoid"])

    async def picked(self, interaction: discord.Interaction):
        if interaction.user.id != self.parent.user_id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return
        if self.parent.user_id in D.MATCHES:
            await interaction.response.send_message("You can't change your squad during a match.", ephemeral=True)
            return
        ids = [int(v) for v in self.select.values]

        def save(d, p, extra):
            d["sangue"]["squad"] = ids
            return d

        self.parent.derby = await D.derby_edit(self.parent.user_id, save)
        self.parent.index = 0
        self.parent.pages = [None] * A.SLOTS
        self.parent.sync()
        await interaction.response.edit_message(content="✅ Squad saved.", embed=None, view=None)
        if self.parent.origin is not None:
            try:
                await self.parent.origin.edit_original_response(embed=self.parent.make_embed(), view=self.parent)
            except discord.HTTPException:
                pass


# ---------------------------------------------------------------- the commands
def need_text(count: int) -> str:
    return (
        f"⛓️ Sangue needs **{NEED} Dark Void clubs**. You have **{count}/{NEED}**.\n"
        "Dark Void copies are sold in the Dark Void Market (/sacrifice market)."
    )


class SangueGroup(commands.GroupCog, name=GROUP):
    """Derby Clash with your Dark Void clubs and the red sangue attacks."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="setup", description="Choose the attacks of your 3 Dark Void clubs for Sangue (normal and sangue attacks)")
    async def setup_cmd(self, interaction: discord.Interaction):
        if await D.busy(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        derby = await D.ensure_started(uid)
        owned = await D.load_owned(uid)
        rows = dark_rows(owned)
        if len(rows) < NEED:
            await interaction.followup.send(need_text(len(rows)), ephemeral=True)
            return
        view = SetupView(uid, derby, owned)
        view.origin = interaction
        await interaction.followup.send(embed=view.make_embed(), view=view, ephemeral=True)

    @app_commands.command(name="play", description="Fight 3 Dark Void bot clubs with your Dark Void clubs and sangue attacks")
    async def play(self, interaction: discord.Interaction):
        enabled, _minutes, seconds, _rewards = await D.load_settings()
        if not enabled:
            await interaction.response.send_message("Derby Clash is switched off right now.", ephemeral=True)
            return
        if not CORE.settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        uid = interaction.user.id
        if await D.busy(interaction):
            return
        if uid in D.PENDING:
            await interaction.response.send_message("You're already setting up a match.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        derby = await D.ensure_started(uid)
        owned = await D.load_owned(uid)
        rows = dark_rows(owned)
        if len(rows) < NEED:
            await interaction.followup.send(need_text(len(rows)), ephemeral=True)
            return
        until = D.cooldown_left(derby, D.SANGUE_COOLDOWN_MINUTES, "sangue")
        if until is not None:
            await interaction.followup.send(f"You can play Sangue again <t:{int(until.timestamp())}:R>.", ephemeral=True)
            return
        try:
            coaches = await D.load_coaches()
            coach = D.equipped_coach(derby, coaches)
            side0 = build_side(interaction.user, derby, owned, coach)
            ids = [club.club_id for club in side0.clubs]
            pictures = await D.club_pictures(owned, ids)
            side1, bot_pictures = await make_bot_side()
            info = {"boost": coach.boost_text(), "coach_img": await asyncio.to_thread(D.coach_picture, coach, 124), "frame": await D.equipped_frame(uid)}
        except ValueError as error:
            await interaction.followup.send(str(error), ephemeral=True)
            return
        images = {(0, cid): data for cid, data in pictures.items()}
        images.update({(1, cid): data for cid, data in bot_pictures.items()})
        battle = A.Battle([side0, side1])
        match = SangueMatch(battle, interaction.user, images, [info, {"boost": "", "coach_img": None}], seconds, interaction.channel)
        match.fallback = interaction.followup
        D.PENDING.add(uid)

        async def picked(inter: discord.Interaction, index: int):
            side0.active = index
            D.PENDING.discard(uid)
            await inter.response.edit_message(content="The match starts in the channel!", embed=None, view=None)
            await D.start_match(inter, match)

        async def expired():
            D.PENDING.discard(uid)
            try:
                await interaction.edit_original_response(content="You took too long to pick a club, so the match was cancelled. Nothing was charged.", view=None)
            except discord.HTTPException:
                pass

        lines = []
        for club, kit in zip(side0.clubs, (c.attacks for c in side0.clubs)):
            lines.append(f"**{club.name}** ({club.max_hp} HP): " + " · ".join(f"{A.ATTACKS[k].dot} {A.ATTACKS[k].name}" for k in kit if k))
        embed = discord.Embed(
            title="🔴 Derby Clash Sangue",
            description=(
                "Pick the club you start with. Only you can see this.\n\n"
                f"**{A.SANGUE_BOT_NAME}**: 3 Dark Void clubs with sangue attacks. They take **half damage** from every attack that isn't a sangue attack.\n"
                f"Win: {prize_text()}\n\n" + "\n".join(lines)
            ),
            color=discord.Color.from_rgb(*A.TIER_RGB["sangue"]),
        )
        await interaction.followup.send(embed=embed, view=D.StarterPick(uid, side0, picked, expired), ephemeral=True)


async def setup(bot):
    await bot.add_cog(SangueGroup(bot))
