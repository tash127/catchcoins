"""Derby Clash extras: Odyssey, Training, Roulette commands, the profile, leaderboards, arena skins, charms and the new shop items.

This file sits next to __init__.py and derby.py. It reaches the rest of the Clubs Dex through CORE, Derby Clash through D, and the battle rules through A.
"""

import asyncio
import io
import logging
import random
from datetime import timedelta

import discord
from django.utils import timezone
from PIL import Image, ImageDraw

from bd_models.models import Player
from catchcoins.models import Club
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
D = CORE.load_sibling("derby")
A = D.A
log = logging.getLogger("catchcoins")

GROUP = D.GROUP
STAGES = ("easy", "easy", "medium", "hard", "extreme")  # the 5 rounds of an Odyssey (they set the bots' attacks); the last one is the boss
ODYSSEY_SQUADS = (  # the bot clubs of each round: 300 HP in total in round 1, 50 more every round up to round 4 (450), then the boss with 600 (see Derby plan_from_kinds)
    ("normal", "normal", "normal"),
    ("normal", "shiny", "shiny"),
    ("shiny", "shiny", "prismatic"),
    ("prismatic", "prismatic", "prismatic"),
    ("darkvoid", "cosmic", "cosmic"),  # the boss: the first (Dark Void) club holds the ultimate (250 + 175 + 175 = 600 HP)
)
STAGE_NAMES = ("Easy", "Easy", "Medium", "Hard", "BOSS")
HP_MULTIPLIER = 3  # your clubs start an Odyssey with this many times their normal HP
MAX_CHARM_SLOTS = 2

TIDES = {
    "high": ("🌊", "High Tide", "Every bot club has +50 HP."),
    "low": ("🌙", "Low Tide", "Bot clubs have 50 less HP, but your hits do 5 less."),
    "rip": ("🌀", "Rip Current", "Bot hits do 5 more, and you take 5 less from every hit."),
    "calm": ("🏖️", "Calm Seas", "Bot hits do 5 less, but bot clubs have +50 HP."),
    "rising": ("📈", "Rising Tide", "Bot clubs get +15 HP for every stage (0, 15, 30, 45, 60)."),
    "sea": ("⚓", "Sea Legs", "Your first hit of every round does +20."),
    "storm": ("⛈️", "Storm Surge", "Every 4th attack, every club on both sides takes 20."),
    "light": ("🏮", "Lighthouse", "One club that would faint comes back with 200 HP (once per run)."),
    "under": ("🌫️", "Undertow", "Your attacks with a cooldown start 1 turn higher in every round."),
    "ebb": ("🔥", "Ebb Tide", "Your hits do +8, but attack heals do nothing."),
}
TIDE_KEYS = tuple(TIDES)


# ---------------------------------------------------------------------------
# The saved run
# ---------------------------------------------------------------------------


def tide_text(key: str) -> str:
    emoji, name, info = TIDES[key]
    return f"{emoji} **{name}**: {info}"


def tracker(run: dict) -> str:
    """The stage tracker at the top of every Odyssey screen."""
    stage = run["stage"]
    icons = []
    for i in range(5):
        if i < stage:
            icons.append("✅")
        elif i == 4:
            icons.append("👑")
        elif i == stage:
            icons.append("▶️")
        else:
            icons.append("🔒")
    names = [f"**{n}**" if i == stage else n for i, n in enumerate(STAGE_NAMES)]
    emoji, name, _ = TIDES[run["tide"]]
    return "🌊 **ODYSSEY**  " + " ➜ ".join(icons) + "\n" + " ➜ ".join(names) + f"\n{emoji} Tide: **{name}**"


def charm_line(run: dict) -> str:
    if not run["charms"]:
        return ""
    parts = []
    for key in run["charms"]:
        c = A.CHARMS[key]
        used = key in run["charm_used"] or (key == "secondwind" and "secondwind" in run["saves_used"]) or (key == "reroll" and run.get("rerolled"))
        parts.append(f"{c['emoji']} ~~{c['name']}~~" if used else f"{c['emoji']} {c['name']}")
    return "🌿 Charms: " + ", ".join(parts)


def new_run(derby: dict, owned: dict, coach, rng=random) -> dict:
    clubs = []
    for cid in derby["squad"]:
        row = owned[cid]
        tier = D.pick_tier(derby, cid, row)
        base = A.base_hp(bool(row.club.is_legacy), tier) + coach.hp + D.token_hp(derby, cid, tier)
        clubs.append(
            {
                "id": cid,
                "name": row.club.name,
                "family": D.family_of(row.club),
                "tier": tier,
                "legacy": bool(row.club.is_legacy),
                "kind": CORE.club_kind(row.club, tier),
                "max": base * HP_MULTIPLIER,
                "hp": base * HP_MULTIPLIER,
                "fainted": False,
                "attacks": D.clean_loadout(derby, cid),
                "glowed": False,
            }
        )
    return {
        "stage": 0,
        "tide": rng.choice(TIDE_KEYS),
        "rerolled": False,
        "clubs": clubs,
        "coach": coach.id,
        "charms": list(derby["equipped"]),
        "charm_used": [],
        "saves_used": [],
        "tokens": [k for k in derby["atk_tokens"] if k in D.owned_attacks(derby)],
        "started": timezone.now().isoformat(),
    }


def run_hp_lines(run: dict) -> str:
    lines = []
    for c in run["clubs"]:
        if c["fainted"] or c["hp"] <= 0:
            lines.append(f"💀 {c['name']}{D.tier_label(c['tier'])}: fainted")
        else:
            lines.append(f"{c['name']}{D.tier_label(c['tier'])}: **{c['hp']}/{c['max']} HP**")
    return "\n".join(lines)


def run_side(run: dict, user, coach) -> A.BSide:
    """The player's side for the next round: the saved clubs with the HP they have left."""
    clubs = []
    for c in run["clubs"]:
        club = A.BClub(
            club_id=c["id"], name=c["name"], family=c["family"], max_hp=c["max"], attacks=list(c["attacks"]), tier=c["tier"], legacy=c["legacy"], kind=c["kind"],
            hp=0 if c["fainted"] else c["hp"], fainted=bool(c["fainted"]), glowed=bool(c.get("glowed")),
        )
        clubs.append(club)
    side = A.BSide(name=user.display_name, clubs=clubs, user_id=user.id, atk_boost=coach.atk, manager_name=coach.name, attack_tokens=tuple(run["tokens"]))
    side.charm_used = list(run["charm_used"])
    return side


def apply_tide(run: dict, battle, side0, side1):
    """The run's Tide modifier and the passive charms, for one round."""
    tide, stage = run["tide"], run["stage"]
    battle.odyssey = True
    if tide == "high" or tide == "calm":
        for c in side1.clubs:
            c.max_hp += 50
            c.hp += 50
    if tide == "low":
        for c in side1.clubs:
            c.max_hp = max(25, c.max_hp - 50)
            c.hp = c.max_hp
        side0.hit_mod -= 5
    if tide == "rip":
        side1.hit_mod += 5
        side0.take_mod += 5
    if tide == "calm":
        side1.hit_mod -= 5
    if tide == "rising":
        for c in side1.clubs:
            c.max_hp += 15 * stage
            c.hp += 15 * stage
    if tide == "sea":
        side0.first_bonus = 20
    if tide == "storm":
        battle.storm = 20
    if tide == "light" and "lighthouse" not in run["saves_used"]:
        side0.saves.append({"key": "lighthouse", "name": "Lighthouse", "emoji": "🏮", "hp": 200})
    if tide == "under":
        side0.cd_plus = 1
    if tide == "ebb":
        side0.hit_mod += 8
        side0.no_heal = True
    if "freshlegs" in run["charms"]:
        side0.fresh_legs = A.CHARMS["freshlegs"]["hp"]
    if "secondwind" in run["charms"] and "secondwind" not in run["saves_used"]:
        side0.saves.append({"key": "secondwind", "name": "Second Wind", "emoji": "🛟", "hp": A.CHARMS["secondwind"]["hp"]})


async def run_pictures(run: dict) -> dict:
    out = {}
    for c in run["clubs"]:
        try:
            club = await Club.objects.aget(pk=c["id"])
            out[c["id"]] = await asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.exception("Could not read an Odyssey club picture")
            out[c["id"]] = b""
    return out


def save_run(run, stamp=None):
    """A change function for derby_edit: store the run (None ends it, and starts the cooldown)."""

    def change(d, p, extra):
        d["odyssey"]["run"] = run
        if run is None:
            d["last"]["odyssey"] = (stamp or timezone.now()).isoformat()
        return d

    return change


def odyssey_prize_text() -> str:
    coins, items = D.ODYSSEY_PRIZE
    return D.reward_text(coins, items)


# ---------------------------------------------------------------------------
# The match
# ---------------------------------------------------------------------------


class OdysseyMatch(D.Match):
    """One round of an Odyssey. Everything the normal match does, plus the tracker, the charm button and the saved run."""

    def __init__(self, run: dict, user, coach, battle, images, infos, seconds, rewards, channel):
        super().__init__("bot", battle, [user, None], images, infos, STAGES[run["stage"]], 0, seconds, rewards, channel)
        self.run = run
        self.user = user
        self.coach = coach
        self.next_view = None

    def title(self) -> str:
        return f"Derby Clash Odyssey - Round {self.run['stage'] + 1}/5 vs {self.battle.sides[1].name}"

    def reward_footer(self) -> str:
        return f"Finish all 5 rounds: {odyssey_prize_text()}"

    def build_embed(self, thinking: bool = False) -> discord.Embed:
        embed = super().build_embed(thinking)
        head = tracker(self.run)
        charms = charm_line({**self.run, "charm_used": self.battle.sides[0].charm_used, "saves_used": self.run["saves_used"] + self.battle.sides[0].used_saves})
        if self.run["stage"] == 4:
            head += f"\n👑 **Boss**: the Dark Void club holds an ultimate, **{self.boss_text()}**."
        embed.description = (head + ("\n" + charms if charms else "") + "\n\n" + (embed.description or ""))[:4000]
        return embed

    def boss_text(self) -> str:
        club = self.battle.sides[1].clubs[0]
        return A.ATTACKS[club.attacks[3]].name if club.attacks[3] else "?"

    def build_view(self):
        if self.done or self.battle.finished:
            return None
        return OdysseyMatchView(self)

    # -- charms --------------------------------------------------------------
    def usable_charms(self) -> list:
        side = self.battle.sides[0]
        return [k for k in self.run["charms"] if not A.CHARMS[k]["passive"] and k not in side.charm_used]

    async def on_charm_menu(self, interaction: discord.Interaction):
        b = self.battle
        if self.done or self.side_of(interaction.user.id) != 0:
            await interaction.response.send_message("This isn't your match.", ephemeral=True)
            return
        if b.need_pick or b.turn != 0 or b.finished:
            await interaction.response.send_message("You can only use a charm on your own turn.", ephemeral=True)
            return
        keys = self.usable_charms()
        if not keys:
            await interaction.response.send_message("You have no charm left to use.", ephemeral=True)
            return
        view = CharmPicker(self, keys)
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)

    async def on_charm(self, interaction: discord.Interaction, key: str, index):
        async with self.lock:
            b = self.battle
            if self.done or b.finished or b.need_pick or b.turn != 0:
                await interaction.response.edit_message(content="It isn't your turn any more.", embed=None, view=None)
                return
            try:
                events = b.use_charm(0, key, index)
            except ValueError as error:
                await interaction.response.edit_message(content=f"{error}", embed=None, view=None)
                return
            await interaction.response.edit_message(content="Charm used! Now pick your attack.", embed=None, view=None)
            self.log.extend(events)
            await self.render()

    # -- the end of a round ------------------------------------------------------
    async def finish(self):
        b = self.battle
        self.done = True
        self.cancel_timer()
        uid = self.user.id
        if D.MATCHES.get(uid) is self:
            D.MATCHES.pop(uid, None)
        won = b.winner == 0
        side = b.sides[0]
        run = self.run
        for c, club in zip(run["clubs"], side.clubs):  # the HP they have left carries over
            c["hp"] = max(0, club.hp)
            c["max"] = club.max_hp
            c["fainted"] = bool(club.fainted or club.hp <= 0)
            c["glowed"] = club.glowed
        run["charm_used"] = list(side.charm_used)
        run["saves_used"] = list(dict.fromkeys(run["saves_used"] + side.used_saves))
        dealt = int(b.dealt[0])
        now = timezone.now()
        finished_all = won and run["stage"] >= 4
        lines = []
        self.next_view = None
        if won and not finished_all:
            run["stage"] += 1
            headline = f"🏆 {side.name} wins round {run['stage']}"
            lines.append(f"Round {run['stage']} cleared. Your clubs keep the HP they have left.")
            lines.append(run_hp_lines(run))
            self.next_view = OdysseyNextView(self.user, self.coach, self.seconds, self.rewards)

            def record(d, p, extra):
                d["stats"]["damage"] = d["stats"].get("damage", 0) + dealt
                d["odyssey"]["run"] = run
                return d
        elif finished_all:
            headline = "👑 ODYSSEY COMPLETE"
            coins, items = D.ODYSSEY_PRIZE
            lines.append(f"You beat the boss! Prize: {D.reward_text(coins, items)}")
            run["stage"] = 5

            def record(d, p, extra):
                d["stats"]["damage"] = d["stats"].get("damage", 0) + dealt
                d["stats"]["odysseys"] = d["stats"].get("odysseys", 0) + 1
                d["odyssey"]["run"] = None
                d["last"]["odyssey"] = now.isoformat()
                return d

            await D.pay_reward(uid, coins, items)
        else:
            how = "resigned" if b.result in ("resign", "timeout") else "lost"
            headline = f"😔 Your Odyssey ends here ({how} in round {run['stage'] + 1})"
            lines.append("No prize this time. You can start a new Odyssey when the cooldown is over.")

            def record(d, p, extra):
                d["stats"]["damage"] = d["stats"].get("damage", 0) + dealt
                d["odyssey"]["run"] = None
                d["last"]["odyssey"] = now.isoformat()
                return d

        try:
            await D.derby_edit(uid, record)
        except Exception:
            log.exception("Could not save an Odyssey result")
        if finished_all:
            try:
                await CORE.fire_quest(uid, {"kind": "odyssey_done", "flawless": not any(c.get("fainted") for c in run["clubs"])}, channel=self.channel)
            except Exception:
                log.exception("Could not tell the quests about an Odyssey")
        if not won:
            hours = await odyssey_hours()
            lines.append(f"Next Odyssey <t:{int((now + timedelta(hours=hours)).timestamp())}:R>")
        elif finished_all:
            hours = await odyssey_hours()
            lines.append(f"Next Odyssey <t:{int((now + timedelta(hours=hours)).timestamp())}:R>")
        shown = dict(run)
        if won and not finished_all:
            shown["stage"] = run["stage"]
        elif finished_all:
            shown["stage"] = 5
        self.final = {"headline": headline, "lines": lines}
        data = await asyncio.to_thread(D.render_pitch, self.snapshot(), self.cache)
        embed = discord.Embed(title=self.title(), description="\n".join([tracker(shown), "", f"**{headline}!**", ""] + [*self.log[-2:], ""] + lines)[:4000], color=CORE.GOLD)
        embed.set_image(url="attachment://pitch.png")
        file = discord.File(io.BytesIO(data), filename="pitch.png")
        try:
            if self.message is None:
                self.message = await self.channel.send(embed=embed, file=file, view=self.next_view) if self.next_view else await self.channel.send(embed=embed, file=file)
            else:
                await self.message.edit(embed=embed, attachments=[file], view=self.next_view)
        except discord.HTTPException:
            log.exception("Could not show the end of an Odyssey round")


async def odyssey_hours() -> int:
    try:
        row = await D.DerbySettings.objects.afirst()
        if row is not None:
            return row.odyssey_cooldown_hours
    except Exception:
        log.exception("Could not read the Odyssey cooldown")
    return D.ODYSSEY_COOLDOWN_HOURS


class OdysseyMatchView(D.MatchView):
    """The attack buttons plus the charm button."""

    def __init__(self, match: OdysseyMatch):
        super().__init__(match)
        b = match.battle
        keys = match.usable_charms()
        button = discord.ui.Button(
            label=f"Use charm ({len(keys)})", emoji="🌿", style=discord.ButtonStyle.secondary,
            disabled=not keys or b.need_pick or b.sides[b.turn].is_bot, row=2,
        )
        button.callback = self.charm_pressed
        self.add_item(button)

    async def charm_pressed(self, interaction: discord.Interaction):
        await self.match.on_charm_menu(interaction)

    async def resign_pressed(self, interaction: discord.Interaction):
        if self.match.side_of(interaction.user.id) is None:
            await interaction.response.send_message("This isn't your match.", ephemeral=True)
            return
        await interaction.response.send_message("Do you really want to resign? Your whole Odyssey ends and you get no prize.", view=D.ResignConfirm(self.match), ephemeral=True)


class CharmPicker(discord.ui.View):
    """Pick a charm, and (for the ones that need it) the club it works on."""

    def __init__(self, match: OdysseyMatch, keys: list):
        super().__init__(timeout=60)
        self.match = match
        self.key = None
        options = [discord.SelectOption(label=A.CHARMS[k]["name"], value=k, emoji=A.CHARMS[k]["emoji"], description=A.CHARMS[k]["info"][:100]) for k in keys]
        self.select = discord.ui.Select(placeholder="Pick a charm (each works once per Odyssey)", options=options[:25], row=0)
        self.select.callback = self.charm_picked
        self.add_item(self.select)
        self.club_select = None

    def make_embed(self) -> discord.Embed:
        text = "Charms don't end your turn. You can use each one once in the whole Odyssey."
        if self.key:
            c = A.CHARMS[self.key]
            text = f"{c['emoji']} **{c['name']}**: {c['info']}\nNow pick the club."
        return discord.Embed(title="🌿 Odyssey charms", description=text, color=CORE.GOLD)

    def club_options(self, key: str) -> list:
        side = self.match.battle.sides[0]
        out = []
        for i, c in enumerate(side.clubs):
            if key == "tidal" and (not c.alive or c.hp >= c.max_hp):
                continue
            if key == "sub" and (not c.alive or i == side.active):
                continue
            out.append(discord.SelectOption(label=f"{c.name} ({c.hp}/{c.max_hp} HP)"[:100], value=str(i)))
        return out

    async def charm_picked(self, interaction: discord.Interaction):
        key = self.select.values[0]
        self.key = key
        for option in self.select.options:
            option.default = option.value == key
        if not A.CHARMS[key].get("needs_club"):
            self.stop()
            await self.match.on_charm(interaction, key, None)
            return
        options = self.club_options(key)
        if not options:
            await interaction.response.edit_message(content="No club can use that right now.", embed=None, view=None)
            return
        if self.club_select is not None:
            self.remove_item(self.club_select)
        self.club_select = discord.ui.Select(placeholder="Which club?", options=options, row=1)
        self.club_select.callback = self.club_picked
        self.add_item(self.club_select)
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def club_picked(self, interaction: discord.Interaction):
        self.stop()
        await self.match.on_charm(interaction, self.key, int(self.club_select.values[0]))


# ---------------------------------------------------------------------------
# /derbyclash odyssey
# ---------------------------------------------------------------------------


def coach_of(run: dict, coaches: list):
    return next((c for c in coaches if c.id == run["coach"]), D.starter_of(coaches))


async def begin_round(interaction: discord.Interaction, user, replace: bool):
    """Set up the next round of the saved run and let the player pick the club they start with.
    `replace`: show the pick in place of the message the button is on (a private message); otherwise the public message loses its buttons and the pick is private."""
    uid = user.id
    enabled, _minutes, seconds, rewards = await D.load_settings()
    if not enabled:
        await reply(interaction, "Derby Clash is switched off right now.", replace)
        return
    player, derby = await D.load_derby(uid)
    run = derby["odyssey"]["run"]
    if run is None:
        await reply(interaction, "You don't have an Odyssey running. Start one with /derbyclash odyssey.", replace)
        return
    if uid in D.MATCHES or uid in D.PENDING:
        await reply(interaction, "You are already in a match.", replace)
        return
    coaches = await D.load_coaches()
    coach = coach_of(run, coaches)
    stage = run["stage"]
    try:
        side0 = run_side(run, user, coach)
        side1, pictures = await D.make_bot_side(STAGES[stage], boss=(stage == 4), squad=ODYSSEY_SQUADS[stage])
    except ValueError as error:
        await reply(interaction, str(error), replace)
        return
    if stage == 4:
        side1.name = "Boss bot"
    images = {(0, cid): data for cid, data in (await run_pictures(run)).items()}
    images.update({(1, cid): data for cid, data in pictures.items()})
    battle = A.Battle([side0, side1])
    apply_tide(run, battle, side0, side1)
    infos = [{"boost": coach.boost_text(), "coach_img": await asyncio.to_thread(D.coach_picture, coach, 124)}, {"boost": "", "coach_img": None}]
    match = OdysseyMatch(run, user, coach, battle, images, infos, seconds, rewards, interaction.channel)
    match.fallback = interaction.followup
    match.skin = derby["skin"]
    D.PENDING.add(uid)

    async def picked(inter: discord.Interaction, index: int):
        side0.active = index
        D.PENDING.discard(uid)
        await inter.response.edit_message(content="The round starts in the channel!", embed=None, view=None)
        await D.start_match(inter, match)

    async def expired():
        D.PENDING.discard(uid)
        try:
            await interaction.edit_original_response(content="You took too long to pick a club. Your Odyssey is saved: run /derbyclash odyssey to carry on.", embed=None, view=None)
        except discord.HTTPException:
            pass

    text = tracker(run) + "\n\n" + charm_line(run) + "\n\nPick the club you start the round with. Only you can see this.\n\n" + run_hp_lines(run)
    if stage == 4:
        text += f"\n\n👑 **Boss round!** The Dark Void club of the boss holds an ultimate: **{match.boss_text()}**."
    embed = discord.Embed(title=f"Odyssey round {stage + 1}/5 vs {side1.name}", description=text[:4000], color=CORE.GOLD)
    view = D.StarterPick(uid, side0, picked, expired)
    if replace:
        await interaction.response.edit_message(embed=embed, view=view, content=None)
    else:
        await interaction.response.edit_message(view=None)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


async def reply(interaction: discord.Interaction, text: str, replace: bool):
    if replace:
        await interaction.response.edit_message(content=text, embed=None, view=None)
    else:
        await interaction.response.send_message(text, ephemeral=True)


async def end_run(user_id: int):
    """Quit the run: it ends and the cooldown starts."""
    await D.derby_edit(user_id, save_run(None))


class QuitConfirm(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=30)
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your Odyssey.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes, end my Odyssey", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await end_run(self.user_id)
        hours = await odyssey_hours()
        await interaction.response.edit_message(content=f"You ended your Odyssey. You can start a new one <t:{int((timezone.now() + timedelta(hours=hours)).timestamp())}:R>.", embed=None, view=None)

    @discord.ui.button(label="Keep going", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Good luck!", embed=None, view=None)


class OdysseyNextView(discord.ui.View):
    """Under the end of a round: carry on with the next stage."""

    def __init__(self, user, coach=None, seconds: int = 60, rewards=None):
        super().__init__(timeout=3600)
        self.user = user

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your Odyssey.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Next stage", emoji="▶️", style=discord.ButtonStyle.success)
    async def next_stage(self, interaction: discord.Interaction, button: discord.ui.Button):
        await begin_round(interaction, self.user, replace=False)

    @discord.ui.button(label="End my Odyssey", emoji="🏳️", style=discord.ButtonStyle.secondary)
    async def quit(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Do you really want to end your Odyssey? You get no prize and the cooldown starts.", view=QuitConfirm(self.user.id), ephemeral=True)


class OdysseyScreen(discord.ui.View):
    """/derbyclash odyssey: the start screen, or the screen of the run you have saved."""

    def __init__(self, user, derby: dict, coaches: list, waiting=None, problem: str | None = None):
        super().__init__(timeout=300)
        self.user, self.derby, self.coaches = user, derby, coaches
        self.waiting, self.problem = waiting, problem
        self.origin: discord.Interaction | None = None
        self.sync()

    @property
    def run(self):
        return self.derby["odyssey"]["run"]

    def sync(self):
        self.clear_items()
        run = self.run
        if run is None:
            start = discord.ui.Button(label="Start Odyssey", emoji="🌊", style=discord.ButtonStyle.success, disabled=bool(self.waiting or self.problem))
            start.callback = self.start_pressed
            self.add_item(start)
            return
        go = discord.ui.Button(label=f"Start round {run['stage'] + 1}", emoji="▶️", style=discord.ButtonStyle.success)
        go.callback = self.go_pressed
        self.add_item(go)
        if "reroll" in run["charms"] and run["stage"] == 0 and not run.get("rerolled"):
            reroll = discord.ui.Button(label="Reroll Tide", emoji="🎲", style=discord.ButtonStyle.secondary)
            reroll.callback = self.reroll_pressed
            self.add_item(reroll)
        quit_button = discord.ui.Button(label="End my Odyssey", emoji="🏳️", style=discord.ButtonStyle.secondary)
        quit_button.callback = self.quit_pressed
        self.add_item(quit_button)

    def make_embed(self) -> discord.Embed:
        run = self.run
        if run is None:
            lines = [
                "Beat **5 rounds in a row** with the same 3 clubs and the same attacks. The bots get tougher every round (300 HP in total in round 1, 50 more each round), then comes the **Boss**: a Dark Void club and two cosmic ones, 600 HP in total.",
                "",
                f"❤️ Your clubs start with **{HP_MULTIPLIER}x HP**, but there is no healing between rounds. A club that faints stays out.",
                "🌀 One random **Tide** changes the whole run. Cooldowns reset every round.",
                "🌿 Your equipped charms work once per Odyssey.",
                "👑 The boss has a club with an ultimate attack.",
                "",
                f"🏆 **Prize for finishing all 5 rounds:** {odyssey_prize_text()}",
                "Rounds don't count for your streak, win counts or normal quests, but the damage you do counts.",
            ]
            if self.waiting is not None:
                lines += ["", f"⏳ You can start a new Odyssey <t:{int(self.waiting.timestamp())}:R>."]
            if self.problem:
                lines += ["", self.problem]
            charms = [A.CHARMS[k] for k in self.derby["equipped"]]
            if charms:
                lines += ["", "🌿 Equipped: " + ", ".join(f"{c['emoji']} {c['name']}" for c in charms)]
            return discord.Embed(title="🌊 Derby Clash Odyssey", description="\n".join(lines), color=CORE.GOLD)
        text = tracker(run) + "\n\n" + run_hp_lines(run)
        charms = charm_line(run)
        if charms:
            text += "\n\n" + charms
        if run["stage"] == 4:
            text += "\n\n👑 The next round is the **boss**."
        text += f"\n\n🏆 Prize: {odyssey_prize_text()}"
        embed = discord.Embed(title="🌊 Your Odyssey", description=text, color=CORE.GOLD)
        embed.set_footer(text="Your Odyssey is saved: you can leave and carry on any time.")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your menu. Run /derbyclash odyssey yourself!", ephemeral=True)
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

    async def start_pressed(self, interaction: discord.Interaction):
        uid = self.user.id
        enabled, _m, _s, _r = await D.load_settings()
        problem, derby, owned = await D.play_check(uid, 0, mode=None)
        hours = await odyssey_hours()
        until = D.cooldown_left(derby, hours * 60, "odyssey")
        if not enabled:
            problem = "Derby Clash is switched off right now."
        elif until is not None:
            problem = f"You can start a new Odyssey <t:{int(until.timestamp())}:R>."
        if problem:
            await interaction.response.edit_message(content=problem, embed=None, view=None)
            return
        coach = D.equipped_coach(derby, self.coaches)
        run = new_run(derby, owned, coach)

        def start(d, p, extra):
            if d["odyssey"]["run"] is not None:
                return False
            d["odyssey"]["run"] = run
            d["stats"]["odyssey_runs"] = d["stats"].get("odyssey_runs", 0) + 1
            return True

        started = await D.derby_edit(uid, start)
        _, self.derby = await D.load_derby(uid)
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)
        if started:
            try:
                await CORE.fire_quest(uid, {"kind": "odyssey_start"}, interaction)
            except Exception:
                log.exception("Could not tell the quests about an Odyssey")

    async def go_pressed(self, interaction: discord.Interaction):
        self.stop()
        await begin_round(interaction, self.user, replace=True)

    async def reroll_pressed(self, interaction: discord.Interaction):
        uid = self.user.id
        pick = random.choice([k for k in TIDE_KEYS if k != self.run["tide"]])

        def change(d, p, extra):
            run = d["odyssey"]["run"]
            if run is None or run["stage"] != 0 or run.get("rerolled"):
                return False
            run["tide"] = pick
            run["rerolled"] = True
            return True

        await D.derby_edit(uid, change)
        _, self.derby = await D.load_derby(uid)
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def quit_pressed(self, interaction: discord.Interaction):
        await interaction.response.send_message("Do you really want to end your Odyssey? You get no prize and the cooldown starts.", view=QuitConfirm(self.user.id), ephemeral=True)


async def odyssey_command(interaction: discord.Interaction):
    enabled, _m, _s, _r = await D.load_settings()
    if not enabled:
        await interaction.response.send_message("Derby Clash is switched off right now.", ephemeral=True)
        return
    uid = interaction.user.id
    await interaction.response.defer(ephemeral=True)
    derby = await D.ensure_started(uid)
    owned = await D.load_owned(uid)
    if uid in D.MATCHES or uid in D.PENDING:
        await interaction.followup.send("You are already in a match.", ephemeral=True)
        return
    coaches = await D.load_coaches()
    waiting, problem = None, None
    if derby["odyssey"]["run"] is None:
        problem = D.squad_problem(derby, owned)
        hours = await odyssey_hours()
        waiting = D.cooldown_left(derby, hours * 60, "odyssey")
    view = OdysseyScreen(interaction.user, derby, coaches, waiting, problem)
    await interaction.followup.send(embed=view.make_embed(), view=view, ephemeral=True)
    view.origin = interaction


# ---------------------------------------------------------------------------
# /derbyclash training
# ---------------------------------------------------------------------------

TRAIN_TYPES = (
    ("normal", "Normal", "⚪"),
    ("shiny", "Shiny", "💎"),
    ("legacy", "Legacy", "⭐"),
    ("legacy_shiny", "Legacy + Shiny", "🌟"),
    ("prismatic", "Prismatic", "🌈"),
    ("legacy_prismatic", "Legacy + Prismatic", "🌠"),
    ("cosmic", "Cosmic", "🌌"),
    ("legacy_cosmic", "Legacy + Cosmic", "🪐"),
    ("eclipse", "Eclipse", "🌑"),
    ("legacy_eclipse", "Legacy + Eclipse", "🌘"),
)
TRAIN_TIER = {
    "normal": "normal", "shiny": "shiny", "legacy": "normal", "legacy_shiny": "shiny", "prismatic": "prismatic", "legacy_prismatic": "prismatic",
    "cosmic": "cosmic", "legacy_cosmic": "cosmic", "eclipse": "eclipse", "legacy_eclipse": "eclipse",
}
TRAIN_NAME = {key: name for key, name, _ in TRAIN_TYPES}
TRAIN_EMOJI = {key: emoji for key, _, emoji in TRAIN_TYPES}


def kit_text(kit) -> str:
    return " · ".join(f"{A.ATTACKS[k].dot} {A.ATTACKS[k].name}" for k in kit if k)


class TrainingMatch(D.Match):
    """A practice match: no cooldown, no rewards, no quests, nothing added to your stats."""

    def title(self) -> str:
        return f"Derby Clash Training - vs {self.battle.sides[1].name}"

    def reward_footer(self) -> str:
        return "Training: no rewards"

    async def finish(self):
        b = self.battle
        self.done = True
        self.cancel_timer()
        for i in self.human_sides():
            if D.MATCHES.get(b.sides[i].user_id) is self:
                D.MATCHES.pop(b.sides[i].user_id, None)
        won = b.winner == 0
        headline = f"🏆 {b.sides[0].name} wins" if won else f"😔 {b.sides[1].name} wins"
        data = await asyncio.to_thread(D.render_pitch, self.snapshot(), self.cache)
        embed = discord.Embed(
            title=self.title(),
            description="\n".join([f"**{headline}!**", ""] + [*self.log[-2:], "", "That was only practice: no rewards, and nothing counts for your stats or quests."])[:4000],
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
            log.exception("Could not show the end of a Training match")


async def training_bot(types: list, difficulty: str, kits: list, rng=None):
    """The bot's squad for a Training match: the chosen kind of club in each slot, the difficulty's AI, and the attacks chosen (or the difficulty's kit)."""
    rng = rng or random.Random()
    everyone = [c async for c in Club.objects.filter(enabled=True, is_secret=False).select_related("family")]
    if not everyone:
        raise ValueError("There are no clubs in the game yet.")
    legacy = [c for c in everyone if c.is_legacy] or everyone
    normal = [c for c in everyone if not c.is_legacy] or everyone
    plan, used = [], []
    for kind in types:
        pool = legacy if kind.startswith("legacy") else normal
        club = (D.choose_clubs(pool, 1, used, rng) or D.choose_clubs(everyone, 1, used, rng) or [rng.choice(everyone)])[0]
        used.append(club)
        plan.append((club, TRAIN_TIER[kind]))
    side, pictures = await D.make_bot_side(difficulty, rng, plan_override=plan)
    side.name = f"Training bot ({D.DIFF_NAME[difficulty]})"
    for club, kit in zip(side.clubs, kits):
        if kit:
            club.attacks = list(kit)
    for club, kit in zip(side.clubs, A.limit_ultimates([c.attacks for c in side.clubs])):
        club.attacks = kit  # a squad holds 1 ultimate at most
    return side, pictures


class TrainingSetup(discord.ui.View):
    """/derbyclash training: choose what kind of clubs the bot brings, how smart it is, and (if you like) its attacks."""

    def __init__(self, user, derby: dict, owned: dict, coaches: list, seconds: int, rewards: dict):
        super().__init__(timeout=600)
        self.user, self.derby, self.owned, self.coaches = user, derby, owned, coaches
        self.seconds, self.rewards = seconds, rewards
        self.types = ["normal", "normal", "normal"]
        self.difficulty = "medium"
        self.kits: list = [None, None, None]  # None: the difficulty's own attacks
        self.origin: discord.Interaction | None = None
        self.type_selects = []
        for i in range(3):
            select = discord.ui.Select(placeholder=f"Bot club {i + 1}", options=self.type_options(i), row=i)
            select.callback = self.type_callback(i)
            self.type_selects.append(select)
            self.add_item(select)
        self.diff_select = discord.ui.Select(placeholder="Difficulty (how smart the bot is)", options=self.diff_options(), row=3)
        self.diff_select.callback = self.diff_picked
        self.add_item(self.diff_select)
        attacks = discord.ui.Button(label="Bot attacks", emoji="⚔️", style=discord.ButtonStyle.secondary, row=4)
        attacks.callback = self.attacks_pressed
        self.add_item(attacks)
        start = discord.ui.Button(label="Start match", emoji="▶️", style=discord.ButtonStyle.success, row=4)
        start.callback = self.start_pressed
        self.add_item(start)

    def type_options(self, i: int) -> list:
        return [discord.SelectOption(label=name, value=key, emoji=emoji, default=self.types[i] == key) for key, name, emoji in TRAIN_TYPES]

    def diff_options(self) -> list:
        return [discord.SelectOption(label=D.DIFF_NAME[d], value=d, emoji=D.DIFF_EMOJI[d], default=self.difficulty == d) for d in D.DIFFICULTIES]

    def refresh(self):
        for i, select in enumerate(self.type_selects):
            select.options = self.type_options(i)
        self.diff_select.options = self.diff_options()

    def make_embed(self) -> discord.Embed:
        lines = [f"{TRAIN_EMOJI[t]} **Club {i + 1}:** {TRAIN_NAME[t]}" for i, t in enumerate(self.types)]
        lines.append(f"{D.DIFF_EMOJI[self.difficulty]} **Difficulty:** {D.DIFF_NAME[self.difficulty]}")
        kit_lines = []
        for i, kit in enumerate(self.kits):
            kit_lines.append(f"**{i + 1}.** " + (kit_text(kit) if kit else "the difficulty's own attacks"))
        coach = D.equipped_coach(self.derby, self.coaches)
        text = (
            "Practise against a bot you build yourself. **No cooldown, no rewards, no quests, and nothing counts for your stats.**\n\n"
            + "\n".join(lines)
            + "\n\n**Bot attacks**\n"
            + "\n".join(kit_lines)
            + "\n\n**Your squad**\n"
            + "\n".join(D.squad_lines(self.derby, self.owned, coach))
        )
        return discord.Embed(title="🏋️ Derby Clash Training", description=text[:4000], color=CORE.GOLD)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your menu. Run /derbyclash training yourself!", ephemeral=True)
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

    def type_callback(self, i: int):
        async def callback(interaction: discord.Interaction):
            self.types[i] = self.type_selects[i].values[0]
            self.refresh()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback

    async def diff_picked(self, interaction: discord.Interaction):
        self.difficulty = self.diff_select.values[0]
        self.refresh()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def attacks_pressed(self, interaction: discord.Interaction):
        view = TrainingAttacks(self)
        await interaction.response.edit_message(embed=view.make_embed(), view=view)

    async def start_pressed(self, interaction: discord.Interaction):
        uid = self.user.id
        problem, derby, owned = await D.play_check(uid, 0, mode=None)
        if problem:
            await interaction.response.edit_message(content=problem, embed=None, view=None)
            return
        try:
            side0, images, info = await D.side_for(self.user, derby, owned, self.coaches, 0)
            side1, pictures = await training_bot(self.types, self.difficulty, self.kits)
        except ValueError as error:
            await interaction.response.edit_message(content=str(error), embed=None, view=None)
            return
        self.stop()
        images.update({(1, cid): data for cid, data in pictures.items()})
        battle = A.Battle([side0, side1])
        match = TrainingMatch("bot", battle, [self.user, None], images, [info, {"boost": "", "coach_img": None}], self.difficulty, 0, self.seconds, self.rewards, interaction.channel)
        match.fallback = interaction.followup
        match.skin = derby["skin"]
        D.PENDING.add(uid)

        async def picked(inter: discord.Interaction, index: int):
            side0.active = index
            D.PENDING.discard(uid)
            await inter.response.edit_message(content="The practice match starts in the channel!", embed=None, view=None)
            await D.start_match(inter, match)

        async def expired():
            D.PENDING.discard(uid)
            try:
                await interaction.edit_original_response(content="You took too long to pick a club, so the practice match was cancelled.", view=None)
            except discord.HTTPException:
                pass

        embed = discord.Embed(
            title=f"Derby Clash Training vs {side1.name}",
            description="Pick the club you start with. Only you can see this.\n\n" + "\n".join(D.squad_lines(derby, owned, D.equipped_coach(derby, self.coaches))),
            color=CORE.GOLD,
        )
        await interaction.response.edit_message(content=None, embed=embed, view=D.StarterPick(uid, side0, picked, expired))


TRAIN_PAGES = (  # the bot's slots 1-3 show one page of attacks at a time: (key, name, emoji, tiers)
    ("common", "common", "🟢", ("common",)),
    ("rare", "rare", "🔵", ("rare",)),
    ("legendary", "legendary", "🟣", ("legendary",)),
)


class TrainingAttacks(discord.ui.View):
    """Choose the attacks of each bot club (any attack a bot can use), or roll a random set."""

    def __init__(self, parent: TrainingSetup):
        super().__init__(timeout=600)
        self.parent = parent
        self.index = 0
        self.pages = [None] * A.SLOTS
        self.club_buttons = []
        for i in range(3):
            button = discord.ui.Button(label=f"Club {i + 1}", row=0)
            button.callback = self.club_callback(i)
            self.club_buttons.append(button)
            self.add_item(button)
        rand = discord.ui.Button(label="Random set", emoji="🎲", style=discord.ButtonStyle.secondary, row=0)
        rand.callback = self.random_pressed
        self.add_item(rand)
        back = discord.ui.Button(label="Back", emoji="↩️", style=discord.ButtonStyle.secondary, row=0)
        back.callback = self.back_pressed
        self.add_item(back)
        self.slot_selects = []
        for slot in range(A.SLOTS):
            select = discord.ui.Select(placeholder=f"Slot {slot + 1}", options=[discord.SelectOption(label="-", value="-")], row=slot + 1)
            select.callback = self.slot_callback(slot)
            self.slot_selects.append(select)
            self.add_item(select)
        self.sync()

    def kit(self) -> list:
        """The attacks of the club being edited (the difficulty's own kit if none were chosen yet)."""
        kit = self.parent.kits[self.index]
        if kit is None:
            kit = A.bot_kit(self.parent.difficulty, random.Random())
            self.parent.kits[self.index] = kit
        return kit

    def sync(self):
        kit = self.kit()
        for i, button in enumerate(self.club_buttons):
            button.style = discord.ButtonStyle.primary if i == self.index else discord.ButtonStyle.secondary
        usable = [a for a in A.ATTACK_LIST if a.key not in A.BOT_NEVER and a.tier != "starter"]
        for slot, select in enumerate(self.slot_selects):
            if slot == A.ULTIMATE_SLOT:
                options = [discord.SelectOption(label=a.name, value=a.key, emoji=a.dot, description=a.info[:100], default=kit[slot] == a.key) for a in usable if a.tier in ("legendary", "ultimate")]
                options.append(discord.SelectOption(label="Empty", value="none", emoji="🔒", description="No 4th attack", default=kit[slot] is None))
                select.options = options[:25]
                select.placeholder = "Slot 4 (legendary or ultimate)"
                continue
            current = A.ATTACKS[kit[slot]].tier if kit[slot] else "common"
            current = "common" if current == "starter" else current
            shown = self.pages[slot] or current
            page = next(p for p in TRAIN_PAGES if p[0] == shown)
            options = [discord.SelectOption(label=a.name, value=a.key, emoji=a.dot, description=a.info[:100], default=kit[slot] == a.key) for a in usable if a.tier in page[3]]
            for other in TRAIN_PAGES:
                if other[0] != shown:
                    options.append(discord.SelectOption(label=f"Show {other[1]} attacks", value=f"page:{other[0]}", emoji=other[2]))
            select.options = options[:25]
            select.placeholder = f"Slot {slot + 1} - {page[1]} attacks"

    def make_embed(self) -> discord.Embed:
        kit = self.kit()
        lines = [f"{A.ATTACKS[k].dot} **{A.ATTACKS[k].name}**: {A.ATTACKS[k].info}" if k else "🔒 Slot 4: empty" for k in kit]
        embed = discord.Embed(title=f"🏋️ Bot club {self.index + 1}: attacks", description="\n".join(lines), color=CORE.GOLD)
        embed.set_footer(text="Same rules as yours: at least 1 common, max 2 legendaries, slot 4 legendary or ultimate, 1 ultimate in the whole squad. Bots can't use Ambidexterity, Super Sub or Max Effort Sprint.")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.parent.user.id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return False
        return True

    def club_callback(self, i: int):
        async def callback(interaction: discord.Interaction):
            self.index = i
            self.pages = [None] * A.SLOTS
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback

    async def random_pressed(self, interaction: discord.Interaction):
        taken = any(k is not None and A.has_ultimate(k) for i, k in enumerate(self.parent.kits) if i != self.index)
        self.parent.kits[self.index] = A.roll_loadout(random.Random(), bot=True, allow_ultimate=not taken)
        self.pages = [None] * A.SLOTS
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def back_pressed(self, interaction: discord.Interaction):
        self.stop()
        self.parent.refresh()
        await interaction.response.edit_message(embed=self.parent.make_embed(), view=self.parent)

    def slot_callback(self, slot: int):
        async def callback(interaction: discord.Interaction):
            value = self.slot_selects[slot].values[0]
            if value.startswith("page:"):
                self.pages[slot] = value[5:]
                self.sync()
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
                return
            self.pages[slot] = None
            new = list(self.kit())
            chosen = None if value == "none" else value
            if chosen is not None and chosen in new and new.index(chosen) != slot:
                other = new.index(chosen)
                new[other], new[slot] = new[slot], chosen
            else:
                new[slot] = chosen
            problem = A.validate_loadout(new)
            if not problem and A.has_ultimate(new) and any(k is not None and A.has_ultimate(k) for i, k in enumerate(self.parent.kits) if i != self.index):
                problem = "Your whole bot squad can only have 1 ultimate attack. Take it off the other club first."
            if problem:
                self.sync()
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
                await interaction.followup.send(problem, ephemeral=True)
                return
            self.parent.kits[self.index] = new
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback


async def training_command(interaction: discord.Interaction):
    enabled, _m, seconds, rewards = await D.load_settings()
    if not enabled:
        await interaction.response.send_message("Derby Clash is switched off right now.", ephemeral=True)
        return
    uid = interaction.user.id
    await interaction.response.defer(ephemeral=True)
    problem, derby, owned = await D.play_check(uid, 0, mode=None)
    if problem:
        await interaction.followup.send(problem, ephemeral=True)
        return
    coaches = await D.load_coaches()
    view = TrainingSetup(interaction.user, derby, owned, coaches, seconds, rewards)
    await interaction.followup.send(embed=view.make_embed(), view=view, ephemeral=True)
    view.origin = interaction


# ---------------------------------------------------------------------------
# /derbyclash roulette
# ---------------------------------------------------------------------------


async def roulette_minutes() -> int:
    try:
        row = await D.DerbySettings.objects.afirst()
        if row is not None:
            return row.roulette_cooldown_minutes
    except Exception:
        log.exception("Could not read the Roulette cooldown")
    return D.ROULETTE_COOLDOWN_MINUTES


async def roulette_friend_minutes() -> int:
    try:
        row = await D.DerbySettings.objects.afirst()
        if row is not None:
            return row.roulette_friend_cooldown_minutes
    except Exception:
        log.exception("Could not read the Roulette friend cooldown")
    return D.ROULETTE_FRIEND_COOLDOWN_MINUTES


async def roulette_command(interaction: discord.Interaction, opponent):
    enabled, _m, seconds, rewards = await D.load_settings()
    if not enabled:
        await interaction.response.send_message("Derby Clash is switched off right now.", ephemeral=True)
        return
    uid = interaction.user.id
    minutes = await (roulette_minutes() if opponent is None else roulette_friend_minutes())  # the bot and a friend have separate cooldowns
    problem, derby, owned = await D.play_check(uid, minutes, mode="roulette" if opponent is None else "roulette_friend")
    if problem:
        await interaction.response.send_message(problem, ephemeral=True)
        return
    coaches = await D.load_coaches()
    if opponent is None:
        view = D.DifficultyView(interaction.user, derby, owned, coaches, minutes, seconds, rewards, roulette=True)
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)
        view.origin = interaction
        return
    if opponent.bot or opponent.id == uid:
        await interaction.response.send_message("Pick another player (not yourself or a bot).", ephemeral=True)
        return
    problem, _, _ = await D.play_check(opponent.id, minutes, opponent.display_name, mode="roulette_friend")
    if problem:
        await interaction.response.send_message(problem, ephemeral=True)
        return
    D.PENDING.add(uid)
    D.PENDING.add(opponent.id)
    view = D.ChallengeView(interaction.user, opponent, minutes, seconds, rewards, coaches, roulette=True)
    coins, items = rewards["friend_win"]
    embed = discord.Embed(
        title="🎰 Derby Clash Roulette challenge",
        description=f"{interaction.user.mention} challenges {opponent.mention} to a **Roulette** match: every club gets 4 completely random attacks, even ones you don't own!\n"
        f"Winner: {D.reward_text(coins, items)}. Loser: {D.reward_text(*rewards['loss'])}.\n\n"
        f"{opponent.display_name} has {D.FRIEND_ASK_SECONDS} seconds to accept.",
        color=CORE.GOLD,
    )
    await interaction.response.send_message(content=opponent.mention, embed=embed, view=view)
    view.message = await interaction.original_response()


# ---------------------------------------------------------------------------
# The new shop items (opened from /club inventory)
# ---------------------------------------------------------------------------


def roll_chest_plus(owned: set, rng=random):
    """An attack you don't own: 65% rare, 30% legendary, 5% ultimate (a tier with nothing left is skipped, the odds of the others stay in proportion)."""
    return roll_chest_odds(D.CHEST_PLUS_ODDS, owned, rng)


def roll_chest_ultra(owned: set, rng=random):
    """An attack you don't own: 75% legendary, 25% ultimate (a tier with nothing left is skipped, the odds of the other stay in proportion)."""
    return roll_chest_odds(D.CHEST_ULTRA_ODDS, owned, rng)


def roll_chest_odds(odds, owned: set, rng=random):
    pools = []
    for tier, weight in odds:
        left = [a.key for a in A.ATTACK_LIST if a.tier == tier and a.key not in owned]
        if left:
            pools.append((weight, left))
    if not pools:
        return None
    pick = rng.uniform(0, sum(w for w, _ in pools))
    for weight, left in pools:
        pick -= weight
        if pick <= 0:
            return rng.choice(left)
    return rng.choice(pools[-1][1])


def charm_embed(title: str, key: str, note: str = "") -> discord.Embed:
    c = A.CHARMS[key]
    return discord.Embed(title=title, description=f"{c['emoji']} **{c['name']}**\n{c['info']}\nOnce per Odyssey." + (f"\n{note}" if note else ""), color=CORE.GOLD)


def skin_embed(title: str, skin: str, note: str = "") -> discord.Embed:
    embed = discord.Embed(title=title, description=f"{D.SKIN_EMOJI[skin]} **{D.SKIN_NAMES[skin]}**" + (f"\n{note}" if note else "") + f"\nPick it with /{GROUP} skins.", color=CORE.GOLD)
    return embed


def skin_preview(skin: str, width: int = 640) -> discord.File:
    image = D.pitch_background(skin)
    image = image.resize((width, int(width * D.PH / D.PW)), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, format="PNG")
    out.seek(0)
    return discord.File(out, filename="arena.png")


async def refresh_inventory(interaction: discord.Interaction, view):
    await view.reload()
    view.sync()
    await interaction.edit_original_response(embed=await view.make_embed(), view=view)


async def open_new_item(interaction: discord.Interaction, view, key: str):
    """Use one of the new Derby Clash items from /club inventory."""
    uid = interaction.user.id
    if key in ("attack_token", "hp_token"):
        await choose_token_target(interaction, view, key)
        return
    _, found = await CORE.take_stored_item(uid, key)
    if not found:
        await view.reload()
        view.sync()
        await interaction.response.edit_message(embed=await view.make_embed(), view=view)
        await interaction.followup.send("You don't have one of those to open.", ephemeral=True)
        return
    await interaction.response.defer()
    file = None
    embed = None
    refund = 0
    try:
        if key in ("attack_chest_plus", "attack_chest_ultra"):
            roller = roll_chest_ultra if key == "attack_chest_ultra" else roll_chest_plus

            def roll(d, p, extra):
                got = roller(D.owned_attacks(d))
                if got:
                    d["attacks"].append(got)
                return got

            got = await D.derby_edit(uid, roll)
            if got:
                embed = D.attack_embed("🔱 Ultra Attack Chest opened!" if key == "attack_chest_ultra" else "🗡️ Attack Chest Plus opened!", got)
        elif key == "odyssey_charm":
            def roll(d, p, extra):
                got = random.choice(A.CHARM_KEYS)
                if got in d["charms"]:
                    return got, True
                d["charms"].append(got)
                if len(d["equipped"]) < d["charm_slots"]:
                    d["equipped"].append(got)
                return got, False

            got, duplicate = await D.derby_edit(uid, roll)
            if duplicate:
                refund = D.CHARM_DUPLICATE_COINS
                embed = charm_embed("🌿 Odyssey Charm opened!", got, f"You already had it, so you got **{refund} {settings.currency_name}** back.")
            else:
                embed = charm_embed("🌿 Odyssey Charm opened!", got, f"It's yours now. Equip it in /{GROUP} setup.")
        elif key == "charm_slot":
            def unlock(d, p, extra):
                if d["charm_slots"] >= MAX_CHARM_SLOTS:
                    return False
                d["charm_slots"] = MAX_CHARM_SLOTS
                return True

            if await D.derby_edit(uid, unlock):
                embed = discord.Embed(title="🧿 Extra Charm Slot unlocked!", description=f"You can now equip **2 Odyssey charms** in /{GROUP} setup. Each one works once per Odyssey.", color=CORE.GOLD)
            else:
                refund = CORE.SHOP_ITEMS["charm_slot"]["price"]
                embed = discord.Embed(title="🧿 Extra Charm Slot", description=f"You already have the second slot, so you got **{refund} {settings.currency_name}** back.", color=CORE.GOLD)
        elif key == "arena_skin":
            def roll(d, p, extra):
                left = [s for s in D.SKIN_ORDER if s != "classic" and s not in d["skins"]]
                if not left:
                    return None
                got = random.choice(left)
                d["skins"].append(got)
                return got

            got = await D.derby_edit(uid, roll)
            if got:
                embed = skin_embed("🏟️ Arena Skin unlocked!", got)
                file = skin_preview(got)
                embed.set_image(url="attachment://arena.png")
    except Exception:
        log.exception("Could not open a Derby Clash item")
        await CORE.return_stored_item(uid, key)
        await refresh_inventory(interaction, view)
        await interaction.followup.send("Something went wrong, so it's back in your inventory.", ephemeral=True)
        return
    if embed is None:
        await CORE.return_stored_item(uid, key)
        await refresh_inventory(interaction, view)
        await interaction.followup.send("There is nothing left for that to give, so it's back in your inventory.", ephemeral=True)
        return
    if refund:
        await D.pay_reward(uid, refund, [])
    await refresh_inventory(interaction, view)
    if file is not None:
        await interaction.followup.send(content=interaction.user.mention, embed=embed, file=file)
    else:
        await interaction.followup.send(content=interaction.user.mention, embed=embed)


TOKEN_TIER_PAGES = (("common", "Starter and common", "🟢", ("starter", "common")), ("rare", "Rare", "🔵", ("rare",)), ("legendary", "Legendary", "🟣", ("legendary",)), ("ultimate", "Ultimate", "🟡", ("ultimate",)))


class TokenView(discord.ui.View):
    """Attack Token: pick an attack you own. HP Token: pick the club (and version) that gets +25 HP. The token is only used up when you pick."""

    def __init__(self, user_id: int, key: str, derby: dict, owned: dict, parent, parent_interaction):
        super().__init__(timeout=120)
        self.user_id, self.key, self.derby, self.owned = user_id, key, derby, owned
        self.parent, self.parent_interaction = parent, parent_interaction
        self.page = "common"
        self.add_selects()

    def attack_choices(self) -> list:
        have = D.owned_attacks(self.derby)
        return [a for a in A.ATTACK_LIST if a.key in have and a.key not in self.derby["atk_tokens"]]

    def copy_choices(self, words=None) -> list:
        """(club id, version) pairs you own that haven't had an HP Token. Your squad first."""
        out = []
        squad = [cid for cid in self.derby["squad"] if cid is not None]
        rows = list(self.owned.values())
        rows.sort(key=lambda r: (r.club_id not in squad, r.club.name.lower()))
        for row in rows:
            if words and not all(w in CORE.normalise(row.club.name) for w in words):
                continue
            for tier in D.owned_tiers(row):
                if f"{row.club_id}:{tier}" not in self.derby["hp_boost"]:
                    out.append((row, tier))
        return out

    def add_selects(self):
        self.clear_items()
        if self.key == "attack_token":
            choices = self.attack_choices()
            pages = [p for p in TOKEN_TIER_PAGES if any(a.tier in p[3] for a in choices)]
            if not pages:
                return
            if self.page not in [p[0] for p in pages]:
                self.page = pages[0][0]
            tier_select = discord.ui.Select(placeholder="Which kind of attack?", options=[discord.SelectOption(label=p[1], value=p[0], emoji=p[2], default=p[0] == self.page) for p in pages], row=0)
            tier_select.callback = self.page_picked
            self.add_item(tier_select)
            page = next(p for p in pages if p[0] == self.page)
            options = [discord.SelectOption(label=a.name, value=a.key, emoji=a.dot, description=a.info[:100]) for a in choices if a.tier in page[3]][:25]
            select = discord.ui.Select(placeholder="Pick the attack that gets the token", options=options, row=1)
            select.callback = self.attack_picked
            self.add_item(select)
        else:
            self.copies = self.copy_choices()[:25]
            if self.copies:
                options = [
                    discord.SelectOption(label=f"{row.club.name} - {D.TIER_TEXT[tier]}"[:100], value=f"{row.club_id}:{tier}", description=f"{A.base_hp(bool(row.club.is_legacy), tier)} HP now")
                    for row, tier in self.copies
                ]
                select = discord.ui.Select(placeholder="Pick the club (your squad is first)", options=options, row=0)
                select.callback = self.copy_picked
                self.add_item(select)
            search = discord.ui.Button(label="Search a club by name", emoji="🔎", style=discord.ButtonStyle.secondary, row=1)
            search.callback = self.search_pressed
            self.add_item(search)

    def make_embed(self) -> discord.Embed:
        if self.key == "attack_token":
            text = f"Pick one attack you own. Every time you use it, it also does **+{A.TOKEN_ACTIVE}** to the active club and **+{A.TOKEN_BENCH}** to each bench club. It works in every mode."
            if not self.attack_choices():
                text = "Every attack you own already has a token."
            return discord.Embed(title="💥 Attack Token", description=text, color=CORE.GOLD)
        text = f"Pick one copy of a club (a club in one version). It gets **+{D.HP_TOKEN_HP} HP** for good. A copy can only get one token."
        if not self.copy_choices():
            text = "Every copy you own already has an HP Token."
        return discord.Embed(title="💪 HP Token", description=text, color=CORE.GOLD)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your item.", ephemeral=True)
            return False
        return True

    async def page_picked(self, interaction: discord.Interaction):
        self.page = interaction.data["values"][0]
        self.add_selects()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def attack_picked(self, interaction: discord.Interaction):
        await self.apply(interaction, interaction.data["values"][0])

    async def copy_picked(self, interaction: discord.Interaction):
        await self.apply(interaction, interaction.data["values"][0])

    async def search_pressed(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ClubSearch(self))

    async def apply(self, interaction: discord.Interaction, value: str):
        uid = self.user_id
        self.stop()
        _, found = await CORE.take_stored_item(uid, self.key)
        if not found:
            await interaction.response.edit_message(content="You don't have one of those any more.", embed=None, view=None)
            return

        def put(d, p, extra):
            if self.key == "attack_token":
                if value in d["atk_tokens"] or value not in D.owned_attacks(d):
                    return False
                d["atk_tokens"].append(value)
                return True
            if value in d["hp_boost"]:
                return False
            cid, tier = D.split_pick(value)
            if cid is None:
                return False
            d["hp_boost"].append(value)
            return True

        try:
            done = await D.derby_edit(uid, put)
        except Exception:
            log.exception("Could not use a token")
            done = False
        if not done:
            await CORE.return_stored_item(uid, self.key)
            await interaction.response.edit_message(content="That one can't take a token, so it's back in your inventory.", embed=None, view=None)
            return
        if self.key == "attack_token":
            a = A.ATTACKS[value]
            embed = discord.Embed(
                title="💥 Attack Token used!",
                description=f"{a.dot} **{a.name}** now also does **+{A.TOKEN_ACTIVE}** to the active club and **+{A.TOKEN_BENCH}** to each bench club.",
                color=CORE.GOLD,
            )
        else:
            cid, tier = D.split_pick(value)
            row = self.owned.get(cid)
            name = row.club.name if row else "your club"
            embed = discord.Embed(title="💪 HP Token used!", description=f"**{name}** ({D.TIER_TEXT[tier]}) now has **+{D.HP_TOKEN_HP} HP**.", color=CORE.GOLD)
        await interaction.response.edit_message(content=None, embed=embed, view=None)
        try:
            await self.parent.reload()
            self.parent.sync()
            await self.parent_interaction.edit_original_response(embed=await self.parent.make_embed(), view=self.parent)
        except discord.HTTPException:
            pass


class ClubSearch(discord.ui.Modal, title="Search your clubs"):
    name = discord.ui.TextInput(label="Part of the club's name", max_length=60)

    def __init__(self, view: TokenView):
        super().__init__()
        self.view = view

    async def on_submit(self, interaction: discord.Interaction):
        words = [w for w in (CORE.normalise(p) for p in str(self.name).split()) if w]
        copies = self.view.copy_choices(words)[:25]
        if not copies:
            await interaction.response.send_message("None of your clubs fit that, or they all have a token already.", ephemeral=True)
            return
        self.view.copies = copies
        self.view.clear_items()
        options = [
            discord.SelectOption(label=f"{row.club.name} - {D.TIER_TEXT[tier]}"[:100], value=f"{row.club_id}:{tier}", description=f"{A.base_hp(bool(row.club.is_legacy), tier)} HP now")
            for row, tier in copies
        ]
        select = discord.ui.Select(placeholder="Pick the club", options=options, row=0)
        select.callback = self.view.copy_picked
        self.view.add_item(select)
        await interaction.response.edit_message(embed=self.view.make_embed(), view=self.view)


async def choose_token_target(interaction: discord.Interaction, view, key: str):
    uid = interaction.user.id
    player, derby = await D.load_derby(uid)
    if CORE.get_inventory(player.extra_data).get(key, 0) <= 0:
        await view.reload()
        view.sync()
        await interaction.response.edit_message(embed=await view.make_embed(), view=view)
        await interaction.followup.send("You don't have one of those.", ephemeral=True)
        return
    owned = await D.load_owned(uid)
    token_view = TokenView(uid, key, derby, owned, view, interaction)
    await interaction.response.send_message(embed=token_view.make_embed(), view=token_view, ephemeral=True)


# ---------------------------------------------------------------------------
# Leaderboards and the profile
# ---------------------------------------------------------------------------

BOARDS = (
    ("bot", "Most bot wins", "🤖", "wins"),
    ("friend", "Most friend wins", "🤝", "wins"),
    ("odysseys", "Most Odysseys completed", "🌊", "Odysseys"),
    ("damage", "Most total damage", "💥", "damage"),
)


async def stat_rows() -> dict:
    """{user id: {bot, friend, odysseys, damage}} for everyone who has played."""
    rows = {}
    async for discord_id, extra in Player.objects.filter(extra_data__has_key=D.DERBY_KEY).values_list("discord_id", "extra_data"):
        s = D.get_derby(extra)["stats"]
        rows[discord_id] = {
            "bot": s["easy"] + s["medium"] + s["hard"] + s["extreme"] + s["roulette_bot"],
            "friend": s["friend"] + s["roulette_friend"],
            "odysseys": s["odysseys"],
            "damage": s["damage"],
        }
    return rows


def ranked(rows: dict, board: str) -> list:
    """[(user id, value)] best first; nobody with 0 is ranked."""
    scored = [(uid, r[board]) for uid, r in rows.items() if r[board] > 0]
    scored.sort(key=lambda s: (-s[1], s[0]))
    return scored


def rank_of(scored: list, user_id: int):
    for n, (uid, _value) in enumerate(scored, 1):
        if uid == user_id:
            return n
    return None


class LeaderboardView(discord.ui.View):
    def __init__(self, user_id: int, rows: dict):
        super().__init__(timeout=300)
        self.user_id, self.rows = user_id, rows
        self.board = "bot"
        self.select.options = [discord.SelectOption(label=name, value=key, emoji=emoji, default=key == self.board) for key, name, emoji, _ in BOARDS]

    def make_embed(self) -> discord.Embed:
        key, name, emoji, unit = next(b for b in BOARDS if b[0] == self.board)
        scored = ranked(self.rows, key)
        top = [f"**{n}.** <@{uid}> - {value:,} {unit if value != 1 or unit == 'damage' else unit.rstrip('s')}" for n, (uid, value) in enumerate(scored[:10], 1)]
        text = "\n".join(top) or "Nobody is on this board yet."
        mine = rank_of(scored, self.user_id)
        value = self.rows.get(self.user_id, {}).get(key, 0)
        text += f"\n\nYour rank: **#{mine}** ({value:,})" if mine else "\n\nYou aren't ranked yet."
        embed = discord.Embed(title=f"{emoji} Derby Clash: {name}", description=text, color=CORE.GOLD)
        if key in ("odysseys", "damage"):
            embed.set_footer(text="Counted from when this board was added.")
        return embed

    @discord.ui.select(placeholder="Which board?", options=[discord.SelectOption(label="-", value="bot")])
    async def select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.board = select.values[0]
        for option in select.options:
            option.default = option.value == self.board
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


async def leaderboards_command(interaction: discord.Interaction):
    await interaction.response.defer()
    view = LeaderboardView(interaction.user.id, await stat_rows())
    await interaction.followup.send(embed=view.make_embed(), view=view)


TITLES = (  # (needs, title): the first one a player qualifies for is shown
    (lambda s: s["odysseys"] >= 25, "Odyssey Legend"),
    (lambda s: s["odysseys"] >= 10, "Odyssey Master"),
    (lambda s: s["odysseys"] >= 5, "Odyssey Veteran"),
    (lambda s: s["best_streak"] >= 15, "Untouchable"),
    (lambda s: s["bot_wins"] >= 250, "Bot Breaker"),
    (lambda s: s["friend_wins"] >= 50, "Rival Slayer"),
    (lambda s: s["best_streak"] >= 8, "On Fire"),
    (lambda s: s["bot_wins"] >= 100, "Bot Crusher"),
    (lambda s: s["odysseys"] >= 1, "Odyssey Sailor"),
    (lambda s: s["friend_wins"] >= 10, "Friend Foe"),
    (lambda s: s["bot_wins"] >= 25, "Regular"),
    (lambda s: s["bot_wins"] + s["friend_wins"] >= 1, "Rookie"),
)


def title_for(stats: dict) -> str:
    s = {
        "odysseys": stats["odysseys"],
        "best_streak": stats["best_streak"],
        "bot_wins": stats["easy"] + stats["medium"] + stats["hard"] + stats["extreme"] + stats["roulette_bot"],
        "friend_wins": stats["friend"] + stats["roulette_friend"],
    }
    for needs, title in TITLES:
        if needs(s):
            return title
    return "Newcomer"


def render_profile_picture(clubs: list, coach, coach_name: str, frame: str, theme: dict) -> bytes:
    """The picture under the profile: the manager, then the 3 squad clubs with their 4 attacks each."""
    W, H = 1100, 640
    CW, M = 330, 30
    img = Image.new("RGB", (W, H), theme["bg"])
    mgr = D.coach_picture(coach, 110)
    mask = Image.new("L", (110, 110), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 109, 109], radius=18, fill=255)
    img.paste(mgr, (40, 30), mask)
    CORE.draw_frame(img, (40, 30, 150, 140), "gold", 18)
    d = ImageDraw.Draw(img)
    big, mid, small = CORE.get_font(34), CORE.get_font(24), CORE.get_font(21)
    d.text((174, 54), "Manager", font=small, fill=D.GREY_TEXT, anchor="lm")
    d.text((174, 88), CORE.fit_text(d, coach_name, big, 860), font=big, fill=theme["text"], anchor="lm")
    d.text((174, 124), f"HP boost +{coach.hp}    ATK boost +{coach.atk}", font=mid, fill=theme["accent"], anchor="lm")
    for i, club in enumerate(clubs):
        x = M + i * (CW + 25)
        box = (x, 170, x + CW, 170 + 210)
        tile = CORE.make_tile(club["data"], (CW, 210), club["kind"], club["tier"], radius=24) if club["data"] else Image.new("RGBA", (CW, 210), (60, 64, 80, 255))
        img.paste(tile, box[:2], tile)
        if frame and frame != "none":
            CORE.draw_frame(img, box, frame, 24)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([x, 394, x + CW, 394 + 44], radius=12, fill=theme["slot"], outline=theme["line"], width=2)
        d.text((x + CW / 2, 416), CORE.fit_text(d, club["name"], mid, CW - 16), font=mid, fill=theme["text"], anchor="mm")
        for s, key in enumerate(club["attacks"]):
            y = 452 + s * 46
            d.rounded_rectangle([x, y, x + CW, y + 40], radius=11, fill=theme["slot"], outline=theme["line"], width=2)
            if key is None:
                d.text((x + 26, y + 20), f"{s + 1}. Empty", font=small, fill=(130, 132, 142), anchor="lm")
                continue
            a = A.ATTACKS[key]
            d.rounded_rectangle([x, y, x + 11, y + 40], radius=7, fill=a.rgb)
            d.text((x + 26, y + 20), CORE.fit_text(d, f"{s + 1}. {a.name}", small, CW - 40), font=small, fill=theme["text"], anchor="lm")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


async def profile_command(interaction: discord.Interaction, target):
    await interaction.response.defer()
    target = target or interaction.user
    uid = target.id
    player, derby = await D.load_derby(uid)
    owned = await D.load_owned(uid)
    coaches = await D.load_coaches()
    coach = D.equipped_coach(derby, coaches)
    stats = derby["stats"]
    rows = await stat_rows()
    bot_wins = stats["easy"] + stats["medium"] + stats["hard"] + stats["extreme"] + stats["roulette_bot"]
    friend_wins = stats["friend"] + stats["roulette_friend"]
    favourite = max(derby["uses"].items(), key=lambda kv: (kv[1], kv[0]), default=None)
    ranks = []
    for key, label in (("bot", "bot wins"), ("friend", "friend wins"), ("odysseys", "Odysseys"), ("damage", "damage")):
        n = rank_of(ranked(rows, key), uid)
        if n:
            ranks.append(f"#{n} {label}")
    dots = "".join("🟢" if r == "W" else "🔴" for r in derby["recent"]) or "No matches yet"
    embed = discord.Embed(title=f"{target.display_name}'s Derby Clash profile", color=CORE.GOLD)
    embed.add_field(name="Win streak", value=f"🔥 {stats['streak']} (best {stats['best_streak']})")
    embed.add_field(name="Odysseys finished", value=f"🌊 {stats['odysseys']}")
    embed.add_field(name="Favourite attack", value=(f"⭐ {A.ATTACKS[favourite[0]].name} ({favourite[1]} uses)" if favourite else "None yet"))
    embed.add_field(name="Bot wins", value=f"{bot_wins:,}")
    embed.add_field(name="Friend wins", value=f"{friend_wins:,}")
    embed.add_field(name="Total damage", value=f"💥 {stats['damage']:,}")
    embed.add_field(name="Last 5 matches", value=dots)
    embed.add_field(name="Ranks", value=", ".join(ranks) or "Not ranked yet")
    embed.add_field(name="Title", value=f"🏅 {title_for(stats)}")
    embed.set_footer(text=f"Streak counts bot, friend and roulette matches. Change your squad with /{GROUP} loadout, attacks with /{GROUP} setup.")
    file = None
    ids = derby["squad"]
    if all(i is not None and i in owned for i in ids):
        pictures = await D.club_pictures(owned, ids)
        clubs = []
        for cid in ids:
            row = owned[cid]
            tier = D.pick_tier(derby, cid, row)
            clubs.append({"name": row.club.name, "data": pictures.get(cid, b""), "kind": CORE.club_kind(row.club, tier), "tier": tier, "attacks": D.clean_loadout(derby, cid)})
        frame = (player.extra_data or {}).get(CORE.FRAME_KEY, "none")
        theme = CORE.get_theme(player.extra_data)
        data = await asyncio.to_thread(render_profile_picture, clubs, coach, coach.name, frame if frame in CORE.FRAMES else "none", theme)
        file = discord.File(io.BytesIO(data), filename="profile.png")
        embed.set_image(url="attachment://profile.png")
    else:
        embed.description = "No full squad yet, so there are no clubs to show."
    if file is not None:
        await interaction.followup.send(embed=embed, file=file)
    else:
        await interaction.followup.send(embed=embed)


# ---------------------------------------------------------------------------
# /derbyclash skins
# ---------------------------------------------------------------------------


class ArenaView(discord.ui.View):
    def __init__(self, user_id: int, derby: dict):
        super().__init__(timeout=300)
        self.user_id, self.derby = user_id, derby
        self.origin: discord.Interaction | None = None
        self.sync()

    def have(self) -> list:
        return [s for s in D.SKIN_ORDER if s == "classic" or s in self.derby["skins"]]

    def sync(self):
        self.select.options = [
            discord.SelectOption(label=D.SKIN_NAMES[s], value=s, emoji=D.SKIN_EMOJI[s], default=s == self.derby["skin"], description="Your arena now" if s == self.derby["skin"] else None)
            for s in self.have()
        ]

    def make_embed(self) -> discord.Embed:
        have = self.have()
        lines = []
        for s in D.SKIN_ORDER:
            mark = "▶️" if s == self.derby["skin"] else ("✅" if s in have else "🔒")
            lines.append(f"{mark} {D.SKIN_EMOJI[s]} {D.SKIN_NAMES[s]}")
        embed = discord.Embed(title="🏟️ Your arena", description="\n".join(lines) + f"\n\nGet more with the **Arena Skin** in /{GROUP} shop. In a friend match the challenger's arena is used.", color=CORE.GOLD)
        embed.set_image(url="attachment://arena.png")
        return embed

    @discord.ui.select(placeholder="Pick your arena", options=[discord.SelectOption(label="-", value="classic")])
    async def select(self, interaction: discord.Interaction, select: discord.ui.Select):
        pick = select.values[0]

        def save(d, p, extra):
            if pick != "classic" and pick not in d["skins"]:
                return False
            d["skin"] = pick
            return True

        await D.derby_edit(self.user_id, save)
        _, self.derby = await D.load_derby(self.user_id)
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self, attachments=[skin_preview(self.derby["skin"])])

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your menu. Run /derbyclash skins yourself!", ephemeral=True)
            return False
        return True


async def arena_command(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    _, derby = await D.load_derby(interaction.user.id)
    view = ArenaView(interaction.user.id, derby)
    await interaction.followup.send(embed=view.make_embed(), view=view, file=skin_preview(derby["skin"]), ephemeral=True)
    view.origin = interaction


# ---------------------------------------------------------------------------
# Charms in /derbyclash setup
# ---------------------------------------------------------------------------


class CharmEquip(discord.ui.View):
    """The Charms menu of /derbyclash setup: equip your Odyssey charms."""

    def __init__(self, parent):
        super().__init__(timeout=120)
        self.parent = parent
        self.selects = []
        self.build()

    @property
    def derby(self) -> dict:
        return self.parent.derby

    def build(self):
        self.clear_items()
        self.selects = []
        for slot in range(self.derby["charm_slots"]):
            current = self.derby["equipped"][slot] if slot < len(self.derby["equipped"]) else None
            taken = {k for i, k in enumerate(self.derby["equipped"]) if i != slot}
            options = [discord.SelectOption(label="No charm", value="none", emoji="➖", default=current is None)]
            for key in A.CHARM_KEYS:
                if key in self.derby["charms"] and key not in taken:
                    c = A.CHARMS[key]
                    options.append(discord.SelectOption(label=c["name"], value=key, emoji=c["emoji"], description=c["info"][:100], default=current == key))
            select = discord.ui.Select(placeholder=f"Odyssey Charm {slot + 1}", options=options, row=slot)
            select.callback = self.make_callback(slot)
            self.selects.append(select)
            self.add_item(select)

    def make_embed(self) -> discord.Embed:
        lines = []
        for key in A.CHARM_KEYS:
            c = A.CHARMS[key]
            have = key in self.derby["charms"]
            mark = "🔹" if key in self.derby["equipped"] else ("✅" if have else "🔒")
            lines.append(f"{mark} {c['emoji']} **{c['name']}**: {c['info']}")
        text = "\n".join(lines) + f"\n\nEquipped: {len(self.derby['equipped'])}/{self.derby['charm_slots']} slot{'s' if self.derby['charm_slots'] != 1 else ''}. Charms only work in an Odyssey, once each per run. Buy more in /{GROUP} shop."
        return discord.Embed(title="🌿 Odyssey charms", description=text, color=CORE.GOLD)

    def make_callback(self, slot: int):
        async def callback(interaction: discord.Interaction):
            pick = self.selects[slot].values[0]

            def save(d, p, extra):
                equipped = list(d["equipped"])
                while len(equipped) <= slot:
                    equipped.append(None)
                equipped[slot] = None if pick == "none" else pick
                d["equipped"] = [k for k in dict.fromkeys(equipped) if k]
                return d

            self.parent.derby = await D.derby_edit(self.parent.user_id, save)
            self.build()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback
