"""/dailydeal: every player gets two daily deals at half price, new every UK day: the top deal (an item from the Club shop or the Derby Clash shop, a few copies) and the
bulk deal underneath (a DIFFERENT item, lots of copies). Each one is its own purchase.

This file sits next to __init__.py. It reaches the rest of the Clubs Dex through CORE.

How it works
- Each item is picked from the items on sale in either shop, by a random generator seeded with the player's id and the UK date, so it is the same all day and
  different for everyone. If an item can't be bought any more during the day (it was hidden in the admin panel, or you now own all there is to find) another one
  is dealt for that deal, as long as that deal hasn't been bought yet.
- Top deal: half of the full price, and the full price is at least MIN_FULL (2,000), so the deal is at least 1,000. An item under 2,000 comes as several copies
  (a 500 club pack comes as 4 packs for 1,000).
- Bulk deal: another item (never the top one), full price at least BULK_FULL (10,000), so the deal is at least 5,000, and always at least twice as many copies as
  the top deal would have. Only items you can hold in lots with room for all of them are picked for it: not tokens, the charm slot, a league fragment or the
  Gold Lottery Ticket, and not a chest with fewer than that many attacks left to find.
- The live prices are used (the admin panel's prices and sales). One purchase of each deal a day, then it shows as sold out until UK midnight.
- In the pool: the club packs, the shiny/prismatic/cosmic packs, the chests, the Blood Moon Chest, the shard box, the tokens, the extra charm slot, the Odyssey
  Charm, the arena skin, the League Fragment and the Gold Lottery Ticket (a deal-only item: it is no longer sold in the shop).
- A League Fragment counts towards the shop's weekly limit and gives a random logo fragment you don't have yet, straight away (it never stores in the inventory).
- Left out: the XP Boost, the Penalty Pass, every Season energy item, the Streak Revive Token, the Quest Reroll, the Cooldown Token and the items that can't be bought.
- The message is public (anyone in the channel sees it), but only its owner can press Buy; the purchase confirmation is only shown to the buyer.
- Saved in the player's extra_data under catchcoins_dailydeal: {"day": UK date, "key": top item, "bulk_key": bulk item, "bought": top deal bought, "bulk_bought": bulk deal bought}.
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
MIN_FULL = 2000  # the full price of the top deal is at least this (so half of it is at least MIN_DEAL)
MIN_DEAL = MIN_FULL // 2
BULK_FULL = 10000  # the full price of the bulk deal is at least this (so half of it is at least 5,000)
EXCLUDED = ("xp_boost", "penalty_pass", "energy_refill", "energy_pack", "big_energy_pack", "streak_revive", "quest_reroll", "spotlight_token", "cooldown_token", "income_token")
DEAL_ONLY = ("gold_ticket",)  # not sold in the shop any more, but dealt here
NO_BULK = ("gold_ticket", "family_fragment")  # never the bulk deal (a fragment is one at a time and counts towards a weekly limit)
FRAGMENT = "family_fragment"
IDLE_SECONDS = 300
WHICH = ("top", "bulk")


def copies_for(price: int) -> int:
    """How many copies make the full price of the top deal at least MIN_FULL."""
    price = max(1, int(price))
    return max(1, -(-MIN_FULL // price))


def deal_prices(price: int) -> tuple:
    """(copies, full price, deal price) of the top deal for an item that costs `price` each."""
    qty = copies_for(price)
    full = int(price) * qty
    return qty, full, full // 2


def bulk_prices(price: int) -> tuple:
    """(copies, full price, deal price) of the bulk deal: the full price is at least BULK_FULL and there are at least twice as many copies as in the top deal."""
    price = max(1, int(price))
    qty = max(-(-BULK_FULL // price), copies_for(price) * 2)
    full = price * qty
    return qty, full, full // 2


def prices_for(which: str, price: int) -> tuple:
    return deal_prices(price) if which == "top" else bulk_prices(price)


async def live_items() -> dict:
    """{key: item} of everything dealt right now (admin panel changes applied): the Club shop and the Derby Clash shop, minus the left out items."""
    out = {}
    for shop in ("club", "derby"):
        try:
            catalog = await CORE.load_shop_catalog(shop)
        except Exception:
            log.exception("Could not load the %s shop for the daily deal", shop)
            continue
        for key, item in catalog.items():
            if key in EXCLUDED or item.get("unavailable") or item.get("instant") or item.get("run_mode"):
                continue
            if item.get("noshop") and key not in DEAL_ONLY:
                continue
            if item.get("limit_week") and key != FRAGMENT:
                continue
            if int(item.get("price") or 0) <= 0:
                continue
            out[key] = item
    for key in DEAL_ONLY:  # not in any shop's list (never sold there), but dealt here
        base = CORE.SHOP_ITEMS.get(key)
        if key not in out and base is not None and int(base.get("price") or 0) > 0 and not base.get("unavailable"):
            out[key] = dict(base)
    return out


async def deal_caps(extra_data) -> dict:
    """The room in this player's account for each item: the Derby Clash caps, plus how many League fragments they can still buy and get."""
    caps = dict(await CORE.derby_caps(extra_data))
    try:
        owned = CORE.get_fragments(extra_data)
        logos = await CORE.load_logos()
        missing = sum(1 for logo in logos for n in range(CORE.FRAGMENT_COUNT) if n not in owned.get(logo.id, []))
        caps[FRAGMENT] = min(CORE.fragment_shop_left(extra_data), missing)
    except Exception:
        log.exception("Could not count the League fragments for the daily deal")
        caps[FRAGMENT] = 0
    return caps


def can_receive(key: str, item: dict, qty: int, extra_data, caps: dict) -> bool:
    """Is there room for `qty` of this item in this player's account (something left for a chest to find, a skin to unlock, the second charm slot not owned yet...)?"""
    inventory = CORE.get_inventory(extra_data)
    if key == FRAGMENT:
        return caps.get(key, 0) >= qty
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


def top_qty(item: dict) -> int:
    return deal_prices(item["price"])[0]


def bulk_qty(item: dict) -> int:
    return bulk_prices(item["price"])[0]


def can_deal(item: dict, key: str, extra_data, caps: dict) -> bool:
    return can_receive(key, item, top_qty(item), extra_data, caps)


def can_bulk(item: dict, key: str, extra_data, caps: dict) -> bool:
    """The bulk deal needs an item that can be held in lots, with room for all of it."""
    return key not in NO_BULK and can_receive(key, item, bulk_qty(item), extra_data, caps)


def slot_key(deal: dict, which: str):
    """The item of the top deal or of the bulk deal (the bulk one is None when nothing could be dealt for it)."""
    return deal["key"] if which == "top" else deal.get("bulk_key")


def slot_item(deal: dict, which: str, items: dict) -> dict:
    key = slot_key(deal, which)
    if key is None:
        return {}
    return items.get(key) or CORE.SHOP_ITEMS.get(key, {})


def availability(deal: dict, items: dict, extra_data, caps: dict) -> dict:
    """{"top": bool, "bulk": bool}: which of the two deals can be bought right now (not bought yet, and there is room for it)."""
    out = {"top": False, "bulk": False}
    key, bulk_key = deal["key"], deal.get("bulk_key")
    if key in items:
        out["top"] = (not deal["bought"]) and can_deal(items[key], key, extra_data, caps)
    if bulk_key is not None and bulk_key in items:
        out["bulk"] = (not deal["bulk_bought"]) and can_bulk(items[bulk_key], bulk_key, extra_data, caps)
    return out


def eligible(items: dict, extra_data, caps: dict) -> list:
    return [key for key in sorted(items) if can_deal(items[key], key, extra_data, caps)]


def eligible_bulk(items: dict, extra_data, caps: dict, leave_out=()) -> list:
    return [key for key in sorted(items) if key not in leave_out and can_bulk(items[key], key, extra_data, caps)]


def pick_key(user_id: int, day: str, keys: list, kind: str = "dailydeal"):
    """The item dealt to this player on this UK day (the same all day), or None when there is nothing to deal."""
    if not keys:
        return None
    return random.Random(f"{kind}:{user_id}:{day}").choice(sorted(keys))


def saved_deal(extra_data, day: str) -> dict:
    raw = (extra_data or {}).get(KEY)
    if isinstance(raw, dict) and raw.get("day") == day and isinstance(raw.get("key"), str):
        bulk_key = raw.get("bulk_key") if isinstance(raw.get("bulk_key"), str) else None
        if bulk_key is None and raw.get("bulk_bought"):  # saved by the version where both deals were the same item
            bulk_key = raw["key"]
        return {"day": day, "key": raw["key"], "bulk_key": bulk_key, "bought": bool(raw.get("bought")), "bulk_bought": bool(raw.get("bulk_bought"))}
    return {}


async def todays_deal(user_id: int, extra_data, now=None):
    """(today's deal, the live items) after dealing what is missing. Each deal has its own item (the bulk item is never the top item) that stays all day. A deal's item
    is only replaced when it can't be bought any more AND that deal wasn't bought yet. Returns (deal dict or None, the live items)."""
    day = CORE.uk_today(now)
    items = await live_items()
    caps = await deal_caps(extra_data)
    deal = saved_deal(extra_data, day)
    key, bulk_key = deal.get("key"), deal.get("bulk_key")
    bought, bulk_bought = bool(deal.get("bought")), bool(deal.get("bulk_bought"))
    keep_top = bool(deal) and (bought or (key in items and can_deal(items[key], key, extra_data, caps) and not (bulk_bought and key == bulk_key)))
    if not keep_top:
        bulk_for_top = bulk_key if bulk_bought else None
        key = pick_key(user_id, day, [k for k in eligible(items, extra_data, caps) if k != bulk_for_top])
        bought = False
        if key is None:
            return None, items
    keep_bulk = bulk_key is not None and (bulk_bought or (key != bulk_key and bulk_key in items and can_bulk(items[bulk_key], bulk_key, extra_data, caps)))
    if not keep_bulk:
        bulk_key = pick_key(user_id, day, eligible_bulk(items, extra_data, caps, leave_out=(key,)), "dailydeal-bulk")
        bulk_bought = False
    return {"day": day, "key": key, "bulk_key": bulk_key, "bought": bought, "bulk_bought": bulk_bought}, items


def next_reset(now=None) -> int:
    """UK midnight, as a Discord timestamp."""
    return CORE.load_sibling("bank").next_midnight(now)


def deal_line(which: str, deal: dict, item: dict, avail: dict, name: str) -> str:
    title = "**Deal 1**" if which == "top" else "**Deal 2: bulk**"
    if slot_key(deal, which) is None:
        return f"{title}: nothing to deal for this one today."
    qty, full, price = prices_for(which, item.get("price") or MIN_FULL)
    label = f"{item.get('emoji', '🎁')} **{item.get('name', slot_key(deal, which))}**" + (f" x{qty}" if qty > 1 else "")
    info = f"\n{item['info']}" if item.get("info") else ""
    bought = deal["bought"] if which == "top" else deal["bulk_bought"]
    if bought:
        return f"{title}: {label}\n✅ **Sold out.**"
    if not avail.get(which):
        return f"{title}: {label}{info}\n~~{full:,}~~ **{price:,}** {name}\n⛔ No room for this one in your account right now."
    return f"{title}: {label}{info}\n~~{full:,}~~ **{price:,}** {name} (half price)"


def deal_embed(deal: dict | None, items: dict, money: int, avail: dict | None = None, bought_text: str | None = None) -> discord.Embed:
    name = CORE.money_name()
    embed = discord.Embed(title="🏷️ Your daily deals", color=CORE.GOLD)
    if deal is None:
        embed.description = "There is nothing to deal you today. Come back after UK midnight."
        return embed
    avail = avail or {"top": not deal["bought"], "bulk": not deal["bulk_bought"] and deal.get("bulk_key") is not None}
    lines = [deal_line("top", deal, slot_item(deal, "top", items), avail, name), "", deal_line("bulk", deal, slot_item(deal, "bulk", items), avail, name)]
    if bought_text:
        lines.append(f"\n{bought_text}")
    lines.append(f"\nNew deals <t:{next_reset()}:R>. You have **{money:,}** {name}.")
    embed.description = "\n".join(lines)
    return embed


class DealView(discord.ui.View):
    """The two deals and their Buy buttons. Only the player can press them."""

    def __init__(self, user_id: int, deal: dict | None, items: dict, money: int, avail: dict | None = None):
        super().__init__(timeout=IDLE_SECONDS)
        self.user_id = user_id
        self.deal = deal
        self.items = items
        self.money = money
        self.avail = avail or {"top": deal is not None and not deal["bought"], "bulk": deal is not None and not deal["bulk_bought"] and deal.get("bulk_key") is not None}
        self.origin: discord.Interaction | None = None
        self.bought_text: str | None = None
        self.qty_bought = 0
        self.price_seen = {"top": 0, "bulk": 0}  # the deal prices on the screen: if one changes before Buy is pressed, the player is asked again
        self.shown_key = {"top": None, "bulk": None}
        self.sync()

    def price(self, which: str) -> int:
        if self.deal is None or slot_key(self.deal, which) is None:
            return 0
        item = slot_item(self.deal, which, self.items)
        return prices_for(which, item.get("price") or MIN_FULL)[2]

    def set_seen(self):
        if self.deal is not None:
            self.price_seen = {"top": self.price("top"), "bulk": self.price("bulk")}
            self.shown_key = {"top": slot_key(self.deal, "top"), "bulk": slot_key(self.deal, "bulk")}

    def sync(self):
        for which, button in (("top", self.buy_top), ("bulk", self.buy_bulk)):
            number = "1" if which == "top" else "2"
            if self.deal is None:
                button.disabled, button.label = True, "Nothing today"
            elif slot_key(self.deal, which) is None:
                button.disabled, button.label = True, f"Deal {number}: nothing today"
            elif (self.deal["bought"] if which == "top" else self.deal["bulk_bought"]):
                button.disabled, button.label = True, f"Deal {number}: sold out"
            elif not self.avail.get(which):
                button.disabled, button.label = True, f"Deal {number}: no room"
            else:
                price = self.price(which)
                button.disabled = self.money < price
                button.label = f"Buy deal {number} for {price:,}"

    def embed(self) -> discord.Embed:
        return deal_embed(self.deal, self.items, self.money, self.avail, self.bought_text)

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    async def press(self, interaction: discord.Interaction, which: str):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your deal. Use /dailydeal to see yours.", ephemeral=True)
            return
        error, text, cost, found = await self.purchase(which)
        self.sync()
        await interaction.response.edit_message(embed=self.embed(), view=self)
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        await interaction.followup.send(f"{text}\nSpent {cost:,} {CORE.money_name()}.", ephemeral=True)
        if found is not None:
            await CORE.announce_fragment(found, self.user_id, interaction)
        await CORE.fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)
        key = slot_key(self.deal, which)
        if key in CORE.STORED_PACKS:
            await CORE.fire_quest(self.user_id, {"kind": "buy_pack", "n": self.qty_bought}, interaction)
        elif key in ("lottery_ticket", "gold_ticket"):
            await CORE.fire_quest(self.user_id, {"kind": "buy_ticket", "gold": key == "gold_ticket", "n": self.qty_bought}, interaction)

    @discord.ui.button(label="Buy deal 1", emoji="🏷️", style=discord.ButtonStyle.success, row=0)
    async def buy_top(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.press(interaction, "top")

    @discord.ui.button(label="Buy deal 2", emoji="📦", style=discord.ButtonStyle.primary, row=0)
    async def buy_bulk(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.press(interaction, "bulk")

    async def purchase(self, which: str):
        """Charge half price and give the copies. Returns (error text or None, success text, price, the fragment found or None)."""
        flag = "bought" if which == "top" else "bulk_bought"
        async with CORE.user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            self.money = player.money
            deal, items = await todays_deal(self.user_id, player.extra_data)
            self.items = items
            if deal is None:
                self.deal, self.avail = None, {"top": False, "bulk": False}
                return "There is nothing to deal you today.", None, 0, None
            caps = await deal_caps(player.extra_data)
            self.deal, self.avail = deal, availability(deal, items, player.extra_data, caps)
            key = slot_key(deal, which)
            if key is None:
                return "There is nothing to deal for that one today.", None, 0, None
            if deal[flag]:
                return "You already bought that deal today.", None, 0, None
            item = items.get(key)
            if item is None:
                return "That item isn't for sale right now.", None, 0, None
            qty, _full, cost = prices_for(which, item["price"])
            if self.price_seen.get(which) != cost or self.shown_key.get(which) != key:  # the deal or its price changed since the menu was drawn
                self.set_seen()
                return f"Your deal changed to **{item['name']}** at **{cost:,} {CORE.money_name()}**. Check it and press Buy again.", None, 0, None
            if not (can_receive(key, item, qty, player.extra_data, caps) and (which == "top" or key not in NO_BULK)):
                return f"There isn't room for {qty} x {item['name']} in your account any more (you'd go over a limit), so you weren't charged.", None, 0, None
            try:
                await player.remove_money(cost)
            except ValueError:
                return f"That costs {cost:,} {CORE.money_name()}, and you have {player.money:,}.", None, 0, None
            found = None
            try:
                if key == FRAGMENT:
                    raw = (player.extra_data or {}).get(CORE.QSTATS_KEY)
                    stats = dict(raw) if isinstance(raw, dict) else {}
                    left = CORE.fragment_shop_left(player.extra_data)
                    found = await CORE.grant_fragment(player, stats)
                    if found is None:
                        await player.add_money(cost)
                        return "There are no fragments left for you to get, so you weren't charged.", None, 0, None
                    week, _reset = CORE.quest_week()
                    data = dict(player.extra_data or {})
                    data[CORE.QSTATS_KEY] = stats
                    data[CORE.FRAGMENT_SHOP_KEY] = {"week": week, "bought": CORE.fragment_limit() - left + 1}  # it counts towards the shop's weekly limit
                else:
                    data = dict(player.extra_data or {})
                    inventory = CORE.get_inventory(data)
                    inventory[key] = inventory.get(key, 0) + qty
                    data[CORE.INVENTORY_KEY] = inventory
                    if item.get("buy_limit"):  # a bought token counts towards its limit, like in the shop
                        derby_file = CORE.load_sibling("derby")
                        derby = derby_file.get_derby(data)
                        derby["bought"][key] = derby["bought"].get(key, 0) + qty
                        data[derby_file.DERBY_KEY] = derby
                saved = dict(deal)
                saved[flag] = True
                data[KEY] = saved
                player.extra_data = data
                await player.asave(update_fields=["extra_data"])
                if found is not None and found["coins"]:
                    await player.add_money(found["coins"])
            except Exception:
                log.exception("Could not store the daily deal")
                await player.add_money(cost)
                return "Something went wrong, so you were refunded.", None, 0, None
            self.deal = dict(deal)
            self.deal[flag] = True
            self.money = player.money
            self.qty_bought = qty
            self.avail = availability(self.deal, items, player.extra_data, await deal_caps(player.extra_data))
            self.set_seen()
            self.bought_text = f"✅ You got {qty} x {item['name']} for {cost:,} {CORE.money_name()}."
            what = "a random League Fragment" if key == FRAGMENT else f"**{item['name']}**" + (f" x{qty}" if qty > 1 else "")
            where = "" if key == FRAGMENT else " It's in your inventory (/club inventory)."
            text = f"{item.get('emoji', '🎁')} You bought {what} from today's deal.{where}"
        return None, text, cost, found


async def save_if_new(user_id: int, deal: dict | None):
    """Keep today's dealt items in the player's data, so they can't change during the day when what the player owns does."""
    if deal is None:
        return
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        if saved_deal(player.extra_data, deal["day"]) == deal:
            return
        data = dict(player.extra_data or {})
        data[KEY] = {"day": deal["day"], "key": deal["key"], "bulk_key": deal.get("bulk_key"), "bought": deal["bought"], "bulk_bought": deal["bulk_bought"]}
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])


class DailyDealCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="dailydeal", description="Your daily deals: a random shop item at half price, plus a different bulk deal, new every day")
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
        avail = None
        if deal is not None:
            avail = availability(deal, items, player.extra_data, await deal_caps(player.extra_data))
        view = DealView(interaction.user.id, deal, items, player.money, avail)
        view.set_seen()
        await interaction.response.send_message(embed=view.embed(), view=view, ephemeral=False)
        view.origin = interaction


async def setup(bot):
    await bot.add_cog(DailyDealCog(bot))
