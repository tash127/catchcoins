"""Derby Clash: the attacks and the battle rules. No Discord code in here, so it can be tested on its own."""

import copy
import random
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Tiers and numbers
# ---------------------------------------------------------------------------

TIERS = ("starter", "common", "rare", "legendary", "ultimate", "sangue")  # sangue: the red attacks that only work in /sangue play (they are not in ATTACK_LIST)
TIER_NAME = {"starter": "Starter", "common": "Common", "rare": "Rare", "legendary": "Legendary", "ultimate": "Ultimate", "sangue": "Sangue"}
TIER_DOT = {"starter": "⚪", "common": "🟢", "rare": "🔵", "legendary": "🟣", "ultimate": "🟡", "sangue": "🔴"}
TIER_RGB = {"starter": (150, 152, 160), "common": (80, 190, 100), "rare": (70, 140, 230), "legendary": (165, 95, 225), "ultimate": (235, 190, 50), "sangue": (214, 40, 52)}
TIER_COOLDOWN = {"starter": 0, "common": 0, "rare": 2, "legendary": 3, "ultimate": 5, "sangue": 2}  # a sangue attack sets its own (see Attack.cd)  # an attack can be used once every N of your turns
CHEST_ODDS = {"common": 58, "rare": 30, "legendary": 10, "ultimate": 2}  # percent, for an attack chest (fixed, not in admin)

SLOTS = 4  # attacks per club; slots 1-3 take anything but an ultimate, slot 4 only a legendary or an ultimate
ULTIMATE_SLOT = 3  # the index of slot 4, the only slot an ultimate can go in (so 1 per club)
MAX_LEGENDARY = 2  # per club (slots 1-4; an ultimate doesn't count)
DEX_CAP = 50  # Dexter Glove can lift a club at most this far above its max HP
TOKEN_ACTIVE = 10  # an Attack Token adds this much to the active club...
TOKEN_BENCH = 5  # ...and this much to each bench club, on top of whatever the attack does
MAX_PER_FAMILY = 2  # clubs of one family in a squad of 3
SQUAD_SIZE = 3

FAMILY_RING = ("England", "Italy", "Spain", "Germany", "France", "Other", "National")  # the seven families (used for squad limits; with FAMILY_BONUS on, each also hits the next for x1.5, the one before for x0.5)
FAMILY_BONUS = False  # the x1.5 / x0.5 family damage bonus is switched off for now; set True to bring it back
WEAK_MULT = 1.5
STRONG_MULT = 0.5

BASE_HP = {"normal": 100, "shiny": 125, "prismatic": 150, "cosmic": 175, "darkvoid": 250, "eclipse": 300, "supernova": 500}  # by the best version used
LEGACY_BONUS = 25  # a legacy club has this much more HP on top of its version
SPECIAL_TIERS = ("cosmic", "eclipse", "supernova")  # the tiers Black Hole knocks out outright
DRAIN_DOT = "🟣"  # shown in text for a club that is being drained


def family_multiplier(attacker_family: str, defender_family: str) -> float:
    """x1.5 against the family after yours in the ring, x0.5 against the one before it, x1 against the rest. Always x1 while FAMILY_BONUS is off."""
    if not FAMILY_BONUS:
        return 1.0
    try:
        a = FAMILY_RING.index(attacker_family)
        d = FAMILY_RING.index(defender_family)
    except ValueError:
        return 1.0
    if (a + 1) % len(FAMILY_RING) == d:
        return WEAK_MULT
    if (a - 1) % len(FAMILY_RING) == d:
        return STRONG_MULT
    return 1.0


def base_hp(is_legacy: bool, best_tier: str) -> int:
    """A club's HP before the manager: the HP of the version it plays as (normal, shiny, ...) plus 25 if it is a legacy club."""
    hp = BASE_HP.get(best_tier, BASE_HP["normal"])
    if is_legacy:
        hp += LEGACY_BONUS
    return hp


@dataclass(frozen=True)
class Attack:
    key: str
    name: str
    tier: str
    info: str
    active: int = 0  # damage to their active club (per hit)
    hits: int = 1  # how many times the active club is hit
    bench_each: int = 0  # damage to each of their other clubs
    all_each: int = 0  # damage to every club of theirs (the active one gets the family multiplier)
    most_hp: int = 0  # damage to their club with the most HP
    least_hp: int = 0  # damage to their club with the least HP
    bench_most: int = 0  # damage to their bench club with the most HP
    drain: int = 0  # damage every turn of yours for a while (on the target club, or on all of them)
    drain_turns: int = 0
    drain_all: bool = False
    stack: bool = False  # can the same drain be on a club twice
    guard: str = ""  # "low" (take N less from their next attack), "roar" (N less for their next turn), "fort" (0 damage), "dummy" (N% chance their next attack misses your active club)
    guard_amount: int = 0
    recoil: int = 0  # HP your active club loses
    ignore_guard: bool = False
    heal: int = 0  # HP your active club gets back (never above its max)
    counter: float = 0.0  # plus this share of the damage their last attack did to you
    per_shiny: int = 0  # plus this much for every club in the match that plays as shiny
    bonus: int = 0  # extra damage to the active club when bonus_if is true: "legacy", "below" (HP under bonus_hp) or "above" (HP over bonus_hp)
    bonus_if: str = ""
    bonus_hp: int = 0
    by_tier: tuple = ()  # extra damage to the active club by its tier, as ((tier, extra), ...): Black Hole's damage when a block stops the knockout
    blackhole: bool = False  # knocks out a cosmic, eclipse or supernova active club outright (a block stops it) and the attacker faints too
    var: bool = False  # heal every club of yours the damage it took from their last attack (VAR Review)
    charge: int = 0  # your next attack deals this much more to the active club
    zoom: bool = False  # their active club takes double damage from your next attack
    bench_turns: int = 0  # your bench clubs take no damage for this many of their turns
    cd_reset: bool = False  # every rare and legendary attack of theirs goes back on full cooldown
    hypno: bool = False  # their next attack hits them instead, and anything good it does is for you
    chance: int = 0  # percent chance the attack works at all (0 = always)
    immune: tuple = ()  # versions this attack does 0 damage to
    steal: int = 0  # HP taken from the active club (at most this much) and added to your active club, even above its max
    self_drain: int = 0  # HP every club of yours loses each turn
    self_drain_turns: int = 0
    random_hit: int = 0  # damage to one random club of theirs (any club, not just the active one)
    retreat: int = 0  # swap your active club for a bench club you pick, the club taken off heals this much
    pressure: int = 0  # their active club takes this many percent more from your attacks...
    pressure_turns: int = 0  # ...for this many of your attacks
    revive: int = 0  # bring back a fainted club with this many percent of its HP
    glow: int = 0  # heal every club of yours this much; a club that was already full gets this much more max HP, once
    extra_turn: bool = False  # their next turn is skipped, so you act again
    cd_minus: int = 0  # all your cooldowns go down by this much extra
    double: bool = False  # use two of your other attacks at once
    negate: bool = False  # their next attack does nothing if it is a starter or common (Woodwork)
    lock: int = 0  # the attack their club uses next can't be used for this many of their turns (Hold Up Play)
    snipe: int = 0  # a bench club of theirs with this much HP or less is knocked out (Brexit Tackle)
    goodbye: bool = False  # your active club faints, the next one comes in at full HP and on its first turn may use 2 attacks at once, ignoring cooldowns (Super Sub)
    odyssey_mult: int = 1  # the damage is multiplied by this in an Odyssey (Riptide Champion)
    per_special: int = 0  # plus this much for every cosmic, eclipse or supernova club in the match, on both sides, fainted ones too (Gravity Wall)
    per_alive: int = 0  # damage to the active club: this much for every living club of yours (Team Spirit)
    seq: tuple = ()  # several hits on the active club, one damage number each
    pick: tuple = ()  # the damage to the active club is one of these numbers, each equally likely (Crimson Blade: 40 or 60)
    delayed: int = 0  # 0 damage now; on your next attack a shot arrives and does this much to the active club (Halfway Line Shot)
    ramp: tuple = ()  # damage to the active club by how often this side has used the attack in this match; the last number repeats (Giant Boost)
    random_times: int = 1  # how many times random_hit happens (Threepeater)
    pincer: int = 0  # this much to their club with the most HP and this much to their club with the least HP (a different club when they have two or more)
    starburst: int = 0  # this much to a supernova club of theirs (the active one first, else the one with the most HP) ...
    starburst_else: int = 0  # ... or this much to one random club of theirs when they have no supernova club
    roulette: bool = False  # their living club with the most HP is knocked out (a block stops it), and 50% your active club is too (Russian Roulette)
    sideline: bool = False  # after the damage their active club swaps with their living bench club with the least HP
    fridge: int = 0  # for this many of their turns their rare attacks do nothing to your clubs (Lucky Fridge)
    frost: int = 0  # their clubs can't heal in any way for this many of their turns (Frostbite)
    weaken: int = 0  # their next attacks do this much less damage per hit...
    weaken_turns: int = 0  # ...for this many of their attacks (Intimidate)
    halve_next: bool = False  # their next attack does half damage (Zoom Out Surge)
    repeat_last: bool = False  # uses your previous attack(s) twice; 50 to the active club when there was none (OHHHH AGAIN AGAIN)
    golden: bool = False  # when it knocks out their active club you attack again straight away; that extra attack can't give another (Golden Goal)
    fresh: bool = False  # all your rare and legendary attacks are ready again (Fresh Legs)
    heal_all: int = 0  # heal every living club of yours this much (Fan Chant)
    cd: int = -1  # this attack's own cooldown (a sangue attack: 2 or 4); -1 = the one of its rarity
    random_distinct: bool = False  # random_hit hits different clubs each time (Nine Lives)
    seal: bool = False  # their clubs can't use sangue attacks on their next turn (Sigil Seal)
    red: bool = False  # knocks out one of their living Dark Void clubs, active or bench, picked at random (a block stops it) (RED)

    @property
    def cooldown(self) -> int:
        return self.cd if self.cd >= 0 else TIER_COOLDOWN[self.tier]

    @property
    def dot(self) -> str:
        return TIER_DOT[self.tier]

    @property
    def rgb(self):
        return TIER_RGB[self.tier]

    @property
    def total(self) -> int:
        """Everything it deals when it hits all three clubs (a rough size of the attack)."""
        return (
            self.active * self.hits + self.bench_each * 2 + self.all_each * 3 + self.most_hp + self.least_hp + self.bench_most
            + self.drain * self.drain_turns * (3 if self.drain_all else 1) + self.random_hit * self.random_times
            + sum(self.seq) + self.pincer * 2 + self.starburst + (sum(self.pick) // len(self.pick) if self.pick else 0) + self.delayed
        )


def _a(key, name, tier, info, **kw):
    return Attack(key=key, name=name, tier=tier, info=info, **kw)


ATTACK_LIST = (
    # starters: every club has them
    _a("basic", "Basic attack", "starter", "15 to the active club", active=15),
    _a("quick", "Quick attack", "starter", "5 to every club", all_each=5),
    _a("lowblock", "Low block", "starter", "5 to the active club, you take 5 less from their next attack", active=5, guard="low", guard_amount=5),
    # common: from attack chests, no cooldown
    _a("lowblock2", "Low Block 2", "common", "10 to the active club, you take 10 less from their next attack", active=10, guard="low", guard_amount=10),
    _a("shoulder", "Shoulder Charge", "common", "25 to the club with the most HP, you take 5 less from their next attack", most_hp=25, guard="low", guard_amount=5),
    _a("controlled", "Controlled Shot", "common", "25 to the active club, ignores all blocks", active=25, ignore_guard=True),
    _a("basic2", "Basic Attack 2", "common", "30 to the active club", active=30),
    _a("longshot", "Long Shot", "common", "30 to the club with the least HP", least_hp=30),
    _a("quick2", "Quick Attack 2", "common", "10 to every club", all_each=10),
    _a("counter", "Counter", "common", "10 to the active club, plus half of what their last attack did to you", active=10, counter=0.5),
    _a("emotional", "Emotional Damage", "common", "5 to the active club every turn for 10 turns", drain=5, drain_turns=10),
    _a("inspire", "Inspire", "common", "5 to the active club, your bench takes 0 damage for 2 turns", active=5, bench_turns=2),
    _a("timetravel", "Time Travel", "common", "50 to a legacy club, 10 to any other club", active=10, bonus=40, bonus_if="legacy"),
    _a("zoom", "Zoom In Surge", "common", "0 damage, their active club takes double from your next attack", zoom=True),
    _a("shinyench", "Shiny Enchantment", "common", "20 to the active club, +10 for every shiny club in the match", active=20, per_shiny=10),
    _a("onetwo", "One Two Charge", "common", "10 to the active club, your next attack deals +20 to the active club", active=10, charge=20),
    _a("single", "Single Charge", "common", "0 damage, your next attack deals +30 to the active club", charge=30),
    _a("loose", "On The Loose", "common", "Your normal clubs take 0 damage on their next turn", guard="loose"),
    _a("clinical", "Clinical Edge", "common", "25 to the active club, +10 if it has under 100 HP", active=25, bonus=10, bonus_if="below", bonus_hp=100),
    _a("interception", "Interception", "common", "Their next attack hits your bench club with the most HP instead of the active club", guard="intercept"),
    _a("pressure", "Pressure", "common", "10 to the active club, then it takes 25% more from your next 2 attacks", active=10, pressure=25, pressure_turns=2),
    _a("stamina", "Stamina Drain", "common", "10 to the active club every turn for 4 turns", drain=10, drain_turns=4),
    _a("highblock", "High Block", "common", "15 to the active club, you take 20 less from their next attack", active=15, guard="low", guard_amount=20),
    _a("woodwork", "Woodwork", "common", "10 to the active club, their next attack does nothing if it's a starter or common", active=10, negate=True),
    _a("friendly", "Friendly Fire", "common", "50 to the active club, your active club loses 50 HP too", active=50, recoil=50),
    _a("gravity", "Gravity Wall", "common", "10 to the active club, +10 for every cosmic, eclipse or supernova club in the match", active=10, per_special=10),
    _a("teamspirit", "Team Spirit", "common", "10 to the active club for every living club of yours", per_alive=10),
    _a("intimidate", "Intimidate", "common", "10 to the active club, their next 2 attacks do 10 less damage", active=10, weaken=10, weaken_turns=2),
    _a("zoomout", "Zoom Out Surge", "common", "5 to the active club, their next attack does half damage", active=5, halve_next=True),
    _a("warmup", "Warm Up", "common", "5 to the active club, all your cooldowns go down by 1 more", active=5, cd_minus=1),
    _a("switchblade", "Switchblade", "common", "20 to the bench club with the most HP", bench_most=20),
    _a("fanchant", "Fan Chant", "common", "Heal all your clubs 10 HP", heal_all=10),
    _a("giantboost", "Giant Boost", "common", "10 to the active club, then 20, 30, 40, 50, 60 on each later use, 60 after that", ramp=(10, 20, 30, 40, 50, 60)),
    # rare: cooldown 2
    _a("spirit", "Spirit Roar", "rare", "10 to each bench club, all your clubs take 50 less on their next turn", bench_each=10, guard="roar", guard_amount=50),
    _a("slide", "Slide Tackle", "rare", "5 to every club, then 5 more to every club on each of their next 2 turns", all_each=5, drain=5, drain_turns=2, drain_all=True, stack=True),
    _a("glancing", "Glancing Header", "rare", "40 to the active club, 10 to the bench club with the most HP", active=40, bench_most=10),
    _a("marking", "Man Marking", "rare", "20 to the active club, 15 to each bench club", active=20, bench_each=15),
    _a("touch", "Double Touch", "rare", "25 to each bench club", bench_each=25),
    _a("through", "Through Ball", "rare", "30 to the club with the least HP, 15 to the bench club with the most HP", least_hp=30, bench_most=15),
    _a("lightning", "Lightning Burst", "rare", "30 to the active club, 20 to the bench club with the most HP", active=30, bench_most=20),
    _a("cross", "Edged Cross", "rare", "10 to the active club, 20 to each bench club", active=10, bench_each=20),
    _a("snap", "Snap Strike", "rare", "50 to the active club", active=50),
    _a("cola", "Cola Drink", "rare", "Heal your active club 40 HP", heal=40),
    _a("bicycle", "Bicycle Kick", "rare", "50% chance to deal 100 to the active club, otherwise 0", active=100, chance=50),
    _a("lockdown", "Lockdown", "rare", "All your clubs take 75 less on their next turn", guard="roar", guard_amount=75),
    _a("delayed", "Delayed Action", "rare", "0 damage, all their rare and legendary attacks go back on full cooldown", cd_reset=True),
    _a("tiki", "Tiki Taka", "rare", "10 to every club each turn for 3 turns", drain=10, drain_turns=3, drain_all=True),
    _a("dipping", "Dipping Shot", "rare", "30 to the active club, +30 if it has over 100 HP", active=30, bonus=30, bonus_if="above", bonus_hp=100),
    _a("holdup", "Hold Up Play", "rare", "10 to the active club, the attack their club uses next can't be used for 4 turns", active=10, lock=4),
    _a("dummy", "Dummy Run", "rare", "0 damage, their next attack has a 50% chance to miss your active club (bench clubs still get hit)", guard="dummy", guard_amount=50),
    _a("underdog", "Underdog", "rare", "25 to the active club, +50 if it has more HP than your active club", active=25, bonus=50, bonus_if="stronger"),
    _a("brexit", "Brexit Tackle", "rare", "30 to the active club, a bench club with 50 HP or less is knocked out", active=30, snipe=50),
    _a("sideline", "Sideline", "rare", "25 to the active club, then it swaps with their bench club with the least HP", active=25, sideline=True),
    _a("fridge", "Lucky Fridge", "rare", "0 damage, their rare attacks do nothing to your clubs for 2 turns", fridge=2),
    _a("frostbite", "Frostbite", "rare", "5 to every club, their clubs can't heal in any way for 3 turns", all_each=5, frost=3),
    _a("freshlegs", "Fresh Legs", "rare", "0 damage, all your rare and legendary attacks are ready again", fresh=True),
    _a("threepeater", "Threepeater", "rare", "3 hits of 20 on random clubs of theirs", random_hit=20, random_times=3),
    _a("pincer", "Pincer Press", "rare", "30 to the club with the most HP and 30 to the club with the least HP", pincer=30),
    # legendary: cooldown 3
    _a("fort", "Aerial Fort", "legendary", "Their next attack does 0 damage to all your clubs, 30 to the active club", active=30, guard="fort"),
    _a("dribble", "Momentum Dribbling", "legendary", "50 to the active club, then 10 to that club on each of their next 5 turns", active=50, drain=10, drain_turns=5),
    _a("finishing", "Phenomenal Finishing", "legendary", "90 to the active club", active=90),
    _a("blitz", "Blitz Curler", "legendary", "50 to the active club, 20 to each other club", active=50, bench_each=20),
    _a("header", "Bullet Header", "legendary", "100 to the active club, your active club loses 10 HP", active=100, recoil=10),
    _a("var", "VAR Review", "legendary", "0 damage, every club of yours heals the damage it took from their last attack", var=True),
    _a("retreat", "Retreat", "legendary", "Swap your active club for a bench club you pick, the club you take off heals 30 HP", retreat=30),
    _a("ambi", "Ambidexterity", "legendary", "Use 2 of your attacks at once: any attack, then a rare or lower one", double=True),
    _a("gegen", "Gegenpress", "legendary", "30 to every club", all_each=30),
    _a("lastman", "Last Man", "legendary", "60 to the active club, 150 if all your other clubs have fainted", active=60, bonus=90, bonus_if="last"),
    _a("xfactor", "X Factor", "legendary", "90 to a random club of theirs", random_hit=90),
    _a("irish", "Super Sub", "legendary", "Club faints; next one comes in at full HP, uses 2 attacks, no cooldowns (max 1 legendary/ultimate)", goodbye=True),
    _a("amigo", "Amigo", "legendary", "60 to the active club, 90 with one other living club of the same family, 120 with two", active=60, bonus=30, bonus_if="friend"),
    _a("derbydex", "Derby Dexterity", "legendary", "75 to the active club, 125 if it didn't start the match as their active club", active=75, bonus=50, bonus_if="sub"),
    _a("hattrick", "Halfway Line Shot", "legendary", "0 damage now, but on your next attack the shot arrives: 100 to the active club", delayed=100),  # the key stays "hattrick" so saved loadouts keep it
    _a("goldengoal", "Golden Goal", "legendary", "60 to the active club, if it is knocked out you attack again straight away", active=60, golden=True),
    _a("again", "OHHHH AGAIN AGAIN", "legendary", "Uses your previous attack twice (50 to the active club if you have none)", repeat_last=True),
    # ultimate: cooldown 5, slot 4
    _a("hypnosis", "Hypnosis", "ultimate", "Their next attack hits them instead, and any heal or block it gives goes to you", hypno=True),
    _a("glove", "Dexter Glove", "ultimate", "Steal 50 HP from the active club and add it to yours, up to 50 above max", active=50, steal=50),
    _a("pulga", "Pulga's Instinct", "ultimate", "50% chance to deal 300 to the active club, otherwise 0", active=300, chance=50),
    _a("krnl", "Krnl Superuser", "ultimate", "50 to every club each turn for 2 turns (300 in all), your clubs lose 5 each turn for 2 turns", drain=50, drain_turns=2, drain_all=True, self_drain=5, self_drain_turns=2),
    _a("vsyk", "Max Effort Sprint", "ultimate", "141 to a random club of theirs", random_hit=141),
    _a("goldcard", "Gold Card", "ultimate", "Their next turn is skipped so you attack again, and your cooldowns go down by 1", extra_turn=True, cd_minus=1),
    _a("lifeline", "Miracle Lifeline", "ultimate", "Bring back one fainted club with half its HP", revive=50),
    _a("glow", "Ayxanov Glow", "ultimate", "Heal all your clubs 30 HP, a club already at full HP gets +30 max HP (once)", glow=30),
    _a("blackhole", "Black Hole", "ultimate", "Knocks out a cosmic, eclipse or supernova club but yours faints too. A block stops it. 100 to others", active=100, by_tier=(("cosmic", 100), ("eclipse", 200), ("supernova", 400)), blackhole=True),
    _a("riptide", "Riptide Champion", "ultimate", "100 to the active club and 10 to each bench club (200 and 20 in an Odyssey)", active=100, bench_each=10, odyssey_mult=2),
    _a("starburst", "Starburst", "ultimate", "500 to a supernova club of theirs (even on the bench), else 200 to a random club", starburst=500, starburst_else=200),
    _a("roulette", "Russian Roulette", "ultimate", "Knocks out their club with the most HP (a block stops it), 50% chance yours faints too", roulette=True),
)
# Sangue attacks: only for /sangue play (loadouts made with /sangue setup). Not in ATTACK_LIST, so chests, Roulette, bots, Season and the normal loadout never see them.
# Tier 1 can be used once every 2 turns, tier 2 once every 4. A Blood Moon Chest gives one you don't own, all equally likely.
SANGUE_LIST = (
    _a("bite", "Bite", "sangue", "10 to the active club", active=10, cd=2),
    _a("bloodbite", "Blood Bite", "sangue", "30 to the active club", active=30, cd=2),
    _a("bloodstrike", "Blood Strike", "sangue", "50 to the active club", active=50, cd=2),
    _a("transfusion", "Transfusion", "sangue", "30 to the active club and heal your active club 30 HP", active=30, heal=30, cd=2),
    _a("leech", "Leech", "sangue", "10 to every club each turn for 3 turns", drain=10, drain_turns=3, drain_all=True, cd=2),
    _a("crimsonblade", "Crimson Blade", "sangue", "40 or 60 to the active club, 50% each", pick=(40, 60), cd=2),
    _a("openwound", "Open Wound", "sangue", "15 to the active club every turn for 5 turns", drain=15, drain_turns=5, cd=2),
    _a("bloodbath", "Bloodbath", "sangue", "100 to the active club", active=100, cd=4),
    _a("ninelives", "Nine Lives", "sangue", "90 to 2 different random clubs of theirs", random_hit=90, random_times=2, random_distinct=True, cd=4),
    _a("pentagram", "Pentagram", "sangue", "50 to every club", all_each=50, cd=4),
    _a("sigilseal", "Sigil Seal", "sangue", "0 damage, they can't use any sangue attack on their next turn", seal=True, cd=4),
    _a("red", "RED", "sangue", "Knocks out one of their Dark Void clubs, active or bench (a block stops it)", red=True, cd=4),
    _a("execution", "Execution", "sangue", "60 to the active club, 200 if it has under 200 HP", active=60, bonus=140, bonus_if="below", bonus_hp=200, cd=4),
    _a("bloodlust", "Bloodlust", "sangue", "0 damage, your next attack deals +100 to the active club", charge=100, cd=4),
)
SANGUE_TIER_1 = tuple(a for a in SANGUE_LIST if a.cd == 2)  # once every 2 turns
SANGUE_TIER_2 = tuple(a for a in SANGUE_LIST if a.cd == 4)  # once every 4 turns
BOT_NO_SANGUE = ("red",)  # the Dark Void bot never gets these
SANGUE_KEYS = tuple(a.key for a in SANGUE_LIST)
ATTACKS = {a.key: a for a in ATTACK_LIST}
ATTACKS.update({a.key: a for a in SANGUE_LIST})
# not in any list: what OHHHH AGAIN AGAIN does when you haven't attacked yet
FALLBACK = Attack(key="again50", name="OHHHH AGAIN AGAIN", tier="starter", info="50 to the active club", active=50)


def _atk(key: str) -> Attack:
    return ATTACKS[key] if key in ATTACKS else FALLBACK
STARTERS = tuple(a.key for a in ATTACK_LIST if a.tier == "starter")
RENAMED = {"strike2": "through"}  # an attack that was replaced: players who had the old one get the new one
DEFAULT_LOADOUT = ["basic", "quick", "lowblock", None]
BOX_CHOICES = ("blitz", "dribble", "finishing")  # the free first attack box offers these three legendaries (never an ultimate)
CHEST_POOL = tuple(a.key for a in ATTACK_LIST if a.tier != "starter")  # what an attack chest can give

# Odyssey charms: used once per Odyssey (a "passive" one works by itself). In a grey box with their emoji, like the rarity dot of an attack.
CHARMS = {
    "secondwind": {"name": "Second Wind", "emoji": "🛟", "info": "The first club that would faint stays up on 50 HP instead", "passive": True, "hp": 50},
    "overcharge": {"name": "Overcharge", "emoji": "⚡", "info": "Your next attack deals +100 to the active club", "passive": False},
    "rewind": {"name": "Rewind", "emoji": "🕰️", "info": "Every attack of yours is ready again", "passive": False},
    "tidal": {"name": "Tidal Heal", "emoji": "🌊", "info": "Heal one club of yours 200 HP", "passive": False, "needs_club": True},
    "freeze": {"name": "Freeze", "emoji": "🧊", "info": "The opponent misses their next turn", "passive": False},
    "phoenix": {"name": "Phoenix", "emoji": "🐦‍🔥", "info": "Bring back a fainted club with 150 HP", "passive": False},
    "reroll": {"name": "Reroll Tide", "emoji": "🎲", "info": "Re-roll your Tide modifier at the start of the run", "passive": True},
    "sub": {"name": "Substitution", "emoji": "🔄", "info": "Swap your active club for free, then attack", "passive": False, "needs_club": True},
    "mirror": {"name": "Mirror", "emoji": "🪞", "info": "The next attack against you is sent back at the attacker", "passive": False},
    "secondhalf": {"name": "Second Half", "emoji": "⏭️", "info": "Your next attack is used twice", "passive": False},
    "sharp": {"name": "Sharpshooter", "emoji": "🎯", "info": "Your next attack ignores blocks", "passive": False},
    "glove": {"name": "Sterile Dexter Glove", "emoji": "🧤", "info": "Your next attack also heals your active club for half the damage it deals", "passive": False},
    "freshlegs": {"name": "Fresh Legs", "emoji": "🦵", "info": "Every club you bring on from the bench gets +100 HP (once per club)", "passive": True, "hp": 100},
    "meltcd": {"name": "Cooldown Melt", "emoji": "♨️", "info": "For your next attack all cooldowns are ignored, and the attack doesn't go on cooldown", "passive": False},
    "varcheck": {"name": "VAR Check", "emoji": "📺", "info": "Undo their last attack: your clubs get the lost HP back and their attack goes on cooldown again", "passive": False},
}
CHARM_KEYS = tuple(CHARMS)


def attack_line(key: str) -> str:
    a = ATTACKS[key]
    return f"{a.dot} **{a.name}**: {a.info}"


def roll_chest(owned, rng=random) -> str | None:
    """A random attack you don't own yet (58% common, 30% rare, 10% legendary, 2% ultimate). None when you own them all.

    If you own every attack of the rolled rarity, the odds are shared out between the rarities you still lack."""
    owned = set(owned)
    left = {tier: [k for k in CHEST_POOL if ATTACKS[k].tier == tier and k not in owned] for tier in CHEST_ODDS}
    odds = {tier: weight for tier, weight in CHEST_ODDS.items() if left[tier]}
    if not odds:
        return None
    tier = rng.choices(list(odds), weights=list(odds.values()))[0]
    return rng.choice(left[tier])


def box_options(owned) -> list:
    """The three attacks the free attack box offers. If you already have some, other legendaries fill the gap."""
    owned = set(owned)
    options = [k for k in BOX_CHOICES if k not in owned]
    if len(options) < 3:
        extra = [a.key for a in ATTACK_LIST if a.tier == "legendary" and a.key not in owned and a.key not in options]
        options += extra
    return options[:3]


def validate_loadout(slots, owned=None, sangue: bool = False) -> str | None:
    """None when a club's four slots are fine, else the reason they aren't. Sangue attacks only pass with `sangue` (the /sangue setup loadouts),
    and there they may go in any slot, slot 4 included."""
    slots = list(slots) + [None] * (SLOTS - len(slots))
    if len(slots) != SLOTS:
        return "A club has 4 attack slots."
    if any(s is None for s in slots[:3]):
        return "Slots 1 to 3 can't be empty."
    chosen = [s for s in slots if s is not None]
    if any(s not in ATTACKS for s in chosen):
        return "That attack doesn't exist."
    if len(set(chosen)) != len(chosen):
        return "A club can't have the same attack twice."
    if not sangue and any(ATTACKS[s].tier == "sangue" for s in chosen):
        return "Sangue attacks only work in /sangue play. Put them on your clubs with /sangue setup."
    if slots[ULTIMATE_SLOT] is not None and ATTACKS[slots[ULTIMATE_SLOT]].tier not in (("legendary", "ultimate", "sangue") if sangue else ("legendary", "ultimate")):
        return "Slot 4 only takes a legendary or an ultimate attack." if not sangue else "Slot 4 only takes a legendary, an ultimate or a sangue attack."
    if any(ATTACKS[s].tier == "ultimate" for s in slots[:ULTIMATE_SLOT] if s is not None):
        return "An ultimate attack only goes in slot 4."
    if sum(1 for s in chosen if ATTACKS[s].tier == "legendary") > MAX_LEGENDARY:
        return f"A club can have at most {MAX_LEGENDARY} legendary attacks."
    if not any(ATTACKS[s].tier in ("starter", "common") for s in chosen):
        return "Every club needs at least 1 starter or common attack, so it always has one to use."
    if owned is not None:
        owned = set(owned) | set(STARTERS)
        if any(s not in owned for s in chosen):
            return "You don't own that attack."
    return None


MAX_SQUAD_ULTIMATES = 1  # a whole squad (all 3 clubs together) can hold this many ultimate attacks
PAIR_BIG_TIERS = ("legendary", "ultimate", "sangue")  # Super Sub: only 1 of its 2 attacks may come from these tiers


def has_ultimate(kit) -> bool:
    return any(k and ATTACKS[k].tier == "ultimate" for k in kit)


def validate_squad(kits) -> str | None:
    """None when the clubs' attacks together hold at most 1 ultimate, else the reason they don't."""
    if sum(1 for kit in kits for k in kit if k and ATTACKS[k].tier == "ultimate") > MAX_SQUAD_ULTIMATES:
        return "Your whole squad can only have 1 ultimate attack."
    return None


def limit_ultimates(kits) -> list:
    """The same kits, but only the first ultimate in the squad is kept; any other ultimate leaves its slot 4 empty."""
    out, seen = [], 0
    for kit in kits:
        kit = list(kit)
        for i, k in enumerate(kit):
            if k and ATTACKS[k].tier == "ultimate":
                seen += 1
                if seen > MAX_SQUAD_ULTIMATES:
                    kit[i] = None
        out.append(kit)
    return out


# ---------------------------------------------------------------------------
# The battle
# ---------------------------------------------------------------------------


@dataclass
class BClub:
    club_id: int
    name: str
    family: str  # one of FAMILY_RING
    max_hp: int
    attacks: list  # four slots: attack keys or None
    tier: str = "normal"  # which version of the club the picture shows
    legacy: bool = False
    kind: str = "normal"  # what the card looks like: normal, featured, legacy, or the tier
    hp: int | None = None
    cd: dict = field(default_factory=dict)  # attack key -> turns of yours before it can be used again
    drains: list = field(default_factory=list)  # [{"key", "name", "dmg", "turns", "owner"}]
    fainted: bool = False
    glowed: bool = False  # already got the max HP bonus from Ayxanov Glow
    free_first: bool = False  # Super Sub: on its first turn it ignores cooldowns and may use 2 attacks at once (an ultimate too)
    sacrificed: bool = False  # it left on purpose (Super Sub): nothing saves it from fainting

    def __post_init__(self):
        if self.hp is None:
            self.hp = self.max_hp

    @property
    def alive(self) -> bool:
        return self.hp > 0


@dataclass
class BSide:
    name: str
    clubs: list
    user_id: int | None = None  # None for the bot
    atk_boost: int = 0
    manager_name: str = ""
    difficulty: str = ""  # "easy", "medium", "hard", "extreme" for a bot
    active: int | None = None
    guard: dict | None = None
    missed: int = 0
    charge: int = 0  # extra damage for this side's next attack
    zoom_target: int | None = None  # the club of the other side that takes double from this side's next attack
    bench_turns: int = 0  # turns left in which this side's bench takes no damage
    hypnotized: bool = False  # this side's next attack turns on itself
    last_taken: int = 0  # HP this side lost to the other side's last attack
    last_hits: dict = field(default_factory=dict)  # club index -> HP that club lost to the other side's last attack (VAR Review)
    last_protect: bool = False  # this side's last attack was a block (the bot doesn't block twice in a row, so fights can't stall)
    pressure_target: int | None = None  # the club of the other side that takes extra damage from this side's attacks
    pressure_pct: int = 0
    pressure_turns: int = 0  # attacks of this side the pressure still lasts for
    swapping: bool = False  # this side must send in a different club (Retreat)
    attack_tokens: tuple = ()  # attack keys that carry an Attack Token: +TOKEN_ACTIVE to the active club and +TOKEN_BENCH to each bench club
    hit_mod: int = 0  # flat damage added to (or taken off) every hit this side makes (Odyssey Tide modifiers)
    take_mod: int = 0  # flat damage taken off every hit this side receives
    home_dmg: int = 0  # Season home advantage: extra damage on every hit this side makes
    home_guard: int = 0  # Season home advantage: damage taken off every hit this side receives
    first_bonus: int = 0  # extra damage on this side's first attack of the match
    no_heal: bool = False  # attack heals do nothing for this side
    cd_plus: int = 0  # this side's rare, legendary and ultimate attacks start this many turns higher
    saves: list = field(default_factory=list)  # [{"key", "name", "emoji", "hp"}]: the next club to faint stays up with this HP instead
    used_saves: list = field(default_factory=list)  # keys of the saves that were used
    woodwork: bool = False  # this side's next starter or common attack does nothing
    lock_next: int = 0  # the attack this side uses next can't be used for this many turns
    goodbye: bool = False  # the next club this side sends in comes in at full HP with a free first attack
    mirror: bool = False  # the next attack against this side is sent back at the attacker
    sharp: bool = False  # this side's next attack ignores blocks
    sharp_active: bool = False
    shot: int = 0  # Halfway Line Shot: the shot that arrives with this side's attack now
    shot_wait: int = 0  # ...and the one fired this turn, which arrives with the next attack
    leech: bool = False  # Sterile Dexter Glove charm: this side's next attack heals its active club for half the damage it deals
    melt: bool = False  # Cooldown Melt charm: this side's next attack ignores every cooldown and doesn't start one
    fresh_legs: int = 0  # Fresh Legs charm: HP a club gets when it comes on from the bench (0 = no charm)
    legs_given: list = field(default_factory=list)  # the clubs that already got the Fresh Legs HP
    repeat_next: bool = False  # this side's next attack is used twice
    freeze_pending: bool = False  # the other side misses its next turn
    charm_used: list = field(default_factory=list)
    starter: int | None = None  # the club this side started the match with (Derby Dexterity)
    last_used: list = field(default_factory=list)  # the attack keys of this side's last attack turn (OHHHH AGAIN AGAIN)
    ramp_used: int = 0  # how often this side has used a ramping attack in this match (Giant Boost)
    weak: int = 0  # damage taken off every hit this side makes for its next weak_turns attacks (Intimidate)
    weak_turns: int = 0
    halve_next: bool = False  # this side's next attack does half damage (Zoom Out Surge)
    frost_turns: int = 0  # this side's clubs can't heal for this many of its turns (Frostbite)
    fridge_turns: int = 0  # the other side's rare attacks do nothing to this side's clubs for this many of its turns (Lucky Fridge)
    bonus_turn: bool = False  # this side's current attack is the extra one a Golden Goal gave
    halve: bool = False  # Sangue mode: this side's clubs take half damage from every attack that isn't a sangue attack (the Dark Void bot)
    no_sangue: int = 0  # this side can't use sangue attacks for this many of its turns (Sigil Seal)

    @property
    def is_bot(self) -> bool:
        return self.user_id is None

    @property
    def total_hp(self) -> int:
        return sum(c.hp for c in self.clubs)

    @property
    def total_max(self) -> int:
        return sum(c.max_hp for c in self.clubs)

    def alive_clubs(self) -> list:
        return [i for i, c in enumerate(self.clubs) if c.alive]


class Battle:
    """Two sides of three clubs. The sides take turns; the caller drives it:

        pick starters -> start(first) -> loop: resolve picks, begin_turn(), act(slot) ...
    """

    def __init__(self, sides, rng=None):
        self.sides = list(sides)
        self.rng = rng or random.Random()
        self.turn = 0  # whose turn it is
        self.rounds = 0  # attacks made so far
        self.winner: int | None = None
        self.result: str = ""  # "ko" or "resign"
        self.need_pick: list = []  # sides that must pick a club to send in
        self.last_events: list = []
        self.dealt = [0, 0]  # damage each side's attacks and drains have done to the other side
        self.odyssey = False  # some attacks are stronger in an Odyssey
        self.storm = 0  # Storm Surge: this much damage to every club every `storm_every` attacks
        self.storm_every = 4
        self.round_limit: int | None = None  # a Season match ends in a draw once this many attacks have been made (both sides together)
        self.draw = False  # the match ended with nobody wiped out
        self.legend_cd = TIER_COOLDOWN["legendary"]  # a legendary attack's cooldown in this match (Season sets 4, frost 5)
        self.common_mod = 0  # Season weather (rain): starter and common attacks do this much less damage
        self.multi_mod = 0  # Season weather (wind): attacks that hit several clubs do this much less damage to each

    # -- helpers -----------------------------------------------------------
    @property
    def finished(self) -> bool:
        return self.winner is not None or self.draw

    def check_limit(self) -> bool:
        """Ends the match as a draw if the attack limit is reached and nobody has won. True when the match is over (either way)."""
        if self.winner is None and not self.draw and self.round_limit is not None and self.rounds >= self.round_limit:
            self.draw = True
            self.result = "draw"
            self.last_events = ["🤝 Full time: nobody was wiped out, so it is a draw."]
        return self.finished

    def cd_of(self, key: str) -> int:
        """The cooldown of an attack in this match: its rarity's, except that a legendary attack can be set per match."""
        atk = ATTACKS[key]
        return self.legend_cd if atk.tier == "legendary" else atk.cooldown

    def foe(self, side: int) -> int:
        return 1 - side

    def active_club(self, side: int):
        s = self.sides[side]
        return s.clubs[s.active] if s.active is not None else None

    def start(self, first: int):
        """Everyone starts on cooldown: a rare is usable from your 2nd turn, a legendary from your 3rd."""
        self.turn = first
        for s in self.sides:
            if s.active is not None:
                s.starter = s.active
            for c in s.clubs:
                c.cd = {k: self.cd_of(k) - 1 + s.cd_plus for k in c.attacks if k and ATTACKS[k].cooldown > 0}

    def no_cd(self, side: int) -> bool:
        """The active club of this side ignores cooldowns right now (the Super Sub's first turn, or the Cooldown Melt charm)."""
        club = self.active_club(side)
        return bool(club is not None and (club.free_first or self.sides[side].melt))

    def remaining(self, side: int, slot: int) -> int:
        club = self.active_club(side)
        key = club.attacks[slot]
        if key is None:
            return 99
        return 0 if self.no_cd(side) else club.cd.get(key, 0)

    def fresh_legs_boost(self, side: int, index: int, events: list):
        """Fresh Legs: a club that comes on from the bench gets extra HP, once per club (not the club the match started with)."""
        s = self.sides[side]
        club = s.clubs[index]
        if s.fresh_legs <= 0 or s.starter is None or index == s.starter or index in s.legs_given or not club.alive:
            return
        s.legs_given.append(index)
        club.hp += s.fresh_legs
        events.append(f"🦵 Fresh Legs: {club.name} comes on with +{s.fresh_legs} HP ({club.hp}).")

    def _single_block(self, side: int, atk: Attack) -> str:
        """Why an attack can't be used at all right now, apart from its cooldown ("" when nothing stops it)."""
        s = self.sides[side]
        if atk.retreat and not [i for i in s.alive_clubs() if i != s.active]:
            return "No other club to send in"
        if atk.revive and not any(c.fainted for c in s.clubs):
            return "No fainted club"
        if atk.goodbye and not [i for i in s.alive_clubs() if i != s.active]:
            return "Your last club"
        if atk.tier == "sangue" and s.no_sangue > 0:
            return "Sealed this turn"
        return ""

    def combo_firsts(self, side: int, ambi_slot: int) -> list:
        """The slots that can be the first attack of Ambidexterity: ready, not an ultimate, not Ambidexterity itself."""
        club = self.active_club(side)
        out = []
        for i, k in enumerate(club.attacks):
            if i == ambi_slot or k is None or (club.cd.get(k, 0) > 0 and not self.no_cd(side)):
                continue
            a = ATTACKS[k]
            if a.double or a.goodbye or a.repeat_last or a.tier == "ultimate" or self._single_block(side, a):
                continue
            out.append(i)
        return out

    def combo_seconds(self, side: int, ambi_slot: int, first: int) -> list:
        """The slots that can be the second attack: the same, but a rare or lower, and not the first one."""
        return [i for i in self.combo_firsts(side, ambi_slot) if i != first and ATTACKS[self.active_club(side).attacks[i]].tier in ("starter", "common", "rare")]

    def pair_seconds(self, side: int, slot: int) -> list:
        """Super Sub: the club that just came in may add a second attack to `slot` on its first turn. Any other attack that can be used on
        its own, an ultimate too, but not Ambidexterity, Super Sub or Max Effort Sprint (they need a choice or send the club away).
        Only 1 of the 2 attacks may be legendary or ultimate (or sangue): when `slot` is one of those, the second must be a starter, common or rare. [] when it can't."""
        club = self.active_club(side)
        if not club.free_first or slot >= len(club.attacks) or club.attacks[slot] is None:
            return []
        first = ATTACKS[club.attacks[slot]]
        if first.double or first.goodbye or first.repeat_last:
            return []
        out = []
        for i, k in enumerate(club.attacks):
            if i == slot or k is None:
                continue
            a = ATTACKS[k]
            if a.double or a.goodbye or a.repeat_last or self._single_block(side, a):
                continue
            if first.tier in PAIR_BIG_TIERS and a.tier in PAIR_BIG_TIERS:  # Super Sub: only 1 of the 2 attacks can be legendary or ultimate
                continue
            out.append(i)
        return out

    def blocked_reason(self, side: int, slot: int) -> str:
        """Why an attack that is off cooldown still can't be used ("" when it can)."""
        club = self.active_club(side)
        key = club.attacks[slot]
        if key is None:
            return ""
        atk = ATTACKS[key]
        reason = self._single_block(side, atk)
        if not reason and atk.double and not any(self.combo_seconds(side, slot, f) for f in self.combo_firsts(side, slot)):
            return "Needs two other ready attacks"
        return reason

    def usable(self, side: int, slot: int) -> bool:
        club = self.active_club(side)
        if slot >= len(club.attacks):
            return False
        key = club.attacks[slot]
        return key is not None and (club.cd.get(key, 0) <= 0 or self.no_cd(side)) and not self.blocked_reason(side, slot)

    def ready_slots(self, side: int) -> list:
        club = self.active_club(side)
        return [i for i in range(len(club.attacks)) if self.usable(side, i)]

    def _faint_check(self, events: list):
        for s in self.sides:
            for c in s.clubs:
                if c.hp <= 0 and not c.fainted:
                    if s.saves and not c.sacrificed:  # a charm or the Lighthouse keeps it up
                        save = s.saves.pop(0)
                        s.used_saves.append(save["key"])
                        c.hp = min(c.max_hp, save["hp"])
                        events.append(f"{save['emoji']} {save['name']}: {c.name} stays up with {c.hp} HP!")
                        continue
                    c.fainted = True
                    c.hp = 0
                    c.drains = []
                    events.append(f"💥 {c.name} fainted!")

    def _after_damage(self, events: list, me: int):
        """Faints, the winner, and who has to pick a new club."""
        self._faint_check(events)
        foe = self.foe(me)
        if not self.sides[foe].alive_clubs():
            self.winner, self.result = me, "ko"
            return
        if not self.sides[me].alive_clubs():
            self.winner, self.result = foe, "ko"
            return
        self.need_pick = []
        for index in (foe, me):
            s = self.sides[index]
            if s.swapping and not [i for i in s.alive_clubs() if i != s.active]:
                s.swapping = False  # nobody left to swap with
            if s.active is None or not s.clubs[s.active].alive or s.swapping:
                self.need_pick.append(index)

    # -- picking clubs ---------------------------------------------------------
    def pick(self, side: int, club_index: int) -> list:
        s = self.sides[side]
        if not (0 <= club_index < len(s.clubs)) or not s.clubs[club_index].alive:
            raise ValueError("That club can't be sent in.")
        if s.swapping and club_index == s.active and s.clubs[s.active].alive:
            raise ValueError("Pick a different club.")
        s.swapping = False
        s.active = club_index
        if side in self.need_pick:
            self.need_pick.remove(side)
        events = [f"{s.name} sends in {s.clubs[club_index].name}."]
        if s.goodbye:  # Super Sub: the next club is fresh and its first attack ignores cooldowns
            s.goodbye = False
            club = s.clubs[club_index]
            club.hp = club.max_hp
            club.drains = []
            club.free_first = True
            events.append(f"🔄 {club.name} comes on as the super sub at full HP ({club.hp}). On its first turn it ignores cooldowns and may use 2 attacks at once (only 1 of them legendary or ultimate).")
        self.fresh_legs_boost(side, club_index, events)
        return events

    # -- one turn -------------------------------------------------------------
    def begin_turn(self) -> list:
        """The drains of the side whose turn it is hit the other side's clubs, before they act (and their own self-drains hit their own clubs)."""
        events = []
        me, foe = self.turn, self.foe(self.turn)
        fs = self.sides[foe]
        hurt = False
        for index, c in enumerate(fs.clubs):
            mine = [d for d in c.drains if d["owner"] == me and not d.get("self")]
            if not c.alive or not mine:
                continue
            dmg = sum((d["dmg"] if (d.get("sangue") or not fs.halve) else max(1, d["dmg"] // 2)) for d in mine)  # the Dark Void bot takes half from normal drains
            guard = fs.guard
            if guard and guard["kind"] == "fort":
                dmg = 0
            elif guard and guard["kind"] == "roar":
                dmg = max(0, dmg - guard["amount"])
            elif guard and guard["kind"] == "loose" and c.tier == "normal":
                dmg = 0
            if fs.bench_turns > 0 and index != fs.active:
                dmg = 0
            names = " and ".join(sorted({d["name"] for d in mine}))
            left = max(d["turns"] for d in mine) - 1
            for d in mine:
                d["turns"] -= 1
            c.drains = [d for d in c.drains if d["turns"] > 0]
            if dmg > 0:
                dmg = min(dmg, c.hp)
                self.dealt[me] += dmg
                c.hp = max(0, c.hp - dmg)
                events.append(f"{DRAIN_DOT} {names}: {dmg} to {c.name}" + (f" ({left} turn{'s' if left != 1 else ''} left)" if left > 0 else ""))
            else:
                events.append(f"🛡️ {c.name} is protected from {names} this turn.")
            hurt = True
        ms = self.sides[me]
        for c in ms.clubs:  # an attack that hurts its own user too (Krnl Superuser)
            own = [d for d in c.drains if d.get("self") and d["owner"] == me]
            if not c.alive or not own:
                continue
            dmg = sum(d["dmg"] for d in own)
            names = " and ".join(sorted({d["name"] for d in own}))
            left = max(d["turns"] for d in own) - 1
            for d in own:
                d["turns"] -= 1
            c.drains = [d for d in c.drains if d["turns"] > 0]
            c.hp = max(0, c.hp - dmg)
            events.append(f"💢 {names}: {dmg} to {c.name}" + (f" ({left} turn{'s' if left != 1 else ''} left)" if left > 0 else ""))
            hurt = True
        if hurt:
            self._after_damage(events, me)
        self.last_events = events
        return events

    def _target_hit(self, me: BSide, hurt: BSide, target: BClub, base: int, attacker: BClub, atk: Attack, active_index: int, index: int,
                    boost: bool = True, double: bool = False, reflected: bool = False) -> tuple:
        """The damage one hit does to one club. Returns (damage, family multiplier, note)."""
        dmg = max(0, base + ((me.atk_boost + me.hit_mod + (me.home_dmg if base > 0 else 0)) if boost else 0))
        if dmg > 0 and me.weak_turns > 0:  # Intimidate
            dmg = max(0, dmg - me.weak)
        if dmg > 0 and me.halve_next:  # Zoom Out Surge
            dmg = dmg // 2
        if dmg > 0 and self.common_mod and atk.tier in ("starter", "common"):  # rain
            dmg = max(0, dmg - self.common_mod)
        if dmg > 0 and self.multi_mod and (atk.bench_each or atk.all_each):  # wind
            dmg = max(0, dmg - self.multi_mod)
        mult = 1.0
        note = ""
        if index == active_index:
            mult = family_multiplier(attacker.family, target.family)
            dmg = int(dmg * mult)
        if double:
            dmg *= 2
            note = "x2, marked"
        if not reflected and me.pressure_turns > 0 and me.pressure_target == index and dmg > 0:
            dmg = int(round(dmg * (100 + me.pressure_pct) / 100))
            note = (note + ", " if note else "") + f"+{me.pressure_pct}% pressure"
        if atk.immune and target.tier in atk.immune:
            dmg = 0
            note = "no effect on " + " and ".join(atk.immune)
        elif not atk.ignore_guard and not me.sharp_active and not reflected:
            if hurt.bench_turns > 0 and index != hurt.active:
                if dmg:
                    note = "protected"
                dmg = 0
            elif hurt.guard:
                kind, amount = hurt.guard["kind"], hurt.guard["amount"]
                if kind == "fort":
                    dmg = 0
                elif kind == "roar":
                    dmg = max(0, dmg - amount)
                elif kind == "low":
                    dmg = max(1, dmg - amount) if dmg > 0 else 0
                elif kind == "dummy":
                    if index == active_index and hurt.guard.get("miss"):  # Dummy Run: the attack misses the active club (bench clubs still get hit)
                        if dmg:
                            note = "dodged"
                        dmg = 0
                elif kind == "loose" and target.tier == "normal":
                    if dmg:
                        note = "protected"
                    dmg = 0
        if hurt.take_mod and dmg > 0:
            dmg = max(0, dmg - hurt.take_mod)
        if hurt.home_guard and dmg > 0:
            dmg = max(0, dmg - hurt.home_guard)
        if hurt.halve and dmg > 0 and atk.tier != "sangue":  # Sangue mode: Dark Void bot clubs take half from everything but sangue attacks
            dmg = max(1, dmg // 2)
            note = (note + ", " if note else "") + "halved"
        target.hp = max(0, target.hp - dmg)
        return dmg, mult, note

    def act(self, slot: int, sure: bool = False, combo=None, target=None) -> list:
        """The side whose turn it is uses the attack in `slot` with its active club. `sure` makes a chance attack land (the bot uses it to try attacks out).

        `combo` is only for Ambidexterity: the two slots of the attacks to use (any attack, then a rare or lower one)."""
        me_i, foe_i = self.turn, self.foe(self.turn)
        me, foe = self.sides[me_i], self.sides[foe_i]
        club = me.clubs[me.active]
        if slot >= len(club.attacks) or not self.usable(me_i, slot):
            raise ValueError("That attack isn't ready.")
        key = club.attacks[slot]
        atk = ATTACKS[key]
        used = [key]  # the attacks that really do something this turn
        if atk.double:
            if not combo or len(combo) != 2 or combo[0] == combo[1]:
                raise ValueError("Pick two different attacks for Ambidexterity.")
            first, second = combo
            if first not in self.combo_firsts(me_i, slot) or second not in self.combo_seconds(me_i, slot, first):
                raise ValueError("Those two attacks can't be used together.")
            used = [club.attacks[first], club.attacks[second]]
        pair = False
        if club.free_first and not atk.double and combo:  # Super Sub: the club that just came in uses 2 attacks together
            if len(combo) != 2 or combo[0] != slot or combo[1] not in self.pair_seconds(me_i, slot):
                raise ValueError("Those two attacks can't be used together.")
            used = [key, club.attacks[combo[1]]]
            pair = True
        was_bonus, me.bonus_turn = me.bonus_turn, False
        for side_ in self.sides:  # the club a side started the match with (Derby Dexterity)
            if side_.starter is None and side_.active is not None:
                side_.starter = side_.active
        if atk.repeat_last:  # OHHHH AGAIN AGAIN: everything you used on your last turn, each twice (50 to the active club when there was nothing)
            previous = list(me.last_used) or [FALLBACK.key]
            used = [k for k in previous for _ in (0, 1)] if me.last_used else [FALLBACK.key]  # nothing to repeat: just the 50, once
            base_used = list(previous)
        else:
            base_used = list(dict.fromkeys(used))
        second_half = False
        if me.repeat_next:  # Second Half charm: this attack is used twice
            me.repeat_next = False
            if not atk.goodbye:
                used = used * 2
                second_half = True
        # Hypnosis and the Mirror charm: everything the attack does to the other side lands on the attacker, everything it does for the attacker happens for the other side
        mirrored = foe.mirror
        foe.mirror = False
        reflected = me.hypnotized or mirrored
        me.hypnotized = False
        woodwork, me.woodwork = me.woodwork, False
        lock_next, me.lock_next = me.lock_next, 0
        hurt_i, help_i = (me_i, foe_i) if reflected else (foe_i, me_i)
        hurt, helper = self.sides[hurt_i], self.sides[help_i]
        hurt.last_taken = 0
        hurt.last_hits = {}
        if atk.double:
            events = [f"{me.name}'s {club.name} used **{atk.name}**: {ATTACKS[used[0]].name} and {ATTACKS[used[1]].name}!"]
        elif pair:
            events = [f"{me.name}'s {club.name} used **{ATTACKS[used[0]].name}** and **{ATTACKS[used[1]].name}** together! 🔄"]
        else:
            events = [f"{me.name}'s {club.name} used **{atk.name}**!"]
        if second_half:
            events.append("⏭️ Second Half: the attack is used twice.")
        if atk.repeat_last:
            events.append("🔁 " + (" and ".join(f"**{_atk(k).name}**" for k in base_used) if me.last_used else "There is nothing to repeat yet.") + (" twice!" if me.last_used else " 50 to the active club."))
        if mirrored:
            events.append(f"🪞 {foe.name}'s Mirror sends the attack back at {me.name}.")
        elif reflected:
            events.append(f"🌀 {me.name} is hypnotized: the attack turns on them.")
        zoom_target, me.zoom_target = me.zoom_target, None
        me.shot, me.shot_wait = me.shot_wait, 0  # a shot fired on an earlier turn arrives with this attack
        extra, me.charge = me.charge, 0  # a charge from an earlier attack is used up by this one
        if me.first_bonus:  # Sea Legs: the first attack of the match hits harder
            extra += me.first_bonus
            me.first_bonus = 0
        me.sharp_active, me.sharp = me.sharp, False
        melt_now, me.melt = me.melt, False  # Cooldown Melt: the attack was allowed through, and it doesn't start a cooldown
        leech_now, me.leech = me.leech, False  # Sterile Dexter Glove
        dealt_before = self.dealt[help_i]
        guard_set, protect = None, False
        fired = []  # the attacks that really happened
        foe_active = foe.active
        foe_active_was_up = foe_active is not None and foe.clubs[foe_active].alive
        for n, sub_key in enumerate(used):
            if n and (not hurt.alive_clubs() or not club.alive):  # nobody left to hit, or the attacker fell with its first attack (Black Hole)
                break
            if n:
                self._faint_check(events)  # the first attack may have knocked a club out before the second lands
            sub = _atk(sub_key)
            if woodwork and sub.tier in ("starter", "common"):
                events.append(f"🪵 Woodwork! {sub.name} does nothing.")
                continue
            g, p = self._use(me_i, club, sub, events, reflected, sure, zoom_target if n == 0 else None, extra if n == 0 else 0, target if n == 0 else None)
            fired.append(sub_key)
            guard_set = g or guard_set
            protect = protect or p
        me.last_used = base_used
        me.sharp_active = False
        club.free_first = False
        if leech_now:  # the Glove: half of what this attack did comes back to the attacker's active club
            done_now = self.dealt[help_i] - dealt_before
            if reflected:
                events.append("🧤 Sterile Dexter Glove: the attack turned on you, so nothing is healed.")
            elif me.frost_turns > 0 or me.no_heal:
                events.append("🧤 Sterile Dexter Glove: your clubs can't heal right now.")
            elif club.alive:
                gain = max(0, min(done_now // 2, club.max_hp - club.hp))
                club.hp += gain
                events.append(f"🧤 Sterile Dexter Glove: {club.name} heals {gain} HP." if gain else f"🧤 Sterile Dexter Glove: {club.name} has nothing to heal.")

        # the turn is over: their guard was used up, my cooldowns tick, the attacks I used start their cooldowns
        foe.guard = None
        if foe.bench_turns > 0:
            foe.bench_turns -= 1
        if guard_set:
            helper.guard = guard_set
        me.last_protect = protect
        for c in me.clubs:
            for k in list(c.cd):
                if c.cd[k] > 0:
                    c.cd[k] -= 1
        cd_minus = sum(_atk(k).cd_minus for k in dict.fromkeys(fired))  # a repeated attack counts once
        if cd_minus:
            side_cd = helper if reflected else me
            for c in side_cd.clubs:
                for k in list(c.cd):
                    c.cd[k] = max(0, c.cd[k] - cd_minus)
            events.append(f"⏩ {side_cd.name}'s cooldowns go down by {cd_minus}.")
        if me.pressure_turns > 0:
            me.pressure_turns -= 1
        if me.weak_turns > 0:  # Intimidate
            me.weak_turns -= 1
        me.halve_next = False  # Zoom Out Surge: only the attack right after it is halved
        if me.frost_turns > 0:  # Frostbite
            me.frost_turns -= 1
        if me.no_sangue > 0:  # Sigil Seal wears off after the sealed side's turn
            me.no_sangue -= 1
        if foe.fridge_turns > 0:  # Lucky Fridge
            foe.fridge_turns -= 1
        for k in [key] + used:
            if k in club.attacks and _atk(k).cooldown and not melt_now:
                club.cd[k] = self.cd_of(k) - 1
        if lock_next:  # Hold Up Play: the attack that was just used can't be used for a while (never shortens a longer cooldown, never locks the last free starter or common of a club)
            only_basic = atk.tier in ("starter", "common") and not [k for k in club.attacks if k and k != key and ATTACKS[k].tier in ("starter", "common") and club.cd.get(k, 0) <= 0]  # another starter or common must stay free
            if not only_basic:
                club.cd[key] = max(club.cd.get(key, 0), lock_next)
                events.append(f"🔒 Hold Up Play: {club.name} can't use {atk.name} for {lock_next} turns.")
        me.missed = 0
        self.rounds += 1
        if self.storm and self.rounds % self.storm_every == 0:
            for side_ in self.sides:
                for c in side_.clubs:
                    if c.alive:
                        c.hp = max(0, c.hp - self.storm)
            events.append(f"⛈️ Storm Surge: every club takes {self.storm}.")
        self._after_damage(events, me_i)
        goal = (not reflected and not was_bonus and foe_active_was_up and any(_atk(k).golden for k in fired)
                and foe.clubs[foe_active].fainted)  # Golden Goal: their active club was knocked out
        if not self.finished:
            freeze, me.freeze_pending = me.freeze_pending, False
            gold_turn = not reflected and any(_atk(k).extra_turn for k in fired)
            if gold_turn or freeze:
                events.append(f"🧊 Freeze: {foe.name} misses their turn, {me.name} attacks again!" if freeze and not gold_turn else f"🟨 {foe.name} misses their turn: {me.name} attacks again!")
                me.last_taken = 0
                if me.bench_turns > 0:
                    me.bench_turns -= 1
                if me.fridge_turns > 0:
                    me.fridge_turns -= 1
                if foe.frost_turns > 0:
                    foe.frost_turns -= 1
                self.turn = me_i
            elif goal:
                events.append(f"⚽ Golden Goal! {me.name} attacks again.")
                me.bonus_turn = True
                me.last_taken = 0
                self.turn = me_i
            else:
                self.turn = foe_i
        self.last_events = events
        return events

    def _use(self, me_i: int, club: BClub, atk: Attack, events: list, reflected: bool, sure: bool, zoom_target, extra: int, target=None) -> tuple:
        """One attack's effects (Ambidexterity uses two of these in one turn). Returns (the guard it sets or None, whether it was a block)."""
        foe_i = self.foe(me_i)
        me = self.sides[me_i]
        hurt_i, help_i = (me_i, foe_i) if reflected else (foe_i, me_i)
        hurt, helper = self.sides[hurt_i], self.sides[help_i]
        start_events = len(events)
        shielded = (not reflected) and hurt.fridge_turns > 0 and atk.tier == "rare"  # Lucky Fridge: this attack does nothing to their clubs
        fridge_hit = [False]
        can_heal = not helper.no_heal and helper.frost_turns == 0
        alive_now = hurt.alive_clubs()
        if not alive_now:
            return None, False
        active_index = hurt.active
        if not hurt.clubs[active_index].alive:  # the active club went down earlier in this turn: the attack goes to the club with the most HP
            active_index = max(alive_now, key=lambda i: (hurt.clubs[i].hp, -i))
        if not reflected and hurt.guard and hurt.guard["kind"] == "intercept":
            others = [i for i in alive_now if i != active_index]
            if others:
                active_index = max(others, key=lambda i: (hurt.clubs[i].hp, -i))
                events.append(f"🛡️ Interception: the attack goes to {hurt.clubs[active_index].name} instead.")
        missed = bool(atk.chance) and not sure and self.rng.random() * 100 >= atk.chance
        if not reflected and hurt.guard and hurt.guard["kind"] == "dummy" and "miss" not in hurt.guard:  # Dummy Run: one roll per attack
            hurt.guard["miss"] = self.rng.random() * 100 < hurt.guard["amount"]
            if hurt.guard["miss"] and not atk.ignore_guard and not me.sharp_active:
                events.append("🎭 Dummy Run: the attack misses the active club!")
        hits: dict = {}  # club index -> [damage, multiplier, note]
        before = {i: c.hp for i, c in enumerate(hurt.clubs)}
        pending = [extra]  # the charge joins the first hit on the active club

        def hit(index: int, base: int, boost: bool = True):
            target = hurt.clubs[index]
            if not target.alive:
                return
            if shielded:
                fridge_hit[0] = True
                return
            if index == active_index and pending[0]:
                base += pending[0]
                pending[0] = 0
            dmg, mult, note = self._target_hit(me, hurt, target, base, club, atk, active_index, index, boost, double=(not reflected and zoom_target == index), reflected=reflected)
            entry = hits.setdefault(index, [0, 1.0, ""])
            entry[0] += dmg
            entry[1] = mult if index == active_index else 1.0
            entry[2] = note or entry[2]

        alive = list(alive_now)
        token_note = False
        snapshot = {i: hurt.clubs[i].hp for i in alive}  # who has the most / least HP is judged before the attack
        bench = [i for i in alive if i != active_index]
        steal_from = hurt.clubs[active_index]
        steal_before = steal_from.hp
        if me.shot and not reflected:  # Halfway Line Shot: the shot fired on an earlier turn arrives now, whatever this attack is
            landed, me.shot = me.shot, 0
            events.append(f"🚀 The shot from the halfway line arrives: {landed} to {hurt.clubs[active_index].name}!")
            held, pending[0] = pending[0], 0  # a charge belongs to the attack itself, not to the shot
            hit(active_index, landed, boost=False)
            pending[0] = held
        if missed:
            pending[0] = 0  # a charge is wasted on a miss
            events.append(f"💨 {atk.name} missed!")
        else:
            active_base = atk.active
            if atk.counter:
                active_base += int(atk.counter * me.last_taken)
            if atk.per_shiny:
                active_base += atk.per_shiny * sum(1 for s in self.sides for c in s.clubs if c.tier == "shiny")
            if atk.bonus and self._bonus_applies(atk, steal_from, me, club, hurt):
                active_base += atk.bonus * (min(2, self._friends(me, club)) if atk.bonus_if == "friend" else 1)  # Amigo: +30 per living friend, up to two
            if atk.per_special:  # Gravity Wall: every cosmic, eclipse or supernova club in the match, both sides, fainted ones too
                active_base += atk.per_special * sum(1 for s_ in self.sides for c_ in s_.clubs if c_.tier in SPECIAL_TIERS)
            if atk.per_alive:  # Team Spirit
                active_base += atk.per_alive * len(me.alive_clubs())
            if atk.ramp:  # Giant Boost: the damage grows each time this side uses it in the match
                active_base = atk.ramp[min(me.ramp_used, len(atk.ramp) - 1)]
                me.ramp_used += 1
            if atk.by_tier:
                active_base += dict(atk.by_tier).get(steal_from.tier, 0)
            knockout = False  # Black Hole: a cosmic, eclipse or supernova club goes down outright, unless a block stops it
            if atk.blackhole and steal_from.alive and steal_from.tier in SPECIAL_TIERS:
                guard = hurt.guard if (hurt.guard and not atk.ignore_guard and not me.sharp_active and not reflected) else None
                stopped = bool(guard) and (guard["kind"] in ("low", "roar", "fort") or (guard["kind"] == "dummy" and bool(guard.get("miss"))))
                knockout = not stopped
            mult_o = atk.odyssey_mult if self.odyssey else 1
            if knockout:
                entry = hits.setdefault(active_index, [0, 1.0, ""])
                entry[0] += steal_from.hp
                entry[2] = "knocked out outright"
                steal_from.hp = 0
            for _ in range(atk.hits if not knockout else 0):
                if atk.active or atk.per_alive or atk.ramp:
                    hit(active_index, active_base * mult_o)
            if atk.pick:  # Crimson Blade: one of the numbers, picked at random
                hit(active_index, self.rng.choice(atk.pick) * mult_o)
            for value in atk.seq:  # several hits on the active club
                hit(active_index, value * mult_o)
            for i in bench:
                if atk.bench_each:
                    hit(i, atk.bench_each * mult_o)
            for i in alive:
                if atk.all_each:
                    hit(i, atk.all_each)
            if atk.most_hp:
                hit(max(alive, key=lambda i: (snapshot[i], -i)), atk.most_hp)
            if atk.least_hp:
                hit(min(alive, key=lambda i: (snapshot[i], i)), atk.least_hp)
            if atk.bench_most and bench:
                hit(max(bench, key=lambda i: (snapshot[i], -i)), atk.bench_most)
            if atk.random_hit:
                hit_before: list = []
                for _ in range(atk.random_times):
                    still = hurt.alive_clubs()
                    if atk.random_distinct:  # Nine Lives: a different club each time (fewer hits when fewer clubs are up)
                        still = [i for i in alive if i not in hit_before and hurt.clubs[i].alive]
                    if not still:
                        break
                    pick = self.rng.choice(still if atk.random_times > 1 else alive)
                    hit_before.append(pick)
                    hit(pick, atk.random_hit)
            if atk.pincer:  # the club with the most HP and the club with the least HP (a different one when there are two or more)
                top = max(alive, key=lambda i: (snapshot[i], -i))
                low = min(alive, key=lambda i: (snapshot[i], i))
                if low == top and len(alive) > 1:
                    low = min((i for i in alive if i != top), key=lambda i: (snapshot[i], i))
                hit(top, atk.pincer)
                hit(low, atk.pincer)
            if atk.starburst:  # a supernova club, the active one first, else the one with the most HP; with none, one random club
                novas = [i for i in alive if hurt.clubs[i].tier == "supernova"]
                if novas:
                    hit(active_index if active_index in novas else max(novas, key=lambda i: (snapshot[i], -i)), atk.starburst)
                else:
                    hit(self.rng.choice(alive), atk.starburst_else)
            if atk.roulette:  # Russian Roulette: the club with the most HP is knocked out unless a block stops it
                victim_i = max(alive, key=lambda i: (snapshot[i], -i))
                victim = hurt.clubs[victim_i]
                guard = hurt.guard if (hurt.guard and not atk.ignore_guard and not me.sharp_active and not reflected) else None
                stopped = bool(guard) and (
                    guard["kind"] in ("low", "roar", "fort")
                    or (guard["kind"] == "dummy" and bool(guard.get("miss")) and victim_i == active_index)
                    or (guard["kind"] == "loose" and victim.tier == "normal"))
                if not guard and not reflected and not me.sharp_active and hurt.bench_turns > 0 and victim_i != hurt.active:
                    stopped = True
                if stopped:
                    events.append(f"🛡️ Russian Roulette is stopped by a block: {victim.name} stays up.")
                else:
                    entry = hits.setdefault(victim_i, [0, 1.0, ""])
                    entry[0] += victim.hp
                    entry[2] = "knocked out outright"
                    victim.hp = 0
            if atk.red:  # RED: one of their living Dark Void clubs, active or bench, picked at random, is knocked out unless a block stops it
                reds = [i for i in alive if hurt.clubs[i].tier == "darkvoid"]
                if not reds:
                    events.append("🔴 RED finds no Dark Void club to knock out.")
                else:
                    victim_i = self.rng.choice(reds)
                    victim = hurt.clubs[victim_i]
                    guard = hurt.guard if (hurt.guard and not atk.ignore_guard and not me.sharp_active and not reflected) else None
                    stopped = bool(guard) and (
                        guard["kind"] in ("low", "roar", "fort")
                        or (guard["kind"] == "dummy" and bool(guard.get("miss")) and victim_i == active_index)
                        or (guard["kind"] == "loose" and victim.tier == "normal"))
                    if not guard and not reflected and not me.sharp_active and hurt.bench_turns > 0 and victim_i != hurt.active:
                        stopped = True
                    if stopped:
                        events.append(f"🛡️ RED is stopped by a block: {victim.name} stays up.")
                    else:
                        entry = hits.setdefault(victim_i, [0, 1.0, ""])
                        entry[0] += victim.hp
                        entry[2] = "knocked out outright"
                        victim.hp = 0
            if atk.key in me.attack_tokens:  # the Attack Token: extra damage on top of whatever the attack does
                hit(active_index, TOKEN_ACTIVE, boost=False)
                for i in bench:
                    hit(i, TOKEN_BENCH, boost=False)
                token_note = True
        if pending[0] and hurt.clubs[active_index].alive:  # a charge with nothing to join: it hits the active club on its own
            hit(active_index, 0, boost=False)  # hit() adds the waiting charge itself

        parts = []
        for index in sorted(hits, key=lambda i: (i != active_index, i)):
            dmg, mult, note = hits[index]
            tag = " (x1.5, super effective)" if mult == WEAK_MULT else " (x0.5, not very effective)" if mult == STRONG_MULT else ""
            if note:
                tag += f" ({note})"
            parts.append(f"{dmg} to {hurt.clubs[index].name}{tag}")
        if parts:
            events.append(", ".join(parts) + ".")
        done = sum(max(0, before[i] - hurt.clubs[i].hp) for i in hits)
        for i in hits:
            if before[i] - hurt.clubs[i].hp > 0:
                hurt.last_hits[i] = hurt.last_hits.get(i, 0) + before[i] - hurt.clubs[i].hp
        if atk.blackhole and not missed and steal_from.tier in SPECIAL_TIERS:  # the Black Hole takes the attacker too, even when the knockout was blocked
            club.hp = 0
            club.sacrificed = True  # nothing saves it
            events.append(f"🕳️ {club.name} is pulled into the Black Hole too and faints!")
        if atk.roulette and not missed:  # 50%: your own active club loses the roulette too, even when their knockout was blocked
            if self.rng.random() < 0.5:
                club.hp = 0
                club.sacrificed = True
                events.append(f"🎰 {club.name} loses the roulette too and faints!")
            else:
                events.append(f"🎰 {club.name} survives the roulette.")
        hurt.last_taken += done
        self.dealt[help_i] += done
        if token_note:
            events.append(f"💥 Attack Token: +{TOKEN_ACTIVE} to the active club and +{TOKEN_BENCH} to each bench club.")
        if atk.snipe and not missed and not shielded:  # Brexit Tackle: one bench club on low HP is knocked out, whatever blocks there are
            down = [i for i in hurt.alive_clubs() if i != active_index and hurt.clubs[i].hp <= atk.snipe]
            if down:
                victim = hurt.clubs[min(down, key=lambda i: (hurt.clubs[i].hp, i))]
                victim.hp = 0
                events.append(f"💀 {atk.name}: {victim.name} is knocked out!")

        if helper.frost_turns > 0 and not missed and (atk.steal or atk.heal or atk.var or atk.glow or atk.revive or atk.retreat or atk.heal_all):
            events.append(f"❄️ Frostbite: {helper.name}'s clubs can't heal.")
        if atk.steal and not missed and can_heal:  # the HP taken from the active club is added to the helper's active club, up to DEX_CAP above its max
            taken = max(0, steal_before - steal_from.hp)
            receiver = helper.clubs[helper.active]
            gain = min(taken, atk.steal, max(0, receiver.max_hp + DEX_CAP - receiver.hp))
            if gain and receiver.alive:
                receiver.hp += gain
                events.append(f"🩸 {receiver.name} steals {gain} HP from {steal_from.name}.")
            elif taken and receiver.alive:
                events.append(f"🩸 {receiver.name} can't hold any more stolen HP.")
        if atk.heal and not missed and can_heal:
            receiver = helper.clubs[helper.active]
            if receiver.alive:
                gain = max(0, min(atk.heal, receiver.max_hp - receiver.hp))
                receiver.hp += gain
                events.append(f"💚 {receiver.name} heals {gain} HP." if gain else f"💚 {receiver.name} is already at full HP.")
        if atk.var and not missed and can_heal:  # VAR Review: every club that was hurt by their last attack gets that HP back (nobody who fainted)
            healed = []
            for i, c in enumerate(helper.clubs):
                lost = helper.last_hits.get(i, 0)
                if lost > 0 and c.alive and not c.fainted:
                    gain = max(0, min(lost, c.max_hp - c.hp))
                    if gain:
                        c.hp += gain
                        healed.append(f"{c.name} +{gain}")
            events.append("📺 VAR Review overturns it: " + ", ".join(healed) + " HP." if healed else "📺 VAR Review: nothing to undo.")
        if atk.heal_all and not missed and can_heal:  # Fan Chant
            notes = []
            for c in helper.clubs:
                if c.alive:
                    gain = max(0, min(atk.heal_all, c.max_hp - c.hp))
                    if gain:
                        c.hp += gain
                        notes.append(f"{c.name} +{gain}")
            events.append("📣 Fan Chant: " + ", ".join(notes) + " HP." if notes else "📣 Fan Chant: everyone is already at full HP.")
        if atk.glow and not missed and can_heal:
            notes = []
            for c in helper.clubs:
                if not c.alive:
                    continue
                if c.hp >= c.max_hp:
                    if not c.glowed:
                        c.glowed = True
                        c.max_hp += atk.glow
                        c.hp += atk.glow
                        notes.append(f"{c.name} +{atk.glow} max HP")
                else:
                    gain = min(atk.glow, c.max_hp - c.hp)
                    c.hp += gain
                    notes.append(f"{c.name} +{gain} HP")
            events.append("✨ " + ", ".join(notes) + "." if notes else "✨ Nothing to heal.")
        if atk.revive and not missed and helper.frost_turns == 0:
            down = [i for i, c in enumerate(helper.clubs) if c.fainted]
            if down:
                c = helper.clubs[max(down, key=lambda i: (helper.clubs[i].max_hp, -i))]
                c.fainted = False
                c.drains = []
                c.hp = max(1, c.max_hp * atk.revive // 100)
                events.append(f"✨ {c.name} is back with {c.hp} HP!")
            else:
                events.append("✨ No club has fainted.")
        if atk.retreat and not missed:
            off = helper.clubs[helper.active]
            gain = max(0, min(atk.retreat, off.max_hp - off.hp)) if off.alive and can_heal else 0
            off.hp += gain
            if [i for i in helper.alive_clubs() if i != helper.active]:
                helper.swapping = True
                events.append(f"↩️ {off.name} is taken off" + (f" and heals {gain} HP." if gain else "."))
            else:
                events.append("↩️ There is no other club to send in.")

        if atk.goodbye and not missed:  # Super Sub: this club leaves on purpose, the next one comes in fresh (see pick())
            club.sacrificed = True
            club.hp = 0
            me.goodbye = True
            events.append(f"🔄 {club.name} is subbed off and faints.")

        # drains stay on the clubs they were put on, even if the other side sends in someone else later
        if atk.drain and atk.drain_turns and not missed and not shielded:
            targets = [i for i in hurt.alive_clubs()] if atk.drain_all else ([active_index] if hurt.clubs[active_index].alive else [])
            for i in targets:
                target = hurt.clubs[i]
                if not atk.stack:
                    target.drains = [d for d in target.drains if not (d["key"] == atk.key and d["owner"] == help_i)]
                target.drains.append({"key": atk.key, "name": atk.name, "dmg": atk.drain, "turns": atk.drain_turns, "owner": help_i, "sangue": atk.tier == "sangue"})
            if targets:
                events.append(f"{DRAIN_DOT} {atk.name} keeps draining for {atk.drain_turns} turns.")
        if atk.self_drain and atk.self_drain_turns and not missed:
            for c in me.clubs:
                if c.alive:
                    c.drains = [d for d in c.drains if not (d["key"] == atk.key and d.get("self"))]
                    c.drains.append({"key": atk.key, "name": atk.name, "dmg": atk.self_drain, "turns": atk.self_drain_turns, "owner": me_i, "self": True})
            events.append(f"{DRAIN_DOT} {me.name}'s clubs lose {atk.self_drain} HP each turn for {atk.self_drain_turns} turns.")

        if atk.recoil and not missed:
            club.hp = max(0, club.hp - atk.recoil)
            events.append(f"💢 {club.name} loses {atk.recoil} HP.")

        if atk.sideline and not missed and not shielded and hurt.active is not None and hurt.clubs[hurt.active].alive:  # Sideline: their active club swaps with their bench club with the least HP
            others = [i for i in hurt.alive_clubs() if i != hurt.active]
            if others:
                old = hurt.clubs[hurt.active]
                hurt.active = min(others, key=lambda i: (hurt.clubs[i].hp, i))
                events.append(f"↔️ Sideline: {old.name} is pulled off, {hurt.clubs[hurt.active].name} comes on.")
        if atk.fridge and not missed:
            helper.fridge_turns = atk.fridge
            events.append(f"🧊 Lucky Fridge: {hurt.name}'s rare attacks do nothing to {helper.name}'s clubs for {atk.fridge} turns.")
        if atk.fresh and not missed:  # Fresh Legs: every rare and legendary attack of yours is ready again (ultimates are not)
            for c in helper.clubs:
                for k in c.attacks:
                    if k and ATTACKS[k].tier in ("rare", "legendary"):
                        c.cd[k] = 0
            events.append(f"🏃 Fresh Legs: all of {helper.name}'s rare and legendary attacks are ready again.")
        if shielded and (fridge_hit[0] or atk.negate or atk.lock or atk.zoom or atk.pressure or atk.cd_reset or atk.hypno or atk.frost
                         or atk.sideline or atk.snipe or (atk.drain and atk.drain_turns)):
            events.append(f"🧊 Lucky Fridge: {atk.name} does nothing to {hurt.name}'s clubs.")
        if not missed and not shielded:
            if atk.frost:
                hurt.frost_turns = atk.frost
                events.append(f"❄️ {hurt.name}'s clubs can't heal for {atk.frost} turns.")
            if atk.weaken:
                hurt.weak = atk.weaken
                hurt.weak_turns = atk.weaken_turns
                events.append(f"😠 {hurt.name}'s next {atk.weaken_turns} attacks do {atk.weaken} less damage.")
            if atk.halve_next:
                hurt.halve_next = True
                events.append(f"🔍 Zoom Out Surge: {hurt.name}'s next attack does half damage.")
        if not missed and not shielded:
            if atk.seal:
                hurt.no_sangue = 1
                events.append(f"🔴 Sigil Seal: {hurt.name} can't use sangue attacks on their next turn.")
            if atk.negate:
                hurt.woodwork = True
                events.append(f"🪵 {hurt.name}'s next attack does nothing if it is a starter or common.")
            if atk.lock:
                hurt.lock_next = atk.lock
                events.append(f"🔒 The attack {hurt.name} uses next can't be used for {atk.lock} turns.")
            if atk.zoom and hurt.clubs[active_index].alive:
                helper.zoom_target = active_index
                events.append(f"🔍 {hurt.clubs[active_index].name} takes double damage from {helper.name}'s next attack.")
            if atk.pressure and hurt.clubs[active_index].alive:
                helper.pressure_target = active_index
                helper.pressure_pct = atk.pressure
                helper.pressure_turns = atk.pressure_turns + 1  # the end of this very turn counts one down
                events.append(f"🔻 {hurt.clubs[active_index].name} takes {atk.pressure}% more from {helper.name}'s next {atk.pressure_turns} attacks.")
            if atk.charge:
                helper.charge = atk.charge
                events.append(f"⚡ {helper.name}'s next attack deals +{atk.charge} to the active club.")
            if atk.delayed:
                helper.shot_wait = atk.delayed
                events.append(f"🚀 {helper.name} shoots from the halfway line. It arrives with the next attack: {atk.delayed} to the active club.")
            if atk.cd_reset:
                for c in hurt.clubs:
                    for k in c.attacks:
                        if k and ATTACKS[k].cooldown:
                            c.cd[k] = max(c.cd.get(k, 0), self.cd_of(k))
                events.append(f"⏳ {hurt.name}'s rare, legendary and ultimate attacks are on cooldown again.")
            if atk.hypno:
                hurt.hypnotized = True
                events.append(f"🌀 {hurt.name}'s next attack will hit themselves, and any heal or block it gives goes to {helper.name}.")
            if atk.bench_turns:
                helper.bench_turns = atk.bench_turns
                events.append(f"🛡️ {helper.name}'s bench takes no damage for {atk.bench_turns} turns.")

        guard_set = None
        if atk.guard and not missed:
            guard_set = {"kind": atk.guard, "amount": atk.guard_amount}
            if atk.guard == "fort":
                events.append("🛡️ Their next attack will do 0 damage to your clubs.")
            elif atk.guard == "roar":
                events.append(f"🛡️ Your clubs take {atk.guard_amount} less on their next turn.")
            elif atk.guard == "loose":
                events.append(f"🛡️ {helper.name}'s normal clubs take no damage on the next turn.")
            elif atk.guard == "intercept":
                events.append("🛡️ Their next attack will hit a bench club instead of the active one.")
            elif atk.guard == "dummy":
                events.append(f"🎭 Their next attack has a {atk.guard_amount}% chance to miss your active club.")
            else:
                events.append(f"🛡️ You take {atk.guard_amount} less from their next attack.")
        if len(events) == start_events:
            events.append("It had no effect.")
        return guard_set, bool(guard_set or (atk.bench_turns and not missed))

    @staticmethod
    def _friends(side, attacker) -> int:
        """How many other living clubs on the attacker's side are from its family (Amigo)."""
        return sum(1 for c in side.clubs if c.alive and c is not attacker and c.family == attacker.family)

    @staticmethod
    def _bonus_applies(atk: Attack, target: BClub, side: BSide | None = None, attacker: BClub | None = None, hurt: BSide | None = None) -> bool:
        if atk.bonus_if == "sub":  # the target did not start the match as its side's active club (Derby Dexterity)
            return hurt is not None and hurt.starter is not None and target is not hurt.clubs[hurt.starter]
        if atk.bonus_if == "legacy":
            return target.legacy
        if atk.bonus_if == "below":
            return target.hp < atk.bonus_hp
        if atk.bonus_if == "above":
            return target.hp > atk.bonus_hp
        if atk.bonus_if == "last":  # all the attacker's other clubs have fainted
            return side is not None and not any(c.alive for c in side.clubs if c is not attacker)
        if atk.bonus_if == "friend":  # another living club of the attacker's side is from the same family
            return side is not None and attacker is not None and Battle._friends(side, attacker) > 0
        if atk.bonus_if == "stronger":  # the target has more HP than the attacker (Underdog)
            return attacker is not None and target.hp > attacker.hp
        return False

    def use_charm(self, side: int, key: str, index=None) -> list:
        """An Odyssey Charm, used on your own turn before you attack (it doesn't end the turn). `index` is the club for the charms that need one."""
        s = self.sides[side]
        if key not in CHARMS or CHARMS[key]["passive"]:
            raise ValueError("That charm can't be used now.")
        if self.finished or self.turn != side or self.need_pick:
            raise ValueError("You can only use a charm on your turn.")
        if key in s.charm_used:
            raise ValueError("That charm is used up.")
        name = f"{CHARMS[key]['emoji']} {CHARMS[key]['name']}"
        events = []
        if key == "overcharge":
            s.charge += 100
            events.append(f"{name}: your next attack deals +100 to the active club.")
        elif key == "rewind":
            for c in s.clubs:
                c.cd = {k: 0 for k in c.cd}
                c.free_first = False
            events.append(f"{name}: every attack of yours is ready again.")
        elif key == "tidal":
            if index is None or not (0 <= index < len(s.clubs)) or not s.clubs[index].alive:
                raise ValueError("Pick a club that hasn't fainted.")
            club = s.clubs[index]
            gain = min(200, club.max_hp - club.hp)
            if gain <= 0:
                raise ValueError("That club is already at full HP.")
            club.hp += gain
            events.append(f"{name}: {club.name} heals {gain} HP.")
        elif key == "freeze":
            s.freeze_pending = True
            events.append(f"{name}: {self.sides[self.foe(side)].name} will miss their next turn.")
        elif key == "phoenix":
            down = [i for i, c in enumerate(s.clubs) if c.fainted]
            if not down:
                raise ValueError("No club has fainted.")
            club = s.clubs[max(down, key=lambda i: (s.clubs[i].max_hp, -i))]
            club.fainted = False
            club.sacrificed = False
            club.drains = []
            club.hp = min(club.max_hp, 150)
            events.append(f"{name}: {club.name} is back with {club.hp} HP!")
        elif key == "sub":
            if index is None or not (0 <= index < len(s.clubs)) or not s.clubs[index].alive or index == s.active:
                raise ValueError("Pick a different club that hasn't fainted.")
            s.active = index
            events.append(f"{name}: {s.name} swaps in {s.clubs[index].name} for free.")
            self.fresh_legs_boost(side, index, events)
        elif key == "mirror":
            s.mirror = True
            events.append(f"{name}: the next attack against you is sent back at the attacker.")
        elif key == "secondhalf":
            s.repeat_next = True
            events.append(f"{name}: your next attack is used twice.")
        elif key == "sharp":
            s.sharp = True
            events.append(f"{name}: your next attack ignores blocks.")
        elif key == "glove":
            s.leech = True
            events.append(f"{name}: your next attack heals your active club for half the damage it deals.")
        elif key == "meltcd":
            s.melt = True
            events.append(f"{name}: for your next attack every cooldown is ignored, and it won't go on cooldown.")
        elif key == "varcheck":
            gains = []
            for i, c in enumerate(s.clubs):
                lost = s.last_hits.get(i, 0)
                if lost > 0 and c.alive and not c.fainted:
                    gain = max(0, min(lost, c.max_hp - c.hp))
                    if gain:
                        gains.append((c, gain))
            foe_s = self.sides[self.foe(side)]
            if not gains and not foe_s.last_used:
                raise ValueError("There is no attack to undo yet.")
            if s.frost_turns > 0 or s.no_heal:
                if gains:
                    gains = []
                    events.append(f"{name}: your clubs can't heal right now.")
            for c, gain in gains:
                c.hp += gain
            foe_club = foe_s.clubs[foe_s.active] if foe_s.active is not None else None
            relocked = []
            if foe_club is not None and foe_club.alive:
                for k in foe_s.last_used:
                    if k not in foe_club.attacks:
                        continue
                    a = _atk(k)
                    if a.tier in ("starter", "common"):  # a basic attack is only locked while the club has another one free
                        if not [o for o in foe_club.attacks if o and o != k and _atk(o).tier in ("starter", "common") and foe_club.cd.get(o, 0) <= 0]:
                            continue
                        foe_club.cd[k] = max(foe_club.cd.get(k, 0), 1)
                    else:
                        foe_club.cd[k] = max(foe_club.cd.get(k, 0), self.cd_of(k))
                    relocked.append(a.name)
            text = ", ".join(f"{c.name} +{gain}" for c, gain in gains)
            events.append(f"{name}: " + (f"{text} HP back" if text else "no HP to give back") + (f", and {', '.join(dict.fromkeys(relocked))} is on cooldown again." if relocked else "."))
        s.charm_used.append(key)
        self.last_events = events
        return events

    def skip(self) -> list:
        """The side whose turn it is ran out of time: the turn passes without an attack."""
        me_i = self.turn
        me, foe = self.sides[me_i], self.sides[self.foe(me_i)]
        foe.guard = None
        foe.last_taken = 0
        me.bonus_turn = False
        if foe.bench_turns > 0:
            foe.bench_turns -= 1
        if foe.fridge_turns > 0:
            foe.fridge_turns -= 1
        if me.frost_turns > 0:
            me.frost_turns -= 1
        if me.weak_turns > 0:
            me.weak_turns -= 1
        me.halve_next = False
        if me.no_sangue > 0:
            me.no_sangue -= 1
        for c in me.clubs:
            for k in list(c.cd):
                if c.cd[k] > 0:
                    c.cd[k] -= 1
        self.turn = self.foe(me_i)
        self.last_events = [f"⏱️ {me.name} ran out of time and missed the turn."]
        return self.last_events

    def resign(self, side: int, reason: str = "resign") -> list:
        self.winner = self.foe(side)
        self.result = reason
        what = "resigned" if reason == "resign" else "ran out of time"
        self.last_events = [f"🏳️ {self.sides[side].name} {what}."]
        return self.last_events


# ---------------------------------------------------------------------------
# The bot
# ---------------------------------------------------------------------------


def _score(battle: Battle, side: int, slot: int, rng) -> float:
    """How good an attack looks right now: damage dealt minus damage taken, plus a little for blocks."""
    trial = copy.deepcopy(battle)
    foe = trial.foe(side)
    before_foe = trial.sides[foe].total_hp
    before_me = trial.sides[side].total_hp
    try:
        trial.act(slot, sure=True)  # a chance attack is tried as if it lands, then its score is scaled by the chance
    except ValueError:
        return -1e9
    gained = before_foe - trial.sides[foe].total_hp
    lost = before_me - trial.sides[side].total_hp
    score = gained - 1.2 * lost
    if trial.winner == side:
        score += 1000
    atk = ATTACKS[battle.active_club(side).attacks[slot]]
    if atk.guard == "fort":
        score += 25
    elif atk.guard == "roar":
        score += 20
    elif atk.guard == "low":
        score += atk.guard_amount * 0.7
    elif atk.guard == "dummy":
        score += 15
    if atk.drain:
        score += atk.drain * min(atk.drain_turns, 3) * 0.5 * (2 if atk.drain_all else 1)
    if atk.self_drain:
        mine = [c for c in battle.sides[side].clubs if c.alive]
        score -= atk.self_drain * min(atk.self_drain_turns, 3) * len(mine) * 0.7
    if atk.charge:
        score += atk.charge * 0.5
    if atk.delayed:
        score += atk.delayed * 0.6
    if atk.zoom:
        score += 25
    if atk.bench_turns:
        score += 8 * max(0, len([c for c in battle.sides[side].clubs if c.alive]) - 1)
    if atk.guard == "loose":
        score += 10 * len([c for c in battle.sides[side].clubs if c.alive and c.tier == "normal"])
    if atk.cd_reset:
        score += 12 * sum(1 for c in battle.sides[foe].clubs if c.alive for k in c.attacks if k and ATTACKS[k].cooldown)
    if atk.hypno:
        score += 35
    if atk.heal_all:
        score -= 6  # a heal every turn must not make a bot stall a match: a hit of the same size is better
    if atk.fridge:
        score += 12
    if atk.frost:
        score += 8
    if atk.weaken:
        score += 8
    if atk.halve_next:
        score += 8
    if atk.fresh:
        score += 8 * sum(1 for k in battle.active_club(side).attacks if k and ATTACKS[k].tier in ("rare", "legendary") and battle.active_club(side).cd.get(k, 0) > 0)
    if atk.negate:
        score += 14
    if atk.lock:
        score += 10
    if atk.seal:  # Sigil Seal is worth more the more sangue attacks they carry
        score += 6 * sum(1 for c in battle.sides[foe].clubs if c.alive for k in c.attacks if k and ATTACKS[k].tier == "sangue")
    mine_active = battle.active_club(side)
    low = mine_active.hp < 0.4 * mine_active.max_hp
    if atk.guard == "intercept":
        score += 15 if low else 3
    if atk.pressure:
        score += 10
    if atk.retreat:
        healthier = [c for c in battle.sides[side].clubs if c.alive and c is not mine_active and c.hp > mine_active.hp]
        score += 30 if (low and healthier) else -25
    if (atk.guard or atk.bench_turns) and battle.sides[side].last_protect:
        score -= 60  # blocked last turn already: attack now
    if atk.chance:
        score *= atk.chance / 100
    return score + rng.random() * 0.01


def bot_choose(battle: Battle, side: int, rng=None) -> int:
    """Which slot the bot plays. Easy: any ready attack. Medium: the best one about half the time. Hard: usually the best one. Extreme: always the best one."""
    rng = rng or battle.rng
    ready = battle.ready_slots(side)
    s = battle.sides[side]
    if len(ready) == 1:
        return ready[0]
    if s.difficulty == "easy":
        return rng.choice(ready)
    scores = {slot: _score(battle, side, slot, rng) for slot in ready}
    if s.difficulty == "extreme":
        me, foe = s.total_hp / max(1, s.total_max), battle.sides[1 - side].total_hp / max(1, battle.sides[1 - side].total_max)
        if me < foe:  # behind: blocks are worth more
            for slot in ready:
                atk = ATTACKS[s.clubs[s.active].attacks[slot]]
                if atk.guard:
                    scores[slot] += 15
        return max(scores, key=scores.get)
    if rng.random() < (0.5 if s.difficulty == "medium" else 0.7):
        return max(scores, key=scores.get)
    return rng.choice(ready)


def bot_pick_club(battle: Battle, side: int, rng=None) -> int:
    """Which club the bot sends in: the healthiest one (a random one on Easy). After a Retreat it has to be a different club."""
    rng = rng or battle.rng
    s = battle.sides[side]
    alive = s.alive_clubs()
    if s.swapping and len(alive) > 1:
        alive = [i for i in alive if i != s.active]
    if s.difficulty == "easy":
        return rng.choice(alive)
    return max(alive, key=lambda i: (s.clubs[i].hp, -i))


BOT_NEVER = ("ambi", "irish", "vsyk", "again", "goldengoal")  # attacks a bot never uses (it can't pick two attacks or judge a sacrifice; Max Effort Sprint is kept from them too, it is too strong without counterplay); bots only get an ultimate as an Odyssey boss
BOSS_ULTIMATES = tuple(a.key for a in ATTACK_LIST if a.tier == "ultimate" and a.key not in BOT_NEVER)  # what an Odyssey boss can hold


# Roulette against the bot: the harder the bot, the rarer its attacks. Per difficulty: the chance (%) of a starter or common, a rare and a
# legendary attack in each of slots 1 to 3, and the chance (%) that slot 4 is an ultimate instead of a legendary.
ROULETTE_ODDS = {
    "easy": ((70, 25, 5), 0),
    "medium": ((50, 35, 15), 15),
    "hard": ((30, 40, 30), 35),
    "extreme": ((15, 35, 50), 60),
}


def roll_loadout(rng=None, bot: bool = False, allow_ultimate: bool = True, difficulty: str | None = None) -> list:
    """Four random attacks for one club (Roulette): any attack, owned or not, within the usual rules (slot 4 a legendary or an ultimate,
    at most 2 legendaries, at least 1 starter or common). A bot's club never gets an attack a bot can't use. `allow_ultimate` False: slot 4 is a legendary.
    With a `difficulty` (the bot's club in Roulette) rarer attacks are more likely the harder it is, see ROULETTE_ODDS. Without one every attack is equally likely."""
    rng = rng or random
    pool = [a.key for a in ATTACK_LIST if not (bot and a.key in BOT_NEVER)]
    if difficulty in ROULETTE_ODDS:
        (low_pct, rare_pct, legend_pct), ultimate_pct = ROULETTE_ODDS[difficulty]
        groups = {
            "low": [k for k in pool if ATTACKS[k].tier in ("starter", "common")],
            "rare": [k for k in pool if ATTACKS[k].tier == "rare"],
            "legend": [k for k in pool if ATTACKS[k].tier == "legendary"],
        }
        ultimates = [k for k in pool if ATTACKS[k].tier == "ultimate"]
        for _ in range(1000):
            if allow_ultimate and ultimates and rng.random() * 100 < ultimate_pct:
                last = rng.choice(ultimates)
            else:
                last = rng.choice(groups["legend"])
            picked = []
            legends = 1 if ATTACKS[last].tier == "legendary" else 0
            for slot in range(3):
                weights = [low_pct, rare_pct, legend_pct]
                if legends >= MAX_LEGENDARY:
                    weights[2] = 0  # the club already holds the most legendaries it may
                if slot == 2 and not any(ATTACKS[k].tier in ("starter", "common") for k in picked):
                    weights = [1, 0, 0]  # every club needs at least 1 starter or common attack
                tier = rng.choices(("low", "rare", "legend"), weights=weights)[0]
                options = [k for k in groups[tier] if k != last and k not in picked]
                picked.append(rng.choice(options))
                legends += tier == "legend"
            kit = picked + [last]
            if validate_loadout(kit) is None:
                return kit
        return list(DEFAULT_LOADOUT)
    top = [k for k in pool if ATTACKS[k].tier == "legendary" or (allow_ultimate and ATTACKS[k].tier == "ultimate")]
    low = [k for k in pool if ATTACKS[k].tier != "ultimate"]
    for _ in range(1000):
        last = rng.choice(top)
        kit = rng.sample([k for k in low if k != last], 3) + [last]
        if validate_loadout(kit) is None:
            return kit
    return list(DEFAULT_LOADOUT)


def roll_squad(count: int, rng=None, bot: bool = False, have_ultimate: bool = False, difficulty: str | None = None) -> list:
    """Random kits for a whole squad (Roulette): at most 1 ultimate across all of them (none if `have_ultimate`)."""
    rng = rng or random
    kits = []
    for _ in range(count):
        kit = roll_loadout(rng, bot=bot, allow_ultimate=not have_ultimate, difficulty=difficulty)
        have_ultimate = have_ultimate or has_ultimate(kit)
        kits.append(kit)
    return kits


# ---------------------------------------------------------------------------
# Season mode: its own attack rules and its own bot kits
# ---------------------------------------------------------------------------

SEASON_ROUND_LIMIT = 30  # attacks in a Season match when the admin setting is missing: 15 for each side
SEASON_MAX_LEGENDARY = 1  # in the whole squad
SEASON_SLOT_TIERS = ("starter", "common", "rare")  # slots 1 to 3 (slot 4 takes a legendary, or stays empty)


def validate_season_loadout(slots, owned=None) -> str | None:
    """None when a Season club's four slots are fine, else the reason they aren't. No ultimates; slots 1-3 are starter, common or rare;
    slot 4 is empty or a legendary; the same attack can't be on one club twice."""
    slots = list(slots) + [None] * (SLOTS - len(slots))
    if len(slots) != SLOTS:
        return "A club has 4 attack slots."
    if any(s is None for s in slots[:3]):
        return "Slots 1 to 3 can't be empty."
    chosen = [s for s in slots if s is not None]
    if any(s not in ATTACKS for s in chosen):
        return "That attack doesn't exist."
    if len(set(chosen)) != len(chosen):
        return "A club can't have the same attack twice."
    if any(ATTACKS[s].tier not in SEASON_SLOT_TIERS for s in slots[:3]):
        return "Slots 1 to 3 take starter, common or rare attacks. Legendaries go in slot 4."
    if slots[ULTIMATE_SLOT] is not None and ATTACKS[slots[ULTIMATE_SLOT]].tier != "legendary":
        return "Slot 4 only takes a legendary attack in Season (no ultimates)."
    if not any(ATTACKS[s].tier in ("starter", "common") for s in slots[:3]):
        return "Every club needs at least 1 starter or common attack, so it always has one to use."
    if owned is not None:
        owned = set(owned) | set(STARTERS)
        if any(s not in owned for s in chosen):
            return "You don't own that attack."
    return None


def validate_season_squad(kits) -> str | None:
    """None when the three kits together hold at most 1 legendary attack and no attack is on two clubs
    (the three starter attacks are the exception: every player has them, so they may repeat)."""
    if sum(1 for kit in kits for k in kit if k and ATTACKS[k].tier == "legendary") > SEASON_MAX_LEGENDARY:
        return "Your whole Season squad can only have 1 legendary attack."
    seen = {}
    for number, kit in enumerate(kits, 1):
        for k in kit:
            if k and k not in STARTERS:
                if k in seen and seen[k] != number:
                    return f"{ATTACKS[k].name} is already on another club. Every club needs different attacks (only the starter attacks can repeat)."
                seen[k] = number
    return None


SEASON_LEGEND_COOLDOWN = 4  # in a Season match a legendary attack can be used once every 4 turns (3 everywhere else)


def season_bot_kit(difficulty: str, rng=None) -> list:
    """The attacks of one Season opponent club. Easy: 2 common, 1 rare. Medium: 1 common, 2 rare. Hard and Extreme: 1 common, 2 rare,
    1 legendary (a normal Extreme bot has 2 legendaries, which is too much for a long league match). Never an ultimate."""
    rng = rng or random
    commons = [a.key for a in ATTACK_LIST if a.tier in ("starter", "common")]
    rares = [a.key for a in ATTACK_LIST if a.tier == "rare"]
    legends = [a.key for a in ATTACK_LIST if a.tier == "legendary" and a.key not in BOT_NEVER]
    if difficulty == "easy":
        return rng.sample(commons, 2) + rng.sample(rares, 1) + [None]
    if difficulty == "medium":
        return rng.sample(commons, 1) + rng.sample(rares, 2) + [None]
    return rng.sample(commons, 1) + rng.sample(rares, 2) + [rng.choice(legends)]


def bot_kit(difficulty: str, rng=None, boss: bool = False) -> list:
    """Four attack slots for one bot club (a bot never gets an ultimate, except an Odyssey boss, which gets one in slot 4).
    Easy: 3 common. Medium: 2 common, 1 rare. Hard: 2 common, 1 rare, 1 legendary. Extreme: 1 common, 1 rare, 2 legendary."""
    rng = rng or random
    commons = [a.key for a in ATTACK_LIST if a.tier in ("starter", "common")]
    rares = [a.key for a in ATTACK_LIST if a.tier == "rare"]
    legends = [a.key for a in ATTACK_LIST if a.tier == "legendary" and a.key not in BOT_NEVER]
    if difficulty == "easy":
        return rng.sample(commons, 3) + [None]
    if difficulty == "medium":
        return rng.sample(commons, 2) + rng.sample(rares, 1) + [None]
    if difficulty == "hard":
        return rng.sample(commons, 2) + rng.sample(rares, 1) + rng.sample(legends, 1)
    first_legend, second_legend = rng.sample(legends, 2)
    if boss:
        return rng.sample(commons, 1) + rng.sample(rares, 1) + [first_legend, rng.choice(BOSS_ULTIMATES)]
    return rng.sample(commons, 1) + rng.sample(rares, 1) + [first_legend, second_legend]


# ---------------------------------------------------------------------------
# Sangue mode: the Dark Void bot
# ---------------------------------------------------------------------------

SANGUE_BOT_NAME = "Dark Void bot"


def sangue_bot_kit(rng=None) -> list:
    """The attacks of one Dark Void bot club in /sangue play: 1 starter and 3 different random sangue attacks (never RED)."""
    rng = rng or random
    return [rng.choice(STARTERS)] + rng.sample([k for k in SANGUE_KEYS if k not in BOT_NO_SANGUE], 3)


def sangue_loadout_fix(slots, owned) -> list:
    """A saved Sangue loadout cut down to what the player owns: always 4 slots, slots 1-3 filled (a starter takes the place of anything missing),
    nothing twice, an ultimate only in slot 4. Falls back to the default loadout if it still isn't valid."""
    have = set(owned) | set(STARTERS)
    slots = (list(slots) + [None] * SLOTS)[:SLOTS]
    slots = [k if (k in ATTACKS and k in have) else None for k in slots]
    for i in range(3):
        if slots[i] is not None and ATTACKS[slots[i]].tier == "ultimate":
            slots[i] = None
    if slots[ULTIMATE_SLOT] is not None and ATTACKS[slots[ULTIMATE_SLOT]].tier not in ("legendary", "ultimate", "sangue"):
        slots[ULTIMATE_SLOT] = None
    slots = [k if k not in slots[:i] else None for i, k in enumerate(slots)]  # the same attack twice: the first one stays
    for i in range(3):
        if slots[i] is None:
            slots[i] = next((k for k in STARTERS if k not in slots), None)
    if validate_loadout(slots, have, sangue=True) is not None:
        return list(DEFAULT_LOADOUT)
    return slots
