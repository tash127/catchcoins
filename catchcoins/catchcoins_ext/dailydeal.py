"""/dailydeal: every player gets one random item from the Club shop or the Derby Clash shop at half price, a new one every UK day.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

How it works
- The deal is picked from the items on sale in either shop, by a random generator seeded with the player's id and the UK date, so it is the same all day and different for everyone.
  If the item you were dealt can't be bought any more during the day (it was hidden in the admin panel, or you now own all there is to find) another one is dealt.
- It costs half of the full price, and the deal must be worth at least MIN_DEAL (1,000): an item whose full price is under MIN_FULL (2,000) comes as several copies
  (for example a 500 club pack comes as 4 packs for 1,000). The live prices are used (the admin panel's prices and sales).
- One purchase a day, then it shows as sold out until UK midnight. The item goes into the inventory, like a bought one.
- The message is public (anyone in the channel sees it), but only its owner can press Buy; the purchase confirmation is only shown to the buyer.
- Left out: the XP Boost, the Penalty Pass, every Season energy item, the Streak Revive Token, the Odyssey Charm, the League Fragment and the items that can't be bought.
  An arena skin or a chest is only dealt while there is something left for it to give, the extra charm slot only to a player without it, and a token only while the
  player can still buy one.
- Saved in the player's extra_data under catchcoins_dailydeal: {"day": UK date, "key": the item, "bought": True once bought}.
"""

import logging
import random
import discord
from discord import app_commands
from discord.ext import commands

from bd_models.models import Player

CORE = globals()["CORE"]  # put in by the main file before this file runs
log = logging.getLogger("catchcoins")

KEY = "catchcoins_dailydeal"
MIN_FULL = 2000  # the full price of the deal is at least this (so half of it is at least MIN_DEAL)
MIN_DEAL = MIN_FULL // 2
EXCLUDED = ("xp_boost", "penalty_pass", "energy_refill", "energy_pack", "big_energy_pack", "streak_revive", "odyssey_charm", "family_fragment")
IDLE_SECONDS = 300


def copies_for(price: int) -> int:
    """How many copies make the full price at least MIN_FULL."""
    price = max(1, int(price))
    return max(1, -(-MIN_FULL // price))


def deal_prices(price: int) -> tuple:
    """(copies, full price, deal price) for an item that costs `price` each."""
    qty = copies_for(price)
    full = int(price) * qty
    return qty, full, full // 2


async def live_items() -> dict:
    """{key: item} of everything on sale in the Club shop and the Derby Clash shop right now (admin panel changes applied), minus the left out items."""
    out = {}
    for shop in ("club", "derby"):
        try:
            catalog = await CORE.load_shop_catalog(shop)
        except Exception:
            log.exception("Could not load the %s shop for the daily deal", shop)
            continue
        for key, item in catalog.items():
            if key in EXCLUDED or item.get("unavailable") or item.get("noshop") or item.get("instant") or item.get("run_mode") or item.get("limit_week"):
                continue
            if int(item.get("price") or 0) <= 0:
                continue
            out[key] = item
    return out


def can_receive(key: str, item: dict, qty: int, extra_data, caps: dict) -> bool:
    """Is there room for this deal in this player's account (something left for a chest to find, a skin to unlock, the second charm slot not owned yet...)?"""
    inventory = CORE.get_inventory(extra_data)
    if item.get("derby_cap"):
        return caps.get(key, 0) - inventory.get(key, 0) >= qty
    if item.get("buy_limit"):
        bought = CORE.load_sibling("derby").get_derby(extra_data)["bought"].get(key, 0)
        return bought + qty <= item["buy_limit"]
    if item.get("hold_max"):
        if inventory.get(key, 0) + qty > item["hold_max"]:
            return False
        if item.get("derby_once") and CORE.load_sibling("derby").get_derby(extra_data)["charm_slots"] >= 2:
            return False
    return True


def eligible(items: dict, extra_data, caps: dict) -> list:
    out = []
    for key in sorted(items):
        qty = deal_prices(items[key]["price"])[0]
        if can_receive(key, items[key], qty, extra_data, caps):
            out.append(key)
    return out


def pick_key(user_id: int, day: str, keys: list):
    """The item dealt to this player on this UK day (the same all day), or None when there is nothing to deal."""
    if not keys:
        return None
    return random.Random(f"dailydeal:{user_id}:{day}").choice(sorted(keys))


def saved_deal(extra_data, day: str) -> dict:
    raw = (extra_data or {}).get(KEY)
    if isinstance(raw, dict) and raw.get("day") == day and isinstance(raw.get("key"), str):
        return {"day": day, "key": raw["key"], "bought": bool(raw.get("bought"))}
    return {}


async def todays_deal(user_id: int, extra_data, now=None):
    """(the saved deal for today, items) after dealing one if needed. The saved deal keeps its item all day unless it can't be bought any more
    (then another is dealt, with the same seeded choice among what is left). Returns (deal dict or None, the live items)."""
    day = CORE.uk_today(now)
    items = await live_items()
    caps = await CORE.derby_caps(extra_data)
    deal = saved_deal(extra_data, day)
    if deal.get("bought"):
        return deal, items
    if deal and deal["key"] in items and can_receive(deal["key"], items[deal["key"]], deal_prices(items[deal["key"]]["price"])[0], extra_data, caps):
        return deal, items
    key = pick_key(user_id, day, eligible(items, extra_data, caps))
    if key is None:
        return None, items
    return {"day": day, "key": key, "bought": False}, items


def next_reset(now=None) -> int:
    """UK midnight, as a Discord timestamp."""
    return CORE.load_sibling("bank").next_midnight(now)


def deal_embed(deal: dict | None, items: dict, money: int, bought_text: str | None = None) -> discord.Embed:
    name = CORE.money_name()
    embed = discord.Embed(title="🏷️ Your daily deal", color=CORE.GOLD)
    if deal is None:
        embed.description = "There is nothing to deal you today. Come back after UK midnight."
        return embed
    item = items.get(deal["key"]) or CORE.SHOP_ITEMS.get(deal["key"], {})
    qty, full, price = deal_prices(item.get("price") or MIN_FULL)
    label = f"{item.get('emoji', '🎁')} **{item.get('name', deal['key'])}**" + (f" x{qty}" if qty > 1 else "")
    lines = [label, item.get("info", "")]
    if deal["bought"]:
        lines.append("\n✅ **Sold out.** " + (bought_text or "You already bought today's deal."))
    else:
        lines.append(f"\n~~{full:,}~~ **{price:,}** {name} (half price)")
    lines.append(f"\nA new deal <t:{next_reset()}:R>. You have **{money:,}** {name}.")
    embed.description = "\n".join(line for line in lines if line is not None)
    return embed


class DealView(discord.ui.View):
    """The deal and its Buy button. Only the player can press it."""

    def __init__(self, user_id: int, deal: dict | None, items: dict, money: int):
        super().__init__(timeout=IDLE_SECONDS)
        self.user_id = user_id
        self.deal = deal
        self.items = items
        self.money = money
        self.origin: discord.Interaction | None = None
        self.bought_text: str | None = None
        self.qty_bought = 0
        self.price_seen = 0  # the deal price on the screen: if it changes before Buy is pressed, the player is asked again
        self.sync()

    def price(self) -> int:
        if self.deal is None:
            return 0
        item = self.items.get(self.deal["key"]) or {}
        return deal_prices(item.get("price") or MIN_FULL)[2]

    def sync(self):
        button = self.buy_button
        if self.deal is None:
            button.disabled = True
            button.label = "Nothing today"
        elif self.deal["bought"]:
            button.disabled = True
            button.label = "Sold out"
        else:
            price = self.price()
            button.disabled = self.money < price
            button.label = f"Buy for {price:,}"

    def embed(self) -> discord.Embed:
        return deal_embed(self.deal, self.items, self.money, self.bought_text)

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Buy", emoji="🏷️", style=discord.ButtonStyle.success)
    async def buy_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your deal. Use /dailydeal to see yours.", ephemeral=True)
            return
        error, text, cost = await self.purchase()
        self.sync()
        await interaction.response.edit_message(embed=self.embed(), view=self)
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        await interaction.followup.send(f"{text}\nSpent {cost:,} {CORE.money_name()}.", ephemeral=True)
        await CORE.fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)
        if self.deal["key"] in CORE.STORED_PACKS:
            await CORE.fire_quest(self.user_id, {"kind": "buy_pack", "n": self.qty_bought}, interaction)

    async def purchase(self):
        """Charge half price and put the copies in the inventory. Returns (error text or None, success text, price)."""
        error, text, cost = None, None, 0
        async with CORE.user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            self.money = player.money
            deal, items = await todays_deal(self.user_id, player.extra_data)
            self.items = items
            if deal is None:
                self.deal = None
                return "There is nothing to deal you today.", None, 0
            if deal["bought"]:
                self.deal = deal
                return "You already bought today's deal.", None, 0
            key = deal["key"]
            item = items[key]
            qty, _full, cost = deal_prices(item["price"])
            if self.deal is None or self.deal["key"] != key or self.price_seen != cost:  # the deal or its price changed since the menu was drawn
                self.deal = deal
                self.price_seen = cost
                return f"Your deal changed to **{item['name']}** at **{cost:,} {CORE.money_name()}**. Check it and press Buy again.", None, 0
            try:
                await player.remove_money(cost)
            except ValueError:
                self.deal = deal
                return f"That costs {cost:,} {CORE.money_name()}, and you have {player.money:,}.", None, 0
            try:
                data = dict(player.extra_data or {})
                inventory = CORE.get_inventory(data)
                inventory[key] = inventory.get(key, 0) + qty
                data[CORE.INVENTORY_KEY] = inventory
                if item.get("buy_limit"):  # a bought token counts towards its limit, like in the shop
                    derby_file = CORE.load_sibling("derby")
                    derby = derby_file.get_derby(data)
                    derby["bought"][key] = derby["bought"].get(key, 0) + qty
                    data[derby_file.DERBY_KEY] = derby
                data[KEY] = {"day": deal["day"], "key": key, "bought": True}
                player.extra_data = data
                await player.asave(update_fields=["extra_data"])
            except Exception:
                log.exception("Could not store the daily deal")
                await player.add_money(cost)
                self.deal = deal
                return "Something went wrong, so you were refunded.", None, 0
            self.deal = {"day": deal["day"], "key": key, "bought": True}
            self.money = player.money
            self.qty_bought = qty
            self.bought_text = f"You got {qty} x {item['name']} for {cost:,} {CORE.money_name()}."
            text = f"{item.get('emoji', '🎁')} You bought **{item['name']}**" + (f" x{qty}" if qty > 1 else "") + " from today's deal. It's in your inventory (/club inventory)."
        return error, text, cost


async def save_if_new(user_id: int, deal: dict | None):
    """Keep today's dealt item in the player's data, so it can't change during the day when what they own does."""
    if deal is None or deal["bought"]:
        return
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        if saved_deal(player.extra_data, deal["day"]).get("key") == deal["key"]:
            return
        data = dict(player.extra_data or {})
        data[KEY] = {"day": deal["day"], "key": deal["key"], "bought": False}
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])


class DailyDealCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="dailydeal", description="Your daily deal: one random shop item at half price, a new one every day")
    async def dailydeal(self, interaction: discord.Interaction):
        if not CORE.settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        deal, items = await todays_deal(interaction.user.id, player.extra_data)
        try:
            await save_if_new(interaction.user.id, deal)
        except Exception:
            log.exception("Could not save the daily deal")
        view = DealView(interaction.user.id, deal, items, player.money)
        if deal is not None and not deal["bought"]:
            view.price_seen = deal_prices(items[deal["key"]]["price"])[2]
        await interaction.response.send_message(embed=view.embed(), view=view, ephemeral=False)
        view.origin = interaction


async def setup(bot):
    await bot.add_cog(DailyDealCog(bot))
