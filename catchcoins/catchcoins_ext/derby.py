"""Derby Clash: /derbyclash (squads, attacks, managers, matches against the bot or a friend).

This file sits next to __init__.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE
(the main file), and the attacks and battle rules through attacks.py.
"""

import asyncio
import io
import logging
import math
import random
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import discord
from discord import app_commands
from discord.ext import commands
from django.utils import timezone
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from bd_models.models import Player
from catchcoins.models import Club, ClubOwnership, DerbyReward, DerbySettings, Manager
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
A = CORE.load_sibling("attacks")
log = logging.getLogger("catchcoins")

GROUP = "derbyclash"
GRANT_ITEMS = {  # /derbyclash grant: the kinds that hand out a stored item: kind -> (item key, name)
    "box": ("attack_box", "Attack Box"),
    "chest": ("attack_chest", "Attack Chest"),
    "chestplus": ("attack_chest_plus", "Attack Chest Plus"),
    "chestultra": ("attack_chest_ultra", "Ultra Attack Chest"),
    "bloodchest": ("blood_chest", "Blood Moon Chest"),
    "shardbox": ("shard_box", "Manager Shard Box"),
    "atktoken": ("attack_token", "Attack Token"),
    "hptoken": ("hp_token", "HP Token"),
    "charm": ("odyssey_charm", "Odyssey Charm"),
    "charmslot": ("charm_slot", "Extra Charm Slot"),
    "skin": ("arena_skin", "Arena Skin"),
}
DERBY_KEY = "catchcoins_derby"
BOT_ID_BASE = 0  # id of the plain manager that exists when no starter manager is set
DIFFICULTIES = ("easy", "medium", "hard", "extreme")
DIFF_NAME = {"easy": "Easy", "medium": "Medium", "hard": "Hard", "extreme": "Extreme"}
DIFF_EMOJI = {"easy": "🟢", "medium": "🟡", "hard": "🟠", "extreme": "🔴"}
CHEST_PRICE = 2000
SHARD_BOX_PRICE = 3000
DERBY_ITEMS = ("attack_box", "attack_chest", "attack_chest_plus", "attack_chest_ultra", "blood_chest", "shard_box", "attack_token", "hp_token", "odyssey_charm", "charm_slot", "arena_skin")  # stored items this file opens
SANGUE_COOLDOWN_MINUTES = 120  # /sangue play: once every 2 hours
SANGUE_PACKS = 3  # shiny packs: the prize for beating the Dark Void bot (plus a normal copy of each of the 10 altar clubs, not the legacy ones)
SANGUE_SQUAD = 3  # Dark Void clubs needed
HP_TOKEN_HP = 25  # an HP Token adds this much HP to one copy of a club (a club in one version)
TOKEN_BUY_LIMIT = 2  # HP tokens and Attack tokens that can be BOUGHT (gifts don't count)
CHEST_PLUS_ODDS = (("rare", 65), ("legendary", 30), ("ultimate", 5))
CHEST_ULTRA_ODDS = (("legendary", 75), ("ultimate", 25))
CHARM_DUPLICATE_COINS = 1000  # what a charm you already have pays back
ODYSSEY_PRIZE = (5000, [("prismatic_pack", 1), ("shiny_pack", 3)])  # finishing all 5 rounds of an Odyssey
ODYSSEY_COOLDOWN_HOURS = 24
ROULETTE_COOLDOWN_MINUTES = 30
ROULETTE_FRIEND_COOLDOWN_MINUTES = 30
ROULETTE_SQUADS = {  # the bot's squad in Roulette, one entry per club: a version, or "legacy" (a legacy club in its normal version)
    "easy": ("legacy", "normal", "normal"),
    "medium": ("prismatic", "prismatic", "normal"),
    "hard": ("prismatic", "prismatic", "cosmic"),
    "extreme": ("eclipse", "cosmic", "shiny"),
}
STANDARD_SQUADS = {  # the bot's squad in standard matches, one entry per club (see plan_from_kinds)
    "easy": ("legacy", "normal", "normal"),
    "medium": ("legacy-shiny", "prismatic", "cosmic"),  # 150 + 150 + 175 = 475 HP
    "hard": ("legacy-cosmic", "cosmic", "darkvoid"),  # 200 + 175 + 250 = 625 HP
    "extreme": ("legacy-eclipse", "legacy-darkvoid", "cosmic"),  # 325 + 275 + 175 = 775 HP
}
SKIN_ORDER = ("classic", "night", "snow", "sand", "neon", "tidebound", "sunset", "lava", "gold", "cherry", "cage", "colosseum", "autumn", "space", "retro", "cubism", "bergamo", "futsal", "aurora", "sangue")
SKIN_NAMES = {"sangue": "Sangue", "classic": "Classic", "night": "Night Match", "snow": "Snow Pitch", "sand": "Sandy Beach", "neon": "Neon Grid", "tidebound": "Tidebound", "sunset": "Sunset", "lava": "Lava Field", "gold": "Gold Cup", "cherry": "Cherry Blossom", "cage": "Street Cage", "colosseum": "Colosseum", "autumn": "Autumn Park", "space": "Space Station", "retro": "Retro 90s", "cubism": "Cubism", "bergamo": "Bergamo", "futsal": "Futsal Court", "aurora": "Aurora Cave"}
SKIN_EMOJI = {"sangue": "🔴", "classic": "🟩", "night": "🌙", "snow": "❄️", "sand": "🏖️", "neon": "🟣", "tidebound": "🌊", "sunset": "🌅", "lava": "🌋", "gold": "🏆", "cherry": "🌸", "cage": "⛓️", "colosseum": "🏛️", "autumn": "🍂", "space": "🛰️", "retro": "👾", "cubism": "🍌", "bergamo": "⚫", "futsal": "🏀", "aurora": "🌌"}
LIGHT_SKINS = ("snow", "sand", "colosseum", "futsal", "cubism")  # names and BENCH get a dark outline on these
FRIEND_ASK_SECONDS = 60
STARTER_PICK_SECONDS = 60
BOT_PAUSE = 2.0  # seconds the bot "thinks"
MISSED_LIMIT = 3  # turns in a row without a move before it counts as a resign
MIN_ROUNDS_FOR_WIN = 3  # a win by resign or time out only pays when at least this many attacks were made
SHARD_EMOJI = "💠"
CHEST_EMOJI = "⚔️"  # the attack chest from the shop
BOX_EMOJI = "🎁"  # the free first attack box
LOG_LINES = 3

DEFAULT_REWARDS = {  # used when the admin panel has no rows (coins, [(item, amount)])
    "easy": (250, [("club_pack", 1), ("lottery_ticket", 1)]),
    "medium": (500, [("club_pack", 1), ("gold_ticket", 1)]),
    "hard": (750, [("club_pack", 3), ("gold_ticket", 1), ("legacy_pack", 1)]),
    "extreme": (1250, [("club_pack", 3), ("shiny_pack", 1), ("gold_ticket", 1)]),
    "friend_win": (750, [("gold_ticket", 2), ("legacy_pack", 1)]),
    "loss": (100, [("lottery_ticket", 1)]),
}

COOLDOWN_MODES = ("easy", "medium", "hard", "extreme", "friend", "roulette", "roulette_friend", "odyssey", "sangue")  # each one has its own cooldown (roulette and odyssey set their own length)
TIER_ORDER = ("normal", "shiny", "prismatic", "cosmic", "darkvoid", "eclipse", "supernova")
TIER_TEXT = {"normal": "⚪ Normal", "shiny": "💎 Shiny", "prismatic": "🌈 Prismatic", "cosmic": "🌌 Cosmic", "darkvoid": "⛓️ Dark Void", "eclipse": "🌑 Eclipse", "supernova": "🔮 Supernova"}

MATCHES: dict = {}  # user id -> the Match they are in (one match per player)
PENDING: set = set()  # users who are setting up a match (difficulty, challenge) so they can't start two


# ---------------------------------------------------------------------------
# What is stored for a player
# ---------------------------------------------------------------------------


MANAGER_SHARDS = 5  # shards that unlock a manager (the admin panel's default, see Manager.shards_needed)


def blank_derby() -> dict:
    return {
        "squad": [None, None, None],
        "attacks": [],  # attacks owned besides the starters
        "loadouts": {},  # club id (text) -> 4 slots
        "mgr": {"shards": {}, "owned": [], "equipped": None, "lock": MANAGER_SHARDS},
        "stats": {
            "easy": 0, "medium": 0, "hard": 0, "extreme": 0, "friend": 0, "losses": 0,
            "roulette_bot": 0, "roulette_friend": 0,  # wins in /derbyclash roulette
            "damage": 0,  # total damage done (counted from when it was added)
            "odysseys": 0,  # Odysseys finished (all 5 rounds)
            "odyssey_runs": 0,  # Odysseys started
            "streak": 0, "best_streak": 0,  # wins in a row (bot, friend and roulette matches)
        },
        "recent": [],  # the last 5 results, newest first: "W" or "L"
        "uses": {},  # attack key -> times used (counted from when it was added)
        "hp_boost": [],  # "club id:version" copies that got an HP Token
        "atk_tokens": [],  # attack keys that carry an Attack Token
        "bought": {},  # shop item key -> bought for coins (the buy limits)
        "charms": [],  # Odyssey charms owned
        "equipped": [],  # charms equipped (1, or 2 with the extra slot)
        "charm_slots": 1,
        "skins": [],  # arena skins owned besides Classic
        "skin": "classic",
        "odyssey": {"run": None},  # a saved Odyssey run, if one is in progress
        "last": {},  # mode (easy, medium, hard, extreme, friend) -> when the last match of that kind ended (ISO)
        "versions": {},  # club id (text) -> the version (tier) to use in matches; missing = your best
        "sangue": {"owned": [], "loadouts": {}, "squad": [], "wins": 0, "plays": 0},  # /sangue: the red attacks you own, their own loadouts, the 3 Dark Void clubs, results
        "box_given": False,
        "box_opened": False,
    }


def normalise_slots(slots) -> list:
    """A saved loadout as exactly 4 slots: unknown attacks dropped, an ultimate found anywhere but slot 4 (older saves had a 5th slot)
    moves to slot 4 if it is empty (a legendary already there stays), slots 1-3 never empty."""
    saved = [A.RENAMED.get(s, s) for s in list(slots)]
    saved = [s if (s in A.ATTACKS and s not in A.SANGUE_KEYS) else None for s in saved]  # sangue attacks have their own loadouts
    last = A.ULTIMATE_SLOT
    slots = (saved + [None] * A.SLOTS)[: A.SLOTS]
    spare = [s for i, s in enumerate(saved) if s and A.ATTACKS[s].tier == "ultimate" and i != last]
    for i in range(last):
        if slots[i] and A.ATTACKS[slots[i]].tier == "ultimate":
            slots[i] = None
    if slots[last] and A.ATTACKS[slots[last]].tier not in ("legendary", "ultimate"):
        slots[last] = None
    if slots[last] is None and spare:
        slots[last] = spare[0]
    for i in range(3):
        if slots[i] is None:
            slots[i] = next((k for k in A.STARTERS if k not in slots), None)
    return slots


def get_derby(extra_data) -> dict:
    """The player's Derby Clash data, cleaned up so the rest of the code can rely on its shape."""
    raw = (extra_data or {}).get(DERBY_KEY)
    raw = raw if isinstance(raw, dict) else {}
    data = blank_derby()
    squad = raw.get("squad")
    if isinstance(squad, list):
        for i in range(3):
            value = squad[i] if i < len(squad) else None
            data["squad"][i] = value if isinstance(value, int) else None
    owned = raw.get("attacks")
    if isinstance(owned, list):
        owned = [A.RENAMED.get(k, k) for k in owned]
        data["attacks"] = [k for k in dict.fromkeys(owned) if k in A.ATTACKS and A.ATTACKS[k].tier != "starter" and k not in A.SANGUE_KEYS]
    loadouts = raw.get("loadouts")
    if isinstance(loadouts, dict):
        for key, slots in loadouts.items():
            if isinstance(slots, list):
                data["loadouts"][str(key)] = normalise_slots(slots)
    mgr = raw.get("mgr")
    if isinstance(mgr, dict):
        shards = mgr.get("shards")
        if isinstance(shards, dict):
            data["mgr"]["shards"] = {str(k): int(v) for k, v in shards.items() if isinstance(v, int) and v > 0}
        owned_m = mgr.get("owned")
        if isinstance(owned_m, list):
            data["mgr"]["owned"] = [m for m in dict.fromkeys(owned_m) if isinstance(m, int)]
        eq = mgr.get("equipped")
        data["mgr"]["equipped"] = eq if isinstance(eq, int) else None
        if mgr.get("lock") != MANAGER_SHARDS:
            # Managers now need 5 shards: one unlocked with fewer is locked again, with 4 shards towards the 5th
            for m in data["mgr"]["owned"]:
                data["mgr"]["shards"][str(m)] = max(data["mgr"]["shards"].get(str(m), 0), MANAGER_SHARDS - 1)
            if data["mgr"]["equipped"] in data["mgr"]["owned"]:
                data["mgr"]["equipped"] = None
            data["mgr"]["owned"] = []
    stats = raw.get("stats")
    if isinstance(stats, dict):
        for key in data["stats"]:
            if isinstance(stats.get(key), int):
                data["stats"][key] = stats[key]
    recent = raw.get("recent")
    if isinstance(recent, list):
        data["recent"] = [r for r in recent if r in ("W", "L")][:5]
    uses = raw.get("uses")
    if isinstance(uses, dict):
        data["uses"] = {A.RENAMED.get(k, k): int(v) for k, v in uses.items() if A.RENAMED.get(k, k) in A.ATTACKS and isinstance(v, int) and v > 0}
    boost = raw.get("hp_boost")
    if isinstance(boost, list):
        data["hp_boost"] = [b for b in dict.fromkeys(boost) if isinstance(b, str) and split_pick(b)[0] is not None]
    tokens = raw.get("atk_tokens")
    if isinstance(tokens, list):
        data["atk_tokens"] = [k for k in dict.fromkeys(tokens) if k in A.ATTACKS]
    bought = raw.get("bought")
    if isinstance(bought, dict):
        data["bought"] = {str(k): int(v) for k, v in bought.items() if isinstance(v, int) and v > 0}
    charms = raw.get("charms")
    if isinstance(charms, list):
        data["charms"] = [c for c in dict.fromkeys(charms) if c in A.CHARMS]
    slots_now = raw.get("charm_slots")
    data["charm_slots"] = 2 if slots_now == 2 else 1
    equipped = raw.get("equipped")
    if isinstance(equipped, list):
        data["equipped"] = [c for c in dict.fromkeys(equipped) if c in data["charms"]][: data["charm_slots"]]
    skins = raw.get("skins")
    if isinstance(skins, list):
        data["skins"] = [s for s in dict.fromkeys(skins) if s in SKIN_ORDER and s != "classic"]
    skin = raw.get("skin")
    data["skin"] = skin if skin in data["skins"] else "classic"
    ody = raw.get("odyssey")
    if isinstance(ody, dict) and isinstance(ody.get("run"), dict):
        data["odyssey"]["run"] = ody["run"]
    last = raw.get("last")
    if isinstance(last, str):  # older saves had one time for every mode
        data["last"] = {mode: last for mode in COOLDOWN_MODES}
    elif isinstance(last, dict):
        data["last"] = {mode: value for mode, value in last.items() if mode in COOLDOWN_MODES and isinstance(value, str)}
    versions = raw.get("versions")
    if isinstance(versions, dict):
        data["versions"] = {str(k): v for k, v in versions.items() if v in TIER_ORDER}
    sangue = raw.get("sangue")
    if isinstance(sangue, dict):
        owned_s = sangue.get("owned")
        if isinstance(owned_s, list):
            data["sangue"]["owned"] = [k for k in dict.fromkeys(owned_s) if k in A.SANGUE_KEYS]
        loads = sangue.get("loadouts")
        if isinstance(loads, dict):
            data["sangue"]["loadouts"] = {str(k): [x if (x is None or x in A.ATTACKS) else None for x in v][: A.SLOTS] for k, v in loads.items() if isinstance(v, list)}
        squad_s = sangue.get("squad")
        if isinstance(squad_s, list):
            data["sangue"]["squad"] = [c for c in dict.fromkeys(squad_s) if isinstance(c, int)][:SANGUE_SQUAD]
        for key in ("wins", "plays"):
            if isinstance(sangue.get(key), int) and sangue[key] > 0:
                data["sangue"][key] = sangue[key]
    data["box_given"] = bool(raw.get("box_given"))
    if "box_opened" in raw:
        data["box_opened"] = bool(raw["box_opened"])
    else:  # saves from before this flag: they opened it if they own one of the 3 attacks it offers
        data["box_opened"] = data["box_given"] and any(k in data["attacks"] for k in A.BOX_CHOICES)
    return data


def owned_attacks(derby: dict) -> set:
    return set(A.STARTERS) | set(derby["attacks"])


def loadout_for(derby: dict, club_id: int) -> list:
    slots = derby["loadouts"].get(str(club_id))
    return list(slots) if slots else list(A.DEFAULT_LOADOUT)


def own_clean_loadout(derby: dict, club_id: int) -> list:
    """A saved loadout cut down to attacks the player still owns (it always stays valid), before the squad's 1-ultimate rule."""
    owned = owned_attacks(derby)
    slots = [s if s in owned else None for s in loadout_for(derby, club_id)]
    if A.validate_loadout(slots, owned) is not None:
        slots = list(A.DEFAULT_LOADOUT)
    return slots


def squad_ids(derby: dict) -> list:
    return [i for i in derby["squad"] if i is not None]


def clean_loadout(derby: dict, club_id: int) -> list:
    """The attacks a club really uses: its saved loadout, but a whole squad can hold only 1 ultimate.
    If saved loadouts have more, the club that comes first in the squad keeps its ultimate and the later ones have an empty slot 4."""
    slots = own_clean_loadout(derby, club_id)
    ids = squad_ids(derby)
    if club_id in ids and A.has_ultimate(slots):
        for earlier in ids[: ids.index(club_id)]:
            if A.has_ultimate(own_clean_loadout(derby, earlier)):
                slots = [None if (k and A.ATTACKS[k].tier == "ultimate") else k for k in slots]
                break
    return slots


def other_ultimate_club(derby: dict, club_id: int):
    """The id of another squad club that really has an ultimate equipped, or None."""
    for cid in squad_ids(derby):
        if cid != club_id and A.has_ultimate(clean_loadout(derby, cid)):
            return cid
    return None


async def derby_edit(user_id: int, change):
    """Run change(derby, player, extra) with the player locked, then save. change returns whatever you want back."""
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        extra = dict(player.extra_data or {})
        derby = get_derby(extra)
        result = change(derby, player, extra)
        extra[DERBY_KEY] = derby
        player.extra_data = extra
        await player.asave(update_fields=["extra_data"])
        return result


async def load_derby(user_id: int):
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    return player, get_derby(player.extra_data)


async def ensure_started(user_id: int) -> dict:
    """The first time anyone uses /derbyclash they get the free attack box. Returns their Derby Clash data."""
    player, derby = await load_derby(user_id)
    if derby["box_opened"]:
        return derby
    if CORE.get_inventory(player.extra_data).get("attack_box", 0) > 0:  # they have it, just haven't opened it yet
        if not derby["box_given"]:
            def mark_given(d, p, extra):
                d["box_given"] = True

            await derby_edit(user_id, mark_given)
            player, derby = await load_derby(user_id)
        return derby
    await CORE.give_item(user_id, "attack_box", 1)  # never opened and not in the inventory: give it (again)

    def mark(d, p, extra):
        d["box_given"] = True

    await derby_edit(user_id, mark)
    player, derby = await load_derby(user_id)
    return derby


# ---------------------------------------------------------------------------
# Settings and rewards
# ---------------------------------------------------------------------------


async def load_settings():
    """(enabled, cooldown minutes, turn seconds, rewards) from the admin panel, or the defaults."""
    enabled, cooldown, seconds = True, 15, 60
    rewards = {key: (coins, list(items)) for key, (coins, items) in DEFAULT_REWARDS.items()}
    try:
        row = await DerbySettings.objects.afirst()
        if row is not None:
            enabled, cooldown, seconds = row.enabled, row.cooldown_minutes, max(10, row.turn_seconds)
            lines = [line async for line in DerbyReward.objects.filter(config=row).order_by("outcome", "id")]
            if lines:  # the admin panel is in charge: an outcome with no lines pays nothing
                rewards = {key: (0, []) for key in DEFAULT_REWARDS}
                for line in lines:
                    coins, items = rewards.setdefault(line.outcome, (0, []))
                    rewards[line.outcome] = (coins + line.coins, items + ([(line.item, line.item_quantity)] if line.item else []))
    except Exception:
        log.exception("Could not load the Derby Clash settings")
    return enabled, cooldown, seconds, rewards


def reward_text(coins: int, items: list) -> str:
    parts = []
    if coins:
        parts.append(f"{coins} {settings.currency_name}")
    for key, amount in items:
        item = CORE.SHOP_ITEMS.get(key)
        if item:
            name = item["name"].lower()
            parts.append(f"{amount} {name}{'s' if amount != 1 else ''}")
    return ", ".join(parts) if parts else "nothing"


async def pay_reward(user_id: int, coins: int, items: list):
    """Give coins and stored items. Failures are logged and skipped so a match always finishes."""
    if coins:
        try:
            async with CORE.user_lock(user_id):
                player, _ = await Player.objects.aget_or_create(discord_id=user_id)
                await player.add_money(coins)
        except Exception:
            log.exception("Could not pay Derby Clash coins")
    for key, amount in items:
        try:
            await CORE.give_item(user_id, key, amount)
        except Exception:
            log.exception("Could not give a Derby Clash item")


# ---------------------------------------------------------------------------
# Managers
# ---------------------------------------------------------------------------


class Coach:
    """A manager for the game: from the admin panel, or the plain built-in one."""

    def __init__(self, ident, name, hp, atk, needed, row=None, starter=False):
        self.id, self.name, self.hp, self.atk, self.needed, self.row, self.starter = ident, name, hp, atk, needed, row, starter

    def boost_text(self) -> str:
        return f"+{self.hp} HP, +{self.atk} ATK"


def plain_coach() -> Coach:
    return Coach(BOT_ID_BASE, "Rookie coach", 0, 0, 1, None, True)


async def load_coaches() -> list:
    """Every manager: the starter first, then the rest by name. Switched-off managers are kept (players may own them)."""
    rows = [row async for row in Manager.objects.order_by("name")]
    coaches = [Coach(r.id, r.name, r.hp_boost, r.atk_boost, r.shards_needed, r, r.starter) for r in rows]
    if not any(c.starter for c in coaches):
        coaches.insert(0, plain_coach())
    coaches.sort(key=lambda c: (not c.starter, c.name.lower()))
    return coaches


def starter_of(coaches: list) -> Coach:
    return next((c for c in coaches if c.starter), plain_coach())


def owned_coach_ids(derby: dict, coaches: list) -> set:
    return {starter_of(coaches).id} | set(derby["mgr"]["owned"])


def equipped_coach(derby: dict, coaches: list) -> Coach:
    """The manager in charge: the one picked if it is still owned, else the starter."""
    owned = owned_coach_ids(derby, coaches)
    for coach in coaches:
        if coach.id == derby["mgr"]["equipped"] and coach.id in owned:
            return coach
    return starter_of(coaches)


def shards_of(derby: dict, coach: Coach) -> int:
    return derby["mgr"]["shards"].get(str(coach.id), 0)


def missing_shards(derby: dict, coaches: list) -> int:
    """Shards still needed for every enabled manager the player doesn't own yet."""
    owned = owned_coach_ids(derby, coaches)
    total = 0
    for coach in coaches:
        if coach.id in owned or coach.starter or (coach.row is not None and not coach.row.enabled):
            continue
        total += max(0, coach.needed - shards_of(derby, coach))
    return total


def add_shard(derby: dict, coaches: list, rng=random):
    """One random shard for a manager the player doesn't own. Returns (coach, finished him now) or None."""
    owned = owned_coach_ids(derby, coaches)
    pool = [c for c in coaches if c.id not in owned and not c.starter and (c.row is None or c.row.enabled)]
    if not pool:
        return None
    coach = rng.choice(pool)
    count = shards_of(derby, coach) + 1
    derby["mgr"]["shards"][str(coach.id)] = count
    done = count >= coach.needed
    if done:
        derby["mgr"]["owned"].append(coach.id)
        derby["mgr"]["shards"].pop(str(coach.id), None)
    return coach, done


async def shop_caps(extra_data) -> dict:
    """How many chests / boxes are worth holding: one per attack or shard still missing."""
    derby = get_derby(extra_data)
    have = owned_attacks(derby)
    attacks_left = len([k for k in A.CHEST_POOL if k not in have])
    plus_left = len([a for a in A.ATTACK_LIST if a.tier in ("rare", "legendary", "ultimate") and a.key not in have])
    ultra_left = len([a for a in A.ATTACK_LIST if a.tier in ("legendary", "ultimate") and a.key not in have])
    skins_left = len([s for s in SKIN_ORDER if s != "classic" and s not in derby["skins"]])
    charms_left = 99 if len(derby["charms"]) < len(A.CHARM_KEYS) else 0  # no limit, until you own every charm
    try:
        shards_left = missing_shards(derby, await load_coaches())
    except Exception:
        log.exception("Could not count the missing shards")
        shards_left = 0
    blood_left = len([k for k in A.SANGUE_KEYS if k not in derby["sangue"]["owned"]])
    return {"attack_chest": attacks_left, "attack_chest_plus": plus_left, "attack_chest_ultra": ultra_left, "blood_chest": blood_left, "shard_box": shards_left, "arena_skin": skins_left, "odyssey_charm": charms_left}


def coach_picture(coach: Coach, size: int) -> Image.Image:
    """The manager's picture cropped to a square, or a plain silhouette."""
    img = None
    if coach.row is not None and coach.row.image:
        try:
            with coach.row.image.open("rb") as f:
                img = Image.open(io.BytesIO(f.read())).convert("RGB")
        except Exception:
            log.exception("Could not load a manager picture")
    if img is None:
        img = Image.new("RGB", (size, size), (44, 50, 70))
        d = ImageDraw.Draw(img)
        d.ellipse([size * 0.34, size * 0.16, size * 0.66, size * 0.48], fill=(120, 130, 160))
        d.ellipse([size * 0.16, size * 0.55, size * 0.84, size * 1.25], fill=(120, 130, 160))
        return img
    return ImageOps.fit(img, (size, size), Image.LANCZOS, centering=(0.5, 0.3))


def rounded(image: Image.Image, radius: int) -> Image.Image:
    image = image.convert("RGBA")
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, image.width - 1, image.height - 1], radius=radius, fill=255)
    image.putalpha(mask)
    return image


# ---------------------------------------------------------------------------
# Squads
# ---------------------------------------------------------------------------


def family_of(club) -> str:
    """One of the seven families of the ring. Clubs without a family count as 'Other'."""
    name = CORE.family_group(club) or "Other"
    return name if name in A.FAMILY_RING else "Other"


def squad_family_error(clubs) -> str | None:
    counts: dict = {}
    for club in clubs:
        fam = family_of(club)
        counts[fam] = counts.get(fam, 0) + 1
        if counts[fam] > A.MAX_PER_FAMILY:
            label = CORE.NO_FAMILY_TITLE if fam == "Other" else fam
            return f"A squad can have at most {A.MAX_PER_FAMILY} clubs from one family. You picked {counts[fam]} from {label}."
    return None


async def load_owned(user_id: int) -> dict:
    """{club id: ownership row} for every enabled club the player has (with the club and its family loaded)."""
    player = await Player.objects.filter(discord_id=user_id).afirst()
    if player is None:
        return {}
    return {
        row.club_id: row
        async for row in ClubOwnership.objects.filter(player=player, club__enabled=True, club__is_secret=False).select_related("club", "club__family")
    }


def squad_problem(derby: dict, owned: dict) -> str | None:
    """Why the player can't play yet (None when the squad is ready)."""
    ids = derby["squad"]
    if any(i is None for i in ids):
        return f"Pick your 3 clubs first with /{GROUP} loadout."
    if len(set(ids)) != 3:
        return f"Your squad has the same club twice. Fix it with /{GROUP} loadout."
    if any(i not in owned for i in ids):
        return f"One of your squad clubs isn't in your collection any more. Fill the empty slot with /{GROUP} loadout."
    return squad_family_error([owned[i].club for i in ids])


def build_side(name: str, user_id: int, derby: dict, owned: dict, coach: Coach):
    clubs = []
    for cid in derby["squad"]:
        row = owned[cid]
        tier = pick_tier(derby, cid, row)
        clubs.append(
            A.BClub(
                club_id=cid,
                name=row.club.name,
                family=family_of(row.club),
                max_hp=A.base_hp(bool(row.club.is_legacy), tier) + coach.hp + token_hp(derby, cid, tier),
                attacks=clean_loadout(derby, cid),
                tier=tier,
                legacy=bool(row.club.is_legacy),
                kind=CORE.club_kind(row.club, tier),
            )
        )
    owned_now = owned_attacks(derby)
    return A.BSide(name=name, clubs=clubs, user_id=user_id, atk_boost=coach.atk, manager_name=coach.name, attack_tokens=tuple(k for k in derby["atk_tokens"] if k in owned_now))


def token_hp(derby: dict, club_id: int, tier: str) -> int:
    """The HP an HP Token gave this copy of the club (one version of it)."""
    return HP_TOKEN_HP if f"{club_id}:{tier}" in derby["hp_boost"] else 0


def hp_for(club, tier: str) -> int:
    return A.base_hp(bool(club.is_legacy), tier)


def owned_tiers(row) -> list:
    """The versions of a club the player holds a copy of, normal first."""
    others = row.shiny_count + row.prismatic_count + row.cosmic_count + row.eclipse_count + row.supernova_count + row.darkvoid_count  # Dark Void copies aren't normal copies
    have = {
        "normal": row.count - others > 0,
        "shiny": row.shiny_count > 0,
        "prismatic": row.prismatic_count > 0,
        "cosmic": row.cosmic_count > 0,
        "darkvoid": row.darkvoid_count > 0,
        "eclipse": row.eclipse_count > 0,
        "supernova": row.supernova_count > 0,
    }
    return [tier for tier in TIER_ORDER if have[tier]]


def pick_tier(derby: dict, club_id: int, row) -> str:
    """The version used in matches: the one the player picked if they still hold it, else their best."""
    chosen = derby["versions"].get(str(club_id))
    if chosen and chosen in owned_tiers(row):
        return chosen
    return CORE.best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count)


def parse_kind(kind: str) -> tuple:
    """A squad entry as (is legacy, version): "shiny", "legacy" (a legacy club in its normal version) or "legacy-shiny"."""
    if kind == "legacy":
        return True, "normal"
    if kind.startswith("legacy-"):
        return True, kind[len("legacy-"):]
    return False, kind


def plan_from_kinds(kinds, legacy: list, normal: list, rng) -> list:
    """[(club, version)] for a squad of kinds, in the order of the kinds. Without enough legacy clubs a plain club takes the place."""
    parsed = [parse_kind(kind) for kind in kinds]
    old = choose_clubs(legacy, sum(1 for is_old, _ in parsed if is_old), [], rng) if legacy else []
    rest = choose_clubs(normal, len(parsed) - len(old), old, rng)
    plan = []
    for is_old, tier in parsed:
        plan.append(((old if is_old and old else rest).pop(0), tier))
    return plan


def choose_clubs(pool: list, count: int, used: list, rng) -> list:
    """Random clubs, at most 2 from one family (the limit is dropped only if the pool is too small)."""
    pool = [c for c in pool if c.id not in {u.id for u in used}]
    rng.shuffle(pool)
    picked: list = []
    counts: dict = {}
    for u in used:
        counts[family_of(u)] = counts.get(family_of(u), 0) + 1
    for club in pool:
        if len(picked) >= count:
            break
        fam = family_of(club)
        if counts.get(fam, 0) >= A.MAX_PER_FAMILY:
            continue
        picked.append(club)
        counts[fam] = counts.get(fam, 0) + 1
    for club in pool:
        if len(picked) >= count:
            break
        if club not in picked:
            picked.append(club)
    return picked


async def make_bot_side(difficulty: str, rng=None, boss: bool = False, plan_override=None, roulette: bool = False, squad=None):
    """The bot's squad and attacks. Returns (side, {club id: picture bytes}). Raises ValueError with no clubs in the game.
    `boss`: the first club of an Extreme squad (the Dark Void club of the Odyssey boss) holds one ultimate. `plan_override`: a list of (club, tier) to use instead (Training).
    `roulette`: the tougher Roulette squads (Easy: 1 legacy + 2 normal, Medium: 2 prismatic + 1 normal, Hard: 2 prismatic + 1 cosmic, Extreme: 1 eclipse + 1 cosmic + 1 shiny).
    `squad`: a tuple of club kinds to use instead of the standard squad of this difficulty (the Odyssey rounds), see plan_from_kinds."""
    rng = rng or random.Random()
    everyone = [c async for c in Club.objects.filter(enabled=True, is_secret=False).select_related("family")]
    normal = [c for c in everyone if not c.is_legacy] or everyone
    legacy = [c for c in everyone if c.is_legacy]
    if not everyone:
        raise ValueError("There are no clubs in the game yet.")
    if roulette:
        kinds = ROULETTE_SQUADS[difficulty]
    elif squad is not None:
        kinds = squad
    else:
        kinds = STANDARD_SQUADS[difficulty]
    plan = plan_from_kinds(kinds, legacy, normal, rng)
    if plan_override is not None:
        plan = list(plan_override)
    clubs, pictures = [], {}
    for n, (club, tier) in enumerate(plan):
        kit = A.bot_kit(difficulty, rng, boss=boss and n == 0)
        clubs.append(
            A.BClub(
                club_id=club.id,
                name=club.name,
                family=family_of(club),
                max_hp=hp_for(club, tier),
                attacks=kit,
                tier=tier,
                legacy=bool(club.is_legacy),
                kind=CORE.club_kind(club, tier),
            )
        )
        try:
            pictures[club.id] = await asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.exception("Could not read a bot club picture")
            pictures[club.id] = b""
    side = A.BSide(name=f"{DIFF_NAME[difficulty]} bot", clubs=clubs, user_id=None, difficulty=difficulty)
    return side, pictures


async def club_pictures(owned: dict, ids) -> dict:
    out = {}
    for cid in ids:
        try:
            out[cid] = await asyncio.to_thread(CORE.read_image, owned[cid].club)
        except Exception:
            log.exception("Could not read a club picture")
            out[cid] = b""
    return out


# ---------------------------------------------------------------------------
# The pitch picture
# ---------------------------------------------------------------------------

PW, PH = 1280, 720
TILE_W, TILE_H = 142, 154  # a bench club at full size
BENCH_SCALE = 1.0
HP_BOX_ALPHA = 77  # 30% of 255  # how big the bench clubs are drawn
ACTIVE_SCALE = 1.55 / 0.82
GOLD_RGB = (240, 200, 60)
_PITCH_CACHE: dict = {}


PX0, PY0, PX1, PY1 = 24, 96, PW - 24, PH - 32  # the pitch inside the picture


def _lines(d, line, w=4):
    cy = (PY0 + PY1) // 2
    d.rectangle([PX0, PY0, PX1, PY1], outline=line, width=w)
    d.line([(PW / 2, PY0), (PW / 2, PY1)], fill=line, width=w)
    d.ellipse([PW / 2 - 76, cy - 76, PW / 2 + 76, cy + 76], outline=line, width=w)
    d.ellipse([PW / 2 - 6, cy - 6, PW / 2 + 6, cy + 6], fill=line)
    for side in (0, 1):
        x = PX0 if side == 0 else PX1
        sgn = 1 if side == 0 else -1
        d.rectangle([min(x, x + sgn * 120), cy - 152, max(x, x + sgn * 120), cy + 152], outline=line, width=w)
        d.rectangle([min(x, x + sgn * 44), cy - 72, max(x, x + sgn * 44), cy + 72], outline=line, width=w)


def _stripes(d, c1, c2, n=10):
    sw = (PX1 - PX0) / n
    for i in range(n):
        d.rectangle([PX0 + i * sw, PY0, PX0 + (i + 1) * sw, PY1], fill=c1 if i % 2 == 0 else c2)


def _overlay(bg, layer, blur=0):
    if blur:
        layer = layer.filter(ImageFilter.GaussianBlur(blur))
    bg.paste(layer, (0, 0), layer)


def _blank() -> Image.Image:
    return Image.new("RGBA", (PW, PH), (0, 0, 0, 0))


NEW_PLAIN = {  # skin: (stripe 1, stripe 2, line colour) for the plain fallback pitch of the newer skins
    "colosseum": ((214, 178, 122), (206, 170, 116), (246, 238, 220)),
    "autumn": ((58, 112, 54), (64, 120, 58), (240, 232, 210)),
    "space": ((26, 34, 54), (30, 40, 62), (90, 230, 255)),
    "retro": ((30, 30, 78), (36, 36, 90), (250, 250, 246)),
    "cubism": ((222, 168, 44), (214, 160, 40), (250, 250, 246)),
    "bergamo": ((14, 40, 96), (18, 22, 36), (240, 244, 250)),
    "futsal": ((212, 164, 98), (204, 156, 90), (250, 250, 246)),
    "aurora": ((70, 120, 160), (76, 128, 170), (230, 250, 255)),
}


def draw_skin_plain(skin: str) -> Image.Image:
    """The plain empty pitch in one arena skin (the detail is added by skins.py)."""
    rng = random.Random(7)  # the same dots every time
    bg = Image.new("RGB", (PW, PH), (20, 24, 34))
    d = ImageDraw.Draw(bg)
    if skin == "sangue":
        _stripes(d, (34, 10, 16), (42, 12, 20))
        _lines(d, (226, 104, 104), 4)
    elif skin == "night":
        _stripes(d, (14, 62, 44), (17, 70, 50))
        _lines(d, (170, 205, 235))
        vg = _blank()
        ImageDraw.Draw(vg).rectangle([PX0, PY0, PX1, PY1], fill=(0, 6, 30, 120))
        _overlay(bg, vg.filter(ImageFilter.GaussianBlur(2)))
        for cx in (PX0 + 40, PX1 - 40):
            gl = _blank()
            ImageDraw.Draw(gl).ellipse([cx - 190, PY0 - 150, cx + 190, PY0 + 190], fill=(255, 245, 200, 110))
            _overlay(bg, gl, 60)
        d = ImageDraw.Draw(bg)
        for cx in (PX0 + 40, PX1 - 40):
            for k in range(3):
                d.ellipse([cx - 40 + k * 26, PY0 - 36, cx - 28 + k * 26, PY0 - 24], fill=(255, 250, 225))
    elif skin == "snow":
        _stripes(d, (214, 232, 244), (224, 240, 250))
        _lines(d, (120, 160, 195))
        sn = _blank()
        sd = ImageDraw.Draw(sn)
        for _ in range(420):
            x, y, r = rng.randint(PX0, PX1), rng.randint(PY0, PY1), rng.choice((2, 2, 3, 4))
            sd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 235))
        _overlay(bg, sn)
    elif skin == "sand":
        _stripes(d, (226, 196, 128), (233, 205, 140))
        _lines(d, (122, 84, 44))
        sd = _blank()
        dd = ImageDraw.Draw(sd)
        for _ in range(900):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1)
            dd.ellipse([x - 1, y - 1, x + 1, y + 1], fill=rng.choice(((150, 108, 60, 150), (255, 236, 180, 170))))
        _overlay(bg, sd)
    elif skin == "neon":
        _stripes(d, (12, 10, 24), (16, 14, 32))
        gl = _blank()
        gd = ImageDraw.Draw(gl)
        for x in range(PX0, PX1, 48):
            gd.line([(x, PY0), (x, PY1)], fill=(120, 60, 220, 40), width=1)
        for y in range(PY0, PY1, 48):
            gd.line([(PX0, y), (PX1, y)], fill=(120, 60, 220, 40), width=1)
        _overlay(bg, gl)
        glow = _blank()
        _lines(ImageDraw.Draw(glow), (255, 40, 190, 255), 6)
        _overlay(bg, glow, 8)
        d = ImageDraw.Draw(bg)
        _lines(d, (255, 120, 220), 3)
        glow = _blank()
        ImageDraw.Draw(glow).line([(PW / 2, PY0), (PW / 2, PY1)], fill=(40, 230, 255, 255), width=6)
        _overlay(bg, glow, 8)
        d = ImageDraw.Draw(bg)
        d.line([(PW / 2, PY0), (PW / 2, PY1)], fill=(190, 250, 255), width=3)
    elif skin == "tidebound":
        _stripes(d, (14, 70, 140), (18, 82, 156))
        wl = _blank()
        wd = ImageDraw.Draw(wl)
        for row, y in enumerate(range(PY0 + 24, PY1, 40)):
            pts = [(x, y + 7 * math.sin((x + row * 47) / 38.0)) for x in range(PX0, PX1, 6)]
            wd.line(pts, fill=(150, 220, 250, 120), width=3)
        _overlay(bg, wl)
        d = ImageDraw.Draw(bg)
        _lines(d, (206, 244, 252))
    elif skin == "sunset":
        _stripes(d, (236, 130, 70), (242, 142, 80))
        gr = _blank()
        gd = ImageDraw.Draw(gr)
        for y in range(PY0, PY1):
            t = (y - PY0) / (PY1 - PY0)
            gd.line([(PX0, y), (PX1, y)], fill=(int(190 - 90 * t), int(60 + 10 * t), int(150 + 20 * t), int(40 + 130 * t)))
        _overlay(bg, gr)
        d = ImageDraw.Draw(bg)
        _lines(d, (255, 236, 210))
    elif skin == "lava":
        _stripes(d, (34, 28, 30), (42, 34, 36))
        glow = _blank()
        _lines(ImageDraw.Draw(glow), (255, 110, 20, 255), 7)
        _overlay(bg, glow, 7)
        cr = _blank()
        cd = ImageDraw.Draw(cr)
        for _ in range(26):
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1)
            pts = [(x, y)]
            for _ in range(rng.randint(3, 6)):
                x += rng.randint(-28, 28)
                y += rng.randint(-28, 28)
                pts.append((x, max(PY0, y)))  # never up into the header band
            cd.line(pts, fill=(255, 120, 30, 200), width=2)
        _overlay(bg, cr, 1)
        d = ImageDraw.Draw(bg)
        _lines(d, (255, 190, 110), 3)
    elif skin == "gold":
        _stripes(d, (12, 20, 48), (16, 28, 62))
        glow = _blank()
        _lines(ImageDraw.Draw(glow), (255, 200, 60, 255), 6)
        _overlay(bg, glow, 7)
        d = ImageDraw.Draw(bg)
        _lines(d, (246, 214, 110), 4)
        for sx in range(PX0 + 60, PX1, 120):
            for sy in (PY0 + 18, PY1 - 18):
                d.polygon([(sx, sy - 7), (sx + 6, sy), (sx, sy + 7), (sx - 6, sy)], fill=(246, 214, 110))
    elif skin == "cherry":
        _stripes(d, (248, 214, 226), (244, 204, 220))
        _lines(d, (255, 248, 250))
        bl = _blank()
        bd = ImageDraw.Draw(bl)
        for _ in range(70):  # petals on the grass
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1)
            w, h = rng.randint(5, 9), rng.randint(3, 6)
            bd.ellipse([x - w, y - h, x + w, y + h], fill=rng.choice(((255, 170, 200, 200), (255, 192, 214, 210), (240, 140, 180, 190))))
        _overlay(bg, bl)
        d = ImageDraw.Draw(bg)
        for (sx, sy, ex, ey) in ((PX0, PY0 + 26, PX0 + 250, PY0 - 4), (PX1, PY1 - 30, PX1 - 260, PY1 + 2)):  # a blossom branch in two corners
            d.line([(sx, sy), ((sx + ex) / 2, (sy + ey) / 2 + 14), (ex, ey)], fill=(92, 58, 52), width=5)
            for k in range(9):
                t = (k + 1) / 10
                x = sx + (ex - sx) * t + rng.randint(-8, 8)
                y = sy + (ey - sy) * t + 14 * math.sin(t * math.pi) + rng.randint(-10, 10)
                for _ in range(5):
                    ox, oy = x + rng.randint(-7, 7), y + rng.randint(-7, 7)
                    d.ellipse([ox - 5, oy - 5, ox + 5, oy + 5], fill=(255, 176, 206))
                d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 226, 120))
    elif skin == "cage":
        _stripes(d, (46, 48, 54), (52, 54, 61))
        sc = _blank()
        sd = ImageDraw.Draw(sc)
        for _ in range(90):  # scratches on the concrete
            x, y = rng.randint(PX0, PX1), rng.randint(PY0, PY1)
            ln = rng.randint(14, 44)
            sd.line([(x, y), (x + ln, y + rng.randint(-8, 8))], fill=(150, 152, 160, 60), width=1)
        _overlay(bg, sc)
        d = ImageDraw.Draw(bg)
        _lines(d, (240, 150, 30))
        for x in range(PX0, PX1, 14):  # the cage fence: a zig-zag along the top and bottom
            d.line([(x, PY0 - 5), (x + 7, PY0 + 4), (x + 14, PY0 - 5)], fill=(120, 124, 134), width=2)
            d.line([(x, PY1 + 5), (x + 7, PY1 - 4), (x + 14, PY1 + 5)], fill=(120, 124, 134), width=2)
    elif skin in NEW_PLAIN:  # the plain pitch of the newer skins (their own files draw everything, this is only the fallback)
        c1, c2, line = NEW_PLAIN[skin]
        _stripes(d, c1, c2)
        _lines(d, line)
    else:  # classic
        _stripes(d, (34, 120, 56), (38, 130, 62))
        _lines(d, (225, 240, 225))
    return bg


def draw_skin(skin: str) -> Image.Image:
    """The empty pitch in one arena skin, with all its detail. If the detail can't be drawn the plain pitch is used."""
    base = draw_skin_plain(skin)
    try:
        return CORE.load_sibling("skins").draw_detailed(skin, base)
    except Exception:
        log.exception("Could not draw the detail of the %s arena skin", skin)
        return base


def pitch_background(skin: str = "classic") -> Image.Image:
    skin = skin if skin in SKIN_ORDER else "classic"  # Sangue is an arena skin like the others (and /sangue play always uses it)
    if skin not in _PITCH_CACHE:
        _PITCH_CACHE[skin] = draw_skin(skin)
    return _PITCH_CACHE[skin].copy()


def club_tiles(cache: dict, key, data: bytes, kind: str, tier: str, size) -> tuple:
    """(colour tile, grey tile) for a club at a size, kept for the whole match."""
    full = (key, size)
    if full in cache:
        return cache[full]
    tile = CORE.make_tile(data, size, kind, tier, radius=max(10, size[0] // 8)) if data else Image.new("RGBA", size, (60, 64, 80, 255))
    grey = ImageOps.grayscale(tile.convert("RGB"))
    grey = ImageEnhance.Brightness(ImageEnhance.Contrast(grey).enhance(0.55)).enhance(1.25).convert("RGBA")
    grey.putalpha(tile.split()[3])
    cache[full] = (tile, grey)
    return cache[full]


def battery(tile: Image.Image, grey: Image.Image, hp: int, mx: int) -> Image.Image:
    """The club filled with colour from the bottom as far as its HP goes, the rest grey."""
    w, h = tile.size
    frac = max(0.0, min(1.0, hp / max(1, mx)))
    out = grey.copy()
    if frac > 0:
        top = int(h * (1 - frac))
        part = tile.crop((0, top, w, h))
        out.paste(part, (0, top), part)
        if frac < 1:
            colour = (70, 220, 100, 255) if frac > 0.5 else ((250, 200, 50, 255) if frac > 0.25 else (240, 70, 70, 255))
            ImageDraw.Draw(out).line([(4, top), (w - 4, top)], fill=colour, width=4)
    return out


def draw_droplet(image: Image.Image, x: int, y: int, turns: int):
    """A purple drop with the turns left in it: this club is being drained."""
    d = ImageDraw.Draw(image)
    r = 17
    d.polygon([(x, y - r - 11), (x - r + 3, y - 3), (x + r - 3, y - 3)], fill=(150, 70, 220), outline=(255, 255, 255))
    d.ellipse([x - r, y - 6, x + r, y - 6 + 2 * r], fill=(150, 70, 220), outline=(255, 255, 255), width=2)
    d.polygon([(x, y - r - 9), (x - r + 4, y - 3), (x + r - 4, y - 3)], fill=(150, 70, 220))
    d.text((x, y + 11), str(turns), font=CORE.get_font(18), fill=(255, 255, 255), anchor="mm")


def render_pitch(snap: dict, cache: dict) -> bytes:
    """The whole match picture (runs in a thread). `snap` is a plain copy of the battle."""
    skin = snap.get("skin", "classic")
    bg = pitch_background(skin)
    d = ImageDraw.Draw(bg)
    light = skin in LIGHT_SKINS
    outline = {"stroke_width": 3, "stroke_fill": (16, 28, 40)} if light else {}  # names and BENCH stay readable on a pale pitch
    theme = CORE.THEMES[CORE.DEFAULT_THEME]
    f_big, f_mid, f_sm, f_xs = CORE.get_font(34), CORE.get_font(26), CORE.get_font(23), CORE.get_font(19)
    f_hp, f_hp_big = CORE.get_font(26), CORE.get_font(32)
    py0, py1 = 96, PH - 32
    cy = (py0 + py1) // 2
    d.rectangle([0, 0, PW, 86], fill=theme["bg"])
    d.text((PW / 2, 28), snap.get("heading", "DERBY CLASH"), font=f_big, fill=GOLD_RGB, anchor="mm")
    d.text((PW / 2, 64), snap["title"], font=f_sm, fill=theme["text"], anchor="mm")

    def chip(side: dict, x: int, right: bool):
        size = 62
        picture = rounded(side["coach_img"], 12) if side.get("coach_img") is not None else None
        px = x - size if right else x
        if picture is not None:
            bg.paste(picture.resize((size, size), Image.LANCZOS), (px, 12), picture.resize((size, size), Image.LANCZOS))  # no frame on the manager
        else:
            d.rounded_rectangle([px, 12, px + size, 12 + size], radius=12, fill=(36, 42, 62), outline=(90, 100, 130), width=2)
            d.text((px + size / 2, 12 + size / 2), "BOT", font=f_sm, fill=(190, 200, 225), anchor="mm")
        tx = px + size + 14 if not right else px - 14
        anchor = "lm" if not right else "rm"
        name = CORE.fit_text(d, side["name"], f_mid, 330)
        d.text((tx, 30), name, font=f_mid, fill=theme["text"], anchor=anchor)  # no manager line any more: name and total HP, centred on the picture
        d.text((tx, 58), f"HP: {side['hp']} / {side['max']}", font=f_sm, fill=(255, 255, 255), anchor=anchor)

    chip(snap["sides"][0], 24, False)
    chip(snap["sides"][1], PW - 24, True)

    def place(side_index: int, club: dict, cx: int, cyy: int, scale: float, active: bool, images: dict):
        w, h = int(TILE_W * scale), int(TILE_H * scale)
        colour, grey = club_tiles(cache, (side_index, club["id"], club["tier"], club["kind"]), images.get((side_index, club["id"]), b""), club["kind"], club["tier"], (w, h))
        if club["hp"] <= 0:
            tile = grey.copy()
        else:
            tile = battery(colour, grey, club["hp"], club["max"])
        x0, y0 = int(cx - w / 2), int(cyy - h / 2)
        if active and club["hp"] > 0:
            glow = Image.new("RGBA", (w + 80, h + 80), (0, 0, 0, 0))
            ImageDraw.Draw(glow).rounded_rectangle([40, 40, w + 40, h + 40], radius=26, fill=(255, 215, 90, 220))
            glow = glow.filter(ImageFilter.GaussianBlur(18))
            bg.paste(glow, (x0 - 40, y0 - 40), glow)
        bg.paste(tile, (x0, y0), tile)
        frame = snap["sides"][side_index].get("frame") or "none"
        if active and club["hp"] > 0 and frame != "none":  # only a human player's active club has a frame: the one they have equipped
            CORE.draw_frame(bg, (x0, y0, x0 + w, y0 + h), frame, radius=22)
        if club["drain"]:
            draw_droplet(bg, x0 + w - 14, y0 + 26, club["drain"])
        label = "FAINTED" if club["hp"] <= 0 else f"{club['hp']} / {club['max']}"
        colour_text = (230, 120, 120) if club["hp"] <= 0 else (255, 255, 255)
        lw, lh = (200, 48) if active else (w + 4, 40)  # the same dark pill as always, just bigger, with big numbers
        ly = y0 + h + 8
        pill = Image.new("RGBA", bg.size, (0, 0, 0, 0))  # a see-through dark box (30%) so the arena skin shows through
        ImageDraw.Draw(pill).rounded_rectangle([cx - lw / 2, ly, cx + lw / 2, ly + lh], radius=11, fill=(10, 12, 20, HP_BOX_ALPHA), outline=(150, 158, 180, 150), width=2)
        bg.paste(pill, (0, 0), pill)
        d.text((cx, ly + lh / 2), label, font=f_hp_big if active else f_hp, fill=colour_text, anchor="mm", stroke_width=2, stroke_fill=(8, 10, 16))
        name = CORE.fit_text(d, club["name"], f_xs, 170 if not active else 240)
        d.text((cx, y0 - (36 if active else 14)), name, font=f_xs, fill=(235, 245, 235), anchor="mm", **outline)

    images = snap["images"]
    for index, side in enumerate(snap["sides"]):
        sgn = 1 if index == 0 else -1
        base = 0 if index == 0 else PW
        ax, bx = base + sgn * 430, base + sgn * 138
        clubs = side["clubs"]
        active = side["active"]
        if active is not None:
            place(index, clubs[active], ax, cy - 12, ACTIVE_SCALE, True, images)
        bench = [c for i, c in enumerate(clubs) if i != active]
        spots = [cy - 136, cy + 146]
        for club, spot in zip(bench, spots):
            place(index, club, bx, spot, BENCH_SCALE, False, images)
        d.text((bx, py0 + 22), "BENCH", font=f_xs, fill=(210, 230, 210), anchor="mm", **outline)
    out = io.BytesIO()
    bg.save(out, format="PNG")
    return out.getvalue()


# ---------------------------------------------------------------------------
# A match
# ---------------------------------------------------------------------------


def turn_word(n: int) -> str:
    return f"{n} turn{'s' if n != 1 else ''}"


class Match:
    """One running match. A single message is edited after every move."""

    def __init__(self, kind: str, battle, users: list, images: dict, infos: list, difficulty: str, cooldown: int, seconds: int, rewards: dict, channel):
        self.kind = kind  # "bot" or "friend"
        self.battle = battle
        self.users = users  # discord users, None for the bot
        self.images = images  # (side, club id) -> picture bytes
        self.infos = infos  # per side: {"boost": text, "coach_img": Image or None}
        self.difficulty = difficulty
        self.cooldown = cooldown
        self.seconds = seconds
        self.rewards = rewards
        self.channel = channel
        self.message = None
        self.lock = asyncio.Lock()
        self.log: list = []
        self.turn_started = False
        self.timer = None
        self.token = 0
        self.cache: dict = {}
        self.done = False
        self.final: dict | None = None
        self.fallback = None  # the interaction's follow-up, used if the channel can't be written to
        self.roulette = False  # a /derbyclash roulette match: random attacks, its own cooldown
        self.skin = "classic"  # the arena skin of the pitch picture
        self.uses: dict = {}  # side index -> the attacks that player used (for favourite attack)

    # -- who is who ---------------------------------------------------------
    def side_of(self, user_id: int):
        for i, side in enumerate(self.battle.sides):
            if side.user_id == user_id:
                return i
        return None

    def human_sides(self) -> list:
        return [i for i, s in enumerate(self.battle.sides) if not s.is_bot]

    def title(self) -> str:
        sides = self.battle.sides
        name = "Derby Clash Roulette" if self.roulette else "Derby Clash"
        if self.kind == "bot":
            return f"{name} - vs {sides[1].name}"
        return f"{name} - {sides[0].name} vs {sides[1].name}"

    # -- the picture --------------------------------------------------------
    def snapshot(self) -> dict:
        b = self.battle
        sides = []
        for i, s in enumerate(b.sides):
            sides.append(
                {
                    "name": s.name,
                    "boost": (f"Manager: {s.manager_name} ({self.infos[i]['boost']})" if s.manager_name else ""),
                    "coach_img": self.infos[i].get("coach_img"),
                    "frame": self.infos[i].get("frame", "none"),
                    "hp": s.total_hp,
                    "max": s.total_max,
                    "active": s.active,
                    "clubs": [
                        {
                            "id": c.club_id,
                            "name": c.name,
                            "hp": c.hp,
                            "max": c.max_hp,
                            "tier": c.tier,
                            "kind": c.kind,
                            "drain": max((d["turns"] for d in c.drains), default=0),
                        }
                        for c in s.clubs
                    ],
                }
            )
        if b.finished:
            title = "Full time"
        elif b.need_pick:
            title = f"{b.sides[b.need_pick[0]].name} picks the next club"
        else:
            title = f"{b.sides[b.turn].name}'s move"
        return {"title": title, "sides": sides, "images": self.images, "skin": self.skin}

    # -- the message ------------------------------------------------------------
    def attack_text(self, side_index: int) -> str:
        club = self.battle.active_club(side_index)
        lines = []
        for slot, key in enumerate(club.attacks):
            if key is None:
                continue
            a = A.ATTACKS[key]
            wait = club.cd.get(key, 0)
            why = self.battle.blocked_reason(side_index, slot) if wait <= 0 else ""
            if wait > 0:
                lines.append(f"{a.dot} *{a.name}: {a.info}* · ready in {turn_word(wait)}")
            elif why:
                lines.append(f"{a.dot} *{a.name}: {a.info}* · {why}")
            else:
                lines.append(f"{a.dot} **{a.name}**: {a.info}")
        return "\n".join(lines)

    def reward_footer(self) -> str:
        if self.kind == "bot":
            coins, items = self.rewards.get(self.difficulty, (0, []))
            return f"Win: {reward_text(coins, items)}"
        coins, items = self.rewards.get("friend_win", (0, []))
        return f"Winner: {reward_text(coins, items)}"

    def build_embed(self, thinking: bool = False) -> discord.Embed:
        b = self.battle
        parts = []
        if self.log:
            parts.append("\n".join(self.log[-LOG_LINES:]))
        if b.need_pick:
            parts.append(f"**{b.sides[b.need_pick[0]].name}**, pick your next club - {self.seconds} seconds")
        elif not b.finished:
            side = b.sides[b.turn]
            if side.is_bot:
                parts.append(f"🤖 {side.name} is thinking...")
            else:
                parts.append(self.attack_text(b.turn))
                parts.append(f"**{side.name}**, your turn - {self.seconds} seconds")
        embed = discord.Embed(title=self.title(), description="\n\n".join(parts)[:4000], color=CORE.GOLD)
        embed.set_image(url="attachment://pitch.png")
        embed.set_footer(text=self.reward_footer())
        return embed

    def build_view(self):
        if self.done or self.battle.finished:
            return None
        return MatchView(self)

    async def render(self):
        """Redraw the picture and edit the one match message."""
        data = await asyncio.to_thread(render_pitch, self.snapshot(), self.cache)
        file = discord.File(io.BytesIO(data), filename="pitch.png")
        embed = self.build_embed()
        view = self.build_view()
        kwargs = {"embed": embed, "attachments": [file]}
        if view is not None:
            kwargs["view"] = view
        else:
            kwargs["view"] = None
        try:
            if self.message is None:
                send = {"embed": embed, "file": file}
                if view is not None:
                    send["view"] = view
                try:
                    self.message = await self.channel.send(**send)
                except (discord.Forbidden, AttributeError):  # no permission in this channel: use the command's follow-up instead
                    send["file"] = discord.File(io.BytesIO(data), filename="pitch.png")
                    self.message = await self.fallback.send(wait=True, **send)
            else:
                await self.message.edit(**kwargs)
        except discord.HTTPException:
            log.exception("Could not update the Derby Clash match message")

    # -- the flow -------------------------------------------------------------
    def cancel_timer(self):
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        self.timer = None

    def start_timer(self):
        self.cancel_timer()
        self.token += 1
        self.timer = asyncio.create_task(self._expire(self.token))

    async def _expire(self, token: int):
        try:
            await asyncio.sleep(self.seconds)
        except asyncio.CancelledError:
            return
        async with self.lock:
            if self.done or token != self.token:
                return
            self.timer = None
            await self.timed_out()

    async def timed_out(self):
        b = self.battle
        picking = bool(b.need_pick)
        index = b.need_pick[0] if picking else b.turn
        side = b.sides[index]
        side.missed += 1
        if side.missed >= MISSED_LIMIT:
            self.log.extend(b.resign(index, "timeout"))
        elif picking:
            choices = [i for i in side.alive_clubs() if not (side.swapping and i == side.active)] or side.alive_clubs()
            self.log.extend(b.pick(index, random.choice(choices)))
            self.log.append(f"⏱️ {side.name} ran out of time, so a club was sent in.")
        else:
            self.log.extend(b.skip())
            self.turn_started = False
        await self.advance()

    async def advance(self):
        """Play on until it is a human's move (or a human has to pick a club), or the match is over."""
        b = self.battle
        while True:
            if b.finished:
                await self.finish()
                return
            if b.need_pick:
                for i in list(b.need_pick):
                    if b.sides[i].is_bot:
                        self.log.extend(b.pick(i, A.bot_pick_club(b, i, b.rng)))
                if b.need_pick:
                    await self.render()
                    self.start_timer()
                    return
                continue
            if not self.turn_started:
                self.log.extend(b.begin_turn())
                self.turn_started = True
                continue
            side = b.sides[b.turn]
            if side.is_bot:
                await self.render()
                await asyncio.sleep(BOT_PAUSE)
                self.log.extend(b.act(A.bot_choose(b, b.turn, b.rng)))
                self.turn_started = False
                continue
            await self.render()
            self.start_timer()
            return

    # -- what the players press ---------------------------------------------------
    async def on_attack(self, interaction: discord.Interaction, slot: int):
        async with self.lock:
            b = self.battle
            if self.done:
                await interaction.response.send_message("This match is over.", ephemeral=True)
                return
            side = self.side_of(interaction.user.id)
            if side is None:
                await interaction.response.send_message("This isn't your match.", ephemeral=True)
                return
            if b.need_pick or b.turn != side:
                await interaction.response.send_message("It isn't your turn.", ephemeral=True)
                return
            club = b.active_club(side)
            key = club.attacks[slot] if 0 <= slot < len(club.attacks) else None
            if key is None or not b.usable(side, slot):
                reason = b.blocked_reason(side, slot) if key is not None and club.cd.get(key, 0) <= 0 else ""
                await interaction.response.send_message(f"{reason}." if reason else "That attack isn't ready yet.", ephemeral=True)
                return
            if A.ATTACKS[key].double:  # Ambidexterity: pick the two attacks first
                view = ComboView(self, side, slot)
                await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)
                return
            if b.pair_seconds(side, slot):  # Super Sub: the club that just came in may add a second attack
                view = PairView(self, side, slot)
                await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)
                return
            await interaction.response.defer()
            self.cancel_timer()
            b.sides[side].missed = 0
            self.uses.setdefault(side, []).append(key)
            self.log.extend(b.act(slot))
            self.turn_started = False
            await self.advance()

    async def on_combo(self, interaction: discord.Interaction, slot: int, combo: tuple):
        """Ambidexterity with its two chosen attacks."""
        async with self.lock:
            b = self.battle
            side = self.side_of(interaction.user.id)
            if self.done or side is None or b.need_pick or b.turn != side:
                await interaction.response.edit_message(content="It isn't your turn any more.", embed=None, view=None)
                return
            club = b.active_club(side)
            used = [club.attacks[slot]] + [club.attacks[i] for i in combo]
            try:
                events = b.act(slot, combo=combo)
            except ValueError as error:
                await interaction.response.edit_message(content=f"{error}", embed=None, view=None)
                return
            self.uses.setdefault(side, []).extend(used)
            await interaction.response.edit_message(content="Both attacks are on their way!", embed=None, view=None)
            self.cancel_timer()
            b.sides[side].missed = 0
            self.log.extend(events)
            self.turn_started = False
            await self.advance()

    async def on_pair(self, interaction: discord.Interaction, slot: int, second: int | None):
        """Super Sub's club on its first turn: the attack it was given plus a second one (None: just the one)."""
        async with self.lock:
            b = self.battle
            side = self.side_of(interaction.user.id)
            if self.done or side is None or b.need_pick or b.turn != side:
                await interaction.response.edit_message(content="It isn't your turn any more.", embed=None, view=None)
                return
            club = b.active_club(side)
            used = [club.attacks[slot]] + ([club.attacks[second]] if second is not None else [])
            try:
                events = b.act(slot, combo=(slot, second) if second is not None else None)
            except ValueError as error:
                await interaction.response.edit_message(content=f"{error}", embed=None, view=None)
                return
            self.uses.setdefault(side, []).extend(used)
            await interaction.response.edit_message(content="Both attacks are on their way!" if second is not None else "Your attack is on its way!", embed=None, view=None)
            self.cancel_timer()
            b.sides[side].missed = 0
            self.log.extend(events)
            self.turn_started = False
            await self.advance()

    async def on_pick(self, interaction: discord.Interaction, club_index: int):
        async with self.lock:
            b = self.battle
            if self.done:
                await interaction.response.send_message("This match is over.", ephemeral=True)
                return
            side = self.side_of(interaction.user.id)
            if side is None:
                await interaction.response.send_message("This isn't your match.", ephemeral=True)
                return
            if not b.need_pick or b.need_pick[0] != side:
                await interaction.response.send_message("You don't have to pick a club right now.", ephemeral=True)
                return
            try:
                events = b.pick(side, club_index)
            except ValueError:
                await interaction.response.send_message("That club can't be sent in.", ephemeral=True)
                return
            await interaction.response.defer()
            self.cancel_timer()
            b.sides[side].missed = 0
            self.log.extend(events)
            await self.advance()

    async def on_resign(self, interaction: discord.Interaction):
        async with self.lock:
            if self.done:
                await interaction.response.edit_message(content="This match is over.", view=None)
                return
            side = self.side_of(interaction.user.id)
            if side is None:
                await interaction.response.edit_message(content="This isn't your match.", view=None)
                return
            await interaction.response.edit_message(content="You resigned.", view=None)
            self.cancel_timer()
            self.log.extend(self.battle.resign(side, "resign"))
            await self.advance()

    # -- the end -----------------------------------------------------------------
    async def finish(self):
        b = self.battle
        self.done = True
        self.cancel_timer()
        for i in self.human_sides():
            if MATCHES.get(b.sides[i].user_id) is self:
                MATCHES.pop(b.sides[i].user_id, None)
        quick = b.result in ("resign", "timeout")
        now = timezone.now()
        next_time = now + timedelta(minutes=self.cooldown)
        friend = self.kind == "friend"
        last_key = ("roulette_friend" if friend else "roulette") if self.roulette else ("friend" if friend else self.difficulty)  # which cooldown this match starts
        win_key = (("roulette_friend" if friend else "roulette_bot") if self.roulette else last_key)  # which win counter it adds to
        lines = []
        for i in self.human_sides():
            side = b.sides[i]
            won = b.winner == i
            outcome, coins, items = "", 0, []
            if self.kind == "bot":
                if won:
                    outcome = self.difficulty
                elif not quick:
                    outcome = "loss"
            else:
                if won:
                    outcome = "friend_win" if (not quick or b.rounds >= MIN_ROUNDS_FOR_WIN) else ""
                elif not quick:
                    outcome = "loss"
            if outcome:
                coins, items = self.rewards.get(outcome, (0, []))

            def record(d, p, extra, won=won, dealt=b.dealt[i], used=list(self.uses.get(i, []))):
                stats = d["stats"]
                if won:
                    stats[win_key] = stats.get(win_key, 0) + 1
                    stats["streak"] = stats.get("streak", 0) + 1
                    stats["best_streak"] = max(stats.get("best_streak", 0), stats["streak"])
                else:
                    stats["losses"] = stats.get("losses", 0) + 1
                    stats["streak"] = 0  # a loss or a resign
                stats["damage"] = stats.get("damage", 0) + int(dealt)
                d["recent"] = (["W" if won else "L"] + d["recent"])[:5]
                for k in used:
                    d["uses"][k] = d["uses"].get(k, 0) + 1
                d["last"][last_key] = now.isoformat()

            try:
                await derby_edit(side.user_id, record)
            except Exception:
                log.exception("Could not save a Derby Clash result")
            await pay_reward(side.user_id, coins, items)
            if outcome:  # the quests: Derby Clash games that paid (or were lost without leaving) count
                try:
                    await CORE.fire_quest(side.user_id, {"kind": "derby", "mode": ("friend" if friend else self.difficulty), "win": won, "roulette": self.roulette}, channel=self.channel)
                except Exception:
                    log.exception("Could not tell the quests about a Derby Clash game")
            who = f"**{side.name}**"
            if won:
                lines.append(f"🏆 {who} won: {reward_text(coins, items)}" if outcome else f"🏆 {who} won.")
            else:
                if outcome:
                    lines.append(f"{who} lost: {reward_text(coins, items)}")
                else:
                    lines.append(f"{who} lost and gets no reward for leaving the match.")
        if b.winner is not None and self.kind == "bot" and b.sides[b.winner].is_bot:
            headline = f"😔 {b.sides[1].name} wins"
        elif b.winner is not None:
            headline = f"🏆 {b.sides[b.winner].name} wins"
        else:
            headline = "Match over"
        self.final = {
            "headline": headline,
            "lines": lines,
            "next": f"Next {('roulette friend' if friend else 'roulette') if self.roulette else ('friend' if friend else DIFF_NAME[self.difficulty])} match <t:{int(next_time.timestamp())}:R>",
        }
        data = await asyncio.to_thread(render_pitch, self.snapshot(), self.cache)
        embed = discord.Embed(
            title=f"{self.title()}",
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
            log.exception("Could not show the end of a Derby Clash match")


class ComboView(discord.ui.View):
    """Ambidexterity: choose the two attacks to use together (the first any non-ultimate, the second rare or lower)."""

    def __init__(self, match: Match, side: int, slot: int):
        super().__init__(timeout=60)
        self.match, self.side, self.slot = match, side, slot
        self.first: int | None = None
        firsts = [s for s in match.battle.combo_firsts(side, slot) if match.battle.combo_seconds(side, slot, s)]
        self.first_select = discord.ui.Select(placeholder="First attack", options=self.options(firsts), row=0)
        self.first_select.callback = self.first_picked
        self.add_item(self.first_select)
        self.second_select = None

    def options(self, slots: list) -> list:
        club = self.match.battle.active_club(self.side)
        out = []
        for s in slots:
            a = A.ATTACKS[club.attacks[s]]
            out.append(discord.SelectOption(label=a.name, value=str(s), emoji=a.dot, description=a.info[:100], default=(s == self.first and self.second_select is None)))
        return out[:25]

    def make_embed(self) -> discord.Embed:
        text = "Pick two attacks to use together. The second one can be rare or lower. Both go on cooldown."
        if self.first is not None:
            club = self.match.battle.active_club(self.side)
            text = f"First: **{A.ATTACKS[club.attacks[self.first]].name}**. Now pick the second attack."
        return discord.Embed(title="Ambidexterity", description=text, color=CORE.GOLD)

    async def first_picked(self, interaction: discord.Interaction):
        self.first = int(self.first_select.values[0])
        seconds = self.match.battle.combo_seconds(self.side, self.slot, self.first)
        for option in self.first_select.options:
            option.default = option.value == str(self.first)
        if self.second_select is not None:
            self.remove_item(self.second_select)
        self.second_select = discord.ui.Select(placeholder="Second attack (rare or lower)", options=self.options(seconds), row=1)
        self.second_select.callback = self.second_picked
        self.add_item(self.second_select)
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def second_picked(self, interaction: discord.Interaction):
        self.stop()
        await self.match.on_combo(interaction, self.slot, (self.first, int(self.second_select.values[0])))


class PairView(discord.ui.View):
    """Super Sub: the club that just came in may use a second attack together with the one it picked (any attack that can be used alone, but only 1 of the 2 may be legendary or ultimate)."""

    def __init__(self, match: Match, side: int, slot: int):
        super().__init__(timeout=60)
        self.match, self.side, self.slot = match, side, slot
        club = match.battle.active_club(side)
        options = []
        for s in match.battle.pair_seconds(side, slot)[:25]:
            a = A.ATTACKS[club.attacks[s]]
            options.append(discord.SelectOption(label=a.name, value=str(s), emoji=a.dot, description=a.info[:100]))
        self.second_select = discord.ui.Select(placeholder="Second attack", options=options, row=0)
        self.second_select.callback = self.second_picked
        self.add_item(self.second_select)
        self.alone = discord.ui.Button(label="Just this attack", style=discord.ButtonStyle.secondary, row=1)
        self.alone.callback = self.alone_pressed
        self.add_item(self.alone)

    def make_embed(self) -> discord.Embed:
        club = self.match.battle.active_club(self.side)
        text = f"🍀 **{club.name}** just came in: no cooldowns this turn, and it can use 2 attacks together.\nFirst: **{A.ATTACKS[club.attacks[self.slot]].name}**. Pick a second attack, or use just this one. Only 1 of the 2 can be a legendary or ultimate attack."
        return discord.Embed(title="Super Sub", description=text, color=CORE.GOLD)

    async def second_picked(self, interaction: discord.Interaction):
        self.stop()
        await self.match.on_pair(interaction, self.slot, int(self.second_select.values[0]))

    async def alone_pressed(self, interaction: discord.Interaction):
        self.stop()
        await self.match.on_pair(interaction, self.slot, None)


class MatchView(discord.ui.View):
    """The buttons under the match message: the attacks (or the clubs to pick from) and Resign."""

    def __init__(self, match: Match):
        super().__init__(timeout=None)
        self.match = match
        b = match.battle
        if b.need_pick:
            side = b.sides[b.need_pick[0]]
            for i, club in enumerate(side.clubs):
                button = discord.ui.Button(
                    label=f"{club.name} ({club.hp} HP)"[:80],
                    style=discord.ButtonStyle.primary,
                    disabled=not club.alive or (side.swapping and i == side.active),
                    row=0,
                )
                button.callback = self.pick_callback(i)
                self.add_item(button)
        else:
            index = b.turn if not b.sides[b.turn].is_bot else (match.human_sides() or [0])[0]
            club = b.active_club(index)
            human_turn = not b.sides[b.turn].is_bot
            for slot, key in enumerate(club.attacks):
                if key is None:
                    continue
                a = A.ATTACKS[key]
                ready = human_turn and b.usable(index, slot)
                button = discord.ui.Button(
                    label=a.name,
                    emoji=a.dot,
                    style=discord.ButtonStyle.success if ready else discord.ButtonStyle.secondary,
                    disabled=not ready,
                    row=0 if slot < 3 else 1,
                )
                button.callback = self.attack_callback(slot)
                self.add_item(button)
        resign = discord.ui.Button(label="Resign", style=discord.ButtonStyle.secondary, row=2)
        resign.callback = self.resign_pressed
        self.add_item(resign)

    def attack_callback(self, slot: int):
        async def callback(interaction: discord.Interaction):
            await self.match.on_attack(interaction, slot)

        return callback

    def pick_callback(self, index: int):
        async def callback(interaction: discord.Interaction):
            await self.match.on_pick(interaction, index)

        return callback

    async def resign_pressed(self, interaction: discord.Interaction):
        if self.match.side_of(interaction.user.id) is None:
            await interaction.response.send_message("This isn't your match.", ephemeral=True)
            return
        await interaction.response.send_message(
            "Do you really want to resign? You get no reward for leaving.", view=ResignConfirm(self.match), ephemeral=True
        )


class ResignConfirm(discord.ui.View):
    def __init__(self, match: Match):
        super().__init__(timeout=30)
        self.match = match

    @discord.ui.button(label="Yes, resign", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.match.on_resign(interaction)

    @discord.ui.button(label="Keep playing", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Good luck!", view=None)


class StarterPick(discord.ui.View):
    """Pick the club you start with. It is an ephemeral message, so nobody sees your choice."""

    def __init__(self, user_id: int, side, on_pick, on_expire=None, blocked=()):
        super().__init__(timeout=STARTER_PICK_SECONDS)
        self.user_id = user_id
        self.on_pick = on_pick
        self.on_expire = on_expire
        self.picked = False
        for i, club in enumerate(side.clubs):  # `blocked`: clubs that can't start (an injured one)
            label = f"{club.name} ({club.hp} HP)" if i not in blocked else f"🤕 {club.name} ({club.hp} HP)"
            button = discord.ui.Button(label=label[:80], style=discord.ButtonStyle.primary, disabled=not club.alive or i in blocked)
            button.callback = self.make_callback(i)
            self.add_item(button)

    def make_callback(self, index: int):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message("This isn't your match.", ephemeral=True)
                return
            if self.picked:
                await interaction.response.send_message("You already picked.", ephemeral=True)
                return
            self.picked = True
            self.stop()
            await self.on_pick(interaction, index)

        return callback

    async def on_timeout(self):
        if not self.picked and self.on_expire is not None:
            await self.on_expire()


def coin_flip(match: Match, rng=random) -> int:
    first = rng.choice((0, 1))
    name = match.battle.sides[first].name
    match.log.append(f"🪙 Coin flip: **{name}** starts!")
    return first


async def start_match(interaction: discord.Interaction, match: Match):
    """Everything is ready: flip the coin, post the match message and play on."""
    b = match.battle
    for i in match.human_sides():
        MATCHES[b.sides[i].user_id] = match
    for i, side in enumerate(b.sides):
        if side.is_bot:
            side.active = A.bot_pick_club(b, i, b.rng)
    first = coin_flip(match, b.rng)
    b.start(first)
    async with match.lock:
        try:
            await match.advance()
        except Exception:
            log.exception("A Derby Clash match crashed")
            match.done = True
            for i in match.human_sides():
                MATCHES.pop(b.sides[i].user_id, None)
            if match.message is not None:
                try:
                    await match.message.edit(content="Something went wrong, so this match was cancelled. Nothing was charged.", view=None)
                except discord.HTTPException:
                    pass


# ---------------------------------------------------------------------------
# Small helpers for the commands
# ---------------------------------------------------------------------------


def tier_label(tier: str) -> str:
    return {"normal": "", "shiny": " 💎", "prismatic": " 🌈", "cosmic": " 🌌", "darkvoid": " ⛓️", "eclipse": " 🌑", "supernova": " 🔮"}.get(tier, "")


def squad_lines(derby: dict, owned: dict, coach: Coach) -> list:
    lines = []
    for i, cid in enumerate(derby["squad"]):
        row = owned.get(cid)
        if row is None:
            lines.append(f"**{i + 1}.** 🕳️ Empty slot")
            continue
        tier = pick_tier(derby, cid, row)
        hp = A.base_hp(bool(row.club.is_legacy), tier) + coach.hp + token_hp(derby, cid, tier)
        label = CORE.NO_FAMILY_TITLE if family_of(row.club) == "Other" else family_of(row.club)
        lines.append(f"**{i + 1}.** {row.club.name}{tier_label(tier)} · {label} · **{hp} HP**")
    return lines


def split_pick(value) -> tuple:
    """(club id, version) from a list value like "12:shiny". Both are None for anything else."""
    head, sep, tail = str(value or "").partition(":")
    if sep and head.strip().isdigit() and tail.strip() in TIER_ORDER:
        return int(head), tail.strip()
    return None, None


def split_label(value) -> tuple:
    """(club name, version) from typed text like "Aston Villa FC - 💎 Shiny (best)". The version is None when there is none."""
    text = str(value or "").replace("(legacy)", "").strip()
    name, sep, tail = text.rpartition(" - ")
    if sep:
        tail = tail.replace("(best)", "").strip()
        for tier, label in TIER_TEXT.items():
            if tail == label or tail == label[2:].strip():
                return name.strip(), tier
    return text, None


def resolve_club(owned: dict, value: str):
    """A club id from what the player picked in the list (or typed)."""
    cid, _ = split_pick(value)
    if cid is not None:
        return cid if cid in owned else None
    try:
        cid = int(value)
        return cid if cid in owned else None
    except (TypeError, ValueError):
        pass
    name, _ = split_label(value)
    wanted = CORE.normalise(name or "")
    for cid, row in owned.items():
        if CORE.normalise(row.club.name) == wanted:
            return cid
    return None


def resolve_pick(owned: dict, value: str) -> tuple:
    """(club id, version) from the loadout list. The version is None when the player didn't pick one, or no longer holds it."""
    cid = resolve_club(owned, value)
    if cid is None:
        return None, None
    tier = split_pick(value)[1] or split_label(value)[1]
    if tier is not None and tier not in owned_tiers(owned[cid]):
        tier = None
    return cid, tier


def slot_text(slots: list) -> str:
    lines = []
    for i, key in enumerate(slots):
        if key is None:
            lines.append(f"**{i + 1}.** 🔒 Empty" + (" (legendary or ultimate only)" if i == A.ULTIMATE_SLOT else ""))
        else:
            a = A.ATTACKS[key]
            lines.append(f"**{i + 1}.** {a.dot} **{a.name}**: {a.info}")
    return "\n".join(lines)


async def busy(interaction: discord.Interaction) -> bool:
    if interaction.user.id in MATCHES:
        await interaction.response.send_message("You're in a match right now. Finish it first.", ephemeral=True)
        return True
    return False


def attack_tier_embed(tier: str, owned: set, tokens: set) -> discord.Embed:
    """One rarity of the attack list: a check next to the ones you own, and (⭐) in front of the ones that carry your Attack Token."""
    items = list(A.SANGUE_LIST) if tier == "sangue" else [a for a in A.ATTACK_LIST if a.tier == tier]
    have = sum(1 for a in items if a.key in owned)
    def line(a):
        return f"{'(⭐) ' if a.key in tokens else ''}{'✅' if a.key in owned else '▫️'} **{a.name}**: {a.info}"

    if tier == "sangue":  # two groups with a header each, like the Derby Clash shop
        lines = ["**Tier 1: once every 2 turns**"] + [line(a) for a in A.SANGUE_TIER_1] + ["", "**Tier 2: once every 4 turns**"] + [line(a) for a in A.SANGUE_TIER_2]
    else:
        lines = [line(a) for a in items]
    embed = discord.Embed(title=f"{A.TIER_DOT[tier]} {A.TIER_NAME[tier]} attacks ({have}/{len(items)})", description="\n".join(lines), color=discord.Color.from_rgb(*A.TIER_RGB[tier]))
    if tier == "sangue":
        embed.set_footer(text="Sangue attacks only work in /sangue play (set them up with /sangue setup). Get them from a Blood Moon Chest in the shop.")
        return embed
    embed.set_footer(text=f"✅ = you own it. (⭐) = carries your Attack Token. Rare attacks can be used every {A.TIER_COOLDOWN['rare']} turns, legendaries every {A.TIER_COOLDOWN['legendary']}, ultimates every {A.TIER_COOLDOWN['ultimate']}.")
    return embed


class AttackListView(discord.ui.View):
    """/derbyclash attacks: one public message, one rarity at a time, a button for each. Only the person who ran the command can switch pages."""

    def __init__(self, user_id: int, owned: set, tokens: set, tier: str = "starter"):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.owned = owned
        self.tokens = tokens
        self.tier = tier
        self.message = None
        for name in A.TIERS:
            button = discord.ui.Button(label=A.TIER_NAME[name], emoji=A.TIER_DOT[name], style=discord.ButtonStyle.secondary, custom_id=f"atklist:{name}")
            button.callback = self.make_callback(name)
            self.add_item(button)
        self.sync()

    def sync(self):
        for button in self.children:
            picked = button.custom_id == f"atklist:{self.tier}"
            button.style = discord.ButtonStyle.primary if picked else discord.ButtonStyle.secondary
            button.disabled = picked

    def embed(self) -> discord.Embed:
        return attack_tier_embed(self.tier, self.owned, self.tokens)

    def make_callback(self, name: str):
        async def callback(interaction: discord.Interaction):
            self.tier = name
            self.sync()
            await interaction.response.edit_message(embed=self.embed(), view=self)

        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This is someone else's list. Use /derbyclash attacks to open yours.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for button in self.children:
            button.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


# ---------------------------------------------------------------------------
# /derbyclash setup (the 4 attacks of each club)
# ---------------------------------------------------------------------------


ATTACK_PAGES = (  # a slot's list shows one page at a time (a menu holds 25 options): (key, name, emoji, tiers)
    ("starter", "starter", "⚪", ("starter",)),
    ("common", "common", "🟢", ("common",)),
    ("rare", "rare", "🔵", ("rare",)),
    ("legendary", "legendary", "🟣", ("legendary",)),
)


PAGE_ITEMS = 18  # most attacks on one page of a slot's menu (a menu holds 25 options, and the rest are the links to the other pages)


def attack_pages(groups, ordered: list) -> list:
    """The pages of an attack menu: [(page key, name, emoji, attacks, part text)]. A group with more than PAGE_ITEMS attacks is split into
    equal numbered pages (common 1/2, common 2/2), so a menu never goes over 25 options. Groups you own nothing of are left out."""
    pages = []
    for key, name, emoji, tiers in groups:
        items = [a for a in ordered if a.tier in tiers]
        if not items:
            continue
        parts = -(-len(items) // PAGE_ITEMS)
        size = -(-len(items) // parts)
        for number in range(parts):
            pages.append((key if number == 0 else f"{key}{number + 1}", name, emoji, items[number * size:(number + 1) * size], f" ({number + 1}/{parts})" if parts > 1 else ""))
    return pages


def page_options(pages: list, shown: str, slots: list, slot: int, keep: list | None = None) -> list:
    """The options of a slot's menu: the attacks of the page that is shown (the current one ticked), then a link to every other page."""
    page = next(p for p in pages if p[0] == shown)
    options = [discord.SelectOption(label=a.name, value=a.key, emoji=a.dot, description=((f"Tier {1 if a.cd == 2 else 2}: " if a.tier == "sangue" else "") + a.info)[:100], default=slots[slot] == a.key) for a in page[3]]
    options += list(keep or [])
    for other in pages:
        if other[0] != shown:
            options.append(discord.SelectOption(label=f"Show {other[1]} attacks{other[4]}", value=f"page:{other[0]}", emoji=other[2], description=f"You own {len(other[3])}"))
    return options


def first_page(pages: list, current: str | None) -> str:
    """The page to open on: the one that holds the slot's attack (the starters for an empty slot)."""
    for page in pages:
        if current and any(a.key == current for a in page[3]):
            return page[0]
    return pages[0][0]


SLOT4_PAGES = (  # slot 4's menu: the legendaries and the ultimates on a page each
    ("legendary", "legendary", "🟣", ("legendary",)),
    ("ultimate", "ultimate", "🟡", ("ultimate",)),
)


class AttacksView(discord.ui.View):
    """Pick a club, then pick its 4 attacks. Every change is saved at once. Slots 1-3 show their attacks a page at a time (common / rare / legendary)."""

    def __init__(self, user_id: int, derby: dict, owned: dict):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.derby = derby
        self.owned = owned
        self.index = 0
        self.pages: list = [None] * A.SLOTS  # the page each slot's list is showing (None: the one the slot's current attack is on)
        self.origin: discord.Interaction | None = None
        self.club_buttons = []
        for i in range(3):
            button = discord.ui.Button(label="-", row=0)
            button.callback = self.club_callback(i)
            self.club_buttons.append(button)
            self.add_item(button)
        self.copy_button = discord.ui.Button(label="Copy attacks", emoji="📋", style=discord.ButtonStyle.secondary, row=0)
        self.copy_button.callback = self.copy_pressed
        self.add_item(self.copy_button)
        self.more_button = discord.ui.Button(label="Charms", emoji="🌿", style=discord.ButtonStyle.secondary, row=0)
        self.more_button.callback = self.more_pressed
        self.add_item(self.more_button)
        self.slot_selects = []
        for slot in range(A.SLOTS):
            select = discord.ui.Select(placeholder=f"Slot {slot + 1}", options=[discord.SelectOption(label="-", value="-")], row=slot + 1)
            select.callback = self.slot_callback(slot)
            self.slot_selects.append(select)
            self.add_item(select)
        self.sync()

    @property
    def club_id(self) -> int:
        return self.derby["squad"][self.index]

    def slots(self) -> list:
        return clean_loadout(self.derby, self.club_id)

    def sync(self):
        owned_attacks_now = owned_attacks(self.derby)
        slots = self.slots()
        for i, button in enumerate(self.club_buttons):
            cid = self.derby["squad"][i]
            button.label = (self.owned[cid].club.name if cid in self.owned else "Empty")[:78]
            button.style = discord.ButtonStyle.primary if i == self.index else discord.ButtonStyle.secondary
        ordered = [a for a in A.ATTACK_LIST if a.key in owned_attacks_now]
        for slot, select in enumerate(self.slot_selects):
            if slot == A.ULTIMATE_SLOT:  # slot 4 takes legendaries and ultimates: one page of each, and Empty on both
                pages = attack_pages(SLOT4_PAGES, ordered)
                empty = [discord.SelectOption(label="Empty (locked)", value="none", emoji="🔒", description="No 4th attack", default=slots[slot] is None)]
                if not pages:
                    select.options = empty
                    select.placeholder = f"Slot {slot + 1} (legendary or ultimate only)"
                    continue
                shown = self.pages[slot] if self.pages[slot] in [p[0] for p in pages] else first_page(pages, slots[slot])
                select.options = page_options(pages, shown, slots, slot, keep=empty)
                select.placeholder = f"Slot {slot + 1} (legendary or ultimate only)"
                continue
            pages = attack_pages(ATTACK_PAGES, ordered)
            shown = self.pages[slot] if self.pages[slot] in [p[0] for p in pages] else first_page(pages, slots[slot] or "basic")
            page = next(p for p in pages if p[0] == shown)
            select.options = page_options(pages, shown, slots, slot)
            select.placeholder = f"Slot {slot + 1} - {page[1]} attacks{page[4]}"

    def make_embed(self) -> discord.Embed:
        row = self.owned[self.club_id]
        slots = self.slots()
        tier = pick_tier(self.derby, self.club_id, row)
        header = f"{TIER_TEXT[tier]} version · **{A.base_hp(bool(row.club.is_legacy), tier) + token_hp(self.derby, self.club_id, tier)} HP** (plus your manager's boost)\n\n"
        embed = discord.Embed(title=f"Attacks: {row.club.name}", description=header + slot_text(slots), color=CORE.GOLD)
        legends = sum(1 for k in slots if k and A.ATTACKS[k].tier == "legendary")
        embed.set_footer(
            text=f"Slots 1-3 are needed, slot 4 is legendary or ultimate only (1 ultimate in your whole squad). Max {A.MAX_LEGENDARY} legendaries and at least 1 starter or common attack per club. "
            f"Saved automatically. ({legends}/{A.MAX_LEGENDARY} legendary)"
        )
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your menu. Run /derbyclash setup yourself!", ephemeral=True)
            return False
        if self.user_id in MATCHES:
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
            problem = A.validate_loadout(new, owned_attacks(self.derby))
            if not problem and A.has_ultimate(new):
                holder = other_ultimate_club(self.derby, self.club_id)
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
                d["loadouts"][str(cid)] = new
                return d

            self.derby = await derby_edit(self.user_id, save)
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback

    async def copy_pressed(self, interaction: discord.Interaction):
        """Copy the attacks of the club you are looking at to the other clubs of your squad (the version of each club is chosen in /derbyclash loadout)."""
        slots = self.slots()
        ids = [i for i in self.derby["squad"] if i is not None]
        source = self.club_id
        has_ultimate = A.has_ultimate(slots)
        copied = list(slots)
        if has_ultimate:  # only 1 ultimate in the squad: the other clubs get an empty slot 4
            copied = [None if (k and A.ATTACKS[k].tier == "ultimate") else k for k in slots]

        def save(d, p, extra):
            for cid in ids:
                d["loadouts"][str(cid)] = list(slots) if cid == source else list(copied)
            return d

        self.derby = await derby_edit(self.user_id, save)
        self.sync()
        note = " Your squad can only have 1 ultimate, so it stays on this club and the others have an empty slot 4." if has_ultimate else ""
        await interaction.response.edit_message(embed=self.make_embed(), view=self)
        await interaction.followup.send("📋 Copied these attacks to all 3 clubs." + note, ephemeral=True)

    async def more_pressed(self, interaction: discord.Interaction):
        """Equip your Odyssey charms."""
        view = CORE.load_sibling("modes").CharmEquip(self)
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)


# ---------------------------------------------------------------------------
# /derbyclash managers
# ---------------------------------------------------------------------------


def render_coach_card(coach: Coach, derby: dict, coaches: list, owned_ids: set, equipped_id: int) -> bytes:
    W, H = 760, 400
    theme = CORE.THEMES[CORE.DEFAULT_THEME]
    img = Image.new("RGB", (W, H), theme["bg"])
    d = ImageDraw.Draw(img)
    picture = rounded(coach_picture(coach, 320), 26)
    img.paste(picture, (40, 40), picture)
    CORE.draw_frame(img, (40, 40, 360, 360), "gold", radius=26)
    f_big, f_mid = CORE.get_font(40), CORE.get_font(28)
    x = 400
    d.text((x, 62), CORE.fit_text(d, coach.name, f_big, W - x - 30), font=f_big, fill=theme["text"], anchor="lm")
    d.text((x, 130), f"HP boost: +{coach.hp}", font=f_mid, fill=(255, 255, 255), anchor="lm")
    d.text((x, 175), f"ATK boost: +{coach.atk}", font=f_mid, fill=(255, 255, 255), anchor="lm")
    have = coach.id in owned_ids
    if have:
        status = "Equipped" if coach.id == equipped_id else ("Starter manager" if coach.starter else "Owned")
        d.rounded_rectangle([x, 240, x + 250, 290], radius=14, fill=(40, 120, 70))
        d.text((x + 125, 265), status, font=f_mid, fill=(255, 255, 255), anchor="mm")
    else:
        got = shards_of(derby, coach)
        d.text((x, 235), f"Shards: {got} / {coach.needed}", font=f_mid, fill=(255, 255, 255), anchor="lm")
        pips = min(coach.needed, 12)
        gap = min(48, (W - x - 40) // max(1, pips))
        for i in range(pips):
            filled = i < got
            d.rounded_rectangle([x + i * gap, 265, x + i * gap + gap - 8, 300], radius=8, fill=(110, 200, 255) if filled else (50, 56, 76), outline=(90, 100, 130), width=2)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


class ManagersView(discord.ui.View):
    def __init__(self, user_id: int, derby: dict, coaches: list, boxes: int):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.derby = derby
        self.coaches = coaches[:25]
        self.boxes = boxes
        self.selected = equipped_coach(derby, coaches).id
        self.origin: discord.Interaction | None = None
        self.sync()

    def coach(self) -> Coach:
        return next((c for c in self.coaches if c.id == self.selected), self.coaches[0])

    def sync(self):
        owned = owned_coach_ids(self.derby, self.coaches)
        equipped = equipped_coach(self.derby, self.coaches).id
        self.pick.options = [
            discord.SelectOption(
                label=c.name[:90],
                value=str(c.id),
                emoji="✅" if c.id == equipped else ("🧑‍💼" if c.id in owned else SHARD_EMOJI),
                description=("Equipped" if c.id == equipped else "Owned" if c.id in owned else f"{shards_of(self.derby, c)}/{c.needed} shards"),
                default=c.id == self.selected,
            )
            for c in self.coaches
        ]
        self.equip.disabled = self.selected not in owned or self.selected == equipped

    async def payload(self) -> dict:
        owned = owned_coach_ids(self.derby, self.coaches)
        equipped = equipped_coach(self.derby, self.coaches).id
        card = await asyncio.to_thread(render_coach_card, self.coach(), self.derby, self.coaches, owned, equipped)
        embed = discord.Embed(title="Your managers", color=CORE.GOLD)
        embed.description = (
            f"{SHARD_EMOJI} You have **{self.boxes}** manager shard box{'es' if self.boxes != 1 else ''} in /{CORE.CLUB_GROUP} inventory. "
            f"Buy more in /{CORE.CLUB_GROUP} shop."
        )
        embed.set_image(url="attachment://manager.png")
        return {"embed": embed, "view": self, "attachments": [discord.File(io.BytesIO(card), filename="manager.png")]}

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your menu. Run /derbyclash managers yourself!", ephemeral=True)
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

    @discord.ui.select(placeholder="Pick a manager", options=[discord.SelectOption(label="-", value="0")], row=0)
    async def pick(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.selected = int(select.values[0])
        self.sync()
        await interaction.response.edit_message(**await self.payload())

    @discord.ui.button(label="Equip this manager", style=discord.ButtonStyle.success, row=1)
    async def equip(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.user_id in MATCHES:
            await interaction.response.send_message("You can't change your manager during a match.", ephemeral=True)
            return
        target = self.selected

        def save(d, p, extra):
            d["mgr"]["equipped"] = target
            return d

        self.derby = await derby_edit(self.user_id, save)
        self.sync()
        await interaction.response.edit_message(**await self.payload())


# ---------------------------------------------------------------------------
# Opening the attack box, attack chests and shard boxes (from /club inventory)
# ---------------------------------------------------------------------------


def attack_embed(title: str, key: str, footer: str = "") -> discord.Embed:
    a = A.ATTACKS[key]
    embed = discord.Embed(
        title=title,
        description=f"{a.dot} **{a.name}** ({A.TIER_NAME[a.tier]})\n{a.info}" + (f"\nCooldown: usable once every {a.cooldown} turns." if a.cooldown else ""),
        color=discord.Color.from_rgb(*a.rgb),
    )
    embed.set_footer(text=footer or f"Give it to your clubs with /{GROUP} setup")
    return embed


class BoxView(discord.ui.View):
    """The free attack box: pick one of 3 legendary attacks."""

    def __init__(self, user_id: int, options: list, parent=None, parent_interaction=None):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.parent = parent
        self.parent_interaction = parent_interaction
        for key in options:
            a = A.ATTACKS[key]
            button = discord.ui.Button(label=a.name, emoji=a.dot, style=discord.ButtonStyle.primary)
            button.callback = self.make_callback(key)
            self.add_item(button)

    def make_callback(self, key: str):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message("This isn't your box.", ephemeral=True)
                return
            self.stop()
            _, found = await CORE.take_stored_item(self.user_id, "attack_box")
            if not found:
                await interaction.response.edit_message(content="You don't have an attack box any more.", embed=None, view=None)
                return

            def save(d, p, extra):
                if key in d["attacks"]:
                    return False
                d["attacks"].append(key)
                d["box_opened"] = True
                return True

            try:
                added = await derby_edit(self.user_id, save)
            except Exception:
                log.exception("Could not save a box attack")
                await CORE.return_stored_item(self.user_id, "attack_box")
                await interaction.response.edit_message(content="Something went wrong, so the box is back in your inventory.", embed=None, view=None)
                return
            if not added:
                await CORE.return_stored_item(self.user_id, "attack_box")
                await interaction.response.edit_message(content="You already have that attack, so the box is back in your inventory.", embed=None, view=None)
                return
            await interaction.response.edit_message(content=None, embed=attack_embed(f"{BOX_EMOJI} Attack Box opened!", key), view=None)
            if self.parent is not None and self.parent_interaction is not None:
                try:
                    await self.parent.reload()
                    self.parent.sync()
                    await self.parent_interaction.edit_original_response(embed=await self.parent.make_embed(), view=self.parent)
                except discord.HTTPException:
                    pass

        return callback


def roll_blood_chest(owned, rng=random):
    """A sangue attack you don't own, all of them equally likely. None when you own all of them."""
    left = [k for k in A.SANGUE_KEYS if k not in set(owned)]
    return rng.choice(left) if left else None


async def open_blood_chest(interaction: discord.Interaction, view):
    """Blood Moon Chest: one sangue attack you don't own yet."""
    uid = interaction.user.id
    _, found = await CORE.take_stored_item(uid, "blood_chest")
    if not found:
        await view.reload()
        view.sync()
        await interaction.response.edit_message(embed=await view.make_embed(), view=view)
        await interaction.followup.send("You don't have one of those to open.", ephemeral=True)
        return
    await interaction.response.defer()

    def roll(d, p, extra):
        got = roll_blood_chest(d["sangue"]["owned"])
        if got:
            d["sangue"]["owned"].append(got)
        return got

    try:
        got = await derby_edit(uid, roll)
    except Exception:
        log.exception("Could not open a Blood Moon Chest")
        got = None
        await CORE.return_stored_item(uid, "blood_chest")
        await view.reload()
        view.sync()
        await interaction.edit_original_response(embed=await view.make_embed(), view=view)
        await interaction.followup.send("Something went wrong, so it's back in your inventory.", ephemeral=True)
        return
    if not got:
        await CORE.return_stored_item(uid, "blood_chest")
        await view.reload()
        view.sync()
        await interaction.edit_original_response(embed=await view.make_embed(), view=view)
        await interaction.followup.send(f"You already own all {len(A.SANGUE_KEYS)} sangue attacks, so it's back in your inventory.", ephemeral=True)
        return
    await view.reload()
    view.sync()
    await interaction.edit_original_response(embed=await view.make_embed(), view=view)
    embed = attack_embed("🩸 Blood Moon Chest opened!", got, "Put it on your clubs with /sangue setup. It only works in /sangue play")
    await interaction.followup.send(content=interaction.user.mention, embed=embed)


async def open_item(interaction: discord.Interaction, view, key: str):
    """Use an attack box, attack chest or shard box (or one of the newer items) from /club inventory."""
    uid = interaction.user.id
    if key == "blood_chest":
        await open_blood_chest(interaction, view)
        return
    if key in ("attack_chest_plus", "attack_chest_ultra", "attack_token", "hp_token", "odyssey_charm", "charm_slot", "arena_skin"):
        await CORE.load_sibling("modes").open_new_item(interaction, view, key)
        return
    if key == "attack_box":
        _, derby = await load_derby(uid)
        options = A.box_options(owned_attacks(derby))
        if not options:
            await interaction.response.send_message("You already own every legendary attack the box can give.", ephemeral=True)
            return
        embed = discord.Embed(
            title=f"{BOX_EMOJI} Attack Box",
            description="Pick **one** attack. Any of your clubs can use it.\n\n" + "\n".join(A.attack_line(k) for k in options),
            color=CORE.GOLD,
        )
        await interaction.response.send_message(embed=embed, view=BoxView(uid, options, view, interaction), ephemeral=True)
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
    try:
        if key == "attack_chest":
            def roll(d, p, extra):
                got = A.roll_chest(owned_attacks(d))
                if got:
                    d["attacks"].append(got)
                return got

            got = await derby_edit(uid, roll)
            embed = attack_embed(f"{CHEST_EMOJI} Attack Chest opened!", got) if got else None
        else:
            coaches = await load_coaches()

            def shard(d, p, extra):
                return add_shard(d, coaches)

            result = await derby_edit(uid, shard)
            embed = None
            if result:
                coach, done = result
                _, derby = await load_derby(uid)
                owned_ids = owned_coach_ids(derby, coaches)
                card = await asyncio.to_thread(render_coach_card, coach, derby, coaches, owned_ids, equipped_coach(derby, coaches).id)
                file = discord.File(io.BytesIO(card), filename="manager.png")
                embed = discord.Embed(
                    title=f"{SHARD_EMOJI} Manager Shard Box opened!",
                    description=(f"🎉 You unlocked **{coach.name}**! Equip him in /{GROUP} managers." if done else f"You found a shard of **{coach.name}**."),
                    color=CORE.GOLD,
                )
                embed.set_image(url="attachment://manager.png")
        if embed is None:
            await CORE.return_stored_item(uid, key)
            await view.reload()
            view.sync()
            await interaction.edit_original_response(embed=await view.make_embed(), view=view)
            await interaction.followup.send("There is nothing left for that to give, so it's back in your inventory.", ephemeral=True)
            return
    except Exception:
        log.exception("Could not open a Derby Clash item")
        await CORE.return_stored_item(uid, key)
        await view.reload()
        view.sync()
        await interaction.edit_original_response(embed=await view.make_embed(), view=view)
        await interaction.followup.send("Something went wrong, so it's back in your inventory.", ephemeral=True)
        return
    await view.reload()
    view.sync()
    await interaction.edit_original_response(embed=await view.make_embed(), view=view)
    if file is not None:
        await interaction.followup.send(content=interaction.user.mention, embed=embed, file=file)
    else:
        await interaction.followup.send(content=interaction.user.mention, embed=embed)


# ---------------------------------------------------------------------------
# Starting a match
# ---------------------------------------------------------------------------


def cooldown_left(derby: dict, minutes: int, mode: str):
    """When the player may play that kind of match again (None if they can already). Every mode has its own cooldown."""
    stamp = derby["last"].get(mode)
    if not stamp:
        return None
    try:
        last = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if last.tzinfo is None:
        last = last.replace(tzinfo=dt_timezone.utc)
    until = last + timedelta(minutes=minutes)
    return until if until > timezone.now() else None


async def play_check(user_id: int, minutes: int, name: str = "You", mode: str | None = None):
    """(problem text or None, derby, owned) for starting a match. `mode` (easy, hard, extreme, friend) is checked for its cooldown."""
    derby = await ensure_started(user_id)
    owned = await load_owned(user_id)
    verb = "are" if name == "You" else "is"
    if user_id in MATCHES or user_id in PENDING:
        return f"{name} {verb} already in a match.", derby, owned
    problem = squad_problem(derby, owned)
    if problem:
        return (problem if name == "You" else f"{name} hasn't set up their squad yet."), derby, owned
    until = cooldown_left(derby, minutes, mode) if mode else None
    if until is not None:
        what = {"friend": "a friend match", "easy": "an Easy match", "medium": "a Medium match", "hard": "a Hard match", "extreme": "an Extreme match", "roulette": "a Roulette match against the bot", "roulette_friend": "a Roulette match against a friend", "odyssey": "an Odyssey"}[mode]
        return f"{name} can play {what} again <t:{int(until.timestamp())}:R>.", derby, owned
    return None, derby, owned


async def equipped_frame(user_id: int) -> str:
    """The frame a player has equipped ("none" if nothing or it isn't a known frame)."""
    try:
        extra = await Player.objects.filter(discord_id=user_id).values_list("extra_data", flat=True).afirst()
    except Exception:
        return "none"
    frame = (extra or {}).get(CORE.FRAME_KEY, "none") if isinstance(extra, dict) else "none"
    return frame if frame in CORE.FRAMES else "none"


async def side_for(user, derby: dict, owned: dict, coaches: list, index: int):
    """The battle side, its club pictures and the manager info for one human player."""
    coach = equipped_coach(derby, coaches)
    side = build_side(user.display_name, user.id, derby, owned, coach)
    pictures = await club_pictures(owned, derby["squad"])
    images = {(index, cid): data for cid, data in pictures.items()}
    info = {"boost": coach.boost_text(), "coach_img": await asyncio.to_thread(coach_picture, coach, 124), "frame": await equipped_frame(user.id)}
    return side, images, info


class Adapter:
    """Lets Match post through a command's follow-up when the channel can't be used."""

    def __init__(self, interaction):
        self.interaction = interaction

    async def send(self, **kwargs):
        return await self.interaction.followup.send(wait=True, **kwargs)


def roll_roulette(*sides, rng=None, diff=None):
    """Roulette: every club of every side gets 4 random attacks of its own, with at most 1 ultimate in a squad
    (a bot club never gets an attack a bot can't use). The bot's clubs get rarer attacks the harder `diff` is; players and friends get any attack at equal odds."""
    rng = rng or random.Random()
    for side in sides:
        for club, kit in zip(side.clubs, A.roll_squad(len(side.clubs), rng, bot=side.is_bot, difficulty=diff if side.is_bot else None)):
            club.attacks = kit


def roulette_text(side) -> str:
    """What each club of a side got in Roulette, for the starting club pick."""
    lines = []
    for club in side.clubs:
        lines.append(f"**{club.name}**: " + " · ".join(f"{A.ATTACKS[k].dot} {A.ATTACKS[k].name}" for k in club.attacks if k))
    return "\n".join(lines)


class DifficultyView(discord.ui.View):
    def __init__(self, user, derby: dict, owned: dict, coaches: list, cooldown: int, seconds: int, rewards: dict, roulette: bool = False):
        super().__init__(timeout=120)
        self.user, self.derby, self.owned, self.coaches = user, derby, owned, coaches
        self.cooldown, self.seconds, self.rewards = cooldown, seconds, rewards
        self.roulette = roulette  # /derbyclash roulette: random attacks and its own cooldown
        self.origin: discord.Interaction | None = None
        for diff, wait in self.waits().items():
            button = discord.ui.Button(
                label=DIFF_NAME[diff],
                emoji=DIFF_EMOJI[diff],
                style=discord.ButtonStyle.secondary if wait is not None else discord.ButtonStyle.primary,
                disabled=wait is not None,
            )
            button.callback = self.make_callback(diff)
            self.add_item(button)

    def waits(self) -> dict:
        return {diff: cooldown_left(self.derby, self.cooldown, "roulette" if self.roulette else diff) for diff in DIFFICULTIES}

    def cooldown_lines(self) -> list:
        if self.roulette:
            until = cooldown_left(self.derby, self.cooldown, "roulette")
            return [f"⏳ Roulette ready again <t:{int(until.timestamp())}:R>", ""] if until is not None else []
        waiting = [f"{DIFF_NAME[d]} ready again <t:{int(t.timestamp())}:R>" for d, t in self.waits().items() if t is not None]
        return ["⏳ " + ", ".join(waiting), ""] if waiting else []

    def make_embed(self) -> discord.Embed:
        coach = equipped_coach(self.derby, self.coaches)
        if self.roulette:  # the Roulette bots are tougher, and every club has random attacks
            squads = {
                "easy": "1 legacy club and 2 normal clubs",
                "medium": "2 prismatic clubs and 1 normal club",
                "hard": "2 prismatic clubs and 1 cosmic club",
                "extreme": "1 eclipse, 1 cosmic and 1 shiny club",
            }
        else:
            squads = {
                "easy": "1 legacy club and 2 normal clubs, simple attacks",
                "medium": "3 shiny clubs, common and rare attacks",
                "hard": "1 prismatic legacy, 1 shiny and 1 legacy club, rare and legendary attacks",
                "extreme": "1 prismatic, 1 cosmic and 1 shiny legacy club, 2 legendary attacks each",
            }
        lines = [
            f"{DIFF_EMOJI['easy']} **Easy**: {squads['easy']}. Win: {reward_text(*self.rewards['easy'])}",
            f"{DIFF_EMOJI['medium']} **Medium**: {squads['medium']}. Win: {reward_text(*self.rewards['medium'])}",
            f"{DIFF_EMOJI['hard']} **Hard**: {squads['hard']}. Win: {reward_text(*self.rewards['hard'])}",
            f"{DIFF_EMOJI['extreme']} **Extreme**: {squads['extreme']}. Win: {reward_text(*self.rewards['extreme'])}",
            "",
            *self.cooldown_lines(),
            f"Losing any match pays {reward_text(*self.rewards['loss'])}. Resigning pays nothing.",
            "",
            "**Your squad**",
            *squad_lines(self.derby, self.owned, coach),
        ]
        if self.roulette:
            lines.insert(0, "🎰 **Roulette**: every club of yours and of the bot gets 4 random attacks, even ones you don't own. The harder the bot, the rarer its attacks. Rewards and quests are the same as a normal match.\n")
        embed = discord.Embed(title="Derby Clash Roulette: pick a difficulty" if self.roulette else "Derby Clash: pick a difficulty", description="\n".join(lines), color=CORE.GOLD)
        embed.set_footer(text=f"Manager: {coach.name} ({coach.boost_text()})")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your menu. Run /derbyclash standard yourself!", ephemeral=True)
            return False
        return True

    def make_callback(self, diff: str):
        async def callback(interaction: discord.Interaction):
            self.stop()
            await self.begin(interaction, diff)

        return callback

    async def begin(self, interaction: discord.Interaction, diff: str):
        uid = self.user.id
        problem, derby, owned = await play_check(uid, self.cooldown, mode="roulette" if self.roulette else diff)
        if problem:
            await interaction.response.edit_message(content=problem, embed=None, view=None)
            return
        try:
            side0, images, info = await side_for(self.user, derby, owned, self.coaches, 0)
            side1, pictures = await make_bot_side(diff, roulette=self.roulette)
        except ValueError as error:
            await interaction.response.edit_message(content=str(error), embed=None, view=None)
            return
        images.update({(1, cid): data for cid, data in pictures.items()})
        if self.roulette:
            roll_roulette(side0, side1, diff=diff)
        battle = A.Battle([side0, side1])
        match = Match("bot", battle, [self.user, None], images, [info, {"boost": "", "coach_img": None}], diff, self.cooldown, self.seconds, self.rewards, interaction.channel)
        match.fallback = interaction.followup
        match.roulette = self.roulette
        match.skin = derby["skin"]
        PENDING.add(uid)

        async def picked(inter: discord.Interaction, index: int):
            side0.active = index
            PENDING.discard(uid)
            await inter.response.edit_message(content="The match starts in the channel!", embed=None, view=None)
            await start_match(inter, match)

        async def expired():
            PENDING.discard(uid)
            try:
                await interaction.edit_original_response(content="You took too long to pick a club, so the match was cancelled. Nothing was charged.", view=None)
            except discord.HTTPException:
                pass

        embed = discord.Embed(
            title=f"Derby Clash{' Roulette' if self.roulette else ''} vs {DIFF_NAME[diff]} bot",
            description="Pick the club you start with. Only you can see this.\n\n"
            + ("\n".join(squad_lines(derby, owned, equipped_coach(derby, self.coaches))) if not self.roulette else "🎰 **Your random attacks**\n" + roulette_text(side0)),
            color=CORE.GOLD,
        )
        await interaction.response.edit_message(embed=embed, view=StarterPick(uid, side0, picked, expired))


class ChallengeView(discord.ui.View):
    """A friend challenge: the other player has 60 seconds to accept."""

    def __init__(self, challenger, opponent, cooldown: int, seconds: int, rewards: dict, coaches: list, roulette: bool = False):
        super().__init__(timeout=FRIEND_ASK_SECONDS)
        self.challenger, self.opponent = challenger, opponent
        self.cooldown, self.seconds, self.rewards, self.coaches = cooldown, seconds, rewards, coaches
        self.roulette = roulette  # random attacks, and the roulette cooldown
        self.message = None
        self.closed = False

    def release(self):
        PENDING.discard(self.challenger.id)
        PENDING.discard(self.opponent.id)

    async def on_timeout(self):
        if self.closed:
            return
        self.closed = True
        self.release()
        if self.message is not None:
            try:
                await self.message.edit(content=f"{self.opponent.display_name} didn't answer in time, so the challenge ran out.", embed=None, view=None)
            except discord.HTTPException:
                pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("Only the challenged player can accept.", ephemeral=True)
            return
        if self.closed:
            await interaction.response.send_message("This challenge is over.", ephemeral=True)
            return
        self.closed = True
        self.stop()
        # both players must still be free and ready
        PENDING.discard(self.challenger.id)
        PENDING.discard(self.opponent.id)
        problems = []
        data = {}
        for user in (self.challenger, self.opponent):
            problem, derby, owned = await play_check(user.id, self.cooldown, "You" if user.id == interaction.user.id else user.display_name, mode="roulette_friend" if self.roulette else "friend")
            if problem:
                problems.append(problem)
            data[user.id] = (derby, owned)
        if problems:
            await interaction.response.edit_message(content="The match can't start: " + " ".join(problems), embed=None, view=None)
            return
        PENDING.add(self.challenger.id)
        PENDING.add(self.opponent.id)
        try:
            sides, images, infos = [], {}, []
            for index, user in enumerate((self.challenger, self.opponent)):
                side, imgs, info = await side_for(user, data[user.id][0], data[user.id][1], self.coaches, index)
                sides.append(side)
                images.update(imgs)
                infos.append(info)
        except Exception:
            log.exception("Could not set up a Derby Clash friend match")
            self.release()
            await interaction.response.edit_message(content="Something went wrong setting up the match. Nothing was charged.", embed=None, view=None)
            return
        if self.roulette:
            roll_roulette(*sides)
        match = Match("friend", A.Battle(sides), [self.challenger, self.opponent], images, infos, "friend", self.cooldown, self.seconds, self.rewards, interaction.channel)
        match.fallback = interaction.followup
        match.roulette = self.roulette
        match.skin = data[self.challenger.id][0]["skin"]  # the challenger's arena skin
        setup = FriendSetup(match, self)
        embed = discord.Embed(
            title=f"Derby Clash: {self.challenger.display_name} vs {self.opponent.display_name}",
            description="Both players press the button and pick the club they start with. Nobody else can see your pick.\n"
            f"You have {STARTER_PICK_SECONDS + 30} seconds.",
            color=CORE.GOLD,
        )
        await interaction.response.edit_message(content=None, embed=embed, view=setup)
        setup.message = interaction.message


    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.closed:
            await interaction.response.send_message("This challenge is over.", ephemeral=True)
            return
        self.closed = True
        self.stop()
        self.release()
        who = "cancelled the challenge" if interaction.user.id == self.challenger.id else "declined the challenge"
        await interaction.response.edit_message(content=f"{interaction.user.display_name} {who}.", embed=None, view=None)


class FriendSetup(discord.ui.View):
    """After the challenge was accepted: both players choose their starting club in secret."""

    def __init__(self, match: Match, challenge: ChallengeView):
        super().__init__(timeout=STARTER_PICK_SECONDS + 30)
        self.match = match
        self.challenge = challenge
        self.picks: dict = {}
        self.message = None
        self.started = False

    def release(self):
        PENDING.discard(self.challenge.challenger.id)
        PENDING.discard(self.challenge.opponent.id)

    async def on_timeout(self):
        if self.started:
            return
        self.started = True
        self.release()
        if self.message is not None:
            try:
                await self.message.edit(content="Someone didn't pick a club in time, so the match was cancelled. Nothing was charged.", embed=None, view=None)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Pick my starting club", style=discord.ButtonStyle.primary)
    async def pick(self, interaction: discord.Interaction, button: discord.ui.Button):
        side = self.match.side_of(interaction.user.id)
        if side is None:
            await interaction.response.send_message("This isn't your match.", ephemeral=True)
            return
        if side in self.picks or self.started:
            await interaction.response.send_message("You already picked. Waiting for the other player.", ephemeral=True)
            return

        async def picked(inter: discord.Interaction, index: int):
            self.picks[side] = index
            await inter.response.edit_message(content="Picked! Waiting for the other player...", embed=None, view=None)
            if len(self.picks) == 2 and not self.started:
                self.started = True
                self.stop()
                for s, idx in self.picks.items():
                    self.match.battle.sides[s].active = idx
                self.release()
                if self.message is not None:
                    try:
                        await self.message.edit(content="The match starts below!", embed=None, view=None)
                    except discord.HTTPException:
                        pass
                await start_match(inter, self.match)

        text = "Pick the club you start with. Only you can see this."
        if self.match.roulette:
            text += "\n\n🎰 **Your random attacks**\n" + roulette_text(self.match.battle.sides[side])
        await interaction.response.send_message(text, view=StarterPick(interaction.user.id, self.match.battle.sides[side], picked), ephemeral=True)


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------


def word_matches(word: str, row, tier: str) -> bool:
    """A typed word fits a club version if it is part of the club's name, the start of the version's name (prism, cosmic...) or of "legacy" for a legacy club."""
    if word in CORE.normalise(row.club.name):
        return True
    if len(word) >= 3 and TIER_ORDER_NAMES[tier].startswith(word):
        return True
    return len(word) >= 3 and bool(row.club.is_legacy) and "legacy".startswith(word)


TIER_ORDER_NAMES = {tier: tier for tier in TIER_ORDER}


async def owned_club_choices(interaction: discord.Interaction, current: str):
    """Clubs you own that fit your squad: not one you already picked in another box, and not a 3rd club of one family."""
    player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
    if player is None:
        return []
    taken = [getattr(interaction.namespace, field, None) for field in ("club1", "club2", "club3")]
    taken = [value for value in taken if value]  # what is typed in the box being filled in right now doesn't match a club, so it is skipped
    rows = ClubOwnership.objects.filter(player=player, club__enabled=True, club__is_secret=False).select_related("club", "club__family")
    everything = {row.club_id: row async for row in rows}
    picked = [cid for cid in (resolve_club(everything, value) for value in taken) if cid is not None]
    counts: dict = {}
    for cid in picked:
        fam = family_of(everything[cid].club)
        counts[fam] = counts.get(fam, 0) + 1
    words = [w for w in (CORE.normalise(part) for part in (current or "").split()) if w]
    entries = []  # (row, version, the club has more than one version)
    for row in everything.values():
        if row.club_id in picked or counts.get(family_of(row.club), 0) >= A.MAX_PER_FAMILY:
            continue
        tiers = owned_tiers(row)
        for tier in tiers:
            entries.append((row, tier, len(tiers) > 1))
    matching = [entry for entry in entries if all(word_matches(word, *entry[:2]) for word in words)]
    # strongest first (version, then legacy), so with nothing typed the top of the list is the clubs worth playing
    matching.sort(key=lambda e: (-TIER_ORDER.index(e[1]), not e[0].club.is_legacy, e[0].club.name.lower()))
    out = []
    for row, tier, multi in matching[:25]:
        legacy = " (legacy)" if row.club.is_legacy else ""
        if multi:  # one entry for every version you hold, so you choose which one plays
            best = CORE.best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count)
            label = f"{row.club.name} - {TIER_TEXT[tier]}" + (" (best)" if tier == best else "") + legacy
            out.append(app_commands.Choice(name=label[:100], value=f"{row.club_id}:{tier}"))
        else:
            label = row.club.name if tier == "normal" else f"{row.club.name} - {TIER_TEXT[tier]}"
            out.append(app_commands.Choice(name=(label + legacy)[:100], value=str(row.club_id)))
    return out


class DerbyGroup(commands.GroupCog, name=GROUP):
    """Derby Clash: 3 clubs, attacks and a manager against the bot or a friend."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="loadout", description="Choose the 3 clubs of your Derby Clash squad")
    @app_commands.describe(club1="Your first club", club2="Your second club", club3="Your third club")
    async def loadout(self, interaction: discord.Interaction, club1: str, club2: str, club3: str):
        if await busy(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        derby = await ensure_started(uid)
        owned = await load_owned(uid)
        picks = [resolve_pick(owned, value) for value in (club1, club2, club3)]
        ids = [cid for cid, _ in picks]
        if any(i is None for i in ids):
            await interaction.followup.send("Pick your clubs from the list that appears as you type. You can only use clubs you own.", ephemeral=True)
            return
        if len(set(ids)) != 3:
            await interaction.followup.send("Pick 3 different clubs.", ephemeral=True)
            return
        problem = squad_family_error([owned[i].club for i in ids])
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return

        def save(d, p, extra):
            d["squad"] = list(ids)
            for cid, tier in picks:
                d["loadouts"].setdefault(str(cid), list(A.DEFAULT_LOADOUT))
                if tier is not None:  # the best version you hold is "automatic", so a better one later is used on its own
                    row = owned[cid]
                    if tier == CORE.best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count):
                        d["versions"].pop(str(cid), None)
                    else:
                        d["versions"][str(cid)] = tier
            return d

        derby = await derby_edit(uid, save)
        coaches = await load_coaches()
        coach = equipped_coach(derby, coaches)
        embed = discord.Embed(title="Your Derby Clash squad", description="\n".join(squad_lines(derby, owned, coach)), color=CORE.GOLD)
        embed.add_field(name="Manager", value=f"{coach.name} ({coach.boost_text()})", inline=False)
        embed.set_footer(text=f"Give them attacks with /{GROUP} setup, then play with /{GROUP} standard.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @loadout.autocomplete("club1")
    async def loadout_ac1(self, interaction: discord.Interaction, current: str):
        return await owned_club_choices(interaction, current)

    @loadout.autocomplete("club2")
    async def loadout_ac2(self, interaction: discord.Interaction, current: str):
        return await owned_club_choices(interaction, current)

    @loadout.autocomplete("club3")
    async def loadout_ac3(self, interaction: discord.Interaction, current: str):
        return await owned_club_choices(interaction, current)

    @app_commands.command(name="attacks", description="See every Derby Clash attack and which ones you own")
    async def attack_list(self, interaction: discord.Interaction):
        _, derby = await load_derby(interaction.user.id)  # only looks: it doesn't hand out the free attack box
        owned = owned_attacks(derby)
        view = AttackListView(interaction.user.id, owned | set(derby["sangue"]["owned"]), {k for k in derby["atk_tokens"] if k in owned})
        await interaction.response.send_message(embed=view.embed(), view=view)
        try:
            view.message = await interaction.original_response()
        except discord.HTTPException:
            pass

    @app_commands.command(name="setup", description="Choose the 4 attacks of each club in your squad")
    async def setup_attacks(self, interaction: discord.Interaction):
        if await busy(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        derby = await ensure_started(uid)
        owned = await load_owned(uid)
        problem = squad_problem(derby, owned)
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return
        view = AttacksView(uid, derby, owned)
        await interaction.followup.send(embed=view.make_embed(), view=view, ephemeral=True)
        view.origin = interaction

    @app_commands.command(name="managers", description="See your managers and shards, and pick who is in charge")
    async def managers(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        derby = await ensure_started(uid)
        player, derby = await load_derby(uid)
        coaches = await load_coaches()
        view = ManagersView(uid, derby, coaches, get_inventory_count(player, "shard_box"))
        payload = await view.payload()
        files = payload.pop("attachments")  # a first message takes files=, only edits take attachments=
        await interaction.followup.send(ephemeral=True, files=files, **payload)
        view.origin = interaction

    @app_commands.command(name="standard", description="Play a Derby Clash match against the bot, or challenge a friend")
    @app_commands.describe(opponent="Leave empty to play the bot, or pick a friend to challenge")
    async def standard(self, interaction: discord.Interaction, opponent: discord.User | None = None):
        enabled, minutes, seconds, rewards = await load_settings()
        if not enabled:
            await interaction.response.send_message("Derby Clash is switched off right now.", ephemeral=True)
            return
        uid = interaction.user.id
        problem, derby, owned = await play_check(uid, minutes)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        coaches = await load_coaches()
        if opponent is None:
            view = DifficultyView(interaction.user, derby, owned, coaches, minutes, seconds, rewards)
            await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)
            view.origin = interaction
            return
        if opponent.bot or opponent.id == uid:
            await interaction.response.send_message("Pick another player (not yourself or a bot).", ephemeral=True)
            return
        problem, _, _ = await play_check(opponent.id, minutes, opponent.display_name, mode="friend")
        if not problem:
            problem, _, _ = await play_check(uid, minutes, mode="friend")
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        PENDING.add(uid)
        PENDING.add(opponent.id)
        view = ChallengeView(interaction.user, opponent, minutes, seconds, rewards, coaches)
        coins, items = rewards["friend_win"]
        embed = discord.Embed(
            title="⚔️ Derby Clash challenge",
            description=f"{interaction.user.mention} challenges {opponent.mention}!\n"
            f"Winner: {reward_text(coins, items)}. Loser: {reward_text(*rewards['loss'])}.\n\n"
            f"{opponent.display_name} has {FRIEND_ASK_SECONDS} seconds to accept.",
            color=CORE.GOLD,
        )
        await interaction.response.send_message(content=opponent.mention, embed=embed, view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="leaderboards", description="Bot wins, friend wins, Odysseys finished and total damage")
    async def leaderboards(self, interaction: discord.Interaction):
        await CORE.load_sibling("modes").leaderboards_command(interaction)

    @app_commands.command(name="profile", description="See your Derby Clash squad, streak, favourite attack and stats")
    @app_commands.describe(player="Whose profile to see (yours if left empty)")
    async def profile(self, interaction: discord.Interaction, player: discord.User | None = None):
        await CORE.load_sibling("modes").profile_command(interaction, player)

    @app_commands.command(name="odyssey", description="5 rounds in a row with the same clubs, ending with a boss. Big prize")
    async def odyssey(self, interaction: discord.Interaction):
        await CORE.load_sibling("modes").odyssey_command(interaction)

    @app_commands.command(name="roulette", description="Random attacks for every club, against the bot or a friend")
    @app_commands.describe(opponent="Leave empty to play the bot, or pick a friend to challenge")
    async def roulette(self, interaction: discord.Interaction, opponent: discord.User | None = None):
        await CORE.load_sibling("modes").roulette_command(interaction, opponent)

    @app_commands.command(name="training", description="Practise against a bot you build yourself (no rewards, no cooldown)")
    async def training(self, interaction: discord.Interaction):
        await CORE.load_sibling("modes").training_command(interaction)

    @app_commands.command(name="skins", description="Pick the arena skin for your matches")
    async def skins(self, interaction: discord.Interaction):
        await CORE.load_sibling("modes").arena_command(interaction)

    @app_commands.command(name="shop", description="Buy attacks, tokens, Odyssey charms and arena skins")
    async def shop(self, interaction: discord.Interaction):
        await CORE.derby_shop_command(interaction)

    @app_commands.command(name="grant", description="Admin: give a player an attack, a manager, manager shards, an attack box or chest, or a shard box")
    @app_commands.describe(user="Who gets it", kind="What to give", name="The attack or manager (not needed for a box)", amount="How many shards or boxes")
    @app_commands.choices(
        kind=[
            app_commands.Choice(name="Attack", value="attack"),
            app_commands.Choice(name="Manager", value="manager"),
            app_commands.Choice(name="Manager shards", value="shards"),
            app_commands.Choice(name="Attack Box (pick 1 of 3 legendaries)", value="box"),
            app_commands.Choice(name="Attack Chest (1 random attack, from the shop)", value="chest"),
            app_commands.Choice(name="Manager Shard Box (1 random shard)", value="shardbox"),
            app_commands.Choice(name="Attack Chest Plus (rare, legendary or ultimate)", value="chestplus"),
            app_commands.Choice(name="Ultra Attack Chest (legendary or ultimate)", value="chestultra"),
            app_commands.Choice(name="Attack Token", value="atktoken"),
            app_commands.Choice(name="HP Token", value="hptoken"),
            app_commands.Choice(name="Odyssey Charm (random)", value="charm"),
            app_commands.Choice(name="Extra Charm Slot", value="charmslot"),
            app_commands.Choice(name="Arena Skin (random)", value="skin"),
        ]
    )
    async def grant(self, interaction: discord.Interaction, user: discord.User, kind: app_commands.Choice[str], name: str = "", amount: int = 1):
        if not await CORE.is_admin(interaction):
            await interaction.response.send_message("Only admins can use this command.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        if kind.value in GRANT_ITEMS:
            item, word = GRANT_ITEMS[kind.value]
            added, held = await CORE.give_item(user.id, item, max(1, min(amount, 20)))
            plural = word + ("es" if word.endswith("x") else "s") if added != 1 else word
            await interaction.followup.send(f"Gave {added} {plural} to {user.mention} (they hold {held}).", ephemeral=True)
            return
        coaches = await load_coaches()
        if kind.value == "attack":
            key = next((a.key for a in (*A.ATTACK_LIST, *A.SANGUE_LIST) if a.tier != "starter" and (a.key == name or CORE.normalise(a.name) == CORE.normalise(name))), None)
            if key is None:
                await interaction.followup.send("I don't know that attack. Pick one from the list.", ephemeral=True)
                return

            def give(d, p, extra):
                mine = d["sangue"]["owned"] if key in A.SANGUE_KEYS else d["attacks"]
                if key in mine:
                    return False
                mine.append(key)
                return True

            added = await derby_edit(user.id, give)
            await interaction.followup.send(f"Gave **{A.ATTACKS[key].name}** to {user.mention}." if added else f"{user.mention} already has it.", ephemeral=True)
            return
        coach = next((c for c in coaches if str(c.id) == name or CORE.normalise(c.name) == CORE.normalise(name)), None)
        if coach is None or coach.starter:
            await interaction.followup.send("I don't know that manager. Pick one from the list (the starter can't be given).", ephemeral=True)
            return
        amount = max(1, min(amount, 100))

        def give_manager(d, p, extra):
            if kind.value == "manager":
                if coach.id not in d["mgr"]["owned"]:
                    d["mgr"]["owned"].append(coach.id)
                d["mgr"]["shards"].pop(str(coach.id), None)
                return "manager"
            if coach.id in d["mgr"]["owned"]:
                return "owned"
            total = shards_of(d, coach) + amount
            if total >= coach.needed:
                d["mgr"]["owned"].append(coach.id)
                d["mgr"]["shards"].pop(str(coach.id), None)
                return "unlocked"
            d["mgr"]["shards"][str(coach.id)] = total
            return f"{total}/{coach.needed}"

        result = await derby_edit(user.id, give_manager)
        await interaction.followup.send(f"{user.mention} and **{coach.name}**: {result}.", ephemeral=True)

    @grant.autocomplete("name")
    async def grant_ac(self, interaction: discord.Interaction, current: str):
        kind = getattr(interaction.namespace, "kind", None)
        wanted = CORE.normalise(current or "")
        if kind == "attack":
            names = [(a.name, a.key) for a in (*A.ATTACK_LIST, *A.SANGUE_LIST) if a.tier != "starter"]
        else:
            names = [(c.name, str(c.id)) for c in await load_coaches() if not c.starter]
        return [app_commands.Choice(name=n[:100], value=v) for n, v in names if wanted in CORE.normalise(n)][:25]


def get_inventory_count(player, key: str) -> int:
    return CORE.get_inventory(player.extra_data).get(key, 0)


async def setup(bot):
    await bot.add_cog(DerbyGroup(bot))


# ---------------------------------------------------------------------------
# The /club info picture: the club, its attacks and your manager
# ---------------------------------------------------------------------------

GREY_TEXT = (170, 172, 182)


def draw_padlock(d, cx, cy, s, fill, hole):
    w, h = s, s * 0.78
    d.arc([cx - w * 0.32, cy - h * 0.95, cx + w * 0.32, cy - h * 0.05], 180, 360, fill=fill, width=max(3, int(s * 0.12)))
    d.rounded_rectangle([cx - w / 2, cy - h * 0.35, cx + w / 2, cy + h * 0.5], radius=int(s * 0.12), fill=fill)
    d.ellipse([cx - s * 0.07, cy - h * 0.1, cx + s * 0.07, cy + h * 0.04], fill=hole)


def grey_picture(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as source:
            im = source.convert("RGBA")
        r, g, b, a = im.split()
        lum = ImageOps.grayscale(im.convert("RGB"))
        out = io.BytesIO()
        Image.merge("RGBA", (lum, lum, lum, a)).save(out, format="PNG")
        return out.getvalue()
    except Exception:
        return data


def render_info_picture(data: bytes, kind: str, tier: str, state: str, attacks, coach: Coach, frame: str, theme: dict) -> bytes:
    """state: 'found' (with its 4 attacks), 'nokit' (owned but not in your squad) or 'locked'."""
    bottom = 638
    W, H = 1100, bottom + 28
    R = 28
    canvas = Image.new("RGB", (W, H), theme["bg"])
    club_bottom = (bottom - 110 - 48) if state == "found" else (bottom - 60 - 26)
    club_box = (60, 60, 620, club_bottom)
    mgr_box = (660, 60, 1040, 440)
    size = (club_box[2] - club_box[0], club_box[3] - club_box[1])
    if state == "locked":
        tile = CORE.make_tile(grey_picture(data), size, "normal", "normal", radius=R)
    else:
        tile = CORE.make_tile(data, size, kind, tier, radius=R)
    canvas.paste(tile, club_box[:2], tile)
    cover = rounded(coach_picture(coach, 380), R)
    canvas.paste(cover, mgr_box[:2], cover)
    if frame and frame != "none" and state != "locked":
        CORE.draw_frame(canvas, club_box, frame, radius=R)
    CORE.draw_frame(canvas, mgr_box, "gold", radius=R)
    d = ImageDraw.Draw(canvas)
    big, row_font, mid, small = CORE.get_font(30), CORE.get_font(23), CORE.get_font(26), CORE.get_font(21)
    x0, x1 = mgr_box[0], mgr_box[2]
    y = 456
    d.rounded_rectangle([x0, y, x1, y + 56], radius=14, fill=theme["slot"], outline=theme["line"], width=2)
    d.text(((x0 + x1) / 2, y + 28), CORE.fit_text(d, coach.name, big, x1 - x0 - 24), font=big, fill=theme["text"], anchor="mm")
    y += 70
    for label, value in (("HP boost", f"+{coach.hp}"), ("ATK boost", f"+{coach.atk}")):
        d.rounded_rectangle([x0, y, x1, y + 50], radius=12, fill=theme["slot"], outline=theme["line"], width=2)
        d.text((x0 + 18, y + 25), f"{label}:", font=row_font, fill=theme["text"], anchor="lm")
        d.text((x1 - 18, y + 25), value, font=row_font, fill=theme["accent"], anchor="rm")
        y += 62
    bx0, bx1 = club_box[0], club_box[2]
    if state == "found":
        d.text((bx0, bottom - 128), "ATTACKS", font=small, fill=GREY_TEXT, anchor="lm")
        cw = (bx1 - bx0 - 12) // 2
        chip_h = 50
        for i, key in enumerate(attacks):
            cx0 = bx0 + (i % 2) * (cw + 12)
            cy0 = bottom - 110 + (i // 2) * (chip_h + 10)
            d.rounded_rectangle([cx0, cy0, cx0 + cw, cy0 + chip_h], radius=12, fill=theme["slot"], outline=theme["line"], width=2)
            if key is None:
                draw_padlock(d, cx0 + 36, cy0 + 27, 30, GREY_TEXT, theme["slot"])
                d.text((cx0 + 66, cy0 + chip_h / 2), "Empty slot", font=small, fill=(130, 132, 142), anchor="lm")
            else:
                a = A.ATTACKS[key]
                d.rounded_rectangle([cx0, cy0, cx0 + 12, cy0 + chip_h], radius=8, fill=a.rgb)
                d.text((cx0 + 28, cy0 + chip_h / 2), CORE.fit_text(d, f"{i + 1}. {a.name}", small, cw - 40), font=small, fill=theme["text"], anchor="lm")
    else:
        by0, by1 = bottom - 60, bottom
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=16, fill=(30, 33, 44))
        if state == "locked":
            draw_padlock(d, (bx0 + bx1) / 2 - 62, by0 + 30, 36, GREY_TEXT, (30, 33, 44))
            d.text(((bx0 + bx1) / 2 - 36, by0 + 30), "Locked", font=mid, fill=GREY_TEXT, anchor="lm")
        else:
            d.text(((bx0 + bx1) / 2, by0 + 30), "Not in your Derby Clash loadout", font=small, fill=GREY_TEXT, anchor="mm")
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


async def info_picture(user_id: int, club, data: bytes, kind: str, tier: str, owned_row) -> bytes:
    """The picture for /club info (the main file calls this)."""
    player, derby = await load_derby(user_id)
    coaches = await load_coaches()
    coach = equipped_coach(derby, coaches)
    frame = (player.extra_data or {}).get(CORE.FRAME_KEY, "none")
    theme = CORE.get_theme(player.extra_data)
    if owned_row is None:
        state, attacks = "locked", None
    elif club.id in derby["squad"]:
        state, attacks = "found", clean_loadout(derby, club.id)
    else:
        state, attacks = "nokit", None
    return await asyncio.to_thread(render_info_picture, data, kind, tier, state, attacks, coach, frame if frame in CORE.FRAMES else "none", theme)
