"""/events list: the events the bot can run and whether each one is on right now (a plain text embed).

This file sits next to __init__.py and reaches the rest of the Clubs Dex through CORE.
The switches live in the admin panel (Special events). To add an event, add one entry to EVENTS: (key, name, what it does, a function that says whether it is active).
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")


def flag_check(key: str):
    async def check() -> bool:
        flags = await CORE.load_events(force=True)
        return bool(flags.get(key))

    return check


EVENTS = (
    (
        "blood_moon",
        "Blood Moon",
        "Clubs on the sacrifice altar are 3x as likely to turn up and appear on a red background.",
        flag_check("blood_moon"),
    ),
    (
        "blue_hour",
        "Blue Hour",
        "Shiny clubs are 3x as likely to turn up in every command.",
        flag_check("blue_hour"),
    ),
    (
        "singularity_night",
        "Singularity Night",
        "Cosmic, eclipse and supernova clubs are twice as likely to turn up (cosmic 1 in 75, eclipse 1 in 250, supernova 1 in 500).",
        flag_check("singularity_night"),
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


def events_embed(rows: list) -> discord.Embed:
    lines = [f"{'🟢 Active' if active else '⚫ Inactive'} · **{name}**\n{text}" for _key, name, text, active in rows]
    embed = discord.Embed(title="🎉 Events", description="\n\n".join(lines) or "There are no events.", color=discord.Color.from_rgb(150, 20, 30))
    embed.set_footer(text="More events will be added here")
    return embed


class EventsGroup(commands.GroupCog, name="events"):
    """See which events are running."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="list", description="See the events and whether each one is active right now")
    async def list_events(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=events_embed(await event_states()))


async def setup(bot):
    await bot.add_cog(EventsGroup(bot))
