"""Season: /season (a football league: 20 teams, 38 matchdays, points, a table and prizes at the end).

This file sits next to __init__.py and derby.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE (the main file),
Derby Clash through D, and the battle rules through A.

The pure parts (rules, schedule, simulated fixtures, table, prizes, league building, energy) come first, then the pictures,
then the match, then the commands.
"""

import asyncio
import copy
import io
import logging
import random
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import discord
from discord import app_commands
from discord.ext import commands
from django.utils import timezone
from PIL import Image, ImageDraw

from bd_models.models import Player
from catchcoins.models import Club, ClubOwnership, SeasonSettings
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
D = CORE.load_sibling("derby")
A = D.A
log = logging.getLogger("catchcoins")

GROUP = "season"
SEASON_KEY = "catchcoins_season"
SIZES = (18, 20, 22, 24)  # how many teams a league has (you and the opponents), chosen when the league is made
DEFAULT_SIZE = 20
TEAMS = DEFAULT_SIZE  # you and 19 opponents (the default league)
OPPONENTS = TEAMS - 1
MATCHDAYS = 2 * (TEAMS - 1)  # everybody plays everybody twice: 38 (34 and 42 for the other sizes)
DIFFICULTIES = ("easy", "medium", "hard", "extreme")
MIXES = {  # the opponents of a league by difficulty, always (so nobody can farm only easy teams)
    18: {"easy": 4, "medium": 6, "hard": 4, "extreme": 3},
    20: {"easy": 5, "medium": 7, "hard": 4, "extreme": 3},
    22: {"easy": 5, "medium": 8, "hard": 5, "extreme": 3},
    24: {"easy": 5, "medium": 8, "hard": 6, "extreme": 4},  # the hardest league: one more hard and one more extreme club than the 22
}
MIX_COUNTS = MIXES[DEFAULT_SIZE]
RELEGATED = {18: 3, 20: 3, 22: 4, 24: 4}  # clubs that go down (and are replaced) at the end of a season


SQUAD_LOCK = True  # your 3 clubs are locked during a season except in the transfer window at the middle of it (attacks can always be changed); False switches the lock off


def window_day(cur: dict) -> int:
    """The league matchday after which the transfer window opens: the middle of the season."""
    return matchdays_for(size_of(cur)) // 2


def squad_locked(cur: dict | None) -> bool:
    """True when you can't swap your 3 clubs right now: a season is going, it has started, and the transfer window isn't open."""
    if not SQUAD_LOCK or cur is None or cur["day"] < 1:
        return False
    window = cur.get("window")
    if window in ("open", "changing"):
        return False
    if window is None and cur["day"] > window_day(cur):  # a season that was already past its middle when the window came in
        return False
    return True


def cup_file():
    """cup.py (the Season cup), loaded the first time a season with a cup needs it."""
    return CORE.load_sibling("cup")


def ucl_file():
    """champions.py (the Champions League), loaded the first time it is needed."""
    return CORE.load_sibling("champions")


def mix_for(size: int) -> dict:
    return dict(MIXES.get(size, MIXES[DEFAULT_SIZE]))


def matchdays_for(size: int) -> int:
    return 2 * (size - 1)


def relegation_spots(size: int) -> int:
    return RELEGATED.get(size, 3)


def size_of(cur: dict) -> int:
    """The number of teams in a saved season (its table has a row for each)."""
    return len(cur["table"])
FAMILIES = A.FAMILY_RING  # the 7 families: a league is made of one family
OPP_VERSIONS = {  # the three copies of an opponent club (one club, three copies), by difficulty
    "easy": ("normal", "normal", "normal"),
    "medium": ("shiny", "shiny", "shiny"),
    "hard": ("prismatic", "shiny", "shiny"),
    "extreme": ("prismatic", "prismatic", "cosmic"),
}
# How the other teams do against each other: every team has a strength (its difficulty's base plus a random swing for this season)
# and a form that drifts match by match, so upsets, surprise teams and slumps happen like in a real league.
TIER_RATING = {"easy": 1400, "medium": 1540, "hard": 1680, "extreme": 1820}
RATING_SPREAD = 90  # how far a team's strength for the season can swing from its difficulty's base
SURPRISE_CHANCE = 0.15  # the chance, for each team, of a dream season or a collapse: its strength moves a lot more than usual
SURPRISE_RANGE = (200, 350)  # ...by this many rating points, up or down
FORM_SWING = 7.0  # how much a team's form moves every matchday
FORM_KEEP = 0.9  # how much of the form carries over to the next matchday
SIM_HOME = 60  # the home side's edge in a simulated match
SIM_DRAWS = 0.30  # the most likely draw chance (two evenly matched teams)
HISTORY_LIMIT = 30  # finished seasons that are kept for /season history
FORM_LENGTH = 5
ZONE_NAMES = {"gold": "Champion", "green": "Top 3", "blue": "Top 6", "purple": "Top 10", "red": "Relegation"}
ZONE_RGB = {"gold": (247, 199, 64), "green": (77, 191, 115), "blue": (77, 140, 242), "purple": (153, 102, 217), "red": (217, 77, 77)}
DIFF_RGB = {"easy": (80, 190, 100), "medium": (240, 200, 60), "hard": (240, 140, 50), "extreme": (225, 70, 70)}
ENERGY_EMOJI = "⚡"
RESULT_WORD = {"W": "WIN", "D": "DRAW", "L": "LOSS"}
RESULT_POINTS = {"W": 3, "D": 1, "L": 0}

DEFAULTS = {
    "enabled": True,
    "opponent_hp_percent": 100,
    "energy_max": 30,
    "energy_cost": 5,
    "energy_minutes": 5,
    "win_coins": 50,
    "draw_coins": 25,
    "loss_coins": 10,
    "last_place_coins": 500,
    "place_step_coins": 500,
    "first_place_coins": 25000,
    "finish_chests": 3,
    "finish_fragments": 1,
    "fragment_done_coins": 5000,
    "top10_shiny_packs": 5,
    "top6_chest_plus": 3,
    "top3_prismatic_packs": 1,
    "turns_each": 15,
    "home_damage_bonus": 5,
    "home_guard_bonus": 5,
    "home_player_too": False,
    "legendary_cooldown": 4,
    "injuries_per_season": 2,
    "injury_hp_percent": 50,
    "weather_enabled": True,
    "rain_damage_cut": 5,
    "wind_damage_cut": 5,
    "frost_extra_cooldown": 1,
    "heat_hp_loss": 10,
    "cup_enabled": True,
    "cup_energy_cost": 5,
    "cup_round_coins": 500,
    "cup_round_packs": 1,
    "cup_loss_coins": 100,
    "cup_win_coins": 3500,
    "cup_win_chests": 1,
    "cup_win_prismatic_packs": 1,
}


async def load_settings() -> dict:
    """The admin panel's Season settings (the defaults for anything missing)."""
    values = dict(DEFAULTS)
    try:
        row = await SeasonSettings.objects.afirst()
        if row is not None:
            for key in DEFAULTS:
                values[key] = getattr(row, key)
    except Exception:
        log.exception("Could not load the Season settings")
    return values


# ---------------------------------------------------------------------------
# What is stored for a player
# ---------------------------------------------------------------------------


def blank_season() -> dict:
    return {
        "squad": [None, None, None],  # the Season squad (separate from the Derby Clash one)
        "versions": {},  # club id (text) -> the version to use; missing = your best
        "loadouts": {},  # club id (text) -> 4 slots
        "energy": {"value": None, "stamp": None},  # None = full
        "draft": {"family": None, "teams": [], "size": DEFAULT_SIZE},  # a league being built with /season league (a "quota" is set when it is the promotion draft)
        "last": {},  # family -> the opponents of the league played last (a new season in the same family reuses it)
        "promo": {},  # family -> the places in last[family] that went to the clubs that came up (you may choose them instead of the random picks)
        "current": None,  # the season being played
        "history": [],
        "stats": {"seasons": 0, "titles": 0, "best": None, "played": 0, "wins": 0, "draws": 0, "losses": 0},
        "guide": False,  # the first-time explainer of /season setup has been shown
        "ucl": None,  # the Champions League you qualified for (see champions.py)
    }


def clean_team(raw) -> dict | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("club"), int) or raw.get("diff") not in DIFFICULTIES:
        return None
    return {"club": raw["club"], "diff": raw["diff"], "name": str(raw.get("name") or "?")[:100], "legacy": bool(raw.get("legacy"))}


def clean_teams(raw) -> list:
    teams = [clean_team(t) for t in raw] if isinstance(raw, list) else []
    return [t for t in teams if t is not None]


def clean_current(raw) -> dict | None:
    """A saved season, or None when it isn't a complete one (it can't be played from a broken save)."""
    if not isinstance(raw, dict) or raw.get("family") not in FAMILIES:
        return None
    teams = clean_teams(raw.get("teams"))
    table = raw.get("table")
    if not isinstance(table, list) or len(table) not in SIZES or len(teams) != len(table) - 1:
        return None
    size = len(table)
    clean_table = []
    for row in table:
        if not isinstance(row, list) or len(row) != 5 or not all(isinstance(v, int) for v in row):
            return None
        clean_table.append(list(row))
    day = raw.get("day")
    if not isinstance(day, int) or not 0 <= day <= matchdays_for(size):
        return None
    entries = []
    for entry in raw.get("log") or []:
        if isinstance(entry, dict) and entry.get("res") in RESULT_POINTS and isinstance(entry.get("day"), int) and isinstance(entry.get("opp"), int):
            entries.append({"day": entry["day"], "opp": entry["opp"], "home": bool(entry.get("home")), "res": entry["res"], "coins": int(entry.get("coins") or 0)})
    rates, form = raw.get("rates"), raw.get("form")
    numbers = lambda values, size: isinstance(values, list) and len(values) == size and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values)
    if numbers(rates, size - 1) and numbers(form, size):
        rates, form = [float(v) for v in rates], [float(v) for v in form]
    else:
        rates = form = None  # made the first time a matchday is played
    injuries = raw.get("injuries")
    if isinstance(injuries, list):
        injuries = [
            {"day": e["day"], "club": e["club"] if isinstance(e.get("club"), int) and not isinstance(e.get("club"), bool) else None}
            for e in injuries
            if isinstance(e, dict) and isinstance(e.get("day"), int) and 1 <= e["day"] <= matchdays_for(size)
        ]
    else:
        injuries = None  # planned the first time a matchday is played
    cup = cup_file().clean_cup(raw.get("cup")) if raw.get("cup") else None
    arrows = raw.get("arrows")
    if isinstance(arrows, dict) and isinstance(arrows.get("cur_day"), int) and not isinstance(arrows.get("cur_day"), bool) and numbers(arrows.get("cur"), size) \
            and (arrows.get("base") is None or numbers(arrows.get("base"), size)):
        arrows = {"base": None if arrows.get("base") is None else [int(v) for v in arrows["base"]], "cur": [int(v) for v in arrows["cur"]], "cur_day": arrows["cur_day"]}
    else:
        arrows = None  # made the first time the table is looked at
    weather = raw.get("weather")
    weather = {"day": weather["day"], "kind": weather["kind"]} if isinstance(weather, dict) and isinstance(weather.get("day"), int) and weather.get("kind") in WEATHER else None
    return {
        "id": str(raw.get("id") or ""),
        "family": raw["family"],
        "teams": teams,
        "table": clean_table,
        "day": day,
        "log": entries,
        "started": str(raw.get("started") or ""),
        "random": bool(raw.get("random")),
        "played_extra": int(raw.get("played_extra") or 0),
        "rates": rates,
        "form": form,
        "injuries": injuries,
        "weather": weather,
        "surprise": bool(raw.get("surprise")),
        "arrows": arrows,
        "cup": cup,
        "window": raw.get("window") if raw.get("window") in ("open", "changing", "closed") else None,  # the transfer window: None (not yet), open, changing (you chose to change) or closed
    }


def get_season(extra_data) -> dict:
    """The player's Season data, cleaned up so the rest of the code can rely on its shape."""
    raw = (extra_data or {}).get(SEASON_KEY)
    raw = raw if isinstance(raw, dict) else {}
    data = blank_season()
    squad = raw.get("squad")
    if isinstance(squad, list):
        for i in range(3):
            value = squad[i] if i < len(squad) else None
            data["squad"][i] = value if isinstance(value, int) else None
    versions = raw.get("versions")
    if isinstance(versions, dict):
        data["versions"] = {str(k): v for k, v in versions.items() if v in D.TIER_ORDER}
    loadouts = raw.get("loadouts")
    if isinstance(loadouts, dict):
        for key, slots in loadouts.items():
            if isinstance(slots, list):
                padded = ([s if s in A.ATTACKS else None for s in slots] + [None] * A.SLOTS)[: A.SLOTS]
                data["loadouts"][str(key)] = padded
    energy = raw.get("energy")
    if isinstance(energy, dict):
        value, stamp = energy.get("value"), energy.get("stamp")
        if isinstance(value, int) and value >= 0 and isinstance(stamp, str):
            data["energy"] = {"value": value, "stamp": stamp}
    draft = raw.get("draft")
    if isinstance(draft, dict) and draft.get("family") in FAMILIES:
        size = draft.get("size") if draft.get("size") in SIZES else DEFAULT_SIZE
        data["draft"] = {"family": draft["family"], "teams": clean_teams(draft.get("teams"))[: size - 1], "size": size}
        quota = draft.get("quota")
        if isinstance(quota, dict) and all(isinstance(quota.get(d), int) and quota[d] >= 0 for d in DIFFICULTIES) and sum(quota[d] for d in DIFFICULTIES) == size - 1:
            data["draft"]["quota"] = {d: quota[d] for d in DIFFICULTIES}
    last = raw.get("last")
    if isinstance(last, dict):
        for family, teams in last.items():
            cleaned = clean_teams(teams)
            if family in FAMILIES and len(cleaned) + 1 in SIZES:
                data["last"][family] = cleaned
    promo = raw.get("promo")
    if isinstance(promo, dict):
        for family, slots in promo.items():
            kept = data["last"].get(family)
            if kept and isinstance(slots, list) and slots and all(isinstance(i, int) and 0 <= i < len(kept) for i in slots) and len(set(slots)) == len(slots):
                data["promo"][family] = list(slots)
    data["current"] = clean_current(raw.get("current"))
    data["guide"] = bool(raw.get("guide"))
    data["ucl"] = ucl_file().clean_ucl(raw.get("ucl")) if raw.get("ucl") else None
    history = raw.get("history")
    if isinstance(history, list):
        data["history"] = [h for h in history if isinstance(h, dict) and isinstance(h.get("pos"), int)][-HISTORY_LIMIT:]
    stats = raw.get("stats")
    if isinstance(stats, dict):
        for key in data["stats"]:
            value = stats.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                data["stats"][key] = value
    return data


async def season_edit(user_id: int, change):
    """Run change(season, player, extra) with the player locked, then save. change returns whatever you want back."""
    async with CORE.user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        extra = dict(player.extra_data or {})
        season = get_season(extra)
        result = change(season, player, extra)
        extra[SEASON_KEY] = season
        player.extra_data = extra
        await player.asave(update_fields=["extra_data"])
        return result


async def load_season(user_id: int):
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    return player, get_season(player.extra_data)


# ---------------------------------------------------------------------------
# Season energy
# ---------------------------------------------------------------------------


def parse_time(stamp) -> datetime | None:
    try:
        moment = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=dt_timezone.utc)


def energy_state(season: dict, s: dict, now: datetime | None = None) -> tuple:
    """(energy now, seconds until the next +1 or None when full). Worked out from a time stamp, so it also fills up while the bot is off."""
    now = now or timezone.now()
    cap = max(1, int(s["energy_max"]))
    saved = season["energy"]
    value = saved["value"]
    moment = parse_time(saved["stamp"])
    if value is None or moment is None:
        return cap, None
    step = timedelta(minutes=max(1, int(s["energy_minutes"])))
    gained = max(0, int((now - moment) // step))
    value = min(cap, value + gained)
    if value >= cap:
        return cap, None
    moment = moment + gained * step
    return value, max(0, int((moment + step - now).total_seconds()))


def spend_energy(season: dict, s: dict, amount: int, now: datetime | None = None) -> bool:
    """Take energy off (changes `season`). False, and nothing is taken, when there isn't enough."""
    now = now or timezone.now()
    cap = max(1, int(s["energy_max"]))
    saved = season["energy"]
    value = saved["value"]
    moment = parse_time(saved["stamp"])
    step = timedelta(minutes=max(1, int(s["energy_minutes"])))
    if value is None or moment is None:
        value, moment = cap, now
    else:
        gained = max(0, int((now - moment) // step))
        if value + gained >= cap:
            value, moment = cap, now
        else:
            value, moment = value + gained, moment + gained * step
    if value < amount:
        return False
    if value >= cap:  # the clock starts when the energy first drops below full
        moment = now
    season["energy"] = {"value": value - amount, "stamp": moment.isoformat()}
    return True


def give_energy(season: dict, s: dict, amount: int, now: datetime | None = None):
    """Hand energy back (a match that crashed)."""
    now = now or timezone.now()
    value, _ = energy_state(season, s, now)
    value = min(int(s["energy_max"]), value + amount)
    if value >= int(s["energy_max"]):
        season["energy"] = {"value": None, "stamp": None}
    else:
        saved = season["energy"]
        moment = parse_time(saved["stamp"]) or now
        season["energy"] = {"value": value, "stamp": moment.isoformat()}


def energy_text(season: dict, s: dict, now: datetime | None = None) -> str:
    value, wait = energy_state(season, s, now)
    text = f"{ENERGY_EMOJI} {value}/{s['energy_max']}"
    if wait is not None:
        text += f" (next +1 in {wait // 60}:{wait % 60:02d})"
    return text


# ---------------------------------------------------------------------------
# The schedule, the simulated fixtures and the table
# ---------------------------------------------------------------------------


def make_schedule(n: int = TEAMS) -> list:
    """Double round robin: a list of matchdays, each a list of (home, away) team numbers. Everybody plays once a day, meets everybody
    once at home and once away (the second half repeats the first with home and away swapped)."""
    ids = list(range(n))
    first = []
    for r in range(n - 1):
        pairs = []
        for i in range(n // 2):
            a, b = ids[i], ids[n - 1 - i]
            pairs.append((a, b) if (r + i) % 2 == 0 else (b, a))
        first.append(pairs)
        ids = [ids[0]] + [ids[-1]] + ids[1:-1]
    second = [[(b, a) for a, b in day] for day in first]
    return first + second


SCHEDULES: dict = {}


def schedule_for(size: int = DEFAULT_SIZE) -> list:
    if size not in SCHEDULES:
        SCHEDULES[size] = make_schedule(size)
    return SCHEDULES[size]


SCHEDULE = schedule_for(DEFAULT_SIZE)


def fixture_of(day: int, team: int = 0, size: int = DEFAULT_SIZE) -> tuple:
    """(opponent team number, True if the team plays at home) on a matchday (1 to 34, 38 or 42, by the size of the league)."""
    for home, away in schedule_for(size)[day - 1]:
        if home == team:
            return away, True
        if away == team:
            return home, False
    raise ValueError("no fixture")


def new_ratings(cur: dict, rng):
    """Give the opponents their strength for this season (and a neutral form). Seasons saved before this existed get it the first time a matchday is played."""
    cur["rates"] = [round(TIER_RATING[t["diff"]] + rng.gauss(0, RATING_SPREAD), 1) for t in cur["teams"]]
    cur["form"] = [0.0] * size_of(cur)
    roll_surprises(cur, rng)


def roll_surprises(cur: dict, rng):
    """Every team has a small chance of a surprise season: a dream one (a lot stronger) or a collapse (a lot weaker), so any team can finish anywhere.
    It is rolled once per season: a season that was already running when this was added gets its roll on its next matchday (it only changes the matchdays still to play)."""
    for i in range(len(cur["rates"])):
        if rng.random() < SURPRISE_CHANCE:
            cur["rates"][i] = round(cur["rates"][i] + rng.choice((-1, 1)) * rng.uniform(*SURPRISE_RANGE), 1)
    cur["surprise"] = True


def strength_of(cur: dict, team: int) -> float:
    return cur["rates"][team - 1] + cur["form"][team]


def sim_result(home_strength: float, away_strength: float, rng) -> str:
    """"A" (home win), "D" or "B" (away win) for a match nobody plays, from the two teams' strengths."""
    expected = 1 / (1 + 10 ** (-(home_strength + SIM_HOME - away_strength) / 400))
    draw = SIM_DRAWS * (1 - abs(2 * expected - 1) ** 1.3)
    roll = rng.random()
    if roll < expected - draw / 2:
        return "A"
    return "D" if roll < expected + draw / 2 else "B"


def drift_form(cur: dict, rng):
    for team in range(1, size_of(cur)):
        cur["form"][team] = cur["form"][team] * FORM_KEEP + rng.gauss(0, FORM_SWING)


def blank_table(size: int = DEFAULT_SIZE) -> list:
    return [[0, 0, 0, 0, 0] for _ in range(size)]  # per team: played, won, drawn, lost, points


def table_add(table: list, a: int, b: int, result: str):
    """Put a result into the table. result: "A" team a won, "D" draw, "B" team b won."""
    for team in (a, b):
        table[team][0] += 1
    if result == "D":
        for team in (a, b):
            table[team][2] += 1
            table[team][4] += 1
        return
    winner, loser = (a, b) if result == "A" else (b, a)
    table[winner][1] += 1
    table[winner][4] += 3
    table[loser][3] += 1


def standings(table: list) -> list:
    """Team numbers, best first: points, then wins, then fewer losses, then the lower team number (you come first if everything is level)."""
    return sorted(range(len(table)), key=lambda t: (-table[t][4], -table[t][1], table[t][3], t))


def position_of(table: list, team: int = 0) -> int:
    return standings(table).index(team) + 1


def table_arrows(cur: dict) -> list:
    """For every team: 1 if it is higher in the table than the last time you looked at it on an earlier matchday, -1 if lower, 0 if the same
    (always 0 the first time you look). Looking again on the same matchday gives the same arrows. Remembers the positions in `cur` (so save it)."""
    size = size_of(cur)
    now = [0] * size
    for place, team in enumerate(standings(cur["table"]), 1):
        now[team] = place
    day = cur["day"]
    seen = cur.get("arrows")
    if seen is None or seen["cur_day"] > day:
        seen = {"base": None, "cur": now, "cur_day": day}
    elif seen["cur_day"] < day:
        seen = {"base": seen["cur"], "cur": now, "cur_day": day}
    else:
        seen = {"base": seen["base"], "cur": now, "cur_day": day}
    cur["arrows"] = seen
    if seen["base"] is None:
        return [0] * size
    return [(b > n) - (b < n) for b, n in zip(seen["base"], now)]


def zone_of(position: int, size: int = DEFAULT_SIZE) -> str | None:
    if position == 1:
        return "gold"
    if position <= 3:
        return "green"
    if position <= 6:
        return "blue"
    if position <= 10:
        return "purple"
    if position > size - relegation_spots(size):
        return "red"
    return None


def team_diff(cur: dict, team: int) -> str | None:
    return None if team == 0 else cur["teams"][team - 1]["diff"]


def team_name(cur: dict, team: int, you: str = "Your squad") -> str:
    return you if team == 0 else cur["teams"][team - 1]["name"]


def play_matchday(cur: dict, result: str, coins: int, rng) -> int:
    """Put your result into the season and simulate every other fixture of that matchday. result is "W", "D" or "L" for you.
    Returns the matchday that was played (changes `cur`)."""
    if not cur.get("rates"):
        new_ratings(cur, rng)
    elif not cur.get("surprise"):
        roll_surprises(cur, rng)
    day = cur["day"] + 1
    for home, away in schedule_for(size_of(cur))[day - 1]:
        if home == 0 or away == 0:
            opponent = away if home == 0 else home
            mine = {"W": "A", "D": "D", "L": "B"}[result] if home == 0 else {"W": "B", "D": "D", "L": "A"}[result]
            table_add(cur["table"], home, away, mine)
            cur["log"].append({"day": day, "opp": opponent, "home": home == 0, "res": result, "coins": coins})
        else:
            table_add(cur["table"], home, away, sim_result(strength_of(cur, home), strength_of(cur, away), rng))
    drift_form(cur, rng)
    cur["day"] = day
    if cur.get("cup"):
        cup_file().catch_up(cur, rng)  # once you are out of the cup its rounds are played as the matchdays go by
    return day


# ---------------------------------------------------------------------------
# Injuries and weather
# ---------------------------------------------------------------------------

WEATHER = {"clear": ("☀️", "Clear"), "rain": ("🌧️", "Rain"), "frost": ("❄️", "Frost"), "wind": ("🌬️", "Windy"), "heat": ("🔥", "Heat")}
# The odds of each weather by how far into the season it is, counted as a 38-matchday season whatever the size (matchday 10 to 18 is winter).
WEATHER_ODDS = (
    (5, {"clear": 55, "heat": 35, "rain": 10}),
    (9, {"clear": 55, "rain": 35, "wind": 5, "heat": 5}),
    (18, {"clear": 30, "rain": 20, "frost": 30, "wind": 20}),
    (28, {"clear": 50, "rain": 30, "wind": 20}),
    (33, {"clear": 55, "rain": 20, "wind": 15, "heat": 10}),
    (38, {"clear": 50, "heat": 35, "rain": 15}),
)


def weather_odds(day: int, total: int) -> dict:
    """The weather odds of a matchday (1 to total), by how far into the season it is."""
    place = 1 + (day - 1) * 37 / max(1, total - 1)
    for upto, odds in WEATHER_ODDS:
        if place <= upto + 1e-9:
            return odds
    return WEATHER_ODDS[-1][1]


def roll_weather(day: int, total: int, rng) -> str:
    odds = weather_odds(day, total)
    return rng.choices(list(odds), weights=list(odds.values()))[0]


def weather_text(kind: str, s: dict) -> str:
    emoji, name = WEATHER[kind]
    effect = {
        "clear": "no effect",
        "rain": f"starter and common attacks do {int(s['rain_damage_cut'])} less damage",
        "frost": f"legendary attacks wait {int(s['frost_extra_cooldown'])} more turn{'s' if int(s['frost_extra_cooldown']) != 1 else ''}",
        "wind": f"attacks that hit several clubs do {int(s['wind_damage_cut'])} less damage to each",
        "heat": f"every club starts the match {int(s['heat_hp_loss'])} HP down",
    }[kind]
    return f"{emoji} {name}: {effect}"


def apply_weather(battle, kind: str, s: dict):
    """Season rules for a match: the legendary cooldown, and the weather's small change for both sides."""
    battle.legend_cd = int(s["legendary_cooldown"])
    if kind == "rain":
        battle.common_mod = int(s["rain_damage_cut"])
    elif kind == "wind":
        battle.multi_mod = int(s["wind_damage_cut"])
    elif kind == "frost":
        battle.legend_cd += int(s["frost_extra_cooldown"])
    elif kind == "heat":
        for side in battle.sides:
            for club in side.clubs:
                club.hp = max(1, club.hp - int(s["heat_hp_loss"]))


def plan_injuries(first_day: int, last_day: int, count: int, rng) -> list:
    """The matchdays your clubs get injured on: `count` days between the two, never on two days in a row."""
    days = list(range(first_day, last_day + 1))
    count = max(0, min(int(count), len(days)))
    for _ in range(100):
        chosen = sorted(rng.sample(days, count)) if count else []
        if all(b - a >= 2 for a, b in zip(chosen, chosen[1:])):
            break
    return [{"day": d, "club": None} for d in chosen]


def prepare_matchday(data: dict, sid: str, day: int, s: dict, rng):
    """Fix the weather and any injury of a matchday the first time it is opened (so opening the pick screen again, or replaying a cancelled match,
    gives the same ones). Seasons that were saved before injuries existed get them planned over the matchdays still to play.
    Returns (weather, id of the injured club or None), or None when the season isn't the one that was asked for."""
    cur = data["current"]
    if cur is None or cur["id"] != sid or cur["day"] != day - 1:
        return None
    total = matchdays_for(size_of(cur))
    if cur.get("injuries") is None:
        wanted = int(s["injuries_per_season"])
        cur["injuries"] = plan_injuries(day, total, wanted if total - cur["day"] >= 10 else min(wanted, 1), rng)
    weather = cur.get("weather")
    if not (isinstance(weather, dict) and weather.get("day") == day):
        cur["weather"] = {"day": day, "kind": roll_weather(day, total, rng) if s["weather_enabled"] else "clear"}
    injured = None
    squad = [cid for cid in squad_ids(data)]
    for entry in cur["injuries"]:
        if entry["day"] != day:
            continue
        if entry["club"] not in squad:
            before = [e["club"] for e in cur["injuries"] if e["day"] < day and e["club"] in squad]
            options = [cid for cid in squad if not before or cid != before[-1]] or squad
            entry["club"] = rng.choice(options)
        injured = entry["club"]
    return cur["weather"]["kind"], injured


def form_of(cur: dict, count: int = FORM_LENGTH) -> list:
    return [entry["res"] for entry in cur["log"]][-count:]


# ---------------------------------------------------------------------------
# Prizes
# ---------------------------------------------------------------------------


def position_coins(position: int, s: dict, size: int = DEFAULT_SIZE) -> int:
    """End of season coins by finishing position (the same in every league size): the champion gets its own amount, every place from 19th up
    pays one step more than the one below, 20th and last place (in any size) pay the base."""
    if position == 1:
        return int(s["first_place_coins"])
    if position >= TEAMS or position >= size:
        return int(s["last_place_coins"])
    return int(s["last_place_coins"]) + (TEAMS - position) * int(s["place_step_coins"])


def season_prizes(position: int, s: dict, size: int = DEFAULT_SIZE) -> dict:
    """Everything a final position wins. The bonuses stack: top 3 also gets the top 6 and top 10 prizes. The league fragment is handled by the caller."""
    items: dict = {}

    def add(key: str, amount: int):
        if amount > 0:
            items[key] = items.get(key, 0) + int(amount)

    add("attack_chest", s["finish_chests"])
    if position <= 10:
        add("shiny_pack", s["top10_shiny_packs"])
    if position <= 6:
        add("attack_chest_plus", s["top6_chest_plus"])
    if position <= 3:
        add("prismatic_pack", s["top3_prismatic_packs"])
    return {"coins": position_coins(position, s, size), "items": items, "fragments": int(s["finish_fragments"])}


def item_name(key: str, amount: int) -> str:
    spec = CORE.SHOP_ITEMS.get(key)
    name = spec["name"] if spec else key
    return f"{amount} {name}{'s' if amount != 1 and not name.endswith('s') else ''}"


# ---------------------------------------------------------------------------
# Building a league
# ---------------------------------------------------------------------------


def team_entry(club, diff: str) -> dict:
    return {"club": club.id, "diff": diff, "name": club.name, "legacy": bool(club.is_legacy)}


def mix_counts(teams: list) -> dict:
    counts = {d: 0 for d in DIFFICULTIES}
    for t in teams:
        counts[t["diff"]] += 1
    return counts


def mix_text(counts: dict | None = None) -> str:
    counts = counts or MIX_COUNTS
    return ", ".join(f"{counts[d]} {d}" for d in DIFFICULTIES)


def draft_size(draft: dict) -> int:
    return draft.get("size") if draft.get("size") in SIZES else DEFAULT_SIZE


def draft_quota(draft: dict) -> dict:
    """How many opponents of each difficulty the draft needs: the promotion draft keeps the mix of its old league, a new one uses its size's mix."""
    return dict(draft.get("quota") or mix_for(draft_size(draft)))


def mix_problem(teams: list, size: int = DEFAULT_SIZE, quota: dict | None = None) -> str | None:
    """Why a full set of opponents can't be used (None when it is right)."""
    quota = quota or mix_for(size)
    if len(teams) != size - 1:
        return f"A {size}-team league needs {size - 1} opponents and yours has {len(teams)}."
    counts = mix_counts(teams)
    if counts != quota:
        return f"The league must have {mix_text(quota)}. Yours has {mix_text(counts)}."
    if len({t["club"] for t in teams}) != size - 1:
        return "The same club is in the league twice."
    return None


def difficulty_slots(rng, quota: dict | None = None, have: dict | None = None) -> list:
    """The difficulties still to fill (the quota minus what is already there), in a random order."""
    quota = quota or MIX_COUNTS
    have = have or {}
    slots = [d for d in DIFFICULTIES for _ in range(max(0, quota[d] - have.get(d, 0)))]
    rng.shuffle(slots)
    return slots


def random_league(pool: list, rng, exclude=(), size: int = DEFAULT_SIZE, quota: dict | None = None, keep=()) -> list | None:
    """The opponents of a league: `keep` plus random clubs from `pool` (no legacy clubs, none of `exclude`, none already kept) for the
    places still open in the difficulty mix. None if there aren't enough clubs."""
    quota = quota or mix_for(size)
    kept = [dict(t) for t in keep]
    slots = difficulty_slots(rng, quota, mix_counts(kept))
    skip = set(exclude) | {t["club"] for t in kept}
    clubs = [c for c in pool if not c.is_legacy and c.id not in skip]
    if len(clubs) < len(slots):
        return None
    rng.shuffle(clubs)
    return kept + [team_entry(club, diff) for club, diff in zip(clubs, slots)]


def relegate(teams: list, table: list, pool: list, rng, exclude=()) -> tuple:
    """The league for the next season of the same family: the bottom clubs (3, or 4 in a 22 or 24-team league) are replaced by new clubs (no legacy
    ones) that take the difficulty of the club they replace. If you are in the bottom yourself, only the others are replaced.
    Returns (new teams, [(old name, new name)], [the places in the list that got a new club])."""
    order = standings(table)
    bottom = [t for t in order[-relegation_spots(len(table)):] if t != 0]
    used = {t["club"] for t in teams} | set(exclude)
    fresh = [c for c in pool if not c.is_legacy and c.id not in used]
    rng.shuffle(fresh)
    new_teams = [dict(t) for t in teams]
    swaps = []
    slots = []
    for team in bottom:
        if not fresh:
            break
        club = fresh.pop()
        old = new_teams[team - 1]
        new_teams[team - 1] = team_entry(club, old["diff"])
        swaps.append((old["name"], club.name))
        slots.append(team - 1)
    return new_teams, swaps, slots


def new_season(family: str, teams: list, rng, random_made: bool) -> dict:
    """A season about to start. The opponents are put in a random order, so the fixtures aren't in the order the clubs were added."""
    shuffled = [dict(t) for t in teams]
    rng.shuffle(shuffled)
    return {
        "id": f"{int(timezone.now().timestamp())}-{rng.randrange(1000, 9999)}",
        "family": family,
        "teams": shuffled,
        "table": blank_table(len(shuffled) + 1),
        "day": 0,
        "log": [],
        "started": timezone.now().isoformat(),
        "random": random_made,
        "played_extra": 0,
        "rates": None,
        "form": None,
        "injuries": None,
        "weather": None,
        "surprise": False,
        "arrows": None,
        "cup": None,  # made when the season starts (see cup.py)
    }


async def family_clubs(family: str) -> list:
    """Every enabled club of a family that isn't secret."""
    clubs = [c async for c in Club.objects.filter(enabled=True, is_secret=False).select_related("family")]
    return [c for c in clubs if D.family_of(c) == family]


# ---------------------------------------------------------------------------
# Your squad and the sides of a match
# ---------------------------------------------------------------------------


NO_SEASON_TIERS = ("supernova",)  # versions that can't be used in Season


def season_owned_tiers(row) -> list:
    """The versions of a club you can use in Season (every version you hold except Supernova)."""
    return [t for t in D.owned_tiers(row) if t not in NO_SEASON_TIERS]


def season_best_tier(row) -> str:
    """Your best version of a club for Season (Supernova is never used)."""
    return CORE.best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, 0, row.darkvoid_count)


def season_tier(season: dict, cid: int, row) -> str:
    """The version used in Season: the one you picked in /season setup if you still hold it, else your best (never Supernova)."""
    chosen = season["versions"].get(str(cid))
    if chosen and chosen in season_owned_tiers(row):
        return chosen
    return season_best_tier(row)


def repair_loadout(slots, owned: set, avoid=()) -> list:
    """A saved Season loadout turned into one that follows the rules: attacks you don't own, wrong rarities and doubles are swapped for starters.
    `avoid`: attacks the other two clubs already use (only the starter attacks may repeat between clubs)."""
    avoid = set(avoid)
    slots = (list(slots) + [None] * A.SLOTS)[: A.SLOTS]
    out: list = []
    for i in range(3):
        key = slots[i]
        good = key in A.ATTACKS and key in owned and A.ATTACKS[key].tier in A.SEASON_SLOT_TIERS and key not in out and (key in A.STARTERS or key not in avoid)
        out.append(key if good else None)
    spare = [k for k in A.STARTERS if k not in out] + [a.key for a in A.ATTACK_LIST if a.tier == "common" and a.key in owned and a.key not in out and a.key not in avoid]
    for i in range(3):
        if out[i] is None and spare:
            out[i] = spare.pop(0)
    last = slots[3]
    out.append(last if (last in A.ATTACKS and last in owned and A.ATTACKS[last].tier == "legendary" and last not in out and last not in avoid) else None)
    if not any(A.ATTACKS[k].tier in ("starter", "common") for k in out[:3]):
        basics = [k for k in A.STARTERS if k not in out[:3]]
        if basics:
            out[2] = basics[0]
    if A.validate_season_loadout(out, owned) is not None:
        return list(A.DEFAULT_LOADOUT)
    return out


def season_loadout(season: dict, derby: dict, cid: int) -> list:
    saved = season["loadouts"].get(str(cid))
    return repair_loadout(saved if saved else A.DEFAULT_LOADOUT, D.owned_attacks(derby))


def season_kits(season: dict, derby: dict, ids: list) -> list:
    """The kits the squad really uses: the saved loadouts, but only the first legendary in the squad is kept."""
    kits = [season_loadout(season, derby, cid) for cid in ids]
    seen = 0
    for kit in kits:
        if kit[3] is not None:
            seen += 1
            if seen > A.SEASON_MAX_LEGENDARY:
                kit[3] = None
    return kits


def shared_attacks(kits: list) -> list:
    """(attack key, first club number, second club number) for every attack that is on two clubs (the starter attacks may repeat)."""
    seen: dict = {}
    found = []
    for number, kit in enumerate(kits):
        for key in kit:
            if key and key not in A.STARTERS:
                if key in seen and seen[key] != number:
                    found.append((key, seen[key], number))
                else:
                    seen.setdefault(key, number)
    return found


def dedupe_squad(season: dict, derby: dict, ids: list) -> list:
    """Make the saved loadouts follow the "no attack on two clubs" rule: the first club keeps an attack, the later club gets a starter (or one
    of its own commons) instead. Changes `season`. Returns [(club id, attack name)] of what was taken off."""
    owned = D.owned_attacks(derby)
    taken: set = set()
    removed = []
    for cid in ids:
        before = season_loadout(season, derby, cid)
        after = repair_loadout(before, owned, avoid=taken)
        for key in before:
            if key and key not in after:
                removed.append((cid, A.ATTACKS[key].name))
        if after != before or str(cid) in season["loadouts"]:
            season["loadouts"][str(cid)] = after
        taken |= {k for k in after if k and k not in A.STARTERS}
    return removed


def squad_ids(season: dict) -> list:
    return [i for i in season["squad"] if i is not None]


def squad_problem(season: dict, owned: dict, family: str | None = None) -> str | None:
    """Why you can't play yet (None when the Season squad is ready). `family`: the league being played, if there is one."""
    ids = season["squad"]
    if any(i is None for i in ids):
        return f"Pick your 3 clubs first with /{GROUP} setup."
    if len(set(ids)) != 3:
        return f"Your Season squad has the same club twice. Fix it with /{GROUP} setup."
    if any(i not in owned for i in ids):
        return f"One of your Season clubs isn't in your collection any more. Pick new ones with /{GROUP} setup."
    for i in ids:
        if not season_owned_tiers(owned[i]):
            return f"You only have a Supernova copy of {owned[i].club.name}, and Supernova clubs can't be used in Season. Pick another club with /{GROUP} setup."
    families = {D.family_of(owned[i].club) for i in ids}
    if len(families) != 1:
        return f"Your 3 Season clubs must all be from the same family. Fix it with /{GROUP} setup."
    if family is not None and families != {family}:
        return f"Your league is {family}, but your squad is from {next(iter(families))}. Change your clubs with /{GROUP} setup, or /{GROUP} abandon the season."
    return None


def squad_family(season: dict, owned: dict) -> str | None:
    ids = squad_ids(season)
    if len(ids) != 3 or any(i not in owned for i in ids):
        return None
    families = {D.family_of(owned[i].club) for i in ids}
    return next(iter(families)) if len(families) == 1 else None


def family_label(family: str) -> str:
    return CORE.NO_FAMILY_TITLE if family == "Other" else family


def build_player_side(user, season: dict, derby: dict, owned: dict, coach) -> A.BSide:
    ids = squad_ids(season)
    kits = season_kits(season, derby, ids)
    clubs = []
    for cid, kit in zip(ids, kits):
        row = owned[cid]
        tier = season_tier(season, cid, row)
        clubs.append(
            A.BClub(
                club_id=cid,
                name=row.club.name,
                family=D.family_of(row.club),
                max_hp=A.base_hp(bool(row.club.is_legacy), tier) + coach.hp + D.token_hp(derby, cid, tier),
                attacks=kit,
                tier=tier,
                legacy=bool(row.club.is_legacy),
                kind=CORE.club_kind(row.club, tier),
            )
        )
    have = D.owned_attacks(derby)
    return A.BSide(name=user.display_name, clubs=clubs, user_id=user.id, atk_boost=coach.atk, manager_name=coach.name, attack_tokens=tuple(k for k in derby["atk_tokens"] if k in have))


def opponent_hp(base: int, percent: int) -> int:
    """Base HP scaled by the admin percent, halves rounded up (no surprises from banker's rounding)."""
    return max(1, (int(base) * int(percent) * 2 + 100) // 200)


async def make_opponent_side(team: dict, s: dict, rng) -> tuple:
    """(side, {club id: picture}) for a league opponent: one club in three copies, flat HP (no manager, no tokens)."""
    club = await Club.objects.select_related("family").filter(pk=team["club"]).afirst()
    diff = team["diff"]
    percent = max(10, int(s["opponent_hp_percent"]))
    clubs = []
    for tier in (team.get("tiers") or OPP_VERSIONS[diff]):  # the Champions League final brings its own squad ("tiers")
        legacy = bool(club.is_legacy) if club is not None else bool(team.get("legacy"))
        hp = opponent_hp(A.base_hp(legacy, tier), percent)
        clubs.append(
            A.BClub(
                club_id=team["club"],
                name=club.name if club is not None else team["name"],
                family=D.family_of(club) if club is not None else "Other",
                max_hp=hp,
                attacks=A.season_bot_kit(diff, rng),
                tier=tier,
                legacy=legacy,
                kind=CORE.club_kind(club, tier) if club is not None else tier,
            )
        )
    picture = b""
    if club is not None:
        try:
            picture = await asyncio.to_thread(CORE.read_image, club)
        except Exception:
            log.exception("Could not read a Season opponent picture")
    side = A.BSide(name=f"{team['name']} ({D.DIFF_NAME[diff]})", clubs=clubs, user_id=None, difficulty=diff)
    return side, {team["club"]: picture}


async def load_context(user_id: int) -> tuple:
    """(player, season data, derby data, owned clubs) for the commands."""
    player, season = await load_season(user_id)
    derby = D.get_derby(player.extra_data)
    owned = await D.load_owned(user_id)
    return player, season, derby, owned


# ---------------------------------------------------------------------------
# Pictures: the table and the match recap
# ---------------------------------------------------------------------------

BG = (32, 33, 41)
CARD = (43, 46, 56)
TEXT = (242, 242, 247)
SOFT = (158, 164, 184)
ROW_YOU = (61, 66, 87)


def _fonts():
    return {size: CORE.get_font(size) for size in (15, 16, 17, 18, 20, 22, 24, 26, 28, 52)}


def _pill(d: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, rgb, label: str, font, text=(255, 255, 255)):
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=rgb)
    d.text((x + w / 2, y + h / 2), label, font=font, fill=text, anchor="mm")


ARROW_UP, ARROW_DOWN, ARROW_SAME = (64, 184, 102), (204, 77, 77), (140, 146, 160)


def draw_arrow(d, x: float, mid: float, kind: int, k: float = 1.0):
    """A small green triangle up, a red one down, or a grey line (a shape, so no font is needed). x is its left side; k makes it bigger."""
    w, h = 11 * k, 5 * k
    if kind > 0:
        d.polygon([(x, mid + h), (x + w, mid + h), (x + w / 2, mid - h)], fill=ARROW_UP)
    elif kind < 0:
        d.polygon([(x, mid - h), (x + w, mid - h), (x + w / 2, mid + h)], fill=ARROW_DOWN)
    else:
        d.rounded_rectangle([x, mid - 1.5 * k, x + w, mid + 1.5 * k], radius=1, fill=ARROW_SAME)


def table_row_height(size: int) -> int:
    """Tall rows with big text: the table is the whole picture (the prize list and the key are in the message under it)."""
    return 54 if size <= 16 else 52 if size <= 18 else 50 if size <= 20 else 48 if size <= 22 else 46


def render_table(cur: dict, s: dict, you: str = "Your squad", arrows: list | None = None) -> bytes:
    """The league table: a coloured stripe for every prize zone, your row highlighted, the club difficulty as a dot, and an arrow for how it moved.
    Only the table is in the picture; the prizes and the key to the dots and arrows are in the message (table_embed)."""
    f = _fonts()
    order = standings(cur["table"])
    size = size_of(cur)
    row_h = table_row_height(size)
    width = 1000
    y0 = 134
    height = y0 + row_h * size + 56
    arrows = arrows if arrows is not None else [0] * size
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([30, 24, width - 30, height - 24], radius=14, fill=CARD)
    d.text((66, 72), f"Season table - {family_label(cur['family'])} - Matchday {cur['day']} of {matchdays_for(size)}", font=f[26], fill=TEXT, anchor="ls")
    heads = ((66, "#"), (120, "Club"), (596, "P"), (662, "W"), (728, "D"), (794, "L"), (866, "Pts"))
    for x, label in heads:
        d.text((x, 118), label, font=f[18], fill=SOFT, anchor="ls")
    for i, team in enumerate(order):
        pos = i + 1
        y = y0 + i * row_h
        you_row = team == 0
        if you_row:
            d.rounded_rectangle([52, y, width - 52, y + row_h - 4], radius=8, fill=ROW_YOU)
        zone = zone_of(pos, size)
        if zone:
            d.rounded_rectangle([56, y + 4, 64, y + row_h - 8], radius=3, fill=ZONE_RGB[zone])
        colour = (250, 250, 255) if you_row else (216, 220, 232)
        p, w, dr, lo, pts = cur["table"][team]
        name = CORE.fit_text(d, team_name(cur, team, you), f[24], 400)
        mid = y + (row_h - 4) / 2
        d.text((76, mid), str(pos), font=f[22], fill=colour, anchor="lm")
        d.text((120, mid), name, font=f[24], fill=colour, anchor="lm")
        diff = team_diff(cur, team)
        width_name = d.textlength(name, font=f[24])
        arrow_x = 130 + width_name
        if diff:
            d.ellipse([arrow_x, mid - 7, arrow_x + 14, mid + 7], fill=DIFF_RGB[diff])
            arrow_x += 24
        draw_arrow(d, arrow_x, mid, arrows[team], 1.3)
        for x, value in ((596, p), (662, w), (728, dr), (794, lo)):
            d.text((x, mid), str(value), font=f[22], fill=colour, anchor="lm")
        d.text((866, mid), str(pts), font=f[24], fill=colour, anchor="lm")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def table_embed(cur: dict, s: dict) -> discord.Embed:
    """The prize list and the key to the dots and arrows (they used to be drawn in the picture, which made the table small)."""
    size = size_of(cur)
    plural = lambda n, word: f"{n} {word}{'s' if n != 1 else ''}"
    prizes = "\n".join(
        (
            f"🟨 **1st:** {s['first_place_coins']:,} coins",
            f"🟩 **Top 3:** {plural(s['top3_prismatic_packs'], 'prismatic pack')}",
            f"🟦 **Top 6:** {s['top6_chest_plus']} Attack Chest Plus",
            f"🟪 **Top 10:** {plural(s['top10_shiny_packs'], 'shiny pack')}",
            f"🟥 **Bottom {relegation_spots(size)}:** replaced next season",
        )
    )
    embed = discord.Embed(colour=discord.Colour.dark_grey())
    embed.add_field(name="Prizes (the coloured stripe)", value=prizes, inline=False)
    embed.add_field(
        name="Dots and arrows",
        value="Dots show the opponent's difficulty: 🟢 easy, 🟡 medium, 🟠 hard, 🔴 extreme.\n"
        "Arrows show how a club moved since the last time you looked at the table: green up, red down, grey line = the same.",
        inline=False,
    )
    embed.set_image(url="attachment://table.png")
    return embed


def next_fixture_text(cur: dict) -> str:
    """The next opponent as a line, e.g. 'Matchday 13: Napoli (Extreme), away'."""
    if cur["day"] >= matchdays_for(size_of(cur)):
        return "The season is over"
    if cur.get("cup"):
        cup_text = cup_file().next_text(cur)
        if cup_text:
            return cup_text
    day = cur["day"] + 1
    opponent, home = fixture_of(day, 0, size_of(cur))
    team = cur["teams"][opponent - 1]
    return f"Matchday {day}: {team['name']} ({D.DIFF_NAME[team['diff']]}), {'home' if home else 'away'}"


def cup_due_name(cur: dict) -> str | None:
    """The name of the cup round you play next (e.g. 'Quarter-final'), or None when your next match is a league game."""
    if not cur.get("cup"):
        return None
    rnd = cup_file().due(cur)
    return None if rnd is None else cup_file().ROUNDS[rnd]


def cup_next_line(name: str | None, window: bool = False) -> str | None:
    lines = []
    if window:
        lines.append(f"🔁 **TRANSFER WINDOW OPEN!** You can swap your clubs before your next match (/{GROUP} setup), or skip it when you press Next matchday.")
    if name:
        lines.append(f"🏆 **CUP MATCH NEXT: {name}**")
    return "\n".join(lines) or None


def recap_info(summary: dict, result: str, opponent: str, clubs_left: tuple, coins: int) -> dict:
    """What the card after a match shows. The total is the league's own number of matchdays (38, 34, 42 or 46 by league size)."""
    return {
        "result": result,
        "day": summary["day"],
        "total": summary["total"],
        "opponent": opponent,
        "clubs_left": clubs_left,
        "coins": coins,
        "before": summary["before"],
        "after": summary["after"],
        "row": summary["row"],
        "form": summary["form"],
        "energy": summary["energy"],
        "next": summary["next"],
    }


def render_recap(info: dict, s: dict, season: dict | None) -> bytes:
    """The card after a match: result, points and coins, table position, form, energy and the next opponent."""
    f = _fonts()
    width, height = 1000, 640
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    result = info["result"]
    colour = {"W": (64, 184, 102), "D": (217, 179, 64), "L": (204, 77, 77)}[result]
    d.rounded_rectangle([30, 24, width - 30, height - 24], radius=14, fill=CARD)
    d.rounded_rectangle([30, 24, 38, height - 24], radius=4, fill=colour)
    d.text((66, 74), f"Season - Matchday {info['day']} of {info.get('total', MATCHDAYS)}", font=f[28], fill=TEXT, anchor="ls")
    d.text((66, 112), "FULL TIME", font=f[17], fill=SOFT, anchor="ls")
    d.rounded_rectangle([66, 134, width - 66, 254], radius=12, fill=(30, 33, 41))
    d.text((260, 186), CORE.fit_text(d, "Your squad", f[26], 300), font=f[26], fill=TEXT, anchor="ms")
    d.text((740, 186), CORE.fit_text(d, info["opponent"], f[26], 340), font=f[26], fill=TEXT, anchor="ms")
    d.text((500, 200), RESULT_WORD[result], font=f[52], fill=tuple(min(255, c + 40) for c in colour), anchor="ms")
    mine, theirs = info["clubs_left"]
    d.text((260, 226), f"{mine} club{'s' if mine != 1 else ''} left", font=f[18], fill=SOFT, anchor="ms")
    d.text((740, 226), f"{theirs} club{'s' if theirs != 1 else ''} left", font=f[18], fill=SOFT, anchor="ms")
    y = 290

    def row(label: str, value: str, sub: str | None = None, sub_rgb=SOFT):
        nonlocal y
        d.text((66, y), label, font=f[18], fill=SOFT, anchor="ls")
        d.text((260, y), value, font=f[20], fill=TEXT, anchor="ls")
        if sub:
            d.text((260, y + 26), sub, font=f[16], fill=sub_rgb, anchor="ls")
            y += 70
        else:
            y += 48

    coins = f"{info['coins']} {settings.currency_name}" if settings.currency_name else "no coins"
    row("Reward", f"+{RESULT_POINTS[result]} point{'s' if RESULT_POINTS[result] != 1 else ''}   |   +{coins}" if info["coins"] else f"+{RESULT_POINTS[result]} point{'s' if RESULT_POINTS[result] != 1 else ''}   |   no coins")
    before, after = info["before"], info["after"]
    d.text((66, y), "Table", font=f[18], fill=SOFT, anchor="ls")
    arrow = f"{ordinal(before)}  ->  {ordinal(after)}"
    d.text((260, y), arrow, font=f[20], fill=TEXT, anchor="ls")
    width_arrow = d.textlength(arrow, font=f[20])
    if after < before:
        _pill(d, int(260 + width_arrow + 22), y - 22, 96, 30, (51, 158, 92), f"up {before - after}", f[15])
    elif after > before:
        _pill(d, int(260 + width_arrow + 22), y - 22, 110, 30, (200, 80, 80), f"down {after - before}", f[15])
    else:
        _pill(d, int(260 + width_arrow + 22), y - 22, 120, 30, (110, 115, 135), "no change", f[15])
    row_data = info["row"]
    d.text((int(260 + width_arrow + 170), y), f"{row_data[4]} pts   |   W{row_data[1]} D{row_data[2]} L{row_data[3]}", font=f[18], fill=(204, 209, 224), anchor="ls")
    y += 26
    zone = zone_of(after, info.get("size", DEFAULT_SIZE))
    zone_note = {
        "gold": "You are top of the league!",
        "green": f"You are in the Top 3 zone ({s['top3_prismatic_packs']} prismatic pack + the Top 6 and Top 10 prizes)",
        "blue": f"You are in the Top 6 zone ({s['top6_chest_plus']} Attack Chest Plus + the Top 10 prize)",
        "purple": f"You are in the Top 10 zone ({s['top10_shiny_packs']} shiny packs)",
        "red": f"You are in the relegation zone (bottom {relegation_spots(info.get('size', DEFAULT_SIZE))})",
        None: "Outside the prize zones. The Top 10 starts one place up.",
    }[zone]
    d.text((260, y), zone_note, font=f[16], fill=ZONE_RGB[zone] if zone else SOFT, anchor="ls")
    y += 48
    d.text((66, y), "Form", font=f[18], fill=SOFT, anchor="ls")
    for i, r in enumerate(info["form"]):
        rgb = {"W": (64, 184, 102), "D": (217, 179, 64), "L": (204, 77, 77)}[r]
        _pill(d, 260 + i * 44, y - 22, 34, 30, rgb, r, f[15])
    y += 48
    row("Energy", str(info["energy"]).replace(ENERGY_EMOJI, "").strip())
    row("Next match", info["next"])
    d.text((66, height - 50), f"/{GROUP} matchday to play again   |   /{GROUP} table to see the league", font=f[15], fill=(140, 148, 166), anchor="ls")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


# ---------------------------------------------------------------------------
# Saving a result and finishing a season
# ---------------------------------------------------------------------------


def apply_result(season: dict, sid: str, day: int, result: str, coins: int, s: dict, pool: list, rng) -> dict | None:
    """Put a finished match into the season (and finish the season after matchday 38). Runs inside season_edit.
    None when this season isn't the one the match was for (it was abandoned), or the match was already saved."""
    cur = season["current"]
    if cur is None or cur["id"] != sid or cur["day"] != day - 1:
        return None
    before = position_of(cur["table"])
    play_matchday(cur, result, coins, rng)
    stats = season["stats"]
    stats["played"] += 1
    stats[{"W": "wins", "D": "draws", "L": "losses"}[result]] += 1
    after = position_of(cur["table"])
    summary = {
        "day": day,
        "before": before,
        "after": after,
        "row": list(cur["table"][0]),
        "form": form_of(cur),
        "next": next_fixture_text(cur),
        "family": cur["family"],
        "size": size_of(cur),
        "total": matchdays_for(size_of(cur)),
        "final": None,
        "has_cup": bool(cur.get("cup")),
        "cup_next": cup_due_name(cur),
        "window": False,
    }
    if cur["day"] == window_day(cur) and cur["day"] < matchdays_for(size_of(cur)) and not cur.get("window"):
        cur["window"] = "open"  # the transfer window opens in the middle of the season
        summary["window"] = True
    if cur["day"] >= matchdays_for(size_of(cur)):
        row = cur["table"][0]
        new_teams, swaps, slots = relegate(cur["teams"], cur["table"], pool, rng, exclude=squad_ids(season))
        season["last"][cur["family"]] = new_teams
        if slots:
            season["promo"][cur["family"]] = slots
        else:
            season["promo"].pop(cur["family"], None)
        cup_code = cup_file().result_code(cur.get("cup")) if cur.get("cup") else None
        entry = {"family": cur["family"], "pos": after, "pts": row[4], "w": row[1], "d": row[2], "l": row[3], "date": timezone.now().date().isoformat(), "swaps": swaps}
        if cup_code:
            entry["cup"] = cup_code
        invite = None
        try:
            invite = ucl_file().qualify(cur, after, season["squad"][0])
        except Exception:
            log.exception("Could not work out the Champions League places")
        if invite is not None:
            season["ucl"] = invite
            entry["ucl"] = "pending"
        season["history"] = (season["history"] + [entry])[-HISTORY_LIMIT:]
        stats["seasons"] += 1
        if after == 1:
            stats["titles"] += 1
        stats["best"] = after if stats["best"] is None else min(stats["best"], after)
        summary["table"] = copy.deepcopy(cur)  # the League table button under the summary still shows this season
        season["current"] = None
        summary["final"] = {"position": after, "points": row[4], "swaps": swaps, "family": cur["family"], "total": matchdays_for(size_of(cur)), "prizes": season_prizes(after, s, size_of(cur)), "ucl": invite is not None, "cup": cup_file().result_text(cur.get("cup")) if cur.get("cup") else None}
        summary["next"] = "The season is over!"
    return summary


async def settle_match(user_id: int, sid: str, day: int, result: str, coins: int, s: dict, rng=None) -> dict | None:
    """Saves a finished match. Returns the summary (see apply_result), or None if there was nothing to save it to."""
    rng = rng or random.Random()
    pool: list = []
    _player, season = await load_season(user_id)
    cur = season["current"]
    if cur is not None and cur["id"] == sid and cur["day"] == day - 1 and day == matchdays_for(size_of(cur)):
        pool = await family_clubs(cur["family"])  # the clubs that can replace the relegated ones

    def change(season_data, player, extra):
        summary = apply_result(season_data, sid, day, result, coins, s, pool, rng)
        if summary is not None:
            summary["energy"] = energy_text(season_data, s)
        return summary

    return await season_edit(user_id, change)


def logo_for(family: str, logos: list):
    for logo in logos:
        if CORE.family_group(logo) == family:
            return logo
    return None


async def give_cosmic_club(user_id: int, family: str | None = None, source: str = "season") -> list:
    """A random cosmic club (enabled, not secret, not legacy), from `family` when one is given. Returns the lines to show. A failure is logged and skipped."""
    try:
        pool = [c async for c in Club.objects.filter(enabled=True, is_secret=False, is_legacy=False).select_related("family")]
        if family is not None:
            pool = [c for c in pool if D.family_of(c) == family]
        if not pool:
            return []
        club = random.choice(pool)
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        is_new = await CORE.record_find(player, club, tier="cosmic", source=source)
        return [f"{CORE.TIER_EMOJI['cosmic']} A cosmic **{club.name}** ({'New' if is_new else 'Duplicate'})"]
    except Exception:
        log.exception("Could not give the cosmic club")
        return []


async def pay_season_prizes(user_id: int, final: dict, s: dict, channel=None) -> list:
    """Pay the end of season prizes. Returns the lines to show. A failure is logged and skipped so a finished season is never lost."""
    prizes = final["prizes"]
    lines = []
    coins = prizes["coins"]
    try:
        async with CORE.user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            if coins:
                await player.add_money(coins)
    except Exception:
        log.exception("Could not pay the Season position coins")
    if coins:
        lines.append(f"🪙 {CORE.coins_text(coins)} for finishing {ordinal(final['position'])}")
    for key, amount in prizes["items"].items():
        try:
            await CORE.give_item(user_id, key, amount)
            lines.append(f"🎁 {item_name(key, amount)}")
        except Exception:
            log.exception("Could not give a Season prize item")
    lines.extend(await give_fragments(user_id, final["family"], prizes["fragments"], s, channel))
    if final["position"] == 1:  # the champions also get a random cosmic club from the family they played in
        lines.extend(await give_cosmic_club(user_id, final["family"], "season"))
    return lines


async def give_fragments(user_id: int, family: str, count: int, s: dict, channel=None) -> list:
    """Give league fragments (the logo of `family` first). Returns the lines to show. A failure is logged and skipped."""
    lines: list = []
    announce = []
    extra_coins = 0
    try:
        logos = await CORE.load_logos()
        logo = logo_for(family, logos)
        async with CORE.user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            raw = (player.extra_data or {}).get(CORE.QSTATS_KEY)
            stats = dict(raw) if isinstance(raw, dict) else {}
            for _ in range(count):
                have = CORE.get_fragments(player.extra_data).get(logo.id, []) if logo is not None else []
                wanted = logo if (logo is not None and len(have) < CORE.FRAGMENT_COUNT) else None
                found = await CORE.grant_fragment(player, stats, only_logo=wanted)
                if found is None:
                    extra_coins += int(s["fragment_done_coins"])
                    lines.append(f"🧩 You have every league fragment already: {CORE.coins_text(int(s['fragment_done_coins']))} instead")
                    continue
                extra_coins += found["coins"]
                announce.append(found)
                title = CORE.logo_title(found["logo"])
                lines.append(f"🧩 A **{title}** fragment ({len(found['have'])}/{CORE.FRAGMENT_COUNT})" + (" - logo complete!" if found["complete"] else ""))
            data = dict(player.extra_data or {})
            data[CORE.QSTATS_KEY] = stats
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
            if extra_coins:
                await player.add_money(extra_coins)
    except Exception:
        log.exception("Could not give the Season league fragment")
    for found in announce:
        await CORE.announce_fragment(found, user_id, None, channel)
    return lines


# ---------------------------------------------------------------------------
# The match
# ---------------------------------------------------------------------------


class SeasonMatch(D.Match):
    """A Derby Clash match against a league opponent: 20 turns each, a draw if nobody is wiped out, saved into the season at the end."""

    def __init__(self, battle, user, images: dict, infos: list, seconds: int, channel, info: dict, s: dict):
        super().__init__("bot", battle, [user, None], images, infos, battle.sides[1].difficulty, 0, seconds, {}, channel)
        self.info = info  # sid, day, user_id, opponent name
        self.s = s
        self.finish_started = False
        self.settled = False  # the result is saved in the season
        self.last_activity = time.monotonic()
        self.cost = int(s["energy_cost"])  # what the match cost (a cup match costs its own amount)

    def title(self) -> str:
        return f"Season - Matchday {self.info['day']} of {self.info.get('total', MATCHDAYS)} - vs {self.battle.sides[1].name}"

    def snapshot(self) -> dict:
        snap = super().snapshot()
        snap["heading"] = "SEASON"
        b = self.battle
        if not b.finished:
            total = max(1, (b.round_limit or 0) // 2)  # attacks each in this match
            left = max(0, (b.round_limit or 0) - b.rounds)
            turn = min(total, max(1, total - (left + 1) // 2 + 1))
            snap["title"] = snap["title"] + f"  ·  Turn {turn}/{total}"
        return snap

    def reward_footer(self) -> str:
        s = self.s
        turns = (self.battle.round_limit or A.SEASON_ROUND_LIMIT) // 2
        note = f" · 🏟️ {self.info['home_note']}" if self.info.get("home_note") else ""
        if self.info.get("weather") and self.info["weather"] != "clear":
            note += f" · {WEATHER[self.info['weather']][0]} {WEATHER[self.info['weather']][1]}"
        if self.info.get("injury_note"):
            note += f" · 🤕 {self.info['injury_note']}"
        return f"Win {s['win_coins']} · Draw {s['draw_coins']} · Loss {s['loss_coins']} {settings.currency_name or ''}".strip() + f" · {turns} turns each, then it's a draw{note}"

    async def render(self):
        self.last_activity = time.monotonic()
        await super().render()

    def stuck(self) -> bool:
        """True when nothing has happened for far longer than a turn can take (a turn timer, a missed turn and the bot's pause), so the match is frozen."""
        return not self.done and time.monotonic() - self.last_activity > max(180, self.seconds * 3 + 60)

    async def cancel(self, stuck: bool = False):
        """Cancel a match that crashed or froze: free the player, give the energy back (unless the result is already saved) and say so."""
        if self.done and self.settled:
            return
        self.done = True
        self.cancel_timer()
        uid = self.info["user_id"]
        if D.MATCHES.get(uid) is self:
            D.MATCHES.pop(uid, None)
        D.PENDING.discard(uid)
        refunded = False
        if not self.settled:
            try:
                await season_edit(uid, lambda season, player, extra: give_energy(season, self.s, self.cost))
                refunded = True
            except Exception:
                log.exception("Could not hand back the Season energy")
        text = "Something went wrong, so this match was cancelled." + (" Your energy was given back." if refunded else "")
        if self.settled:
            text = "Your result was saved, but showing it failed. Check /season table."
        if stuck:
            text = "This match froze, so it was cancelled." + (" Your energy was given back." if refunded else "")
        if self.message is not None:
            try:
                await self.message.edit(content=text, view=None)
            except discord.HTTPException:
                pass
        else:
            try:
                await self.channel.send(content=f"<@{uid}> {text}")
            except (discord.HTTPException, AttributeError):
                pass

    async def advance(self):
        try:
            await self._advance()
        except (discord.HTTPException, asyncio.CancelledError):
            raise
        except Exception:
            log.exception("A Season match crashed")
            await self.cancel()

    async def on_attack(self, interaction: discord.Interaction, slot: int):
        try:
            await super().on_attack(interaction, slot)
        except (discord.HTTPException, asyncio.CancelledError):
            raise
        except Exception:
            log.exception("A Season match crashed on an attack")
            await self.cancel()

    async def on_pick(self, interaction: discord.Interaction, club_index: int):
        try:
            await super().on_pick(interaction, club_index)
        except (discord.HTTPException, asyncio.CancelledError):
            raise
        except Exception:
            log.exception("A Season match crashed on a club pick")
            await self.cancel()

    async def on_resign(self, interaction: discord.Interaction):
        try:
            await super().on_resign(interaction)
        except (discord.HTTPException, asyncio.CancelledError):
            raise
        except Exception:
            log.exception("A Season match crashed on a resign")
            await self.cancel()

    async def timed_out(self):
        try:
            await super().timed_out()
        except (discord.HTTPException, asyncio.CancelledError):
            raise
        except Exception:
            log.exception("A Season match crashed on a timeout")
            await self.cancel()

    async def _advance(self):
        """Like a normal match, but it also ends in a draw once the attack limit is reached."""
        b = self.battle
        while True:
            if b.check_limit() or b.finished:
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
                await asyncio.sleep(D.BOT_PAUSE)
                self.log.extend(b.act(A.bot_choose(b, b.turn, b.rng)))
                self.turn_started = False
                continue
            await self.render()
            self.start_timer()
            return

    async def finish(self):
        if self.finish_started:
            return
        self.finish_started = True
        b = self.battle
        self.done = True
        self.cancel_timer()
        uid = self.info["user_id"]
        if D.MATCHES.get(uid) is self:
            D.MATCHES.pop(uid, None)
        quick = b.result in ("resign", "timeout")
        result = "D" if b.draw else ("W" if b.winner == 0 else "L")
        s = self.s
        coins = 0 if (quick and result == "L") else {"W": s["win_coins"], "D": s["draw_coins"], "L": s["loss_coins"]}[result]
        summary = None
        try:
            summary = await settle_match(uid, self.info["sid"], self.info["day"], result, coins, s)
        except Exception:
            log.exception("Could not save a Season result")
        self.settled = summary is not None
        if summary is not None and coins and settings.currency_name:
            await D.pay_reward(uid, coins, [])
        if summary is not None:
            try:
                await CORE.fire_quest(uid, {"kind": "season", "result": result, "day": self.info["day"]}, channel=self.channel)
            except Exception:
                log.exception("Could not tell the quests about a Season game")
        lines = []
        final_lines: list = []
        if summary is not None and summary["final"] is not None:
            try:
                final_lines = await pay_season_prizes(uid, summary["final"], s, self.channel)
            except Exception:
                log.exception("Could not pay the Season prizes")
        if summary is None:
            lines.append("This season doesn't exist any more, so the result was not saved.")
        headline = {"W": "🏆 You win", "D": "🤝 It's a draw", "L": f"😔 {b.sides[1].name} wins"}[result]
        pitch = await asyncio.to_thread(D.render_pitch, self.snapshot(), self.cache)
        embeds = [discord.Embed(title=self.title(), description="\n".join([f"**{headline}!**", "", *self.log[-2:]] + lines)[:4000], color=CORE.GOLD)]
        embeds[0].set_image(url="attachment://pitch.png")
        files = [discord.File(io.BytesIO(pitch), filename="pitch.png")]
        if summary is not None:
            info = recap_info(summary, result, b.sides[1].name, (len(b.sides[0].alive_clubs()), len(b.sides[1].alive_clubs())), coins)
            recap = await asyncio.to_thread(render_recap, info, s, None)
            files.append(discord.File(io.BytesIO(recap), filename="recap.png"))
            card = discord.Embed(color={"W": discord.Color.green(), "D": discord.Color.gold(), "L": discord.Color.red()}[result])
            card.set_image(url="attachment://recap.png")
            embeds.append(card)
            if summary["final"] is not None:
                embeds.append(final_embed(summary["final"], final_lines))
        again = None
        if summary is not None and summary["final"] is None:
            again = NextMatchView(uid, cup=bool(summary.get("has_cup")), next_cup=summary.get("cup_next"))
        elif summary is not None and summary["final"] is not None and summary["final"]["swaps"]:
            again = PromotionView(uid, summary["final"]["family"], summary.get("table"))
        elif summary is not None and summary["final"] is not None:
            again = TableOnlyView(uid, summary.get("table"))
        try:
            if self.message is None:
                self.message = await self.channel.send(content=cup_next_line(summary.get("cup_next"), summary.get("window", False)) if summary is not None else None, embeds=embeds, files=files, **({"view": again} if again else {}))
            else:
                await self.message.edit(content=cup_next_line(summary.get("cup_next"), summary.get("window", False)) if summary is not None else None, embeds=embeds, attachments=files, view=again)
            if again is not None:
                again.message = self.message
        except discord.HTTPException:
            log.exception("Could not show the end of a Season match")


async def table_for(user_id: int, snapshot: dict | None = None):
    """(the season to show, the arrows of its table), or None when there is no season going. Remembers where everyone was, for the next time.
    A `snapshot` is a finished season (the button under the final summary), which is not saved again."""
    if snapshot is not None:
        cur = copy.deepcopy(snapshot)
        return cur, table_arrows(cur)

    def change(season, _player, _extra):
        cur = season["current"]
        if cur is None:
            return None
        arrows = table_arrows(cur)
        return copy.deepcopy(cur), arrows

    return await season_edit(user_id, change)


def table_line(cur: dict, name: str) -> str:
    row = cur["table"][0]
    return f"**{name}** is {ordinal(position_of(cur['table']))} with {row[4]} points (W{row[1]} D{row[2]} L{row[3]}). Next: {next_fixture_text(cur)}."


async def show_table(interaction: discord.Interaction, snapshot: dict | None = None):
    """The League table button: the same picture as /season table, posted in the channel for everyone (like Cup brackets)."""
    got = await table_for(interaction.user.id, snapshot)
    if got is None:
        await interaction.response.send_message(f"You don't have a season going. Start one with /{GROUP} start.", ephemeral=True)
        return
    await interaction.response.defer(thinking=True)
    s = await load_settings()
    cur, arrows = got
    data = await asyncio.to_thread(render_table, cur, s, interaction.user.display_name, arrows)
    await interaction.followup.send(content=table_line(cur, interaction.user.display_name), embed=table_embed(cur, s), file=discord.File(io.BytesIO(data), filename="table.png"),
                                    allowed_mentions=discord.AllowedMentions.none())


class TableButton(discord.ui.Button):
    """📊 League table: next to Next matchday, and under the final summary."""

    def __init__(self, snapshot: dict | None = None):
        super().__init__(label="League table", emoji="📊", style=discord.ButtonStyle.secondary)
        self.snapshot = snapshot

    async def callback(self, interaction: discord.Interaction):
        await show_table(interaction, self.snapshot)


class TableOnlyView(discord.ui.View):
    """Under a finished season's summary when there is nothing to choose: just the League table button."""

    def __init__(self, user_id: int, snapshot: dict | None = None):
        super().__init__(timeout=3600)
        self.user_id = user_id
        self.message = None
        self.add_item(TableButton(snapshot))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your season.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


class PromotionView(discord.ui.View):
    """Under the season summary: the clubs that came up were picked at random, but you can choose them yourself."""

    def __init__(self, user_id: int, family: str, snapshot: dict | None = None):
        super().__init__(timeout=3600)
        self.user_id = user_id
        self.family = family
        self.message = None
        button = discord.ui.Button(label="Choose the clubs that come up", emoji="✋", style=discord.ButtonStyle.primary)
        button.callback = self.pressed
        self.add_item(button)
        self.add_item(TableButton(snapshot))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your season.", ephemeral=True)
            return False
        return True

    async def pressed(self, interaction: discord.Interaction):
        await open_promotion_builder(interaction, self.family)

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


async def promotion_draft(user_id: int, family: str):
    """The season data with a draft for choosing the clubs that came up after a season (the clubs that stayed, and the places left to fill,
    keeping the mix of the old league). None when there is nothing to choose or the player is busy with another league."""

    def change(data, p, extra):
        last, slots = data["last"].get(family), data["promo"].get(family)
        draft = data["draft"]
        if data["current"] is not None or not last or not slots:
            return None
        if draft["teams"] and draft["family"] == family:
            return None
        keep = [dict(t) for i, t in enumerate(last) if i not in slots]
        data["draft"] = {"family": family, "teams": keep, "size": len(last) + 1, "quota": mix_counts(last)}
        return data

    return await season_edit(user_id, change)


async def open_promotion_builder(interaction: discord.Interaction, family: str):
    """The Choose button: the league builder with the clubs that stayed, and empty places for the ones that come up."""
    await interaction.response.defer(ephemeral=True, thinking=True)
    uid = interaction.user.id
    season = await promotion_draft(uid, family)
    if season is None:
        _player, season = await load_season(uid)
        draft = season["draft"]
        if draft["teams"] and draft["family"] == family and draft.get("quota"):  # already opened before: carry on
            pass
        else:
            await interaction.followup.send(f"There is nothing to choose any more. Your next league is set (see /{GROUP} league view).", ephemeral=True)
            return
    draft = season["draft"]
    view = LeagueBuilderView(uid, family, await family_clubs(family), squad_ids(season), draft["teams"], draft_size(draft), draft.get("quota"))
    view.origin = interaction
    view.note = "Tick the clubs that come up. Places you leave empty are filled randomly (no legacy clubs) when you start the season."
    await interaction.followup.send(embed=view.make_embed(), view=view, ephemeral=True)


class NextMatchView(discord.ui.View):
    """The button under a finished Season match: start the next matchday without typing the command again."""

    def __init__(self, user_id: int, cup: bool = False, next_cup: str | None = None):
        super().__init__(timeout=900)
        self.user_id = user_id
        self.message = None
        if next_cup:  # the next game is a cup tie: say so on the button
            button = discord.ui.Button(label=f"Cup match: {next_cup}"[:80], emoji="🏆", style=discord.ButtonStyle.primary)
        else:
            button = discord.ui.Button(label="Next match" if cup else "Next matchday", emoji="▶️", style=discord.ButtonStyle.success)
        button.callback = self.pressed
        self.add_item(button)
        self.add_item(TableButton())
        if cup:  # the season has a cup: a button for its bracket
            brackets = discord.ui.Button(label="Cup brackets", emoji="🏆", style=discord.ButtonStyle.secondary)
            brackets.callback = self.brackets_pressed
            self.add_item(brackets)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your match. Use /{GROUP} matchday to play yours.", ephemeral=True)
            return False
        return True

    async def pressed(self, interaction: discord.Interaction):
        await begin_matchday(interaction)

    async def brackets_pressed(self, interaction: discord.Interaction):
        await cup_file().show_cup(interaction, True)

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


def final_embed(final: dict, lines: list) -> discord.Embed:
    position = final["position"]
    place = {1: "🏆 CHAMPIONS! ", 2: "🥈 ", 3: "🥉 "}.get(position, "")
    embed = discord.Embed(
        title=f"{place}Season complete: you finished {ordinal(position)} in {family_label(final['family'])}",
        description=f"**{final['points']} points** after {final.get('total', MATCHDAYS)} matchdays." + (f"\n🏆 Cup: {final['cup']}" if final.get("cup") else "") + "\n\n**Your prizes**\n" + ("\n".join(lines) if lines else "None"),
        color=CORE.GOLD,
    )
    if final.get("ucl"):
        embed.add_field(name="🌍 Champions League!", value="You qualified! Play it with /champions matchday. If you start a new season first, you skip it and lose its rewards.", inline=False)
    if final["swaps"]:
        embed.add_field(
            name="Next season in this league",
            value="The bottom of the table goes down, new clubs come in (picked at random, or press the button to choose them yourself):\n" + "\n".join(f"• {old} ➜ {new}" for old, new in final["swaps"]),
            inline=False,
        )
    embed.set_footer(text=f"Start a new one with /{GROUP} start")
    return embed


async def start_season_match(inter: discord.Interaction, match: SeasonMatch, s: dict):
    """The sides are ready and the energy is paid: flip the coin, post the match and play on. A crash hands the energy back."""
    b = match.battle
    uid = match.info["user_id"]
    D.MATCHES[uid] = match
    b.sides[1].active = A.bot_pick_club(b, 1, b.rng)
    first = D.coin_flip(match, b.rng)
    b.start(first)
    async with match.lock:
        try:
            await match.advance()
        except Exception:
            log.exception("A Season match crashed")
            await match.cancel()


# ---------------------------------------------------------------------------
# /season setup: the 3 clubs and their attacks
# ---------------------------------------------------------------------------

SLOT_PAGES = (  # slots 1 to 3 show their attacks a page at a time (a menu holds 25 options): (key, name, emoji, tiers)
    ("starter", "starter", "⚪", ("starter",)),
    ("common", "common", "🟢", ("common",)),
    ("rare", "rare", "🔵", ("rare",)),
)


def kit_text(kit: list) -> str:
    lines = []
    for i, key in enumerate(kit):
        if key is None:
            lines.append(f"**{i + 1}.** 🔒 Empty (legendary only, optional)")
        else:
            a = A.ATTACKS[key]
            lines.append(f"**{i + 1}.** {a.dot} **{a.name}**: {a.info}")
    return "\n".join(lines)


class SeasonAttacksView(discord.ui.View):
    """Pick a club, then its 4 attacks. Every change is saved at once. Slots 1-3: starter, common or rare. Slot 4: a legendary, or empty."""

    def __init__(self, user_id: int, season: dict, derby: dict, owned: dict, coach):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.season = season
        self.derby = derby
        self.owned = owned
        self.coach = coach
        self.index = 0
        self.pages: list = [None] * A.SLOTS
        self.origin: discord.Interaction | None = None
        self.club_buttons = []
        for i in range(3):
            button = discord.ui.Button(label="-", row=0)
            button.callback = self.club_callback(i)
            self.club_buttons.append(button)
            self.add_item(button)
        self.slot_selects = []
        for slot in range(A.SLOTS):
            select = discord.ui.Select(placeholder=f"Slot {slot + 1}", options=[discord.SelectOption(label="-", value="-")], row=slot + 1)
            select.callback = self.slot_callback(slot)
            self.slot_selects.append(select)
            self.add_item(select)
        self.sync()

    @property
    def club_id(self) -> int:
        return self.season["squad"][self.index]

    def kits(self) -> list:
        return season_kits(self.season, self.derby, squad_ids(self.season))

    def slots(self) -> list:
        return self.kits()[squad_ids(self.season).index(self.club_id)]

    def sync(self):
        have = D.owned_attacks(self.derby)
        slots = self.slots()
        for i, button in enumerate(self.club_buttons):
            cid = self.season["squad"][i]
            button.label = (self.owned[cid].club.name if cid in self.owned else "Empty")[:78]
            button.style = discord.ButtonStyle.primary if i == self.index else discord.ButtonStyle.secondary
        ids = squad_ids(self.season)
        used = {k for n, kit in enumerate(self.kits()) if ids[n] != self.club_id for k in kit if k and k not in A.STARTERS}  # on another club: hidden here
        ordered = [a for a in A.ATTACK_LIST if a.key in have and a.key not in used]
        for slot, select in enumerate(self.slot_selects):
            if slot == A.ULTIMATE_SLOT:
                options = [
                    discord.SelectOption(label=a.name, value=a.key, emoji=a.dot, description=a.info[:100], default=slots[slot] == a.key)
                    for a in ordered
                    if a.tier == "legendary"
                ]
                options.append(discord.SelectOption(label="Empty (no legendary)", value="none", emoji="🔒", description="Only 1 legendary in the whole squad", default=slots[slot] is None))
                select.options = options[:25]
                select.placeholder = f"Slot {slot + 1} (a legendary, or empty)"
                continue
            pages = D.attack_pages(SLOT_PAGES, ordered)
            shown = self.pages[slot] if self.pages[slot] in [p[0] for p in pages] else D.first_page(pages, slots[slot] or "basic")
            page = next(p for p in pages if p[0] == shown)
            select.options = D.page_options(pages, shown, slots, slot)
            select.placeholder = f"Slot {slot + 1} - {page[1]} attacks{page[4]}"

    def make_embed(self) -> discord.Embed:
        row = self.owned[self.club_id]
        tier = season_tier(self.season, self.club_id, row)
        hp = A.base_hp(bool(row.club.is_legacy), tier) + self.coach.hp + D.token_hp(self.derby, self.club_id, tier)
        header = f"{D.TIER_TEXT[tier]} version · **{hp} HP** (with your manager and tokens)\n\n"
        embed = discord.Embed(title=f"Season attacks: {row.club.name}", description=header + kit_text(self.slots()), color=CORE.GOLD)
        embed.set_footer(text="Slots 1-3: starter, common or rare. Slot 4: one legendary for the whole squad, or empty. No ultimates. Every club needs different attacks (only the 3 starters can repeat), so attacks on your other clubs are hidden. Saved automatically.")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your menu. Run /{GROUP} setup yourself!", ephemeral=True)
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

    def slot_callback(self, slot: int):
        async def callback(interaction: discord.Interaction):
            value = self.slot_selects[slot].values[0]
            if value.startswith("page:"):
                self.pages[slot] = value[5:]
                self.sync()
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
                return
            self.pages[slot] = None
            new = list(self.slots())
            chosen = None if value == "none" else value
            if chosen is not None and chosen in new and new.index(chosen) != slot:
                other = new.index(chosen)
                new[other], new[slot] = new[slot], chosen
            else:
                new[slot] = chosen
            problem = A.validate_season_loadout(new, D.owned_attacks(self.derby))
            if not problem:
                ids = squad_ids(self.season)
                for key in new:
                    if key and key not in A.STARTERS:
                        for number, kit in enumerate(self.kits()):
                            if ids[number] != self.club_id and key in kit:
                                name = self.owned[ids[number]].club.name if ids[number] in self.owned else "another club"
                                problem = f"{A.ATTACKS[key].name} is already on {name}. Every club needs different attacks (only the starter attacks can repeat). Take it off {name} first."
                                break
                    if problem:
                        break
            if not problem and new[A.ULTIMATE_SLOT] is not None:
                for cid, kit in zip(squad_ids(self.season), self.kits()):
                    if cid != self.club_id and kit[A.ULTIMATE_SLOT] is not None:
                        name = self.owned[cid].club.name if cid in self.owned else "another club"
                        problem = f"Your whole Season squad can only have 1 legendary, and {name} already has one. Take it off {name} first."
                        break
            if problem:
                self.sync()
                await interaction.response.edit_message(embed=self.make_embed(), view=self)
                await interaction.followup.send(problem, ephemeral=True)
                return
            cid = self.club_id

            def save(season, player, extra):
                season["loadouts"][str(cid)] = new

            await season_edit(self.user_id, save)
            self.season["loadouts"][str(cid)] = new
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback


async def season_club_choices(interaction: discord.Interaction, current: str):
    """Your clubs for the Season squad: all from one family (the one you already picked, or the league you are in)."""
    player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
    if player is None:
        return []
    season = get_season(player.extra_data)
    taken = [getattr(interaction.namespace, field, None) for field in ("club1", "club2", "club3")]
    rows = ClubOwnership.objects.filter(player=player, club__enabled=True, club__is_secret=False).select_related("club", "club__family")
    everything = {row.club_id: row async for row in rows}
    picked = [cid for cid in (D.resolve_club(everything, value) for value in taken if value) if cid is not None]
    families = {D.family_of(everything[cid].club) for cid in picked}
    if not families and season["current"] is not None:
        families = {season["current"]["family"]}
    words = [w for w in (CORE.normalise(part) for part in (current or "").split()) if w]
    entries = []
    for row in everything.values():
        if row.club_id in picked or (families and D.family_of(row.club) not in families):
            continue
        tiers = season_owned_tiers(row)
        for tier in tiers:
            entries.append((row, tier, len(tiers) > 1))
    matching = [entry for entry in entries if all(D.word_matches(word, *entry[:2]) for word in words)]
    matching.sort(key=lambda e: (-D.TIER_ORDER.index(e[1]), not e[0].club.is_legacy, e[0].club.name.lower()))
    out = []
    for row, tier, multi in matching[:25]:
        legacy = " (legacy)" if row.club.is_legacy else ""
        if multi:
            best = season_best_tier(row)
            label = f"{row.club.name} - {D.TIER_TEXT[tier]}" + (" (best)" if tier == best else "") + legacy
            out.append(app_commands.Choice(name=label[:100], value=f"{row.club_id}:{tier}"))
        else:
            label = row.club.name if tier == "normal" else f"{row.club.name} - {D.TIER_TEXT[tier]}"
            out.append(app_commands.Choice(name=(label + legacy)[:100], value=str(row.club_id)))
    return out


class ConfirmView(discord.ui.View):
    def __init__(self, user_id: int, on_yes, text: str):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.on_yes = on_yes
        self.text = text
        self.done = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.done:
            return
        self.done = True
        self.stop()
        await self.on_yes(interaction)

    @discord.ui.button(label="No", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.done = True
        self.stop()
        await interaction.response.edit_message(content="Nothing changed.", embed=None, view=None)


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------

DIFF_CHOICES = [app_commands.Choice(name=f"{D.DIFF_EMOJI[d]} {D.DIFF_NAME[d]}", value=d) for d in DIFFICULTIES]
SIZE_CHOICES = [app_commands.Choice(name=f"{n} teams ({matchdays_for(n)} matchdays)", value=n) for n in SIZES]
DIFF_STYLE = {
    "easy": "2 common and 1 rare attack, normal clubs",
    "medium": "1 common and 2 rare attacks, shiny clubs",
    "hard": "1 common, 2 rare and 1 legendary attack, a prismatic and two shiny clubs",
    "extreme": "1 common, 2 rare and 1 legendary attack, two prismatic clubs and a cosmic one",
}


async def off_message(interaction: discord.Interaction, s: dict) -> bool:
    if not s["enabled"]:
        await interaction.response.send_message("Season is switched off right now.", ephemeral=True)
        return True
    return False


def guide_embed(s: dict) -> discord.Embed:
    """The short explainer a player sees the first time they use /season setup."""
    embed = discord.Embed(title="🏟️ How Season works", color=CORE.GOLD)
    embed.description = (
        f"**Your squad:** 3 clubs from one family. That family is also your league: 18, 20, 22 or 24 teams (20 if you don't choose; 24 is the hardest), and you play everybody twice.\n"
        f"**Matches:** every matchday is one Derby-style battle against one club. Win {3} points, draw 1, lose 0. "
        f"{int(s['turns_each'])} attacks each, then it's a draw if nobody is wiped out.\n"
        f"**Energy {ENERGY_EMOJI}:** a match costs {s['energy_cost']}, you hold up to {s['energy_max']} and get 1 back every {s['energy_minutes']} minutes.\n"
        "**Attacks:** slots 1-3 take starter, common or rare attacks, slot 4 can hold 1 legendary for the whole squad. No ultimates, and no attack can be on two clubs (only the 3 starters can repeat), so you need plenty of different attacks.\n"
        f"**Your edge:** your manager, HP and attack tokens and arena skin all count. Opponents have none of them, but league bots get +{s['home_damage_bonus']} damage and -{s['home_guard_bonus']} damage taken when they play at home.\n"
        "**The league:** easy, medium, hard and extreme opponents, always in the same mix for the size (20 teams: 5, 7, 4 and 3). Build your own with /season league build, or start with a random one.\n"
        f"**Cup:** every new season has a 32-team knockout cup played between the league matchdays (5 rounds, penalties if it's a draw, {int(s['cup_energy_cost'])} {ENERGY_EMOJI} a match). See /{GROUP} brackets.\n"
        f"**Prizes:** coins for every match you play, then coins for your final place, a league fragment and attack chests for finishing, and bonus packs for the top 10, 6 and 3 (see /{GROUP} prizes).\n\n"
        f"**Next:** choose your attacks below, then /{GROUP} start and /{GROUP} matchday."
    )
    return embed


def league_lines(teams: list, quota: dict | None = None) -> list:
    quota = quota or mix_for(len(teams) + 1 if len(teams) + 1 in SIZES else DEFAULT_SIZE)
    lines = []
    for diff in DIFFICULTIES:
        names = sorted(t["name"] + (" (legacy)" if t.get("legacy") else "") for t in teams if t["diff"] == diff)
        have = len(names)
        lines.append(f"{D.DIFF_EMOJI[diff]} **{D.DIFF_NAME[diff]}** ({have}/{quota[diff]}): " + (", ".join(names) if names else "-"))
    return lines


async def begin_matchday(interaction: discord.Interaction):
    """/season matchday, and the Next matchday button: check everything, let the player pick a starter, take the energy and start the match."""
    s = await load_settings()
    uid = interaction.user.id
    stuck_note = ""
    running = D.MATCHES.get(uid)
    if isinstance(running, SeasonMatch) and running.stuck():
        await running.cancel(stuck=True)
        stuck_note = "Your last match looked stuck, so it was cancelled and your energy was given back.\n\n"
    done = interaction.response.is_done()  # true when this runs from the transfer window's Skip button (that already answered the click)

    async def reply(text: str):
        if done:
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)

    if not s["enabled"]:
        await reply("Season is switched off right now.")
        return
    if uid in D.MATCHES:
        await reply("You're in a match right now. Finish it first.")
        return
    if uid in D.PENDING:
        await reply("You are already setting up a match.")
        return
    if not done:  # the transfer window asks first (once): change your squad, or skip it
        _player, season_now = await load_season(uid)
        cur_now = season_now["current"]
        if cur_now is not None and cur_now.get("window") == "open":
            window_note = stuck_note + (
                "🔁 **Transfer window!** It's the middle of the season. You can swap your 3 clubs now (they stay locked after this until next season). "
                "Nothing else changes. Want to make changes, or skip and play?"
            )
            await interaction.response.send_message(window_note, view=TransferWindowView(uid), ephemeral=True)
            return
    D.PENDING.add(uid)  # reserved at once, so two quick presses can't open two pick screens
    state = {"handed": False}
    try:
        await open_matchday(interaction, s, uid, stuck_note, state)
    finally:
        if not state["handed"]:  # whatever went wrong (or if there was nothing to play), you are never left "setting up a match"
            D.PENDING.discard(uid)
            PICKS.pop(uid, None)


PICKS: dict = {}  # user id -> (the starter pick view, its holder) while a Season pick screen is open


async def cancel_pick(uid: int, text: str):
    """Close an open Season pick screen (for /season abandon): nothing was charged."""
    entry = PICKS.pop(uid, None)
    D.PENDING.discard(uid)
    if entry is None:
        return False
    view, holder = entry
    view.picked = True
    view.stop()
    try:
        await holder["message"].edit(content=text, embed=None, view=None)
    except (discord.HTTPException, KeyError):
        pass
    return True


class TransferWindowView(discord.ui.View):
    """The prompt when the transfer window is open: change your squad first, or skip the window and play."""

    def __init__(self, user_id: int):
        super().__init__(timeout=300)
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your transfer window.", ephemeral=True)
            return False
        return True

    @staticmethod
    def _set(state: str):
        def change(data, p, extra):
            cur = data["current"]
            if cur is None or cur.get("window") != "open":
                return False
            cur["window"] = state
            return True

        return change

    @discord.ui.button(label="Change my squad", emoji="🔁", style=discord.ButtonStyle.primary)
    async def change_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await season_edit(self.user_id, self._set("changing"))
        await interaction.response.edit_message(
            content=f"🔁 **The window is open.** Swap your clubs with /{GROUP} setup (3 clubs from your league's family), and change their attacks if you like. "
            f"The window closes when your next match starts (/{GROUP} matchday or the Next matchday button).",
            view=None,
        )

    @discord.ui.button(label="Skip, play my match", emoji="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await season_edit(self.user_id, self._set("closed"))
        await interaction.response.edit_message(content="⏭️ Transfer window skipped. Setting up your match...", view=None)
        await begin_matchday(interaction)


async def open_matchday(interaction: discord.Interaction, s: dict, uid: int, stuck_note: str, state: dict, ucl: bool = False):
    """Set up a league, cup or (with ucl=True) Champions League game: the pick screen, the energy and the match."""
    C = ucl_file() if ucl else None
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True, thinking=True)
    await D.ensure_started(uid)
    player, season, derby, owned = await load_context(uid)
    cur = season["current"]
    run = season.get("ucl") if C else None
    game = C.next_game(run) if (C and run is not None and run["state"] == "playing") else None
    if C:
        if game is None:
            await interaction.followup.send(stuck_note + "You don't have a Champions League game to play.", ephemeral=True)
            return
        cur = {"id": run["id"], "day": game["no"] - 1, "family": None, "cup": None}  # only the id and the family are used below
    elif cur is None:
        await interaction.followup.send(stuck_note + f"You don't have a season going. Start one with /{GROUP} start.", ephemeral=True)
        return
    problem = squad_problem(season, owned, cur["family"])
    if problem:
        await interaction.followup.send(stuck_note + problem, ephemeral=True)
        return
    ids = squad_ids(season)
    if shared_attacks(season_kits(season, derby, ids)):
        removed = await season_edit(uid, lambda data, p, extra: dedupe_squad(data, derby, ids))
        names = {cid: owned[cid].club.name for cid in ids}
        lines = "\n".join(f"• {names[cid]} lost **{attack}**" for cid, attack in removed) or "• (nothing to remove)"
        await interaction.followup.send(
            stuck_note + "Your clubs shared some attacks, which isn't allowed any more: every club needs different attacks (only the 3 starters can repeat). "
            f"The first club kept them and the others were changed:\n{lines}\n\nCheck your clubs with /{GROUP} setup, then play again. Nothing was charged.",
            ephemeral=True,
        )
        return
    cup_round = cup_file().due(cur) if cur.get("cup") else None  # the cup tie is next when its matchday has come
    cost = C.COST if C else (int(s["cup_energy_cost"]) if cup_round is not None else int(s["energy_cost"]))
    value, wait = energy_state(season, s)
    if value < cost:
        await interaction.followup.send(stuck_note + f"Not enough energy: a match costs {cost} {ENERGY_EMOJI} and you have {value}/{s['energy_max']}. You get 1 back every {s['energy_minutes']} minutes (next in {wait // 60}:{wait % 60:02d}).", ephemeral=True)
        return
    coaches = await D.load_coaches()
    coach = D.equipped_coach(derby, coaches)
    rng = random.Random()
    day = cur["day"] + 1
    total = C.MAX_GAMES if C else matchdays_for(size_of(cur))
    cups = cup_file() if cup_round is not None else None
    if C:
        home = game["home"]
        team = game["team"]
    elif cup_round is not None:
        cup_data = cur["cup"]
        opp_index = cups.opponent_of(cup_data, cup_round)
        if opp_index is None:
            await interaction.followup.send(stuck_note + "Your cup tie isn't ready. Try again in a moment.", ephemeral=True)
            return
        day = cup_data["slots"][cup_round]
        home = None
        team = cup_data["teams"][opp_index]
        team = {**team, "diff": team["diff"] or "easy"}
    else:
        opponent, home = fixture_of(day, 0, size_of(cur))
        team = cur["teams"][opponent - 1]
    side0 = build_player_side(interaction.user, season, derby, owned, coach)
    side1, pictures = await make_opponent_side(team, s, rng)
    sid_now = cur["id"]
    if C:  # a Champions League game: home and away like the league, no injuries
        weather = await season_edit(uid, lambda data, p, extra: C.prepare_game(data, sid_now, day, s, rng))
        prepared = None if weather is None else (weather, None)
    elif cup_round is not None:  # a cup tie: no home advantage and no injuries, the weather still counts
        weather = await season_edit(uid, lambda data, p, extra: cups.prepare_round(data, sid_now, cup_round, s, rng))
        prepared = None if weather is None else (weather, None)
    else:
        prepared = await season_edit(uid, lambda data, p, extra: prepare_matchday(data, sid_now, day, s, rng))
    if prepared is None:
        await interaction.followup.send(stuck_note + "Your season changed just now. Try /season matchday again.", ephemeral=True)
        return
    weather, injured = prepared
    injury_note = ""
    blocked: tuple = ()
    if injured is not None:
        for index, club in enumerate(side0.clubs):
            if club.club_id == injured:
                club.hp = max(1, -(-club.max_hp * int(s["injury_hp_percent"]) // 100))
                blocked = (index,)
                injury_note = f"{club.name} is injured: it starts at {club.hp}/{club.max_hp} HP and can't start the match"
    bonus = (int(s["home_damage_bonus"]), int(s["home_guard_bonus"]))
    home_note = ""
    if home is None:  # a cup tie (or the Champions League final) is played on neutral ground
        pass
    elif not home:  # the bot's ground
        side1.home_dmg, side1.home_guard = bonus
        home_note = f"{team['name']} has home advantage"
    elif s["home_player_too"]:
        side0.home_dmg, side0.home_guard = bonus
        home_note = "you have home advantage"
    mine = await D.club_pictures(owned, squad_ids(season))
    images = {(0, cid): data for cid, data in mine.items()}
    images.update({(1, cid): data for cid, data in pictures.items()})
    infos = [{"boost": coach.boost_text(), "coach_img": await asyncio.to_thread(D.coach_picture, coach, 124), "frame": await D.equipped_frame(interaction.user.id)}, {"boost": "", "coach_img": None}]
    battle = A.Battle([side0, side1], rng=rng)
    battle.round_limit = max(2, int(s["turns_each"]) * 2)
    apply_weather(battle, weather, s)
    info = {"sid": cur["id"], "day": day, "total": total, "user_id": uid, "opponent": team["name"], "home_note": home_note, "weather": weather, "injury_note": injury_note}
    _enabled, _cooldown, seconds, _rewards = await D.load_settings()
    if C:
        info["game"] = game
        match = C.UclMatch(battle, interaction.user, images, infos, seconds, interaction.channel, info, s)
    elif cup_round is not None:
        info["round"] = cup_round
        match = cups.CupMatch(battle, interaction.user, images, infos, seconds, interaction.channel, info, s)
    else:
        match = SeasonMatch(battle, interaction.user, images, infos, seconds, interaction.channel, info, s)
    match.fallback = interaction.followup
    match.skin = derby["skin"]
    holder: dict = {}

    async def picked(inter: discord.Interaction, index: int):
        side0.active = index
        D.PENDING.discard(uid)
        PICKS.pop(uid, None)

        def pay(data, p, extra):
            if C:
                if not C.pay_check(data, cur["id"], game["no"]):
                    return "season"
                return "ok" if spend_energy(data, s, cost) else "energy"
            now_cur = data["current"]
            if now_cur is None or now_cur["id"] != cur["id"] or now_cur["day"] != cur["day"]:
                return "season"
            if cup_round is not None and (not now_cur.get("cup") or now_cur["cup"]["round"] != cup_round or now_cur["cup"]["out"] is not None):
                return "season"
            if not spend_energy(data, s, cost):
                return "energy"
            if now_cur.get("window") in ("open", "changing"):
                now_cur["window"] = "closed"  # your match has started: the transfer window is over
            return "ok"

        outcome = await season_edit(uid, pay)
        if outcome != "ok":
            text = "Your season changed while you were choosing, so the match was cancelled." if outcome == "season" else "You don't have enough energy any more."
            await inter.response.edit_message(content=text, embed=None, view=None)
            return
        await inter.response.edit_message(content="The match starts in the channel!", embed=None, view=None)
        await start_season_match(inter, match, s)

    async def expired():
        D.PENDING.discard(uid)
        PICKS.pop(uid, None)
        try:
            await holder["message"].edit(content="You took too long to pick a club, so the match was cancelled. Nothing was charged.", embed=None, view=None)
        except (discord.HTTPException, KeyError):
            pass

    opp_text = f"{D.DIFF_EMOJI[team['diff']]} **{team['name']}** ({D.DIFF_NAME[team['diff']]})" + ("" if home is None else f", {'home' if home else 'away'}")
    home_line = f"\n🏟️ Home advantage: {home_note} (+{bonus[0]} damage dealt, -{bonus[1]} damage taken)" if home_note else ""
    home_line += f"\n{weather_text(weather, s)}" if weather != "clear" else ""
    home_line += f"\n🤕 {injury_note}" if injury_note else ""
    embed = discord.Embed(
        title=f"🌍 CHAMPIONS LEAGUE - {game['label']}" if C else (f"🏆 CUP MATCH - {cups.ROUNDS[cup_round]}" if cup_round is not None else f"Season - Matchday {day} of {total}"),
        description=(f"**🌍 {game['label']}**\n" if C else "") + (f"**🏆 Cup match: {cups.ROUNDS[cup_round]}**\n" if cup_round is not None else "") + f"Against {opp_text}{home_line}\n" + ((game["note"] + "\n") if C and game.get("note") else "") + ("A draw goes to a penalty shootout.\n" if cup_round is not None else "") + f"Costs {cost} {ENERGY_EMOJI} ({value}/{s['energy_max']} now)\n\nPick the club you start with. Only you can see this.\n\n" + "\n".join(D.squad_lines({"squad": season["squad"], "versions": season["versions"], "hp_boost": derby["hp_boost"]}, owned, coach)),
        color=CORE.GOLD,
    )
    view = D.StarterPick(uid, side0, picked, expired, blocked)
    holder["message"] = await interaction.followup.send(content=stuck_note or None, embed=embed, view=view, ephemeral=True, wait=True)
    PICKS[uid] = (view, holder)
    state["handed"] = True  # from here the pick screen releases the player (a pick, a timeout or /season abandon)


class SearchModal(discord.ui.Modal):
    def __init__(self, view):
        super().__init__(title="Search clubs", timeout=300)
        self.panel = view
        self.box = discord.ui.TextInput(label="Part of a club name (empty shows all)", required=False, max_length=40, default=view.filter_text or None)
        self.add_item(self.box)

    async def on_submit(self, interaction: discord.Interaction):
        self.panel.filter_text = str(self.box.value or "").strip()
        self.panel.page = 0
        self.panel.sync()
        await interaction.response.edit_message(embed=self.panel.make_embed(), view=self.panel)


class LeagueBuilderView(discord.ui.View):
    """/season league build: pick the difficulty, tick several clubs at once, or fill the rest randomly."""

    PER_PAGE = 25

    def __init__(self, user_id: int, family: str, pool: list, squad: list, draft_teams: list, size: int = DEFAULT_SIZE, quota: dict | None = None):
        super().__init__(timeout=900)
        self.user_id = user_id
        self.family = family
        self.promo = quota is not None  # the clubs that came up after a season: the mix and the size are those of the old league
        self.size = size if size in SIZES else DEFAULT_SIZE
        self.quota = dict(quota) if quota else mix_for(self.size)
        self.pool = sorted(pool, key=lambda c: c.name.lower())
        self.squad = list(squad)
        self.teams = [dict(t) for t in draft_teams]
        self.diff = "easy"
        self.page = 0
        self.filter_text = ""
        self.origin = None
        self.note = ""
        self.diff_buttons = []
        for i, diff in enumerate(DIFFICULTIES):
            button = discord.ui.Button(label=diff, emoji=D.DIFF_EMOJI[diff], row=0)
            button.callback = self.diff_callback(diff)
            self.diff_buttons.append(button)
            self.add_item(button)
        self.picker = discord.ui.Select(placeholder="Pick clubs", options=[discord.SelectOption(label="-", value="-")], min_values=1, max_values=1, row=1)
        self.picker.callback = self.picked
        self.add_item(self.picker)
        self.prev_button = discord.ui.Button(label="Previous", emoji="◀️", row=2)
        self.prev_button.callback = self.prev_pressed
        self.next_button = discord.ui.Button(label="Next", emoji="▶️", row=2)
        self.next_button.callback = self.next_pressed
        self.search_button = discord.ui.Button(label="Search", emoji="🔍", row=2)
        self.search_button.callback = self.search_pressed
        self.clear_search_button = discord.ui.Button(label="Show all", emoji="✖️", row=2)
        self.clear_search_button.callback = self.clear_search_pressed
        self.fill_button = discord.ui.Button(label="Fill the rest randomly", emoji="🎲", style=discord.ButtonStyle.primary, row=3)
        self.fill_button.callback = self.fill_pressed
        self.undo_button = discord.ui.Button(label="Undo last", emoji="↩️", row=3)
        self.undo_button.callback = self.undo_pressed
        self.reset_button = discord.ui.Button(label="Clear all", emoji="🗑️", style=discord.ButtonStyle.danger, row=3)
        self.reset_button.callback = self.reset_pressed
        self.done_button = discord.ui.Button(label="Done", emoji="✅", style=discord.ButtonStyle.success, row=3)
        self.done_button.callback = self.done_pressed
        for button in (self.prev_button, self.next_button, self.search_button, self.clear_search_button, self.fill_button, self.undo_button, self.reset_button, self.done_button):
            self.add_item(button)
        self.size_select = discord.ui.Select(placeholder="League size", options=[discord.SelectOption(label="-", value="-")], min_values=1, max_values=1, row=4)
        self.size_select.callback = self.size_picked
        if not self.promo:  # a league that comes back after a season keeps its size
            self.add_item(self.size_select)
        self.sync()

    # ---- what is shown -----------------------------------------------------
    def counts(self) -> dict:
        return mix_counts(self.teams)

    def available(self) -> list:
        taken = {t["club"] for t in self.teams}  # your own squad clubs can be opponents too
        words = [w for w in (CORE.normalise(part) for part in self.filter_text.split()) if w]
        return [c for c in self.pool if c.id not in taken and all(w in CORE.normalise(c.name) for w in words)]

    def pages(self) -> int:
        return max(1, -(-len(self.available()) // self.PER_PAGE))

    def sync(self):
        counts = self.counts()
        self.size_select.options = [
            discord.SelectOption(label=f"{n} teams ({n - 1} opponents, {matchdays_for(n)} matchdays)", value=str(n), default=(n == self.size)) for n in SIZES
        ]
        self.size_select.placeholder = f"League size: {self.size} teams"
        if counts[self.diff] >= self.quota[self.diff]:  # the chosen difficulty is full: move to one that isn't
            self.diff = next((d for d in DIFFICULTIES if counts[d] < self.quota[d]), self.diff)
        for button, diff in zip(self.diff_buttons, DIFFICULTIES):
            button.label = f"{D.DIFF_NAME[diff]} {counts[diff]}/{self.quota[diff]}"
            button.style = discord.ButtonStyle.primary if diff == self.diff else discord.ButtonStyle.secondary
            button.disabled = counts[diff] >= self.quota[diff] and diff != self.diff
        self.page = min(self.page, self.pages() - 1)
        shown = self.available()[self.page * self.PER_PAGE : (self.page + 1) * self.PER_PAGE]
        room = self.quota[self.diff] - counts[self.diff]
        if shown and room > 0:
            self.picker.options = [discord.SelectOption(label=(c.name + (" (legacy)" if c.is_legacy else ""))[:100], value=str(c.id)) for c in shown]
            self.picker.max_values = min(room, len(shown))
            self.picker.disabled = False
            self.picker.placeholder = f"Tick clubs to add as {D.DIFF_NAME[self.diff]} ({room} left)"
        else:
            self.picker.options = [discord.SelectOption(label="-", value="-")]
            self.picker.max_values = 1
            self.picker.disabled = True
            self.picker.placeholder = "League full" if len(self.teams) >= self.size - 1 else ("No clubs match" if not shown else f"{D.DIFF_NAME[self.diff]} is full")
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.pages() - 1
        self.clear_search_button.disabled = not self.filter_text
        self.fill_button.disabled = len(self.teams) >= self.size - 1
        self.undo_button.disabled = not self.teams
        self.reset_button.disabled = not self.teams

    def make_embed(self) -> discord.Embed:
        have = len(self.teams)
        opponents = self.size - 1
        head = "Choose the clubs that come up" if self.promo else "League builder"
        embed = discord.Embed(title=f"{head} - {family_label(self.family)}: {have}/{opponents} ({self.size} teams)", description="\n".join(league_lines(self.teams, self.quota)), color=CORE.GOLD)
        if have >= opponents:
            embed.set_footer(text=mix_problem(self.teams, self.size, self.quota) or f"Ready! Press Done, then start with /{GROUP} start.")
        else:
            where = f"Page {self.page + 1}/{self.pages()}" + (f" · search: {self.filter_text}" if self.filter_text else "")
            embed.set_footer(text=f"Choose a difficulty, then tick clubs. {where}")
        if self.note:
            embed.add_field(name="Last change", value=self.note[:1000], inline=False)
        return embed

    async def refresh(self, interaction: discord.Interaction):
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    # ---- saving ---------------------------------------------------------------
    async def save(self, change):
        """Run change(teams) on the saved draft (so it matches the database even with two menus open), then take the result."""
        family = self.family

        def edit(data, p, extra):
            if data["current"] is not None:
                return None
            draft = data["draft"]
            if draft["family"] != family:
                draft["family"], draft["teams"] = family, []
            draft["size"] = self.size
            if self.promo:
                draft["quota"] = dict(self.quota)
            else:
                draft.pop("quota", None)
            message = change(draft["teams"])
            self.teams = [dict(t) for t in draft["teams"]]
            return message or ""

        message = await season_edit(self.user_id, edit)
        return message

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your menu. Use /{GROUP} league build yourself!", ephemeral=True)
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

    async def started_message(self, interaction: discord.Interaction):
        await interaction.response.edit_message(content="You already have a season going, so the league can't be changed.", embed=None, view=None)
        self.stop()

    # ---- buttons --------------------------------------------------------------
    def diff_callback(self, diff: str):
        async def callback(interaction: discord.Interaction):
            self.diff = diff
            self.page = 0
            self.note = ""
            await self.refresh(interaction)

        return callback

    async def picked(self, interaction: discord.Interaction):
        ids = [int(v) for v in self.picker.values if v.isdigit()]
        diff = self.diff
        by_id = {c.id: c for c in self.pool}
        added: list = []

        def change(teams):
            counts = mix_counts(teams)
            for cid in ids:
                club = by_id.get(cid)
                if club is None or any(t["club"] == cid for t in teams):
                    continue
                if len(teams) >= self.size - 1 or counts[diff] >= self.quota[diff]:
                    break
                teams.append(team_entry(club, diff))
                counts[diff] += 1
                added.append(club.name)
            return None

        result = await self.save(change)
        if result is None:
            await self.started_message(interaction)
            return
        self.note = f"Added as {D.DIFF_NAME[diff]}: " + ", ".join(added) if added else "Nothing was added."
        await self.refresh(interaction)

    async def size_picked(self, interaction: discord.Interaction):
        """A different league size: the mix changes, and clubs that no longer fit their difficulty are taken out (the last ones added first)."""
        try:
            size = int(self.size_select.values[0])
        except (ValueError, IndexError):
            size = self.size
        if size not in SIZES or size == self.size:
            await self.refresh(interaction)
            return
        self.size = size
        self.quota = mix_for(size)
        removed: list = []

        def change(teams):
            counts = mix_counts(teams)
            for diff in DIFFICULTIES:
                while counts[diff] > self.quota[diff]:
                    index = max(i for i, t in enumerate(teams) if t["diff"] == diff)
                    removed.append(teams.pop(index)["name"])
                    counts[diff] -= 1
            return None

        result = await self.save(change)
        if result is None:
            await self.started_message(interaction)
            return
        self.note = f"{size} teams: {size - 1} opponents, {matchdays_for(size)} matchdays, {relegation_spots(size)} go down." + (" Taken out because they no longer fit: " + ", ".join(removed) + "." if removed else "")
        self.page = 0
        await self.refresh(interaction)

    async def prev_pressed(self, interaction: discord.Interaction):
        self.page = max(0, self.page - 1)
        await self.refresh(interaction)

    async def next_pressed(self, interaction: discord.Interaction):
        self.page += 1
        await self.refresh(interaction)

    async def search_pressed(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SearchModal(self))

    async def clear_search_pressed(self, interaction: discord.Interaction):
        self.filter_text = ""
        self.page = 0
        await self.refresh(interaction)

    async def fill_pressed(self, interaction: discord.Interaction):
        rng = random.Random()
        pool = self.pool
        squad = self.squad
        problem: list = []
        added = [0]

        def change(teams):
            taken = {t["club"] for t in teams} | set(squad)
            spare = [c for c in pool if c.id not in taken and not c.is_legacy]
            rng.shuffle(spare)
            counts = mix_counts(teams)
            need = {d: self.quota[d] - counts[d] for d in DIFFICULTIES}
            if sum(need.values()) > len(spare):
                problem.append(f"Only {len(spare)} clubs are left that aren't legacy, but {sum(need.values())} are needed. Add some by hand (legacy clubs can be chosen in the list).")
                return None
            for diff in DIFFICULTIES:
                for _ in range(need[diff]):
                    teams.append(team_entry(spare.pop(), diff))
                    added[0] += 1
            return None

        result = await self.save(change)
        if result is None:
            await self.started_message(interaction)
            return
        self.note = problem[0] if problem else f"Filled the rest with {added[0]} random clubs (no legacy clubs)."
        await self.refresh(interaction)

    async def undo_pressed(self, interaction: discord.Interaction):
        removed: list = []

        def change(teams):
            if teams:
                removed.append(teams.pop()["name"])
            return None

        result = await self.save(change)
        if result is None:
            await self.started_message(interaction)
            return
        self.note = f"Removed {removed[0]}." if removed else ""
        await self.refresh(interaction)

    async def reset_pressed(self, interaction: discord.Interaction):
        def change(teams):
            teams.clear()
            return None

        result = await self.save(change)
        if result is None:
            await self.started_message(interaction)
            return
        self.note = "The league was cleared."
        self.diff = "easy"
        await self.refresh(interaction)

    async def done_pressed(self, interaction: discord.Interaction):
        for child in self.children:
            child.disabled = True
        self.stop()
        embed = self.make_embed()
        have = len(self.teams)
        embed.set_footer(text=(mix_problem(self.teams, self.size, self.quota) or f"Ready! Start the season with /{GROUP} start.") if have >= self.size - 1 else f"{self.size - 1 - have} clubs short. Open /{GROUP} league build again to finish it.")
        await interaction.response.edit_message(embed=embed, view=self)


class SeasonGroup(commands.GroupCog, name=GROUP):
    """Season: a football league with 19 opponents."""

    def __init__(self, bot):
        self.bot = bot

    # ---- setup ---------------------------------------------------------------
    @app_commands.command(name="setup", description="Pick your 3 Season clubs (one family) and their attacks")
    @app_commands.describe(club1="Your first club", club2="Your second club", club3="Your third club")
    async def setup_squad(self, interaction: discord.Interaction, club1: str | None = None, club2: str | None = None, club3: str | None = None):
        if await D.busy(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        await D.ensure_started(uid)
        player, season, derby, owned = await load_context(uid)
        removed: list = []
        given = [c for c in (club1, club2, club3) if c]
        if given:
            if len(given) != 3:
                await interaction.followup.send("Pick all 3 clubs, or none to only change your attacks.", ephemeral=True)
                return
            picks = [D.resolve_pick(owned, value) for value in given]
            ids = [cid for cid, _ in picks]
            if any(i is None for i in ids):
                await interaction.followup.send("Pick your clubs from the list that appears as you type. You can only use clubs you own (not secret ones).", ephemeral=True)
                return
            if len(set(ids)) != 3:
                await interaction.followup.send("Pick 3 different clubs.", ephemeral=True)
                return
            for cid, tier in picks:
                if tier in NO_SEASON_TIERS or not season_owned_tiers(owned[cid]):
                    await interaction.followup.send(f"Supernova clubs can't be used in Season, so {owned[cid].club.name} can't be picked. Choose another club or another version of it.", ephemeral=True)
                    return
            families = {D.family_of(owned[i].club) for i in ids}
            if len(families) != 1:
                await interaction.followup.send("All 3 Season clubs must be from the same family. That family is also the league you play in.", ephemeral=True)
                return
            family = next(iter(families))
            cur = season["current"]
            if cur is not None and squad_locked(cur) and squad_problem(season, owned) is None and set(ids) != set(i for i in season["squad"] if i is not None):
                mid = window_day(cur)
                await interaction.followup.send(
                    f"🔒 Your 3 clubs are locked during a season. The **transfer window** opens after matchday {mid} and lets you swap them once. "
                    "You can still change your attacks and the versions you use.", ephemeral=True)
                return
            if cur is not None and cur["family"] != family:
                await interaction.followup.send(f"You are playing a {family_label(cur['family'])} season right now, so your clubs must be from that family. Use /{GROUP} abandon first to change family.", ephemeral=True)
                return

            def save(data, p, extra):
                data["squad"] = list(ids)
                for cid, tier in picks:
                    row = owned[cid]
                    if tier is None or tier == season_best_tier(row):
                        data["versions"].pop(str(cid), None)
                    else:
                        data["versions"][str(cid)] = tier
                if data["draft"]["family"] not in (None, family):
                    data["draft"] = {"family": None, "teams": []}  # a league of another family can't be used
                removed.extend(dedupe_squad(data, derby, list(ids)))  # clubs can't share attacks

            await season_edit(uid, save)
            player, season, derby, owned = await load_context(uid)
        problem = squad_problem(season, owned)
        if problem:
            await interaction.followup.send(f"{problem}\nUse the 3 boxes of this command to pick your clubs.", ephemeral=True)
            return
        if not season["guide"]:
            await interaction.followup.send(embed=guide_embed(await load_settings()), ephemeral=True)
            await season_edit(uid, lambda data, p, extra: data.update(guide=True))
        if removed:
            names = {cid: owned[cid].club.name for cid in squad_ids(season) if cid in owned}
            await interaction.followup.send("Some of your clubs shared attacks, which isn't allowed (every club needs different attacks, only the 3 starters can repeat):\n" + "\n".join(f"• {names.get(cid, 'A club')} lost **{attack}**" for cid, attack in removed), ephemeral=True)
        coach = D.equipped_coach(derby, await D.load_coaches())
        view = SeasonAttacksView(uid, season, derby, owned, coach)
        view.origin = interaction
        family = squad_family(season, owned)
        embed = view.make_embed()
        embed.set_author(name=f"Your {family_label(family)} squad. Your league will be {family_label(family)}.")
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @setup_squad.autocomplete("club1")
    async def setup_ac1(self, interaction: discord.Interaction, current: str):
        return await season_club_choices(interaction, current)

    @setup_squad.autocomplete("club2")
    async def setup_ac2(self, interaction: discord.Interaction, current: str):
        return await season_club_choices(interaction, current)

    @setup_squad.autocomplete("club3")
    async def setup_ac3(self, interaction: discord.Interaction, current: str):
        return await season_club_choices(interaction, current)

    # ---- the league builder ----------------------------------------------------
    league = app_commands.Group(name="league", description="Build your own league before a season starts")

    async def league_check(self, interaction: discord.Interaction):
        """(season data, owned) when you may change the league draft, else None (already answered)."""
        if await D.busy(interaction):
            return None
        await interaction.response.defer(ephemeral=True)
        _player, season, _derby, owned = await load_context(interaction.user.id)
        if season["current"] is not None:
            await interaction.followup.send(f"You already have a season going. A league can only be built before it starts (/{GROUP} abandon to start again).", ephemeral=True)
            return None
        problem = squad_problem(season, owned)
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return None
        return season, owned

    @league.command(name="add", description="Add an opponent club and its difficulty to your league")
    @app_commands.describe(club="A club of your league's family", difficulty="How tough this opponent is")
    @app_commands.choices(difficulty=DIFF_CHOICES)
    async def league_add(self, interaction: discord.Interaction, club: str, difficulty: app_commands.Choice[str]):
        checked = await self.league_check(interaction)
        if checked is None:
            return
        season, owned = checked
        family = squad_family(season, owned)
        pool = await family_clubs(family)
        by_id = {c.id: c for c in pool}
        try:
            picked = by_id.get(int(club))
        except ValueError:
            picked = next((c for c in pool if CORE.normalise(c.name) == CORE.normalise(club)), None)
        if picked is None:
            await interaction.followup.send(f"Pick a {family_label(family)} club from the list that appears as you type.", ephemeral=True)
            return
        diff = difficulty.value

        def change(data, p, extra):
            draft = data["draft"]
            if draft["family"] != family:
                draft.clear()
                draft.update({"family": family, "teams": [], "size": DEFAULT_SIZE})
            size, quota = draft_size(draft), draft_quota(draft)
            if any(t["club"] == picked.id for t in draft["teams"]):
                return "That club is already in your league. Remove it first to change its difficulty."
            if len(draft["teams"]) >= size - 1:
                return f"Your league is full ({size - 1} opponents)."
            counts = mix_counts(draft["teams"])
            if counts[diff] >= quota[diff]:
                return f"A {size}-team league has only {quota[diff]} {diff} opponents, and you already have them. The mix is {mix_text(quota)}."
            draft["teams"].append(team_entry(picked, diff))
            return None

        error = await season_edit(interaction.user.id, change)
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        await self.show_draft(interaction, added=f"Added **{picked.name}** as {D.DIFF_NAME[diff]}.")

    @league_add.autocomplete("club")
    async def league_add_ac(self, interaction: discord.Interaction, current: str):
        _player, season, _derby, owned = await load_context(interaction.user.id)
        family = squad_family(season, owned)
        if family is None:
            return []
        taken = {t["club"] for t in season["draft"]["teams"]}
        words = [w for w in (CORE.normalise(part) for part in (current or "").split()) if w]
        out = []
        for club in sorted(await family_clubs(family), key=lambda c: c.name.lower()):
            if club.id in taken:
                continue
            if words and not all(word in CORE.normalise(club.name) for word in words):
                continue
            out.append(app_commands.Choice(name=(club.name + (" (legacy)" if club.is_legacy else ""))[:100], value=str(club.id)))
            if len(out) >= 25:
                break
        return out

    @league.command(name="build", description="Open the league builder: pick many opponents and difficulties from a menu")
    async def league_build(self, interaction: discord.Interaction):
        checked = await self.league_check(interaction)
        if checked is None:
            return
        season, owned = checked
        family = squad_family(season, owned)
        draft = season["draft"]
        same = draft["family"] == family and bool(draft["teams"])
        promo = await promotion_draft(interaction.user.id, family) if not same else None
        if promo is not None:
            season = promo
            draft = season["draft"]
            same = True
        teams = draft["teams"] if same else []
        size = draft_size(draft) if same else DEFAULT_SIZE
        quota = draft.get("quota") if same else None
        view = LeagueBuilderView(interaction.user.id, family, await family_clubs(family), squad_ids(season), teams, size, quota)
        view.origin = interaction
        await interaction.followup.send(embed=view.make_embed(), view=view, ephemeral=True)

    @league.command(name="remove", description="Take a club out of your league")
    @app_commands.describe(club="The club to remove")
    async def league_remove(self, interaction: discord.Interaction, club: str):
        checked = await self.league_check(interaction)
        if checked is None:
            return

        def change(data, p, extra):
            teams = data["draft"]["teams"]
            for i, t in enumerate(teams):
                if str(t["club"]) == club or CORE.normalise(t["name"]) == CORE.normalise(club):
                    return teams.pop(i)["name"]
            return None

        name = await season_edit(interaction.user.id, change)
        if name is None:
            await interaction.followup.send("That club isn't in your league. Pick it from the list.", ephemeral=True)
            return
        await self.show_draft(interaction, added=f"Removed **{name}**.")

    @league_remove.autocomplete("club")
    async def league_remove_ac(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        words = [w for w in (CORE.normalise(part) for part in (current or "").split()) if w]
        return [
            app_commands.Choice(name=f"{t['name']} ({D.DIFF_NAME[t['diff']]})"[:100], value=str(t["club"]))
            for t in get_season(player.extra_data)["draft"]["teams"]
            if all(word in CORE.normalise(t["name"]) for word in words)
        ][:25]

    @league.command(name="random", description="Fill your league with random clubs of your family (no legacy clubs)")
    @app_commands.describe(teams="How many teams the league has (20 if you don't say)")
    @app_commands.choices(teams=SIZE_CHOICES)
    async def league_random(self, interaction: discord.Interaction, teams: app_commands.Choice[int] | None = None):
        checked = await self.league_check(interaction)
        if checked is None:
            return
        season, owned = checked
        family = squad_family(season, owned)
        size = teams.value if teams is not None else DEFAULT_SIZE
        teams = random_league(await family_clubs(family), random.Random(), exclude=squad_ids(season), size=size)
        if teams is None:
            await interaction.followup.send(f"There aren't enough {family_label(family)} clubs for a random {size}-team league (it needs {size - 1} that aren't legacy or in your squad).", ephemeral=True)
            return

        def change(data, p, extra):
            data["draft"] = {"family": family, "teams": teams, "size": size}

        await season_edit(interaction.user.id, change)
        await self.show_draft(interaction, added="A random league was made. You can still swap clubs with /season league add and remove.")

    @league.command(name="view", description="See the league you are building, or the one you are playing")
    async def league_view(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        player, season = await load_season(interaction.user.id)
        cur = season["current"]
        if cur is not None:
            embed = discord.Embed(title=f"Your {family_label(cur['family'])} league", description="\n".join(league_lines(cur["teams"])), color=CORE.GOLD)
            embed.set_footer(text=f"Matchday {cur['day']} of {matchdays_for(size_of(cur))}")
            await interaction.followup.send(embed=embed, ephemeral=True)
            return
        await self.show_draft(interaction)

    async def show_draft(self, interaction: discord.Interaction, added: str = ""):
        _player, season = await load_season(interaction.user.id)
        draft = season["draft"]
        if not draft["teams"]:
            family = None
            owned = await D.load_owned(interaction.user.id)
            family = squad_family(season, owned)
            last = season["last"].get(family) if family else None
            if last:
                promoted = len(season["promo"].get(family, []))
                text = (
                    f"No custom league. Your next {family_label(family)} season uses the league you played last time (the bottom {promoted or relegation_spots(len(last) + 1)} were replaced).\n"
                    + (f"Want to choose the {promoted} clubs that came up yourself? Open /{GROUP} league build.\n\n" if promoted else "\n")
                    + "\n".join(league_lines(last, mix_counts(last)))
                )
            else:
                text = f"No custom league. /{GROUP} start makes a random league.\nBuild yours with /{GROUP} league build (the mix is always {mix_text()}), or fill it with /{GROUP} league random."
            await interaction.followup.send((added + "\n\n" if added else "") + text, ephemeral=True)
            return
        have = len(draft["teams"])
        size, quota = draft_size(draft), draft_quota(draft)
        embed = discord.Embed(title=f"Your {family_label(draft['family'])} league: {have}/{size - 1} opponents ({size} teams)", description="\n".join(league_lines(draft["teams"], quota)), color=CORE.GOLD)
        problem = mix_problem(draft["teams"], size, quota) if have == size - 1 else None
        if have < size - 1:
            embed.set_footer(text=f"Add {size - 1 - have} more with /{GROUP} league build. The mix must be {mix_text(quota)}.")
        elif problem:
            embed.set_footer(text=problem)
        else:
            embed.set_footer(text=f"Ready! Start the season with /{GROUP} start.")
        await interaction.followup.send(content=added or None, embed=embed, ephemeral=True)

    # ---- start / abandon ---------------------------------------------------------
    @app_commands.command(name="start", description="Start a new season: 18, 20, 22 or 24 teams")
    @app_commands.describe(teams="How many teams the league has (20 if you don't say). A league you built or played before keeps its size")
    @app_commands.choices(teams=SIZE_CHOICES)
    async def start(self, interaction: discord.Interaction, teams: app_commands.Choice[int] | None = None):
        s = await load_settings()
        if await off_message(interaction, s) or await D.busy(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        uid = interaction.user.id
        _player, season, _derby, owned = await load_context(uid)
        run = season.get("ucl")
        if run is not None and run["state"] in ("invited", "playing"):  # a Champions League place or run is open
            await ucl_file().start_blocked(interaction, run)
            return
        if season["current"] is not None:
            cur = season["current"]
            await interaction.followup.send(f"You are already in a {family_label(cur['family'])} season (matchday {cur['day']} of {matchdays_for(size_of(cur))}). Play it with /{GROUP} matchday, or /{GROUP} abandon it first.", ephemeral=True)
            return
        problem = squad_problem(season, owned)
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return
        family = squad_family(season, owned)
        rng = random.Random()
        draft = season["draft"]
        random_made, note = False, ""
        asked = teams.value if teams is not None else None
        if draft["teams"] and draft["family"] == family:
            size, quota = draft_size(draft), draft_quota(draft)
            if asked is not None and asked != size:
                await interaction.followup.send(f"Your custom league is for {size} teams. Change that in /{GROUP} league build (the size menu), or build a new league with /{GROUP} league random.", ephemeral=True)
                return
            league = list(draft["teams"])
            note = "Your own league."
            if len(league) < size - 1:
                if not draft.get("quota"):
                    await interaction.followup.send(f"Your custom league has {len(league)}/{size - 1} clubs. Finish it with /{GROUP} league build, or clear it with /{GROUP} league random.", ephemeral=True)
                    return
                filled = random_league(await family_clubs(family), rng, exclude=squad_ids(season), size=size, quota=quota, keep=league)
                if filled is None:
                    await interaction.followup.send(f"There aren't enough {family_label(family)} clubs left to fill the places you didn't choose.", ephemeral=True)
                    return
                league, note = filled, "The clubs you chose came up, and random clubs took the other places."
            bad = mix_problem(league, size, quota)
            if bad:
                await interaction.followup.send(bad + f" Fix it with /{GROUP} league remove and add.", ephemeral=True)
                return
            teams = league
        elif season["last"].get(family):
            teams = [dict(t) for t in season["last"][family]]
            if asked is not None and asked != len(teams) + 1:
                await interaction.followup.send(
                    f"Your {family_label(family)} league carries over from last season with {len(teams) + 1} teams. For {asked} teams make a new league with /{GROUP} league random teams:{asked}, or use the builder.",
                    ephemeral=True,
                )
                return
            last = next((h for h in reversed(season["history"]) if h["family"] == family), None)
            swaps = last.get("swaps") if last else None
            note = "The same league as last time" + (": " + ", ".join(f"{old} was replaced by {new}" for old, new in swaps) + "." if swaps else ".")
        else:
            size = asked or DEFAULT_SIZE
            teams = random_league(await family_clubs(family), rng, exclude=squad_ids(season), size=size)
            random_made = True
            note = "A random league."
            if teams is None:
                await interaction.followup.send(f"There aren't enough {family_label(family)} clubs yet for a {size}-team league (it needs {size - 1} that aren't legacy or in your squad).", ephemeral=True)
                return
        cur = new_season(family, teams, rng, random_made)
        try:
            cur["cup"] = await cup_file().make_cup(cur, squad_ids(season), s, rng)
        except Exception:
            log.exception("Could not make the Season cup")
            cur["cup"] = None

        def save(data, p, extra):
            if data["current"] is not None:
                return False
            data["current"] = cur
            data["draft"] = {"family": None, "teams": [], "size": DEFAULT_SIZE}
            data["promo"].pop(family, None)
            return True

        if not await season_edit(uid, save):
            await interaction.followup.send("You already have a season going.", ephemeral=True)
            return
        value, _wait = energy_state(season, s)
        embed = discord.Embed(
            title=f"🏟️ A new {family_label(family)} season!",
            description=(
                f"{note}\n\n**{size_of(cur)} teams, {matchdays_for(size_of(cur))} matchdays**: you play everybody twice. Opponents: {mix_text(mix_counts(cur['teams']))}. The bottom {relegation_spots(size_of(cur))} are replaced next season.\n"
                f"Win 3 points, draw 1. Every match costs {s['energy_cost']} {ENERGY_EMOJI} (you have {value}/{s['energy_max']}).\n\n"
                + (f"🏆 **Season Cup:** 32 teams, 5 rounds, played between the league matchdays (the first one after matchday {cur['cup']['slots'][0]}). See /{GROUP} brackets and /{GROUP} cup.\n\n" if cur.get("cup") else "")
                + f"**First match:** {next_fixture_text(cur)}"
            ),
            color=CORE.GOLD,
        )
        embed.set_footer(text=f"/{GROUP} matchday plays your next game. /{GROUP} table, /{GROUP} fixtures and /{GROUP} opponent show the rest.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="abandon", description="Give up your current season (no prizes)")
    async def abandon(self, interaction: discord.Interaction):
        if await D.busy(interaction):
            return
        uid = interaction.user.id
        if uid in D.PENDING and uid not in PICKS:  # setting up some other match (a Derby Clash challenge, say)
            await interaction.response.send_message("You are setting up a match. Finish that first.", ephemeral=True)
            return
        _player, season = await load_season(uid)
        cur = season["current"]
        if cur is None:
            await interaction.response.send_message("You don't have a season going.", ephemeral=True)
            return

        async def yes(inter: discord.Interaction):
            if uid in PICKS:  # an open pick screen for a matchday of this season: close it, nothing was charged
                await cancel_pick(uid, "This match was cancelled because you abandoned your season. Nothing was charged.")

            def drop(data, p, extra):
                gone = data["current"] is not None
                data["current"] = None
                return gone

            await season_edit(uid, drop)
            await inter.response.edit_message(content=f"Season abandoned. No prizes, and your {family_label(cur['family'])} league is unchanged. Start again with /{GROUP} start.", view=None)

        text = f"Abandon your {family_label(cur['family'])} season (matchday {cur['day']} of {matchdays_for(size_of(cur))})? You get **no prizes** and the table is lost."
        await interaction.response.send_message(text, view=ConfirmView(uid, yes, text), ephemeral=True)

    # ---- playing -------------------------------------------------------------------
    @app_commands.command(name="matchday", description="Play your next league or cup match (costs Season energy)")
    async def matchday(self, interaction: discord.Interaction):
        await begin_matchday(interaction)

    # ---- looking -----------------------------------------------------------------
    @app_commands.command(name="table", description="The league table")
    async def table(self, interaction: discord.Interaction):
        await interaction.response.defer()
        s = await load_settings()
        got = await table_for(interaction.user.id)
        if got is None:
            await interaction.followup.send(f"You don't have a season going. Start one with /{GROUP} start.", ephemeral=True)
            return
        cur, arrows = got
        data = await asyncio.to_thread(render_table, cur, s, interaction.user.display_name, arrows)
        text = table_line(cur, interaction.user.display_name)
        await interaction.followup.send(content=text, embed=table_embed(cur, s), file=discord.File(io.BytesIO(data), filename="table.png"), allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(name="fixtures", description="Your last results and your next matches")
    async def fixtures(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        _player, season = await load_season(interaction.user.id)
        cur = season["current"]
        if cur is None:
            await interaction.followup.send(f"You don't have a season going. Start one with /{GROUP} start.", ephemeral=True)
            return
        past = []
        for entry in cur["log"][-5:]:
            team = cur["teams"][entry["opp"] - 1]
            past.append(f"{D.DIFF_EMOJI[team['diff']]} MD{entry['day']}: {team['name']} ({'H' if entry['home'] else 'A'}) - {RESULT_WORD[entry['res']]}")
        coming = []
        for day in range(cur["day"] + 1, min(matchdays_for(size_of(cur)), cur["day"] + 5) + 1):
            opponent, home = fixture_of(day, 0, size_of(cur))
            team = cur["teams"][opponent - 1]
            coming.append(f"{D.DIFF_EMOJI[team['diff']]} MD{day}: {team['name']} ({'H' if home else 'A'}) - {D.DIFF_NAME[team['diff']]}")
        embed = discord.Embed(title=f"Fixtures - {family_label(cur['family'])}", color=CORE.GOLD)
        embed.add_field(name="Last results", value="\n".join(past) or "No matches yet.", inline=False)
        embed.add_field(name="Coming up", value="\n".join(coming) or "The season is over.", inline=False)
        if cur.get("cup"):
            embed.add_field(name="🏆 Cup", value=cup_file().header_note(cur), inline=False)
        embed.set_footer(text=f"Matchday {cur['day']} of {matchdays_for(size_of(cur))} played. H = home, A = away.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="brackets", description="The whole Season cup: every tie of every round with all 32 club logos")
    async def brackets(self, interaction: discord.Interaction):
        await cup_file().show_cup(interaction, True)

    @app_commands.command(name="cup", description="Your own Season cup tie and your path through the rounds")
    async def cup(self, interaction: discord.Interaction):
        await cup_file().show_cup(interaction, False)

    @app_commands.command(name="opponent", description="Your next opponent: difficulty, versions and HP")
    async def opponent(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        s = await load_settings()
        _player, season = await load_season(interaction.user.id)
        cur = season["current"]
        if cur is None:
            await interaction.followup.send(f"You don't have a season going. Start one with /{GROUP} start.", ephemeral=True)
            return
        day = cur["day"] + 1
        if day > matchdays_for(size_of(cur)):
            await interaction.followup.send("Your season is over.", ephemeral=True)
            return
        cup_round = cup_file().due(cur) if cur.get("cup") else None
        league_row = None
        if cup_round is not None:  # the cup tie is next: neutral ground, and the opponent may be a bot from outside your league
            cup_data = cur["cup"]
            cup_team = cup_data["teams"][cup_file().opponent_of(cup_data, cup_round)]
            team = {**cup_team, "diff": cup_team["diff"] or "easy"}
            home = None
            league_row = cup_team.get("lg")
        else:
            opponent, home = fixture_of(day, 0, size_of(cur))
            team = cur["teams"][opponent - 1]
            league_row = opponent
        diff = team["diff"]
        percent = max(10, int(s["opponent_hp_percent"]))
        copies = []
        for tier in OPP_VERSIONS[diff]:
            hp = opponent_hp(A.base_hp(bool(team.get("legacy")), tier), percent)
            copies.append(f"{D.TIER_TEXT[tier]}: **{hp} HP**")
        title = f"Cup, {cup_file().ROUNDS[cup_round]}: {team['name']}" if cup_round is not None else f"Matchday {day}: {team['name']}"
        where = "neutral ground" if home is None else ("home" if home else "away")
        embed = discord.Embed(
            title=title + (" (legacy)" if team.get("legacy") else ""),
            description=f"{D.DIFF_EMOJI[diff]} **{D.DIFF_NAME[diff]}** · {where}\n{DIFF_STYLE[diff]}",
            color=CORE.GOLD,
        )
        embed.add_field(name="Their three copies", value="\n".join(copies), inline=False)
        if league_row:
            row = cur["table"][league_row]
            embed.add_field(name="In the table", value=f"{ordinal(position_of(cur['table'], league_row))} · {row[4]} pts · W{row[1]} D{row[2]} L{row[3]}", inline=False)
        embed.set_footer(text="Opponents have no manager and no tokens. Their attacks are picked at random for each match.")
        club = await Club.objects.filter(pk=team["club"]).afirst()
        file = None
        if club is not None:
            try:
                data = await asyncio.to_thread(CORE.read_image, club)
                file = discord.File(io.BytesIO(data), filename="opponent.png")
                embed.set_thumbnail(url="attachment://opponent.png")
            except Exception:
                log.exception("Could not read the opponent picture")
        if file is not None:
            await interaction.followup.send(embed=embed, file=file, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="team", description="Your Season squad, attacks, manager and energy")
    async def team(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        s = await load_settings()
        _player, season, derby, owned = await load_context(interaction.user.id)
        coach = D.equipped_coach(derby, await D.load_coaches())
        problem = squad_problem(season, owned)
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return
        ids = squad_ids(season)
        kits = season_kits(season, derby, ids)
        embed = discord.Embed(title=f"Your Season squad - {family_label(squad_family(season, owned))}", color=CORE.GOLD)
        for cid, kit in zip(ids, kits):
            row = owned[cid]
            tier = season_tier(season, cid, row)
            hp = A.base_hp(bool(row.club.is_legacy), tier) + coach.hp + D.token_hp(derby, cid, tier)
            embed.add_field(name=f"{row.club.name}{D.tier_label(tier)} · {hp} HP", value="\n".join(f"{A.ATTACKS[k].dot} {A.ATTACKS[k].name}" for k in kit if k), inline=False)
        tokens = [A.ATTACKS[k].name for k in derby["atk_tokens"] if k in D.owned_attacks(derby)]
        embed.add_field(name="Manager", value=f"{coach.name} ({coach.boost_text()})", inline=True)
        embed.add_field(name="Energy", value=energy_text(season, s), inline=True)
        embed.add_field(name="Tokens", value=("Attack tokens: " + ", ".join(tokens)) if tokens else "No attack tokens", inline=True)
        embed.set_footer(text=f"Your manager, HP tokens, attack tokens and arena skin come from Derby Clash. Change clubs and attacks with /{GROUP} setup.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="prizes", description="What the league pays: per match and at the end of the season")
    async def prizes(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        s = await load_settings()
        _player, season = await load_season(interaction.user.id)
        cur = season["current"]
        coin = settings.currency_name or "coins"
        embed = discord.Embed(title="Season prizes", color=CORE.GOLD)
        embed.add_field(
            name="Every match you play",
            value=f"Win: **{s['win_coins']}** {coin} · Draw: **{s['draw_coins']}** · Loss: **{s['loss_coins']}** (nothing if you resign or run out of time)\nMatches between the other teams pay nothing.",
            inline=False,
        )
        embed.add_field(
            name="Everyone who finishes the season",
            value=f"{position_coins(TEAMS, s):,} {coin} for last place (and for 20th or lower), **{s['place_step_coins']:,}** more for every place higher from 19th ({position_coins(2, s):,} for 2nd), **{s['first_place_coins']:,}** for 1st. The same coins in every league size.\n"
            f"{s['finish_fragments']} league fragment of the league you played · {s['finish_chests']} Attack Chests\n"
            f"(Own every fragment of that league? You get a random fragment of another one. Own them all? {s['fragment_done_coins']:,} {coin}.)",
            inline=False,
        )
        embed.add_field(
            name="Bonus prizes (they stack)",
            value=f"🥉 Top 10: **{s['top10_shiny_packs']}** shiny packs\n🔵 Top 6: **{s['top6_chest_plus']}** Attack Chest Plus\n🟢 Top 3: **{s['top3_prismatic_packs']}** prismatic pack\n🏆 1st place: a random **cosmic** club from the family you played",
            inline=False,
        )
        if cur is not None:
            position = position_of(cur["table"])
            prizes = season_prizes(position, s, size_of(cur))
            items = ", ".join(item_name(k, v) for k, v in prizes["items"].items())
            embed.add_field(name=f"If it ended now ({ordinal(position)})", value=f"{prizes['coins']:,} {coin}, {items}, {prizes['fragments']} fragment", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="history", description="Your finished seasons")
    async def history(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        _player, season = await load_season(interaction.user.id)
        stats = season["stats"]
        if not season["history"] and stats["played"] == 0:
            await interaction.followup.send(f"You haven't played a season yet. Start one with /{GROUP} start.", ephemeral=True)
            return
        lines = []
        for entry in reversed(season["history"][-10:]):
            medal = {1: "🏆", 2: "🥈", 3: "🥉"}.get(entry["pos"], "▫️")
            cup_note = f" · {cup_file().RESULT_TEXT[entry['cup']]}" if entry.get("cup") in cup_file().RESULT_TEXT else ""
            ucl_text = ucl_file().history_text(entry.get("ucl")) if entry.get("ucl") else None
            ucl_note = f" · {ucl_text}" if ucl_text else ""
            lines.append(f"{medal} {entry['date']} · {family_label(entry['family'])} · **{ordinal(entry['pos'])}** · {entry['pts']} pts (W{entry['w']} D{entry['d']} L{entry['l']}){cup_note}{ucl_note}")
        embed = discord.Embed(title="Your Season history", description="\n".join(lines) or "No finished seasons yet.", color=CORE.GOLD)
        best = ordinal(stats["best"]) if stats["best"] else "-"
        embed.add_field(
            name="Totals",
            value=f"Seasons finished: **{stats['seasons']}** · Titles: **{stats['titles']}** · Best finish: **{best}**\nMatches: **{stats['played']}** (W{stats['wins']} D{stats['draws']} L{stats['losses']})",
            inline=False,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(SeasonGroup(bot))
