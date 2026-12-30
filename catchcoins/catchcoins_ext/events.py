"""/events list: the events the bot can run and whether each one is on right now.

This file sits next to __init__.py and reaches the rest of the Clubs Dex through CORE.
To add an event, add one entry to EVENTS: (key, name, what it does, a function that says whether it is active). Active events are shown first.
"""

import asyncio
import io
import logging

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw

from catchcoins.models import SpawnSettings

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

W = 1000
ROW_H, ROW_GAP, HEAD_H, FOOT_H, PAD = 150, 22, 150, 70, 36


async def blood_moon_active() -> bool:
    row = await SpawnSettings.objects.afirst()
    return bool(row and row.blood_moon)


EVENTS = (
    (
        "blood_moon",
        "Blood Moon",
        "Clubs on the sacrifice altar are 3x as likely to turn up (spawns, guess modes, packs, /club find, Marathon, scouting) and appear on a red background.",
        blood_moon_active,
    ),
)


async def event_states() -> list:
    """[(key, name, text, active)] with the active events first. A broken check counts as inactive."""
    rows = []
    for key, name, text, check in EVENTS:
        try:
            active = bool(await check())
        except Exception:
            log.exception("Could not check the %s event", key)
            active = False
        rows.append((key, name, text, active))
    rows.sort(key=lambda row: not row[3])
    return rows


def _wrap(draw, text: str, font, width: int) -> list:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _moon(draw, cx: int, cy: int, r: int, active: bool):
    colour = ((226, 54, 38), (112, 12, 14)) if active else ((120, 120, 128), (60, 60, 66))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour[1])
    draw.ellipse([cx - r + 6, cy - r + 6, cx + r - 14, cy + r - 14], fill=colour[0])
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 214, 190) if active else (150, 150, 158), width=3)


def render_events(rows: list) -> bytes:
    """The events list as a picture on the Dark Void Market background."""
    market = CORE.load_sibling("market")
    count = max(1, len(rows))
    height = HEAD_H + count * (ROW_H + ROW_GAP) + FOOT_H
    base = market.backdrop().convert("RGBA")
    canvas = base.crop((0, 0, min(W, base.width), min(height, base.height)))
    if canvas.size != (W, height):
        canvas = canvas.resize((W, height))
    dr = ImageDraw.Draw(canvas, "RGBA")
    dr.text((PAD, 40), "EVENTS", font=CORE.get_font(62), fill=(240, 228, 210, 255), stroke_width=3, stroke_fill=(30, 0, 4, 255))
    active_count = sum(1 for row in rows if row[3])
    dr.text((W - PAD, 118), f"{active_count} active · {len(rows) - active_count} inactive", font=CORE.get_font(28), fill=(255, 190, 170, 255), anchor="rs", stroke_width=2, stroke_fill=(30, 0, 4, 255))
    name_font, text_font, pill_font = CORE.get_font(40), CORE.get_font(23), CORE.get_font(26)
    y = HEAD_H
    for key, name, text, active in rows:
        panel = Image.new("RGBA", (W - 2 * PAD, ROW_H), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle([0, 0, W - 2 * PAD - 1, ROW_H - 1], radius=24, fill=(18, 8, 12, 214 if active else 190))
        canvas.alpha_composite(panel, (PAD, y))
        dr.rounded_rectangle([PAD, y, W - PAD, y + ROW_H], radius=24, outline=(214, 60, 64, 255) if active else (96, 70, 74, 255), width=4 if active else 3)
        _moon(dr, PAD + 70, y + ROW_H // 2, 42, active)
        dr.text((PAD + 140, y + 16), name, font=name_font, fill=(250, 244, 236, 255) if active else (190, 180, 180, 255), stroke_width=2, stroke_fill=(0, 0, 0, 230))
        for number, line in enumerate(_wrap(dr, text, text_font, W - 2 * PAD - 140 - 210)[:4]):
            dr.text((PAD + 140, y + 66 + number * 28), line, font=text_font, fill=(235, 205, 205, 255) if active else (160, 148, 150, 255))
        label = "ACTIVE" if active else "INACTIVE"
        pill_w = dr.textlength(label, font=pill_font) + 44
        px1 = W - PAD - 22
        dr.rounded_rectangle([px1 - pill_w, y + 18, px1, y + 62], radius=20, fill=(24, 96, 52, 245) if active else (50, 44, 48, 245), outline=(110, 230, 150, 255) if active else (120, 110, 114, 255), width=3)
        dr.text((px1 - pill_w / 2, y + 40), label, font=pill_font, fill=(220, 255, 230, 255) if active else (170, 160, 164, 255), anchor="mm")
        y += ROW_H + ROW_GAP
    dr.text((W // 2, height - 34), "More events will be added here" if len(rows) < 3 else "Events are switched on and off by the bot's admins", font=CORE.get_font(24), fill=(255, 200, 180, 255), anchor="mm", stroke_width=2, stroke_fill=(20, 0, 4, 255))
    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def events_embed(rows: list, with_image: bool) -> discord.Embed:
    lines = [f"{'🟢 **ACTIVE**' if active else '⚫ **INACTIVE**'} · **{name}**\n{text}" for _key, name, text, active in rows]
    embed = discord.Embed(title="🩸 Events", description="\n\n".join(lines) or "There are no events.", color=discord.Color.from_rgb(150, 20, 30))
    if with_image:
        embed.set_image(url="attachment://events.png")
    return embed


class EventsGroup(commands.GroupCog, name="events"):
    """See which events are running."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="list", description="See the events and whether each one is active right now")
    async def list_events(self, interaction: discord.Interaction):
        await interaction.response.defer()
        rows = await event_states()
        try:
            data = await asyncio.to_thread(render_events, rows)
        except Exception:
            log.exception("Could not draw the events list")
            await interaction.followup.send(embed=events_embed(rows, False))
            return
        await interaction.followup.send(embed=events_embed(rows, True), file=discord.File(io.BytesIO(data), filename="events.png"))


async def setup(bot):
    await bot.add_cog(EventsGroup(bot))
