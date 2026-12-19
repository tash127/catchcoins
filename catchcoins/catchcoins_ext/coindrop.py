"""/club coindrop: a Plinko-style coin game.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.
Everything is set by the constants below, so no admin model is needed. The player's state lives in Player.extra_data.
"""

import asyncio
import colorsys
import io
import logging
import math
import random
import time

import discord
from PIL import Image, ImageDraw

from bd_models.models import Player
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

STATE_KEY = "catchcoins_coindrop"  # {"last": epoch seconds of the last drop, "pack_day": UK day of the last jackpot pack, "bet": last bet}
MIN_BET = 500
MAX_BET = 50000
CONFIRM_OVER = 2000  # bets above this ask "are you sure?"
COOLDOWN = 3600  # seconds between drops
JACKPOT_ODDS = 50  # 1 in this many drops is a jackpot drop
ROWS = 6  # peg rows (7 slots)

# slot multipliers from the left edge to the right edge, and how likely the ball is to land in each (out of 1000)
NORMAL_MULTS = (4, 1.8, 0.8, 0.2, 0.8, 1.8, 4)
NORMAL_WEIGHTS = (15, 95, 235, 310, 235, 95, 15)  # 31% middle, 47% next, 19% next, 3% edges: about 90% back
JACKPOT_MULTS = (5, 2, 1.5, 1, 1.5, 2, 5)
JACKPOT_WEIGHTS = (1, 6, 15, 20, 15, 6, 1)  # a ball bouncing freely: about 155% back

# ---- the odds -------------------------------------------------------------------------------------------------------


def roll_drop(rng: random.Random | None = None, jackpot: bool | None = None) -> dict:
    """Decide a drop before it is drawn: {"jackpot", "slot", "dirs" (-1 left / 1 right for each row)}."""
    rng = rng or random
    if jackpot is None:
        jackpot = rng.randrange(JACKPOT_ODDS) == 0
    weights = JACKPOT_WEIGHTS if jackpot else NORMAL_WEIGHTS
    slot = rng.choices(range(len(weights)), weights=weights)[0]
    steps = [1] * slot + [-1] * (ROWS - slot)  # `slot` rights out of the 6 rows lands in that slot
    rng.shuffle(steps)
    return {"jackpot": bool(jackpot), "slot": slot, "dirs": steps}


def multiplier(jackpot: bool, slot: int) -> float:
    return (JACKPOT_MULTS if jackpot else NORMAL_MULTS)[slot]


def payout(bet: int, mult: float) -> int:
    return int(bet * mult)


def fmt_mult(mult: float) -> str:
    return f"x{mult:g}"


# ---- the player's state ---------------------------------------------------------------------------------------------


def get_state(extra_data) -> dict:
    raw = (extra_data or {}).get(STATE_KEY)
    state = {"last": 0.0, "pack_day": "", "bet": MIN_BET}
    if isinstance(raw, dict):
        try:
            state["last"] = float(raw.get("last", 0) or 0)
        except (TypeError, ValueError):
            pass
        state["pack_day"] = str(raw.get("pack_day", "") or "")
        try:
            state["bet"] = min(MAX_BET, max(MIN_BET, int(raw.get("bet", MIN_BET) or MIN_BET)))
        except (TypeError, ValueError):
            pass
    return state


def cooldown_end(state: dict) -> float:
    return state["last"] + COOLDOWN


def cooldown_left(state: dict, now: float | None = None) -> int:
    """Seconds until the next drop (0 when you can drop now)."""
    now = time.time() if now is None else now
    return max(0, int(math.ceil(cooldown_end(state) - now)))


def store_state(player: Player, state: dict):
    data = dict(player.extra_data or {})
    data[STATE_KEY] = {"last": state["last"], "pack_day": state["pack_day"], "bet": state["bet"]}
    player.extra_data = data


def parse_bet(text: str):
    """A bet typed by the player ("2,500", "2500", "5k"). Returns an int, or None when it isn't a number."""
    cleaned = str(text).strip().lower().replace(",", "").replace(" ", "").replace("_", "")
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


# ---- the picture ----------------------------------------------------------------------------------------------------

S = 2  # drawn this many times bigger, then shrunk, so the edges are smooth
W, H = 520, 604
CX, DX, TOP, DY = 260, 62, 120, 56
SLOT_Y = TOP + ROWS * DY + 6
OUT_SCALE = 0.75  # the size of the finished picture
GOOD_DARK, GOOD_LIGHT = (140, 255, 150), (20, 120, 45)
BAD_DARK, BAD_LIGHT = (255, 170, 140), (170, 50, 20)


def _mix(a, b, t):
    return tuple(int(x * (1 - t) + y * t) for x, y in zip(a, b))


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _prism(k, shift):
    r, g, b = colorsys.hsv_to_rgb(((k / 7) + shift) % 1.0, 0.55, 1.0)
    return (int(r * 255), int(g * 255), int(b * 255))


def slot_color(theme: dict, mult: float):
    """The colour of a normal slot, from the player's /club theme."""
    if mult <= 0.2:
        return theme["line"]
    if mult <= 0.8:
        return _mix(theme["slot"], theme["accent"], 0.5)
    if mult <= 1.8:
        return theme["accent"]
    return _mix(theme["accent"], (255, 90, 90), 0.5)


def _text(draw, xy, text, size, color, anchor="ms"):
    draw.text((xy[0] * S, xy[1] * S), text, font=CORE.get_font(int(size * S)), fill=color, anchor=anchor)


def draw_board(theme, bet, jackpot=False, pack=True, ball=None, trail=(), hit=None, result=None, banner=None, glow=0.0, shift=0.0):
    img = Image.new("RGB", (W * S, H * S), theme["bg"])
    d = ImageDraw.Draw(img, "RGBA")
    mults = JACKPOT_MULTS if jackpot else NORMAL_MULTS
    if jackpot:
        title = "JACKPOT DROP"
        font = CORE.get_font(26 * S)
        total = d.textlength(title, font=font)
        x = CX * S - total / 2
        for n, ch in enumerate(title):
            d.text((x, 40 * S), ch, font=font, fill=_prism(n * 0.6, shift), anchor="ls")
            x += d.textlength(ch, font=font)
        sub = f"Bet: {bet:,} {settings.currency_name}" + ("  +  a Prismatic Pack" if pack else "")
        _text(d, (CX, 66), sub, 15, theme["text"])
    else:
        _text(d, (CX, 40), "COIN DROP", 26, theme["accent"])
        _text(d, (CX, 66), f"Bet: {bet:,} {settings.currency_name}", 15, theme["text"])
    d.rectangle([(CX - 14) * S, 76 * S, (CX + 14) * S, 98 * S], fill=theme["line"])
    for r in range(ROWS):
        for j in range(r + 1):
            x, y = CX + (j - r / 2) * DX, TOP + r * DY
            on = hit == (r, j)
            rad = 7 if on else 6
            d.ellipse([(x - rad) * S, (y - rad) * S, (x + rad) * S, (y + rad) * S], fill=theme["accent"] if on else _mix(theme["text"], theme["bg"], 0.25))
    sw = DX - 6
    for k, m in enumerate(mults):
        x = CX + (k - 3) * DX
        col = _prism(k, shift) if jackpot else slot_color(theme, m)
        lit = result == k
        box = [(x - sw / 2) * S, SLOT_Y * S, (x + sw / 2) * S, (SLOT_Y + 64) * S]
        d.rectangle(box, fill=col + (255 if lit else 215,))
        if lit:
            d.rectangle(box, outline=(255, 255, 255, int(255 * (0.4 + 0.4 * glow))), width=4 * S)
        _text(d, (x, SLOT_Y + 38), fmt_mult(m), 17, (20, 20, 30) if _lum(col) > 150 else (255, 255, 255), anchor="ms")
    for i, (tx, ty) in enumerate(trail):
        rad = 6 * (i + 1) / (len(trail) + 1)
        d.ellipse([(tx - rad) * S, (ty - rad) * S, (tx + rad) * S, (ty + rad) * S], fill=(255, 217, 77, int(255 * (0.12 + 0.35 * (i + 1) / len(trail)))))
    if ball:
        bx, by = ball
        d.ellipse([(bx + 2 - 11) * S, (by + 3 - 11) * S, (bx + 2 + 11) * S, (by + 3 + 11) * S], fill=(0, 0, 0, 90))
        d.ellipse([(bx - 11) * S, (by - 11) * S, (bx + 11) * S, (by + 11) * S], fill=(115, 64, 8))
        d.ellipse([(bx - 9.2) * S, (by - 9.2) * S, (bx + 9.2) * S, (by + 9.2) * S], fill=(242, 153, 26))
        d.ellipse([(bx - 7) * S, (by - 7) * S, (bx + 4) * S, (by + 4) * S], fill=(255, 214, 110))
        d.ellipse([(bx - 5) * S, (by - 6) * S, (bx - 1) * S, (by - 2) * S], fill=(255, 250, 200))
    if banner:
        line1, line2, color = banner
        _text(d, (CX, SLOT_Y + 100), line1, 21, color)
        _text(d, (CX, SLOT_Y + 124), line2, 15, theme["text"])
    return img.resize((int(W * OUT_SCALE), int(H * OUT_SCALE)), Image.LANCZOS)


def banner_for(theme, bet, win, mult, jackpot, pack):
    dark = _lum(theme["bg"]) < 128
    name = settings.currency_name
    if jackpot:
        line1 = f"JACKPOT!  {win:,} {name} ({fmt_mult(mult)})"
        line2 = f"+ a Prismatic Pack     {bet:,} -> {win:,}" if pack else f"daily Prismatic Pack already won     {bet:,} -> {win:,}"
        return (line1, line2, (255, 235, 140) if dark else (150, 90, 0))
    if win >= bet:
        color = GOOD_DARK if dark else GOOD_LIGHT
        line1 = f"You won {win:,} {name}!  ({fmt_mult(mult)})"
    else:
        color = BAD_DARK if dark else BAD_LIGHT
        line1 = f"You got {win:,} {name} back  ({fmt_mult(mult)})"
    return (line1, f"{bet:,} -> {win:,}   ({win - bet:+,})", color)


def build_frames(theme, bet, drop, pack=True):
    """The animation: a list of PIL images and how many of the last ones are the held end of the drop."""
    jackpot, dirs, slot = drop["jackpot"], drop["dirs"], drop["slot"]
    frames, trail = [], []

    def shift():
        return len(frames) * 0.02

    def add(point, hit=None):
        frames.append(draw_board(theme, bet, jackpot, pack, ball=point, trail=list(trail[-5:]), hit=hit, shift=shift()))
        trail.append(point)

    for _ in range(3):
        add((CX, 100))
    j, cur = 0, (CX, 100)
    steps = 5
    for r in range(ROWS):
        px, py = CX + (j - r / 2) * DX, TOP + r * DY
        for s in range(1, steps + 1):
            t = s / steps
            add((cur[0] + (px - cur[0]) * t, cur[1] + (py - 16 - cur[1]) * t * t))
        d = dirs[r]
        nx = px + d * DX / 2
        pj = j
        j += 1 if d > 0 else 0
        ny = TOP + (r + 1) * DY - 16 if r + 1 < ROWS else SLOT_Y - 4
        start = (px, py - 16)
        for s in range(1, steps + 1):
            t = s / steps
            add((start[0] + (nx - start[0]) * t, start[1] - 16 * math.sin(math.pi * t) * (1 - t) + (ny - start[1]) * t * t), hit=(r, pj) if s <= 2 else None)
        cur = (nx, ny)
    sx = CX + (slot - 3) * DX
    for s in range(5):
        frames.append(draw_board(theme, bet, jackpot, pack, ball=(sx, SLOT_Y + 13 - 10 * abs(math.cos(s * 0.9)) * (1 - s / 5)), result=slot, glow=0.5, shift=shift()))
    mult = multiplier(jackpot, slot)
    banner = banner_for(theme, bet, payout(bet, mult), mult, jackpot, pack)
    tail = 8
    for i in range(tail):
        frames.append(draw_board(theme, bet, jackpot, pack, ball=(sx, SLOT_Y + 13), result=slot, banner=banner, glow=(math.sin(i / 2) + 1) / 2, shift=shift()))
    return frames, tail


def render_gif(theme, bet, drop, pack=True) -> bytes:
    frames, tail = build_frames(theme, bet, drop, pack)
    pal = [frame.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for frame in frames]
    durations = [45] * (len(frames) - tail) + [90] * tail
    durations[-1] = 4000
    out = io.BytesIO()
    pal[0].save(out, format="GIF", save_all=True, append_images=pal[1:], duration=durations, loop=0, disposal=1)
    return out.getvalue()


# ---- playing --------------------------------------------------------------------------------------------------------


def odds_text() -> str:
    parts = []
    for mult in sorted(set(NORMAL_MULTS)):
        chance = sum(w for m, w in zip(NORMAL_MULTS, NORMAL_WEIGHTS) if m == mult) / sum(NORMAL_WEIGHTS) * 100
        parts.append(f"**{fmt_mult(mult)}** ({chance:g}%)")
    return " • ".join(parts)


def menu_embed(player: Player, state: dict, theme=None) -> discord.Embed:
    name = settings.currency_name
    left = cooldown_left(state)
    lines = [
        "Drop a coin down the board and win the multiplier of the slot it lands in.",
        "",
        f"Slots: {odds_text()}",
        f"About 1 in {JACKPOT_ODDS} drops is a 🌈 **Jackpot Drop**: bigger multipliers (up to **x5**) and a **Prismatic Pack**.",
        "A Prismatic Pack from a jackpot can be won once a day.",
        "",
        f"Bet: **{state['bet']:,}** {name} (from {MIN_BET:,} to {MAX_BET:,})",
        f"💰 Balance: **{player.money:,}** {name}",
    ]
    if left > 0:
        lines.append(f"⏳ Next drop <t:{int(cooldown_end(state))}:R>")
    embed = discord.Embed(title="Coin Drop", description="\n".join(lines), color=discord.Color.from_rgb(*(theme or CORE.get_theme(player.extra_data))["accent"]))
    return embed


async def run_drop(user_id: int, bet: int, rng: random.Random | None = None):
    """Take the bet, decide the drop and pay it. Returns a result dict, or {"error": text}."""
    if not settings.currency_name:
        return {"error": "Currency is not enabled."}
    if bet < MIN_BET or bet > MAX_BET:
        return {"error": f"A bet is from {MIN_BET:,} to {MAX_BET:,} {settings.currency_name}."}
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state = get_state(player.extra_data)
        left = cooldown_left(state)
        if left > 0:
            return {"error": f"You can drop again <t:{int(cooldown_end(state))}:R>."}
        if player.money < bet:
            return {"error": f"You need {bet:,} {settings.currency_name} for that bet, and you have {player.money:,}."}
        drop = roll_drop(rng)
        mult = multiplier(drop["jackpot"], drop["slot"])
        win = payout(bet, mult)
        today = CORE.uk_today()
        pack = bool(drop["jackpot"] and state["pack_day"] != today)
        net = win - bet
        if net > 0:
            await player.add_money(net)
        elif net < 0:
            await player.remove_money(-net)
        state["last"] = time.time()
        state["bet"] = bet
        if pack:
            state["pack_day"] = today
        store_state(player, state)
        if pack:
            data = dict(player.extra_data or {})
            inventory = CORE.get_inventory(data)
            inventory["prismatic_pack"] = inventory.get("prismatic_pack", 0) + 1
            data[CORE.INVENTORY_KEY] = inventory
            player.extra_data = data
        await player.asave(update_fields=["extra_data"])
        return {"drop": drop, "mult": mult, "win": win, "bet": bet, "pack": pack, "jackpot": drop["jackpot"], "player": player, "state": state}


def result_embed(result: dict, theme: dict) -> discord.Embed:
    name = settings.currency_name
    player, state = result["player"], result["state"]
    win, bet = result["win"], result["bet"]
    if result["jackpot"]:
        title = "🌈 JACKPOT DROP!"
        color = discord.Color.from_rgb(*_prism(2, 0.1))
    else:
        title = "Coin Drop"
        color = discord.Color.from_rgb(*theme["accent"])
    lines = [f"Slot **{fmt_mult(result['mult'])}**: **{win:,}** {name} for a **{bet:,}** bet (**{win - bet:+,}**)."]
    if result["jackpot"]:
        if result["pack"]:
            lines.append("🎁 **+1 Prismatic Pack!** Open it from /club inventory.")
        else:
            lines.append("You already won a Prismatic Pack from a jackpot today, so this one pays the multiplier only.")
    lines.append(f"💰 Balance: **{player.money:,}** {name}")
    lines.append(f"⏳ Next drop <t:{int(cooldown_end(state))}:R>")
    embed = discord.Embed(title=title, description="\n".join(lines), color=color)
    embed.set_image(url="attachment://coindrop.gif")
    return embed


class BetModal(discord.ui.Modal, title="Change your bet"):
    amount = discord.ui.TextInput(label=f"Bet ({MIN_BET:,} to {MAX_BET:,})", placeholder="For example 1000 or 2.5k", max_length=12)

    def __init__(self, view: "DropView"):
        super().__init__()
        self.view_ref = view

    async def on_submit(self, interaction: discord.Interaction):
        bet = parse_bet(self.amount.value)
        if bet is None or bet < MIN_BET or bet > MAX_BET:
            await interaction.response.send_message(f"Enter a whole number from {MIN_BET:,} to {MAX_BET:,}.", ephemeral=True)
            return
        await self.view_ref.set_bet(interaction, bet)


class ConfirmView(discord.ui.View):
    def __init__(self, user_id: int, bet: int, back: "DropView"):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.bet = bet
        self.back = back

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your drop.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes, drop it", style=discord.ButtonStyle.success)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.defer()
        await drop_now(interaction, self.user_id, self.bet)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await self.back.refresh(interaction)


class DropView(discord.ui.View):
    """The menu (and the buttons under a finished drop). Both buttons are greyed out while the drop is cooling down."""

    def __init__(self, user_id: int, money: int, state: dict, finished: bool = False):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.money = money
        self.state = state
        self.finished = finished
        self.sync()

    def sync(self):
        waiting = cooldown_left(self.state) > 0
        self.drop_button.label = ("Drop again" if self.finished else "Drop") + f" ({self.state['bet']:,})"
        self.drop_button.disabled = waiting or self.money < self.state["bet"]
        self.bet_button.disabled = waiting and self.finished

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your Coin Drop. Use /club coindrop to play.", ephemeral=True)
            return False
        return True

    async def refresh(self, interaction: discord.Interaction):
        player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
        self.state = get_state(player.extra_data)
        self.money = player.money
        self.finished = False
        view = DropView(self.user_id, self.money, self.state)
        await interaction.response.edit_message(content=None, embed=menu_embed(player, self.state), view=view)

    async def set_bet(self, interaction: discord.Interaction, bet: int):
        async with CORE.user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            state = get_state(player.extra_data)
            state["bet"] = bet
            store_state(player, state)
            await player.asave(update_fields=["extra_data"])
        view = DropView(self.user_id, player.money, state)
        await interaction.response.edit_message(embed=menu_embed(player, state), view=view)

    @discord.ui.button(label="Drop", emoji="🪙", style=discord.ButtonStyle.success)
    async def drop_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        bet = self.state["bet"]
        if bet > CONFIRM_OVER:
            view = ConfirmView(self.user_id, bet, self)
            await interaction.response.edit_message(
                content=f"Drop **{bet:,}** {settings.currency_name}? You could win up to **{payout(bet, 4):,}** (or **{payout(bet, 5):,}** on a jackpot), or get back as little as **{payout(bet, 0.2):,}**.",
                embed=None,
                view=view,
            )
            return
        await interaction.response.defer()
        await drop_now(interaction, self.user_id, bet)

    @discord.ui.button(label="Change bet", style=discord.ButtonStyle.secondary)
    async def bet_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(BetModal(self))


async def drop_now(interaction: discord.Interaction, user_id: int, bet: int):
    """Run a drop for a deferred button press and show the animation."""
    result = await run_drop(user_id, bet)
    if "error" in result:
        await interaction.edit_original_response(content=result["error"], embed=None, view=None)
        return
    player = result["player"]
    theme = CORE.get_theme(player.extra_data)
    try:
        gif = await asyncio.to_thread(render_gif, theme, bet, result["drop"], result["pack"])
        file = discord.File(io.BytesIO(gif), filename="coindrop.gif")
    except Exception:
        log.exception("Could not draw the coin drop")
        file = None
    embed = result_embed(result, theme)
    view = DropView(user_id, player.money, result["state"], finished=True)
    if file is not None:
        await interaction.edit_original_response(content=None, embed=embed, attachments=[file], view=view)
    else:
        embed.set_image(url=None)
        await interaction.edit_original_response(content=None, embed=embed, view=view)


async def start(interaction: discord.Interaction):
    """/club coindrop: the menu."""
    if not settings.currency_name:
        await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
        return
    player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
    state = get_state(player.extra_data)
    view = DropView(interaction.user.id, player.money, state)
    await interaction.response.send_message(embed=menu_embed(player, state), view=view)
