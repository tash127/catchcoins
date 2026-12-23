"""/find club: open boxes to find clubs, but don't open the bomb.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

How a run works
- The board has 16 boxes (a 4x4 grid; the admin panel can change the numbers): 1 prismatic club, 1 shiny club, 3 normal clubs,
  1 bomb, and the rest are empty. The boxes are dealt before anything is opened.
- You open up to 3 boxes (an empty box still uses up a pick). Clubs you find are kept until the end of the run.
- A bomb loses everything found in the run and ends it.
- At the end every box turns over. One run a day, resetting at midnight UK time.
- The clubs are chosen like spawns choose them (legacy and featured clubs weigh the same), the box sets the version.
"""

import asyncio
import io
import logging
import random

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageOps

from bd_models.models import Player
from catchcoins.models import FindSettings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

GROUP = "find"
KEY = "catchcoins_find"  # per player: {"day": UK date of the latest run, "runs": runs played}
IDLE_SECONDS = 180  # a run nobody touches for this long is ended for the player (what they found is kept)
BOMB = "bomb"
EMPTY = "empty"
CLUB = "club"
TIER_LABEL = {"prismatic": "prismatic", "shiny": "shiny", "normal": "normal"}
TIER_ORDER = ("prismatic", "shiny", "normal")

DEFAULTS = {"enabled": True, "boxes": 16, "prismatic_boxes": 1, "shiny_boxes": 1, "normal_boxes": 3, "bomb_boxes": 1, "picks": 3}
ACTIVE: set = set()  # players with a board open right now (one at a time)


async def load_settings() -> dict:
    """The admin panel's Find settings (the defaults for anything missing)."""
    values = dict(DEFAULTS)
    try:
        row = await FindSettings.objects.afirst()
        if row is None:
            row = await FindSettings.objects.acreate()
        for key in DEFAULTS:
            values[key] = getattr(row, key)
    except Exception:
        log.exception("Could not load the Find settings")
    return values


def layout(s: dict) -> tuple:
    """(number of boxes, {setting name: how many}) with the counts trimmed so everything fits on the board (normal clubs go first)."""
    boxes = max(4, min(25, int(s["boxes"])))
    counts = {key: max(0, int(s[key])) for key in ("prismatic_boxes", "shiny_boxes", "normal_boxes", "bomb_boxes")}
    over = sum(counts.values()) - boxes
    for key in ("normal_boxes", "shiny_boxes", "prismatic_boxes", "bomb_boxes"):
        if over <= 0:
            break
        cut = min(counts[key], over)
        counts[key] -= cut
        over -= cut
    return boxes, counts


def find_state(extra_data) -> dict:
    raw = (extra_data or {}).get(KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def columns(boxes: int) -> int:
    return 4 if boxes <= 16 else 5


async def deal(s: dict, rng=random) -> list:
    """The boxes, dealt before anything is opened: a list of {"kind": club / bomb / empty, ...}. Clubs on one board are different."""
    boxes, counts = layout(s)
    wanted = counts["prismatic_boxes"] + counts["shiny_boxes"] + counts["normal_boxes"]
    tiers = ["prismatic"] * counts["prismatic_boxes"] + ["shiny"] * counts["shiny_boxes"] + ["normal"] * counts["normal_boxes"]
    clubs: list = []
    seen: set = set()
    for _ in range(8):
        if len(clubs) >= wanted:
            break
        for club, _rolled in await CORE.pick_clubs(wanted - len(clubs)):
            if club.id not in seen:
                seen.add(club.id)
                clubs.append(club)
    cells = [{"kind": CLUB, "club": club, "tier": tier} for club, tier in zip(clubs, tiers)]  # too few clubs: the rarest are kept
    cells += [{"kind": BOMB} for _ in range(counts["bomb_boxes"])]
    cells += [{"kind": EMPTY} for _ in range(boxes - len(cells))]
    rng.shuffle(cells)
    return cells


def cell_title(cell: dict) -> str:
    if cell["kind"] == BOMB:
        return "Bomb"
    if cell["kind"] == EMPTY:
        return "Empty"
    return f"{cell['club'].name} ({TIER_LABEL[cell['tier']]})"


def won_lines(cells: list) -> list:
    return [f"{'🌈' if c['tier'] == 'prismatic' else '💎' if c['tier'] == 'shiny' else '⚽'} {c['club'].name} ({TIER_LABEL[c['tier']]})" for c in cells]


# ---------------------------------------------------------------------------
# The picture
# ---------------------------------------------------------------------------


def read_images(cells: list) -> dict:
    """Every club picture the board needs, read once: {club id: bytes}."""
    images: dict = {}
    for cell in cells:
        if cell["kind"] != CLUB or cell["club"].id in images:
            continue
        try:
            images[cell["club"].id] = CORE.read_image(cell["club"])
        except Exception:
            log.exception("Could not read a Find club picture")
            images[cell["club"].id] = None
    return images


def draw_bomb(draw, box):
    """A plain bomb (a dark ball with a fuse and a spark)."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + 12
    r = min(x1 - x0, y1 - y0) * 0.28
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(30, 30, 38), outline=(120, 120, 140), width=4)
    draw.ellipse([cx - r * 0.55, cy - r * 0.6, cx - r * 0.2, cy - r * 0.25], fill=(95, 95, 112))
    draw.line([(cx + r * 0.55, cy - r * 0.8), (cx + r * 0.95, cy - r * 1.35)], fill=(180, 150, 90), width=7)
    sx, sy = cx + r * 0.95, cy - r * 1.4
    for dx, dy, size in ((0, 0, 15), (-16, -6, 8), (14, -12, 8), (4, -22, 7)):
        draw.ellipse([sx + dx - size / 2, sy + dy - size / 2, sx + dx + size / 2, sy + dy + size / 2], fill=(255, 190, 60))
    draw.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=(255, 245, 200))


def build_image(cells: list, opened, theme: dict, images: dict, status: str, picks_left: int, reveal: bool = False, layout_text: str = "") -> bytes:
    """The board, drawn like a /club gallery page. Face-down boxes show their number; opened ones show what was inside.
    `reveal` turns every box over at the end, dimming the ones you didn't open."""
    boxes = len(cells)
    cols = columns(boxes)
    rows = -(-boxes // cols)
    sw, sh, pad, header = CORE.GALLERY_SLOT_W, CORE.GALLERY_SLOT_H, CORE.GALLERY_PAD, CORE.GALLERY_HEADER
    width = cols * sw + (cols + 1) * pad
    height = header + rows * sh + (rows + 1) * pad
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    opened = set(opened)
    get_font = CORE.get_font
    small_font, title_font, count_font = get_font(30), get_font(58), get_font(44)
    name_font, number_font, mark_font = get_font(23), get_font(30), get_font(100)
    count_text = f"{picks_left} pick{'s' if picks_left != 1 else ''} left" if not reveal else f"{len(opened)} opened"
    count_width = draw.textlength(count_text, font=count_font)
    draw.text((pad, 14), f"FIND CLUB  -  {layout_text}".strip(" -").upper() if layout_text else "FIND CLUB", font=small_font, fill=theme["accent"])
    draw.text((pad, 52), CORE.fit_text(draw, status.upper(), title_font, int(width - count_width - 3 * pad)), font=title_font, fill=theme["text"])
    draw.text((width - pad - count_width, 62), count_text, font=count_font, fill=theme["accent"])
    draw.line([(pad, header - 8), (width - pad, header - 8)], fill=theme["line"], width=4)
    back_fill = tuple(int(a * 0.72 + b * 0.28) for a, b in zip(theme["slot"], theme["accent"]))
    for index, cell in enumerate(cells):
        x = pad + (index % cols) * (sw + pad)
        y = header + pad + (index // cols) * (sh + pad)
        box = [x, y, x + sw, y + sh]
        face_up = index in opened or reveal
        picked = index in opened
        if not face_up:
            draw.rounded_rectangle(box, radius=22, fill=back_fill, outline=theme["accent"], width=4)
            draw.rounded_rectangle([x + 14, y + 14, x + sw - 14, y + sh - 14], radius=16, outline=theme["line"], width=2)
            mark_w = draw.textlength("?", font=mark_font)
            draw.text((x + (sw - mark_w) / 2, y + 58), "?", font=mark_font, fill=theme["line"])
            label = f"BOX {index + 1}"
            draw.text((x + (sw - draw.textlength(label, font=number_font)) / 2, y + sh - 56), label, font=number_font, fill=theme["text"])
            continue
        if cell["kind"] == BOMB:
            draw.rounded_rectangle(box, radius=22, fill=(96, 18, 24), outline=(236, 54, 66), width=6 if picked else 3)
            draw_bomb(draw, (x, y + 10, x + sw, y + sh - 50))
            label = "BOMB"
            draw.text((x + (sw - draw.textlength(label, font=name_font)) / 2, y + sh - 44), label, font=name_font, fill=(255, 205, 205))
        elif cell["kind"] == EMPTY:
            draw.rounded_rectangle(box, radius=22, fill=tuple(int(c * 0.8) for c in theme["slot"]), outline=theme["accent"] if picked else theme["line"], width=6 if picked else 2)
            cross = draw.textlength("X", font=mark_font)
            draw.text((x + (sw - cross) / 2, y + 58), "X", font=mark_font, fill=theme["line"])
            label = "EMPTY"
            draw.text((x + (sw - draw.textlength(label, font=name_font)) / 2, y + sh - 44), label, font=name_font, fill=theme["text"])
        else:
            tier = cell["tier"]
            outline = theme["accent"] if picked else theme["line"]
            draw.rounded_rectangle(box, radius=22, fill=theme["slot"], outline=outline, width=6 if picked else 2)
            data = images.get(cell["club"].id)
            name = CORE.fit_text(draw, cell["club"].name, name_font, sw - 24)
            on_art = tier in CORE.ART_TIERS
            if on_art:
                art = CORE.slot_art(tier, sw + 1, sh + 1, 22, (sw - 40, sh - 100), 36 + (sh - 100) // 2, True)
                canvas.paste(art, (x, y), art)
                draw.rounded_rectangle(box, radius=22, outline=CORE.TIER_OUTLINE[tier] if picked else theme["line"], width=6 if picked else 2)
            if data:
                try:
                    with Image.open(io.BytesIO(data)) as source:
                        logo = ImageOps.contain(source.convert("RGBA"), (sw - 40, sh - 100))
                    logo = CORE.apply_tier(logo, tier)
                    canvas.paste(logo, (x + (sw - logo.width) // 2, y + 36 + (sh - 100 - logo.height) // 2), logo)
                except Exception:
                    log.exception("Could not draw a Find club")
            if on_art:
                draw.text((x + (sw - draw.textlength(name, font=name_font)) / 2, y + sh - 44), name, font=name_font, fill=(250, 250, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 210))
            else:
                draw.text((x + (sw - draw.textlength(name, font=name_font)) / 2, y + sh - 44), name, font=name_font, fill=theme["text"])
            if tier != "normal":
                CORE.add_sparkles(draw, (x + 14, y + 40, x + sw - 14, y + sh - 60), 4, 6, 12, CORE.TIER_SPARKS[tier])
        if reveal and not picked:
            draw.rounded_rectangle(box, radius=22, fill=(0, 0, 0, 125))
        badge = str(index + 1)
        badge_w = draw.textlength(badge, font=get_font(22))
        draw.rounded_rectangle([x + 10, y + 10, x + 10 + badge_w + 16, y + 36], radius=10, fill=(0, 0, 0, 150))
        draw.text((x + 18, y + 12), badge, font=get_font(22), fill=(255, 255, 255, 255))
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------


async def begin(user_id: int):
    """Take today's run. Returns (error text or None, the player's record from before, so a run that can't start can be undone)."""
    today = CORE.uk_today()
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data = dict(player.extra_data or {})
        before = find_state(data)
        if before.get("day") == today:
            return f"You've already played **/{GROUP} club** today. It comes back <t:{int(CORE.lottery_reset().timestamp())}:R> (midnight UK time).", before
        state = dict(before)
        state["day"] = today
        data[KEY] = state
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
    return None, before


async def set_state(user_id: int, state: dict):
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        player.extra_data = {**(player.extra_data or {}), KEY: state}
        await player.asave(update_fields=["extra_data"])


async def count_run(user_id: int):
    try:
        async with CORE.user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            state = find_state(player.extra_data)
            state["runs"] = int(state.get("runs", 0) or 0) + 1
            player.extra_data = {**(player.extra_data or {}), KEY: state}
            await player.asave(update_fields=["extra_data"])
    except Exception:
        log.exception("Could not count a Find run")


class FindView(discord.ui.View):
    """One run: a numbered button for every box, and the board drawn above them. Only the player who started it can press."""

    def __init__(self, user_id: int, cells: list, images: dict, theme: dict, s: dict):
        super().__init__(timeout=IDLE_SECONDS)
        self.user_id = user_id
        self.cells = cells
        self.images = images
        self.theme = theme
        self.s = s
        self.picks = max(1, int(s["picks"]))
        self.opened: list = []
        self.finished = False
        self.lock = asyncio.Lock()
        self.message = None
        self.buttons: list = []
        cols = columns(len(cells))
        for index in range(len(cells)):
            button = discord.ui.Button(label=str(index + 1), style=discord.ButtonStyle.secondary, row=index // cols)
            button.callback = self.make_open(index)
            self.buttons.append(button)
            self.add_item(button)
        _boxes, counts = layout(s)
        parts = [f"{counts[k]} {name}" for k, name in (("prismatic_boxes", "prismatic"), ("shiny_boxes", "shiny"), ("normal_boxes", "normal"), ("bomb_boxes", "bomb")) if counts[k]]
        self.layout_text = ", ".join(parts)

    # ---- what is on the board
    def picks_left(self) -> int:
        return max(0, self.picks - len(self.opened))

    def found(self) -> list:
        return [self.cells[i] for i in self.opened if self.cells[i]["kind"] == CLUB]

    def sync_buttons(self, over: bool = False):
        for index, button in enumerate(self.buttons):
            if index in self.opened:
                kind = self.cells[index]["kind"]
                button.style = discord.ButtonStyle.danger if kind == BOMB else discord.ButtonStyle.success if kind == CLUB else discord.ButtonStyle.secondary
                button.emoji = "💣" if kind == BOMB else "🎁" if kind == CLUB else "▫️"
            button.disabled = over or index in self.opened

    def make_embed(self, final: dict | None = None) -> discord.Embed:
        if final is None:
            found = won_lines(self.found())
            text = (
                f"Open up to **{self.picks}** boxes with the numbered buttons. Clubs you find are kept at the end of the run.\n"
                f"A 💣 bomb **loses everything** you found and ends the run. The other boxes are empty.\n\n"
                + ("**Found so far:**\n" + "\n".join(found) if found else "Nothing found yet - open a box!")
                + f"\n\n🎲 **{self.picks_left()}** pick{'s' if self.picks_left() != 1 else ''} left"
            )
            embed = discord.Embed(title="📦 Find a club", description=text, color=CORE.ORANGE)
            embed.set_footer(text=f"Only the player who started the run can press the buttons. A run nobody touches for {IDLE_SECONDS // 60} minutes ends and keeps what you found.")
        else:
            embed = discord.Embed(title=final["title"], description=final["text"], color=final["color"])
            embed.set_footer(text=final.get("footer") or "")
        embed.set_image(url="attachment://find.png")
        return embed

    async def render(self, final: dict | None = None):
        status = final["status"] if final else "Open a box"
        png = await asyncio.to_thread(build_image, self.cells, self.opened, self.theme, self.images, status, self.picks_left(), bool(final), self.layout_text)
        return self.make_embed(final), discord.File(io.BytesIO(png), filename="find.png")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your run. Start your own with /{GROUP} club!", ephemeral=True)
            return False
        return True

    # ---- playing
    def make_open(self, index: int):
        async def pressed(interaction: discord.Interaction):
            await self.open_box(interaction, index)

        return pressed

    async def open_box(self, interaction: discord.Interaction, index: int):
        async with self.lock:
            if self.finished or index in self.opened:
                await interaction.response.defer()
                return
            self.opened.append(index)
            if self.cells[index]["kind"] == BOMB:
                await self.finish(interaction, "bomb")
            elif self.picks_left() == 0:
                await self.finish(interaction, "done")
            else:
                self.sync_buttons()
                await interaction.response.defer()
                embed, file = await self.render()
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def finish(self, interaction, how: str):
        """End the run. how: bomb, done (all picks used) or auto (nobody pressed anything for a while). The caller holds the lock."""
        self.finished = True
        self.stop()
        won = self.found()
        self.sync_buttons(over=True)
        results: list = []
        if interaction is not None and not interaction.response.is_done():
            await interaction.response.defer()  # giving the clubs and drawing the picture can take a moment
        if how == "bomb":
            lost = won_lines(won)
            text = "You opened the 💣 **bomb**!\n" + ("You lose everything this run found:\n" + "\n".join(lost) if lost else "You hadn't found anything yet, so there's nothing to lose.")
            final = {"title": "💣 Find a club - bomb!", "text": text, "color": CORE.RED, "status": "Bomb!", "footer": f"{len(self.opened)} box{'es' if len(self.opened) != 1 else ''} opened"}
        else:
            if won:
                results = await CORE.rc_give_prizes(self.user_id, [CORE.RolledClub(cell["club"], cell["tier"]) for cell in won])
            lines = CORE.rc_result_lines(results)
            intro = {"done": "🎉 That was your last pick!", "auto": "⌛ Nobody pressed anything for a while, so the run ended."}[how]
            text = intro + ("\n\n**You found:**\n" + "\n".join(lines) if lines else "\n\nYou didn't find a club this time.")
            final = {"title": "📦 Find a club - done", "text": text, "color": CORE.GREEN if won else CORE.ORANGE, "status": "Run over", "footer": f"{len(won)} club{'s' if len(won) != 1 else ''} found"}
        ACTIVE.discard(self.user_id)
        await count_run(self.user_id)
        try:
            embed, file = await self.render(final)
            if interaction is not None:
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
            elif self.message is not None:
                await self.message.edit(embed=embed, attachments=[file], view=self)
        except Exception:
            log.warning("Could not show the end of a Find run", exc_info=True)
        if how != "bomb" and won:
            xp = sum(int(result.get("xp", 0) or 0) for _prize, result in results)
            event = {"kind": "find", "found": len(won), "prismatic": any(cell["tier"] == "prismatic" for cell in won)}
            if xp:
                event["xp"] = xp
            await CORE.fire_quest(self.user_id, event, interaction)

    async def on_timeout(self):
        async with self.lock:
            if not self.finished:
                await self.finish(None, "auto")


async def start_run(interaction: discord.Interaction):
    """/find club: take today's run, deal the board and post it."""
    s = await load_settings()
    uid = interaction.user.id
    if not s["enabled"]:
        await interaction.response.send_message("/find is switched off right now.", ephemeral=True)
        return
    if uid in ACTIVE:
        await interaction.response.send_message("You already have a board open. Finish that one first!", ephemeral=True)
        return
    ACTIVE.add(uid)
    started = False
    before: dict = {}
    try:
        error, before = await begin(uid)
        if error:
            ACTIVE.discard(uid)
            await interaction.response.send_message(error, ephemeral=True)
            return
        started = True
        await interaction.response.defer()
        cells = await deal(s)
        if not cells:
            raise RuntimeError("no clubs to put on the board")
        images = await asyncio.to_thread(read_images, cells)
        player, _ = await Player.objects.aget_or_create(discord_id=uid)
        view = FindView(uid, cells, images, CORE.get_theme(player.extra_data), s)
        embed, file = await view.render()
        view.message = await interaction.followup.send(embed=embed, file=file, view=view, wait=True)
    except Exception:
        log.exception("Could not start a Find run")
        ACTIVE.discard(uid)
        if started:
            try:
                await set_state(uid, before)
            except Exception:
                log.exception("Could not undo a Find run that failed to start")
        try:
            text = "Something went wrong starting your run, so it didn't count. Try again!"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except Exception:
            log.warning("Could not tell the player a Find run failed", exc_info=True)


class FindGroup(commands.GroupCog, name=GROUP):
    """Find: open boxes to find clubs, but don't open the bomb!"""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="club", description="Open boxes to find clubs, but a bomb loses it all. Once a day")
    async def club(self, interaction: discord.Interaction):
        await start_run(interaction)


async def setup(bot):
    await bot.add_cog(FindGroup(bot))
