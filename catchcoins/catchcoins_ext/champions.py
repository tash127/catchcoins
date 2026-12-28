"""The Champions League: a 32-club tournament you qualify for at the end of a Season.

This file sits next to season.py and is loaded by it. It reaches the rest of the Clubs Dex through CORE.

How it works
- When a season finishes, your family sends its top 5 (the final table) plus the Season cup winner if that club wasn't in the top 5: up to 6 clubs.
  You qualify when you are one of them (top 5, or you won the cup). Nothing is played until you say so: /champions matchday asks you to play or skip.
- The draw: your family's clubs plus clubs of the other families (not National; the older a club, the likelier; at most 6 per family) make 32 clubs
  in 8 groups of 4. Your family's clubs are spread over different groups. Group games are home and away (6 each). Points, then goal difference,
  then goals scored, then luck decide the order. The top two go through: group winners meet runners-up of another group in the Round of 16.
- Knockout ties have two legs (the group winner hosts the second); a tie level on aggregate is settled by a played penalty shootout. The final is one game.
- Every game costs 5 Season energy and uses your Season squad. Clubs from your league keep their league difficulty, the other clubs get the stage's
  difficulty: groups 2 medium and 1 hard, Round of 16 medium, quarter-final, semi-final and final hard. The final opponent's squad is 1 eclipse and 2 prismatic clubs.
- Prizes: every game pays 100 (win), 50 (draw) or 25 (loss) coins. The winner gets 10,000 coins, 2 league fragments, 2 prismatic packs and a random cosmic club, the runner-up
  5,000 coins, 1 fragment and 1 prismatic pack.
- Starting a new season while you have a place (or a run) is blocked, unless you skip it (lose the rewards) or /champions abandon.
- Everything is saved in the player's Season data under "ucl".
"""

import asyncio
import io
import logging
import random
import uuid

import discord
from discord import app_commands
from discord.ext import commands
from django.utils import timezone
from PIL import Image, ImageDraw

from catchcoins.models import Club
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
S = CORE.load_sibling("season")
D = S.D
A = S.A
K = S.cup_file()
log = logging.getLogger("catchcoins")

GROUP = "champions"
COST = 5  # Season energy a game costs
TEAMS = 32
GROUPS = 8
MAX_FAMILY = 6  # clubs of one family in the draw (your own family sends up to 6)
MAX_GAMES = 13  # 6 group games, 2 legs in each of 3 rounds, and the final
EXCLUDED_FAMILIES = ("National",)  # their clubs never come from these families (unless it is your own)
BIG_FAMILIES = ("Italy", "England", "Spain", "Germany", "France")  # each sends PER_FAMILY clubs to the draw (your own family sends your qualifiers instead)
PER_FAMILY = 5
REDRAW_COST = 1000  # the first redraw of a run is free, the second costs this many coins (and there is no third)
MAX_REDRAWS = 2
POOL_SIZE = 10  # a family's clubs for the draw are picked at random from its earliest POOL_SIZE eligible clubs (the lowest ids)
GAME_COINS = {"W": 100, "D": 50, "L": 25}
WIN_PRIZE = {"coins": 10000, "fragments": 2, "packs": 2}
RUNNER_PRIZE = {"coins": 5000, "fragments": 1, "packs": 1}
STAGES = ("Group stage", "Round of 16", "Quarter-final", "Semi-final", "Final")
STAGE_CODES = ("group", "r16", "qf", "sf", "final")
FINAL_TIERS = ("eclipse", "prismatic", "prismatic")  # the squad of the final opponent: 1 eclipse and 2 prismatic clubs
KO_DIFF = {1: "medium", 2: "hard", 3: "hard", 4: "hard"}  # what a club that isn't from your league plays at in each knockout round
GROUP_DIFFS = ("medium", "medium", "hard")
# the 6 group matchdays of a group of 4 (positions in the group): (home, away) pairs
FIXTURES = (((0, 1), (2, 3)), ((2, 0), (1, 3)), ((0, 3), (1, 2)), ((1, 0), (3, 2)), ((0, 2), (3, 1)), ((3, 0), (2, 1)))
R16_PAIRS = ((0, 1), (2, 3), (4, 5), (6, 7), (1, 0), (3, 2), (5, 4), (7, 6))  # (group of the winner, group of the runner-up), in bracket order
HISTORY_TEXT = {
    "pending": "🌍 Champions League: qualified",
    "skipped": "🌍 Champions League: skipped",
    "abandoned": "🌍 Champions League: abandoned",
    "group": "🌍 Champions League: out in the groups",
    "r16": "🌍 Champions League: out in the Round of 16",
    "qf": "🌍 Champions League: out in the Quarter-final",
    "sf": "🌍 Champions League: out in the Semi-final",
    "final": "🥈 Champions League: lost the final",
    "won": "🏆 Won the Champions League",
}


def history_text(code) -> str | None:
    return HISTORY_TEXT.get(code)


# ---------------------------------------------------------------------------
# What is saved
# ---------------------------------------------------------------------------


def _int(v, lo: int, hi: int) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ValueError("bad number")
    return v


def _opt(v, lo: int, hi: int):
    return None if v is None else _int(v, lo, hi)


def clean_team(t) -> dict:
    if not isinstance(t, dict) or t.get("src") not in ("me", "league", "new"):
        raise ValueError("bad team")
    club = t.get("club")
    rate = t.get("rate")
    return {
        "club": club if isinstance(club, int) and not isinstance(club, bool) else None,
        "name": str(t.get("name") or "?")[:100],
        "diff": t.get("diff") if t.get("diff") in S.DIFFICULTIES else None,
        "legacy": bool(t.get("legacy")),
        "src": t["src"],
        "fam": str(t.get("fam") or "")[:30],
        "rate": float(rate) if isinstance(rate, (int, float)) and not isinstance(rate, bool) else None,
    }


def clean_tie(t) -> dict:
    if not isinstance(t, dict):
        raise ValueError("bad tie")
    legs = []
    for key in ("l1", "l2"):
        leg = t.get(key)
        legs.append(None if leg is None else [_int(leg[0], 0, 99), _int(leg[1], 0, 99)])
    return {"a": _opt(t.get("a"), 0, TEAMS - 1), "b": _opt(t.get("b"), 0, TEAMS - 1), "l1": legs[0], "l2": legs[1],
            "pa": _opt(t.get("pa"), 0, 99), "pb": _opt(t.get("pb"), 0, 99), "w": _opt(t.get("w"), 0, TEAMS - 1)}


def _clean(raw) -> dict | None:
    if not isinstance(raw, dict) or raw.get("state") not in ("invited", "playing", "done") or raw.get("family") not in S.FAMILIES:
        return None
    out = {
        "id": str(raw.get("id") or ""),
        "state": raw["state"],
        "family": raw["family"],
        "pos": _int(raw.get("pos"), 1, 99),
        "date": str(raw.get("date") or ""),
        "qual": [clean_team(t) for t in raw.get("qual") or []][:MAX_FAMILY],
    }
    if raw["state"] == "invited":
        return out if 1 <= len(out["qual"]) and any(t["src"] == "me" for t in out["qual"]) else None
    teams = [clean_team(t) for t in raw["teams"]]
    if len(teams) != TEAMS:
        return None
    me = _int(raw.get("me"), 0, TEAMS - 1)
    if teams[me]["src"] != "me":
        return None
    groups = [[_int(i, 0, TEAMS - 1) for i in g] for g in raw["groups"]]
    if [len(g) for g in groups] != [4] * GROUPS or sorted(i for g in groups for i in g) != list(range(TEAMS)):
        return None
    table = [[_int(v, 0, 999) for v in row] for row in raw["table"]]
    if len(table) != TEAMS or any(len(row) != 7 for row in table):
        return None
    tb = [float(v) for v in raw["tb"]]
    if len(tb) != TEAMS:
        return None
    ko = [[clean_tie(t) for t in ties] for ties in raw["ko"]]
    if [len(ties) for ties in ko] != [8, 4, 2, 1]:
        return None
    weather = raw.get("weather")
    weather = {"game": weather["game"], "kind": weather["kind"]} if isinstance(weather, dict) and isinstance(weather.get("game"), int) and weather.get("kind") in S.WEATHER else None
    log_rows = []
    for e in raw.get("log") or []:
        log_rows.append({"no": _int(e["no"], 1, MAX_GAMES), "opp": _int(e["opp"], 0, TEAMS - 1), "gf": _int(e["gf"], 0, 99), "ga": _int(e["ga"], 0, 99), "pf": _opt(e.get("pf"), 0, 99), "pa": _opt(e.get("pa"), 0, 99)})
    out.update(
        {
            "teams": teams, "me": me, "groups": groups, "table": table, "tb": tb, "ko": ko, "log": log_rows, "weather": weather,
            "md": _int(raw.get("md"), 0, 6), "stage": _int(raw.get("stage"), 0, 5), "leg": _int(raw.get("leg"), 1, 2),
            "out": raw.get("out") if raw.get("out") in STAGE_CODES else None,
            "winner": _opt(raw.get("winner"), 0, TEAMS - 1), "runner": _opt(raw.get("runner"), 0, TEAMS - 1),
            "coins": _int(raw.get("coins") or 0, 0, 10**9),
            "redraws": _int(raw.get("redraws", 1 if raw.get("redrawn") else 0), 0, MAX_REDRAWS),
        }
    )
    return out


def clean_ucl(raw) -> dict | None:
    """A saved Champions League, or None when it isn't a complete one."""
    try:
        return _clean(raw)
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def result_code(u: dict) -> str | None:
    """How a finished run went for you: 'won', or the stage you went out in."""
    if u.get("winner") == u["me"]:
        return "won"
    return u.get("out")


# ---------------------------------------------------------------------------
# Qualifying and the draw
# ---------------------------------------------------------------------------


def me_entry(club) -> dict:
    return {"club": club, "name": "You", "diff": None, "legacy": False, "src": "me", "fam": "", "rate": None}


def qualify(cur: dict, position: int, first_club) -> dict | None:
    """The Champions League place of a season that has just finished (runs inside season_edit), or None when you didn't qualify:
    your family sends its top 5 and the cup winner, and you qualify as one of them."""
    order = S.standings(cur["table"])
    top = order[:5]
    cup = cur.get("cup")
    won_cup = bool(cup and cup.get("winner") is not None and cup["winner"] == cup["me"])
    if 0 not in top and not won_cup:
        return None
    has_form = bool(cur.get("rates") and cur.get("form"))
    entries: list = []

    def league(t: int) -> dict:
        team = cur["teams"][t - 1]
        rate = round(S.strength_of(cur, t), 1) if has_form else float(S.TIER_RATING[team["diff"]])
        return {"club": team["club"], "name": team["name"], "diff": team["diff"], "legacy": bool(team.get("legacy")), "src": "league", "fam": cur["family"], "rate": rate}

    for t in top:
        entries.append(me_entry(first_club) if t == 0 else league(t))
    if won_cup and 0 not in top:
        entries.append(me_entry(first_club))
    if cup and cup.get("winner") is not None and not won_cup:
        champion = cup["teams"][cup["winner"]]
        lg = champion.get("lg")
        if lg is None:  # a club of your family that wasn't in your league
            if champion.get("club") and all(e["club"] != champion["club"] for e in entries):
                entries.append({"club": champion["club"], "name": champion["name"], "diff": None, "legacy": False, "src": "new", "fam": cur["family"], "rate": None})
        elif lg not in top:
            entries.append(league(lg))
    return {
        "id": uuid.uuid4().hex[:12],
        "state": "invited",
        "family": cur["family"],
        "pos": position,
        "date": timezone.now().date().isoformat(),
        "qual": entries[:MAX_FAMILY],
    }


def split_needs(u: dict, need: int) -> tuple:
    """(the big families that send clubs, how many 'Other' clubs). Your own family sends your qualifiers instead of PER_FAMILY clubs, so the
    draw is always 32 clubs: your league's 5 (or 6), 5 from each other big family and the rest from 'Other' (7, or 6 with a sixth qualifier).
    A league of the Other or National family has all five big families send clubs and 'Other' only fills the last 1 or 2 places."""
    big = [f for f in BIG_FAMILIES if f != u["family"]]
    return big, max(0, need - PER_FAMILY * len(big))


async def pick_others(u: dict, need: int, rng) -> list | None:
    """`need` clubs from the other families for the draw: PER_FAMILY from each other big family and the rest from 'Other', each picked at random
    from that family's earliest POOL_SIZE eligible clubs (never a legacy or secret club). Short of clubs, the gap is filled from the earliest
    clubs left in the other families, then from your own family. None when there still aren't enough."""
    taken = {t["club"] for t in u["qual"] if t["club"]}
    clubs = sorted([c async for c in Club.objects.filter(enabled=True, is_secret=False).select_related("family")], key=lambda c: c.pk)
    eligible = [c for c in clubs if not c.is_legacy and c.pk not in taken]
    by_family: dict = {}
    for club in eligible:
        by_family.setdefault(D.family_of(club), []).append(club)
    big, other_n = split_needs(u, need)
    chosen: list = []

    def take(family: str, count: int):
        pool = by_family.get(family, [])[:POOL_SIZE]
        chosen.extend(rng.sample(pool, min(count, len(pool))))

    for family in big:
        take(family, PER_FAMILY)
    take("Other", other_n)
    if len(chosen) < need:  # a family ran short: the earliest clubs left in the other families (never National or your own family)
        left = [c for c in eligible if c not in chosen and D.family_of(c) != u["family"] and D.family_of(c) not in EXCLUDED_FAMILIES]
        for club in left:
            chosen.append(club)
            if len(chosen) == need:
                break
    if len(chosen) < need:  # still short: your own family's other clubs
        for club in eligible:
            if club not in chosen and D.family_of(club) == u["family"]:
                chosen.append(club)
                if len(chosen) == need:
                    break
    return chosen if len(chosen) == need else None


def blank_tie() -> dict:
    return {"a": None, "b": None, "l1": None, "l2": None, "pa": None, "pb": None, "w": None}


def blank_table() -> list:
    return [[0] * 7 for _ in range(TEAMS)]  # per club: played, won, drawn, lost, goals for, goals against, points


def build_draw(u: dict, others: list, rng) -> dict:
    """The invited run turned into a drawn one (a new dict). `others` = the clubs picked from other families."""
    teams = [dict(t) for t in u["qual"]]
    for club in others:
        teams.append({"club": club.pk, "name": club.name, "diff": None, "legacy": False, "src": "new", "fam": D.family_of(club), "rate": None})
    family_idx = [i for i, t in enumerate(teams) if i < len(u["qual"])]
    rng.shuffle(family_idx)
    new_idx = [i for i in range(len(teams)) if i >= len(u["qual"])]
    rng.shuffle(new_idx)
    groups: list = [[] for _ in range(GROUPS)]
    order = list(range(GROUPS))
    rng.shuffle(order)
    for k, i in enumerate(family_idx):  # your family's clubs go to different groups
        groups[order[k % GROUPS]].append(i)
    for g in groups:
        while len(g) < 4:
            g.append(new_idx.pop())
        rng.shuffle(g)
    for g in groups:  # the clubs that aren't from your league get the group difficulties
        diffs = list(GROUP_DIFFS)
        rng.shuffle(diffs)
        diffs.append(rng.choice(("medium", "hard")))
        for i in g:
            if teams[i]["src"] == "new":
                teams[i]["diff"] = diffs.pop(0)
    for t in teams:
        if t["src"] == "new":
            t["rate"] = round(S.TIER_RATING[t["diff"]] + rng.gauss(0, S.RATING_SPREAD), 1)
        elif t["src"] == "me":
            t["rate"] = float(S.TIER_RATING["hard"])
        if t["rate"] is None:
            t["rate"] = float(S.TIER_RATING[t["diff"] or "medium"])
    me = next(i for i, t in enumerate(teams) if t["src"] == "me")
    return {
        "id": u["id"], "state": "playing", "family": u["family"], "pos": u["pos"], "date": u["date"], "qual": u["qual"],
        "teams": teams, "me": me, "groups": groups, "table": blank_table(), "tb": [rng.random() for _ in range(TEAMS)],
        "ko": [[blank_tie() for _ in range(n)] for n in (8, 4, 2, 1)], "log": [], "weather": None,
        "md": 0, "stage": 0, "leg": 1, "out": None, "winner": None, "runner": None, "coins": 0, "redraws": 0,
    }


# ---------------------------------------------------------------------------
# Playing: groups, ties, simulated games
# ---------------------------------------------------------------------------


def group_of(u: dict, team: int) -> int:
    return next(gi for gi, g in enumerate(u["groups"]) if team in g)


def rank_group(u: dict, gi: int) -> list:
    """The clubs of a group, best first: points, goal difference, goals scored, then the draw's luck."""
    table = u["table"]
    return sorted(u["groups"][gi], key=lambda t: (-table[t][6], -(table[t][4] - table[t][5]), -table[t][4], u["tb"][t]))


def record(table: list, home: int, away: int, gh: int, ga: int):
    for team, (scored, conceded) in ((home, (gh, ga)), (away, (ga, gh))):
        row = table[team]
        row[0] += 1
        row[4] += scored
        row[5] += conceded
        if scored > conceded:
            row[1] += 1
            row[6] += 3
        elif scored == conceded:
            row[2] += 1
            row[6] += 1
        else:
            row[3] += 1


def goals_for(result: str, rng) -> tuple:
    """(home goals, away goals) of a simulated game: 'A' home win, 'D' draw, 'B' away win."""
    if result == "D":
        g = rng.choice((0, 0, 1, 1, 1, 2, 2, 3))
        return g, g
    won = rng.choices((1, 2, 3), (4, 4, 2))[0]
    lost = rng.randrange(0, won)
    return (won, lost) if result == "A" else (lost, won)


def sim_game(u: dict, home: int, away: int, rng) -> tuple:
    return goals_for(S.sim_result(u["teams"][home]["rate"], u["teams"][away]["rate"], rng), rng)


def sim_pens(u: dict, a: int, b: int, rng) -> tuple:
    """(penalties a, penalties b) of a shootout nobody plays."""
    a_wins = rng.random() < 1 / (1 + 10 ** (-(u["teams"][a]["rate"] - u["teams"][b]["rate"]) / 400))
    high, low = rng.choice(((5, 4), (4, 3), (3, 2), (4, 2), (5, 3), (3, 1)))
    return (high, low) if a_wins else (low, high)


def my_fixture(u: dict, md: int) -> tuple:
    """(opponent, True when you are at home) of your group game on matchday md (1 to 6)."""
    g = u["groups"][group_of(u, u["me"])]
    for home_pos, away_pos in FIXTURES[md - 1]:
        if g[home_pos] == u["me"]:
            return g[away_pos], True
        if g[away_pos] == u["me"]:
            return g[home_pos], False
    raise ValueError("no fixture")


def my_tie(u: dict, stage: int | None = None) -> dict | None:
    stage = u["stage"] if stage is None else stage
    if not 1 <= stage <= 4:
        return None
    return next((t for t in u["ko"][stage - 1] if u["me"] in (t["a"], t["b"])), None)


def tie_total(tie: dict) -> tuple:
    """(goals of a, goals of b) over the legs played so far."""
    legs = [leg for leg in (tie["l1"], tie["l2"]) if leg]
    return sum(leg[0] for leg in legs), sum(leg[1] for leg in legs)


def current_no(u: dict) -> int | None:
    """The number of the game you play next (1 to 13), or None."""
    if u["state"] != "playing":
        return None
    stage = u["stage"]
    if stage == 0:
        return u["md"] + 1
    if 1 <= stage <= 3:
        return 6 + 2 * (stage - 1) + u["leg"]
    return 13 if stage == 4 else None


def next_game(u: dict) -> dict | None:
    """Everything the match setup needs about your next game: its number, label, opponent, whether you are at home (None = neutral)."""
    no = current_no(u)
    if no is None or u["out"] or u["winner"] is not None:
        return None
    stage = u["stage"]
    note = ""
    if stage == 0:
        opp, home = my_fixture(u, u["md"] + 1)
        label = f"Group stage, matchday {u['md'] + 1} of 6"
        diff = u["teams"][opp]["diff"]
    else:
        tie = my_tie(u)
        if tie is None:
            return None
        opp = tie["b"] if tie["a"] == u["me"] else tie["a"]
        leg = u["leg"]
        if stage == 4:
            home, label = None, "Final"
        else:
            home = (u["me"] == tie["b"]) if leg == 1 else (u["me"] == tie["a"])
            label = f"{STAGES[stage]}, leg {leg} of 2"
        if leg == 2 and tie["l1"]:
            mine, theirs = (tie["l1"][0], tie["l1"][1]) if tie["a"] == u["me"] else (tie["l1"][1], tie["l1"][0])
            note = f"First leg: you {mine}-{theirs}. A tie that is level after this game goes to penalties."
        elif stage == 4:
            note = "A draw goes to a penalty shootout. The opposition fields 1 eclipse and 2 prismatic clubs."
        team = u["teams"][opp]
        diff = team["diff"] if team["src"] == "league" else KO_DIFF[stage]
    team = u["teams"][opp]
    return {
        "no": no, "stage": stage, "leg": u["leg"], "label": label, "opp": opp, "home": home, "note": note,
        "team": {"club": team["club"], "name": team["name"], "diff": diff or "medium", "legacy": team["legacy"], **({"tiers": FINAL_TIERS} if stage == 4 else {})},
    }


def pay_check(data: dict, run_id: str, no: int) -> bool:
    """True when the run is still the one a game was set up for, at the same game (runs inside season_edit)."""
    u = data.get("ucl")
    return bool(u and u["id"] == run_id and u["state"] == "playing" and current_no(u) == no)


def prepare_game(data: dict, run_id: str, no: int, s: dict, rng) -> str | None:
    """Fix the weather of a game the first time it is opened. None when this isn't the run or game that was asked for (runs inside season_edit)."""
    if not pay_check(data, run_id, no):
        return None
    u = data["ucl"]
    weather = u.get("weather")
    if not (isinstance(weather, dict) and weather.get("game") == no):
        kind = S.roll_weather(rng.randint(1, 38), 38, rng) if s["weather_enabled"] else "clear"
        u["weather"] = {"game": no, "kind": kind}
    return u["weather"]["kind"]


def shootout_needed(u: dict, gf: int, ga: int) -> bool:
    """True when the game you are about to save leaves your tie level (the second leg, or the final), so a penalty shootout has to be played."""
    stage = u["stage"]
    tie = my_tie(u)
    if tie is None or not (stage == 4 or u["leg"] == 2):
        return False
    total_a, total_b = tie_total(tie)
    mine = (total_a if tie["a"] == u["me"] else total_b) + gf
    theirs = (total_b if tie["a"] == u["me"] else total_a) + ga
    return mine == theirs


def play_group_day(u: dict, md: int, mine: tuple, rng):
    """Play matchday md of every group; your game's score is `mine` = (your goals, their goals)."""
    for gi, g in enumerate(u["groups"]):
        for home_pos, away_pos in FIXTURES[md - 1]:
            home, away = g[home_pos], g[away_pos]
            if u["me"] in (home, away):
                gf, ga = mine
                gh, gaw = (gf, ga) if home == u["me"] else (ga, gf)
            else:
                gh, gaw = sim_game(u, home, away, rng)
            record(u["table"], home, away, gh, gaw)


def draw_knockouts(u: dict):
    """The groups are done: winners play runners-up of another group. You are out when you finished 3rd or 4th."""
    ranks = [rank_group(u, gi) for gi in range(GROUPS)]
    for tie, (wg, rg) in zip(u["ko"][0], R16_PAIRS):
        tie["a"], tie["b"] = ranks[wg][0], ranks[rg][1]
    u["stage"], u["leg"] = 1, 1
    if u["me"] not in {t for r in ranks for t in r[:2]}:
        u["out"] = "group"


def decide(u: dict, tie: dict, rng):
    """Everything of the tie is played: its winner (a shootout when level, simulated unless it has its penalties already)."""
    total_a, total_b = tie_total(tie)
    if total_a == total_b:
        if tie["pa"] is None:
            tie["pa"], tie["pb"] = sim_pens(u, tie["a"], tie["b"], rng)
        tie["w"] = tie["a"] if tie["pa"] > tie["pb"] else tie["b"]
    else:
        tie["w"] = tie["a"] if total_a > total_b else tie["b"]


def sim_leg(u: dict, tie: dict, leg: int, rng):
    """Play leg 1 or 2 of a tie nobody plays. Leg 1 is at b's ground, leg 2 at a's; the final is on neutral ground."""
    key = "l1" if leg == 1 else "l2"
    if tie[key] is not None:
        return
    if u["stage"] == 4:
        goals = goals_for(S.sim_result(u["teams"][tie["a"]]["rate"] - S.SIM_HOME, u["teams"][tie["b"]]["rate"], rng), rng)
        tie[key] = [goals[0], goals[1]]
    elif leg == 1:
        gh, ga = sim_game(u, tie["b"], tie["a"], rng)
        tie[key] = [ga, gh]
    else:
        gh, ga = sim_game(u, tie["a"], tie["b"], rng)
        tie[key] = [gh, ga]


def advance(u: dict):
    """The stage's ties are all decided: put the winners into the next round (or crown the winner)."""
    stage = u["stage"]
    ties = u["ko"][stage - 1]
    winners = [t["w"] for t in ties]
    if stage == 4:
        tie = ties[0]
        u["winner"] = tie["w"]
        u["runner"] = tie["b"] if tie["w"] == tie["a"] else tie["a"]
        u["stage"] = 5
        return
    for i, nxt in enumerate(u["ko"][stage]):
        nxt["a"], nxt["b"] = winners[2 * i], winners[2 * i + 1]
    u["stage"] = stage + 1
    u["leg"] = 1


def sim_rest(u: dict, rng):
    """You are out: play every tie that is left."""
    while 1 <= u["stage"] <= 4:
        for tie in u["ko"][u["stage"] - 1]:
            sim_leg(u, tie, 1, rng)
            if u["stage"] != 4:
                sim_leg(u, tie, 2, rng)
            decide(u, tie, rng)
        advance(u)


def set_history(data: dict, code: str):
    """Put how the Champions League went on the finished season it belongs to (the newest one still waiting)."""
    for entry in reversed(data["history"]):
        if entry.get("ucl") == "pending":
            entry["ucl"] = code
            return


def apply_game(data: dict, run_id: str, no: int, mine: tuple, rng, quick: bool = False) -> dict | None:
    """Put the game you played into the run (inside season_edit). mine = (your goals, their goals, your penalties, their penalties).
    None when this isn't the run or game it was played for (or it was already saved)."""
    if not pay_check(data, run_id, no):
        return None
    u = data["ucl"]
    gf, ga, pf, pa = mine
    me = u["me"]
    res = "W" if gf > ga else ("D" if gf == ga else "L")
    stage = u["stage"]
    through = None
    game = next_game(u)
    opp = game["opp"] if game else me
    if stage == 0:
        md = u["md"] + 1
        play_group_day(u, md, (gf, ga), rng)
        u["md"] = md
        if md == 6:
            draw_knockouts(u)
    else:
        tie = my_tie(u)
        leg = u["leg"]
        key = "l1" if leg == 1 else "l2"
        tie[key] = [gf, ga] if tie["a"] == me else [ga, gf]
        for other in u["ko"][stage - 1]:
            if other is not tie:
                sim_leg(u, other, leg, rng)
        if stage == 4 or leg == 2:
            if pf is not None:
                tie["pa"], tie["pb"] = (pf, pa) if tie["a"] == me else (pa, pf)
            for t in u["ko"][stage - 1]:
                decide(u, t, rng)
            through = tie["w"] == me
            if not through:
                u["out"] = STAGE_CODES[stage]
            advance(u)
        else:
            u["leg"] = 2
    u["log"].append({"no": no, "opp": opp, "gf": gf, "ga": ga, "pf": pf, "pa": pa})
    coins = 0 if (quick and res == "L") else GAME_COINS[res]
    u["coins"] += coins
    if u["out"] and u["winner"] is None:
        sim_rest(u, rng)
    info = {"no": no, "stage": stage, "res": res, "coins": coins, "through": through, "out": u["out"], "done": False, "prize": None, "family": u["family"]}
    if u["winner"] is not None or (u["out"] and u["stage"] == 5):
        u["state"] = "done"
        info["done"] = True
        info["prize"] = "won" if u["winner"] == me else ("runner" if u["runner"] == me else None)
        set_history(data, result_code(u) or "group")
    return info


# ---------------------------------------------------------------------------
# Prizes
# ---------------------------------------------------------------------------


async def pay_final_prize(uid: int, kind: str, family: str, s: dict, channel=None) -> list:
    """The winner's or the runner-up's prize. Returns the lines to show."""
    prize = WIN_PRIZE if kind == "won" else RUNNER_PRIZE
    await D.pay_reward(uid, prize["coins"], [("prismatic_pack", prize["packs"])])
    lines = [f"🪙 {CORE.coins_text(prize['coins'])}", f"🎁 {S.item_name('prismatic_pack', prize['packs'])}"]
    lines += await S.give_fragments(uid, family, prize["fragments"], s, channel)
    if kind == "won":  # the winners also get a random cosmic club from any family
        lines += await S.give_cosmic_club(uid, None, "champions")
    return lines


def prize_text() -> str:
    return (
        f"Winner: {WIN_PRIZE['coins']:,} coins, {WIN_PRIZE['fragments']} league fragments, {WIN_PRIZE['packs']} prismatic packs and a random cosmic club · "
        f"Runner-up: {RUNNER_PRIZE['coins']:,} coins, {RUNNER_PRIZE['fragments']} fragment and {RUNNER_PRIZE['packs']} prismatic pack"
    )


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------

BG, CARD, TEXT, SOFT, GOLD, GREEN, RED, LINE, EDGE, HOLE = K.BG, K.CARD, K.TEXT, K.SOFT, K.GOLD, K.GREEN, K.RED, K.LINE, K.EDGE, K.HOLE
font, rrect, ctext = K.font, K.rrect, K.ctext
ORDINALS = ("1st", "2nd", "3rd", "4th")


def short(name: str, limit: int = 15) -> str:
    return name if len(name) <= limit else name[: limit - 1] + "."


def render_groups(u: dict, logos: dict, note: str) -> bytes:
    """The eight group tables with the club logos. Runs in a thread."""
    badges = K.Badges(logos)
    width, height = 1700, 1000
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 84], fill=(24, 25, 32))
    d.text((40, 42), "CHAMPIONS LEAGUE", font=font(34), fill=TEXT, anchor="lm")
    d.text((width - 40, 42), note, font=font(18), fill=SOFT, anchor="rm")
    cardw, cardh, gapx, gapy = 392, 410, 20, 20
    left = (width - (4 * cardw + 3 * gapx)) // 2
    me = u["me"]
    for gi in range(GROUPS):
        x0 = left + (gi % 4) * (cardw + gapx)
        y0 = 108 + (gi // 4) * (cardh + gapy)
        mine = me in u["groups"][gi]
        rrect(d, [x0, y0, x0 + cardw, y0 + cardh], 16, fill=CARD, outline=GOLD if mine else EDGE, width=3 if mine else 2)
        d.text((x0 + 18, y0 + 26), f"GROUP {chr(65 + gi)}", font=font(18), fill=GOLD if mine else TEXT, anchor="lm")
        for label, dx in (("P", 232), ("GD", 280), ("PTS", 350)):
            d.text((x0 + dx, y0 + 26), label, font=font(13), fill=SOFT, anchor="mm")
        for place, team in enumerate(rank_group(u, gi)):
            y = y0 + 54 + place * 88
            row = u["table"][team]
            if place < 2:
                d.rectangle([x0 + 4, y + 8, x0 + 8, y + 72], fill=GREEN)
            badge = badges.get(team, 52, you=team == me)
            img.paste(badge, (x0 + 20, y + 14), badge)
            d.text((x0 + 82, y + 40), short(u["teams"][team]["name"] if team != me else "You"), font=font(16), fill=GOLD if team == me else TEXT, anchor="lm")
            diff = row[4] - row[5]
            d.text((x0 + 232, y + 40), str(row[0]), font=font(17), fill=SOFT, anchor="mm")
            d.text((x0 + 280, y + 40), f"{diff:+d}" if diff else "0", font=font(17), fill=SOFT, anchor="mm")
            d.text((x0 + 350, y + 40), str(row[6]), font=font(22), fill=TEXT, anchor="mm")
    d.rectangle([40, height - 34, 48, height - 18], fill=GREEN)
    d.text((58, height - 26), "Top two go through", font=font(14), fill=SOFT, anchor="lm")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def agg_text(tie: dict) -> tuple:
    """(text of a, text of b) for a tie card: the goals over the legs so far, with penalties after a level tie."""
    if not (tie["l1"] or tie["l2"]):
        return "", ""
    total_a, total_b = tie_total(tie)
    return K.score_text(total_a, tie["pa"]), K.score_text(total_b, tie["pb"])


def render_bracket(u: dict, logos: dict, note: str) -> bytes:
    """The knockout rounds: 8 ties on each side narrowing to the final. Runs in a thread."""
    badges = K.Badges(logos)
    width, height = 1800, 1000
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 84], fill=(24, 25, 32))
    d.text((40, 42), "CHAMPIONS LEAGUE", font=font(34), fill=TEXT, anchor="lm")
    d.text((width - 40, 42), note, font=font(18), fill=SOFT, anchor="rm")
    cardw, cardh, step, logo = 200, 104, 218, 46
    top = 130
    avail = height - top - 50
    me, ko = u["me"], u["ko"]
    pos: dict = {}
    for side in "LR":
        for rnd in range(3):
            half = len(ko[rnd]) // 2
            ids = range(0, half) if side == "L" else range(half, len(ko[rnd]))
            x = 24 + rnd * step if side == "L" else width - 24 - cardw - rnd * step
            for k, ti in enumerate(ids):
                pos[(rnd, ti)] = (x, top + avail / len(ids) * k + avail / len(ids) / 2, side)
    fw, fh = 250, 140
    pos[(3, 0)] = (width // 2 - fw // 2, top + avail / 2 + 110, "C")

    def link(rnd, ti, colour, w):
        x, y, side = pos[(rnd, ti)]
        x2, y2, side2 = pos[(rnd + 1, ti // 2)]
        start = (x + cardw, y) if side == "L" else (x, y)
        if side2 == "C":
            stop = (x2, y2) if side == "L" else (x2 + fw, y2)
        else:
            stop = (x2, y2) if side == "L" else (x2 + cardw, y2)
        mid = (start[0] + stop[0]) / 2
        d.line([start, (mid, start[1]), (mid, stop[1]), stop], fill=colour, width=w, joint="curve")

    for rnd in range(3):
        for ti in range(len(ko[rnd])):
            link(rnd, ti, LINE, 3)
    for rnd in range(3):
        for ti, tie in enumerate(ko[rnd]):
            if me in (tie["a"], tie["b"]) and tie["w"] == me:
                link(rnd, ti, GOLD, 4)

    def tie_card(tie, x, y, w, h):
        mine = me in (tie["a"], tie["b"])
        x0, y0 = int(x), int(y - h / 2)
        rrect(d, [x0, y0, x0 + w, y0 + h], 12, fill=CARD, outline=GOLD if mine else EDGE, width=3 if mine else 2)
        texts = agg_text(tie)
        for row, idx in enumerate((tie["a"], tie["b"])):
            ry = y0 + h * (0.25 + 0.5 * row)
            if idx is None:
                d.ellipse([x0 + 12, ry - logo / 2 + 2, x0 + 8 + logo, ry + logo / 2 - 2], outline=LINE, width=2)
                ctext(d, (x0 + 10 + logo / 2, ry), "?", 16, HOLE)
                continue
            lost = tie["w"] is not None and tie["w"] != idx
            badge = badges.get(idx, logo, you=idx == me, dim=lost)
            img.paste(badge, (x0 + 10, int(ry - logo / 2)), badge)
            d.text((x0 + 66, ry), short(u["teams"][idx]["name"] if idx != me else "You", 11), font=font(13), fill=SOFT if lost else TEXT, anchor="lm")
            if texts[row]:
                d.text((x0 + w - 12, ry), texts[row], font=font(20 if "(" not in texts[row] else 15), fill=SOFT if lost else TEXT, anchor="rm")

    for (rnd, ti), (x, y, side) in pos.items():
        if rnd < 3:
            tie_card(ko[rnd][ti], x, y, cardw, cardh)
    names = ("ROUND OF 16", "QUARTER-FINAL", "SEMI-FINAL")
    for side in "LR":
        for rnd in range(3):
            x = (24 + rnd * step if side == "L" else width - 24 - cardw - rnd * step) + cardw / 2
            ctext(d, (x, 108), names[rnd], 13, GOLD if u["stage"] == rnd + 1 else SOFT)
    ctext(d, (width // 2, 108), "FINAL", 13, GOLD if u["stage"] == 4 else SOFT)
    K.draw_trophy(d, width // 2, top + avail // 2 - 110)
    fx, fy, _ = pos[(3, 0)]
    tie_card(ko[3][0], fx, fy, fw, fh)
    d.ellipse([40, height - 34, 58, height - 16], outline=GOLD, width=3)
    d.text((68, height - 25), "You", font=font(14), fill=SOFT, anchor="lm")
    d.text((120, height - 25), "Totals over two legs · faded = knocked out · (5) = penalty shootout score", font=font(14), fill=SOFT, anchor="lm")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def path_cells(u: dict) -> list:
    """Five cells for the path picture: (title, opponent index or None, text, colour)."""
    me = u["me"]
    cells = []
    gi = group_of(u, me)
    ranks = rank_group(u, gi)
    place = ranks.index(me)
    if u["md"] >= 6:
        cells.append(("GROUP", None, f"{ORDINALS[place]}  {u['table'][me][6]} pts", GREEN if place < 2 else RED))
    else:
        cells.append(("GROUP", None, f"Game {u['md']}/6  {u['table'][me][6]} pts", GOLD))
    for stage in range(1, 5):
        tie = my_tie(u, stage) if u["stage"] >= stage else None
        if tie is None:
            cells.append((STAGES[stage].upper(), None, "Out" if u["out"] else "Waiting", (110, 115, 135)))
            continue
        opp = tie["b"] if tie["a"] == me else tie["a"]
        mine, theirs = agg_text(tie) if tie["a"] == me else agg_text(tie)[::-1]
        if tie["w"] is not None:
            cells.append((STAGES[stage].upper(), opp, f"{mine or '0'}-{theirs or '0'}".replace("-", " - ") if mine else "", GREEN if tie["w"] == me else RED))
        else:
            cells.append((STAGES[stage].upper(), opp, (f"{mine}-{theirs}" if mine else "Next"), GOLD))
    return cells


def render_tie(u: dict, logos: dict) -> bytes:
    """Your next game (or how your run ended) and your path through the stages. Runs in a thread."""
    badges = K.Badges(logos)
    me = u["me"]
    width, height = 1100, 560
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 76], fill=(24, 25, 32))
    d.text((36, 38), "YOUR CHAMPIONS LEAGUE", font=font(30), fill=TEXT, anchor="lm")
    game = next_game(u) if u["state"] == "playing" else None
    cx = width // 2
    mine_badge = badges.get(me, 180, you=True)
    img.paste(mine_badge, (cx - 340, 110), mine_badge)
    ctext(d, (cx - 250, 316), "YOU", 22, GOLD)
    if game is not None:
        d.text((width - 36, 38), game["label"], font=font(18), fill=SOFT, anchor="rm")
        other = badges.get(game["opp"], 180)
        img.paste(other, (cx + 160, 110), other)
        ctext(d, (cx, 200), "VS", 54, TEXT)
        rgb = S.DIFF_RGB[game["team"]["diff"]]
        rrect(d, [cx + 190, 298, cx + 310, 332], 17, fill=tuple(int(v * 0.4) for v in rgb), outline=rgb, width=2)
        ctext(d, (cx + 250, 315), D.DIFF_NAME[game["team"]["diff"]].upper(), 16, rgb)
        chip, colour = f"Next: {game['label']}  -  /champions matchday", GREEN
    else:
        last = u["log"][-1] if u["log"] else None
        if last is not None:
            other = badges.get(last["opp"], 180)
            img.paste(other, (cx + 160, 110), other)
            ctext(d, (cx, 190), f"{last['gf']} - {last['ga']}", 54, TEXT)
            if last["pf"] is not None:
                ctext(d, (cx, 240), f"{last['pf']}-{last['pa']} on penalties", 18, SOFT)
        code = result_code(u)
        chip, colour = {"won": ("You won the Champions League!", GOLD), "final": ("You lost the final", RED), "group": ("Knocked out in the groups", RED)}.get(code, (f"Knocked out in the {STAGES[STAGE_CODES.index(code)] if code in STAGE_CODES else 'tournament'}", RED))
    rrect(d, [cx - 260, 352, cx + 260, 402], 25, fill=CARD, outline=EDGE, width=2)
    ctext(d, (cx, 377), chip, 17, colour)
    d.text((36, 438), "YOUR PATH", font=font(14), fill=SOFT, anchor="lm")
    cell, gap, x = 196, 14, 36
    for index, (title, opp, text, colour) in enumerate(path_cells(u)):
        rrect(d, [x, 462, x + cell, 540], 14, fill=CARD, outline=colour if colour in (GOLD, RED) else EDGE, width=3 if colour in (GOLD, RED) else 2)
        d.text((x + 14, 478), title, font=font(11), fill=GOLD if colour == GOLD else SOFT, anchor="lm")
        if opp is not None:
            badge = badges.get(opp, 34, dim=colour == RED)
            img.paste(badge, (x + 14, 492), badge)
            d.text((x + 58, 509), text, font=font(16), fill=colour, anchor="lm")
        else:
            d.text((x + 14, 509), text, font=font(15), fill=colour, anchor="lm")
        x += cell + gap
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def note_for(u: dict) -> str:
    if u["state"] == "done":
        if u["winner"] == u["me"]:
            return "You won the Champions League!"
        return f"{u['teams'][u['winner']]['name']} won the Champions League"
    if u["out"]:
        return "You are out"
    return f"{STAGES[min(u['stage'], 4)]} is next"


async def logos_for(u: dict) -> dict:
    return await K.load_logos(u)


# ---------------------------------------------------------------------------
# The match
# ---------------------------------------------------------------------------


class UclMatch(S.SeasonMatch):
    """A Season match that is a Champions League game: the result goes into the tournament, a level tie goes to a penalty shootout."""

    def __init__(self, battle, user, images: dict, infos: list, seconds: int, channel, info: dict, s: dict):
        super().__init__(battle, user, images, infos, seconds, channel, info, s)
        self.cost = COST
        self.game = info["game"]

    def title(self) -> str:
        return f"Champions League - {self.game['label']} - vs {self.battle.sides[1].name}"

    def snapshot(self) -> dict:
        snap = super().snapshot()
        snap["heading"] = "CHAMPIONS LEAGUE"
        return snap

    def reward_footer(self) -> str:
        note = ""
        if self.info.get("weather") and self.info["weather"] != "clear":
            note = f" · {S.WEATHER[self.info['weather']][0]} {S.WEATHER[self.info['weather']][1]}"
        if self.info.get("home_note"):
            note += f" · 🏟️ {self.info['home_note']}"
        turns = (self.battle.round_limit or A.SEASON_ROUND_LIMIT) // 2
        coin = settings.currency_name or ""
        return f"Win {GAME_COINS['W']} · Draw {GAME_COINS['D']} · Loss {GAME_COINS['L']} {coin}".strip() + f" · {turns} turns each, then it's a draw{note}"

    async def finish(self):
        if self.finish_started:
            return
        self.finish_started = True
        b = self.battle
        self.done = True
        self.cancel_timer()
        uid = self.info["user_id"]
        run_id = self.info["sid"]
        no = self.game["no"]
        quick = b.result in ("resign", "timeout")
        wiped_them = len(b.sides[1].clubs) - len(b.sides[1].alive_clubs())
        wiped_me = len(b.sides[0].clubs) - len(b.sides[0].alive_clubs())
        if b.draw:
            goals_me = goals_them = min(wiped_them, wiped_me)
        elif b.winner == 0:
            goals_me, goals_them = len(b.sides[1].clubs), wiped_me
        else:
            goals_me, goals_them = wiped_them, len(b.sides[0].clubs)
        pens_me = pens_them = None
        needs = False
        try:
            _player, season = await S.load_season(uid)
            u = season["ucl"]
            needs = bool(u and u["id"] == run_id and shootout_needed(u, goals_me, goals_them))
        except Exception:
            log.exception("Could not check for a Champions League shootout")
        if needs and not quick:
            try:
                pens_me, pens_them = await K.run_shootout(self)
            except Exception:
                log.exception("The Champions League penalty shootout failed")
                pens_me, pens_them = (5, 4) if random.random() < 0.5 else (4, 5)
        elif needs:  # you resigned or ran out of time in a tie that was level: it is lost on penalties
            pens_me, pens_them = 0, 1
        if D.MATCHES.get(uid) is self:
            D.MATCHES.pop(uid, None)
        rng = random.Random()
        result = None
        try:
            result = await S.season_edit(uid, lambda data, p, extra: apply_game(data, run_id, no, (goals_me, goals_them, pens_me, pens_them), rng, quick))
        except Exception:
            log.exception("Could not save a Champions League result")
        self.settled = result is not None
        lines: list = []
        if result is None:
            lines.append("This Champions League run doesn't exist any more, so the result was not saved.")
        else:
            await D.pay_reward(uid, result["coins"], [])
            if result["coins"]:
                lines.append(f"🪙 {CORE.coins_text(result['coins'])}")
            if result["prize"]:
                try:
                    lines += await pay_final_prize(uid, result["prize"], result["family"], self.s, self.channel)
                except Exception:
                    log.exception("Could not pay the Champions League prize")
        res = result["res"] if result else ("W" if goals_me > goals_them else ("D" if goals_me == goals_them else "L"))
        pen_note = f" ({pens_me}-{pens_them} on penalties)" if pens_me is not None else ""
        headline = {"W": "🏆 You win", "D": "🤝 It's a draw", "L": f"😔 {b.sides[1].name} wins"}[res]
        if result is not None and result["done"]:
            headline = "🏆 You are the Champions League winners" if result["prize"] == "won" else headline
        pitch = await asyncio.to_thread(D.render_pitch, self.snapshot(), self.cache)
        progress = ""
        files = [discord.File(io.BytesIO(pitch), filename="pitch.png")]
        embeds: list = []
        again = None
        if result is not None:
            try:
                _p, season = await S.load_season(uid)
                u = season["ucl"]
                if u is not None and u["id"] == run_id:
                    progress = progress_line(u, result)
                    logos = await logos_for(u)
                    card = await asyncio.to_thread(render_tie, u, logos)
                    files.append(discord.File(io.BytesIO(card), filename="champions_tie.png"))
                    embed2 = discord.Embed(color={"W": discord.Color.green(), "D": discord.Color.gold(), "L": discord.Color.red()}[res])
                    embed2.set_image(url="attachment://champions_tie.png")
                    embeds.append(embed2)
                    again = NextGameView(uid, u)
            except Exception:
                log.exception("Could not draw the Champions League picture after a game")
        first = discord.Embed(title=self.title(), description="\n".join([f"**{headline}!** ({goals_me}-{goals_them}{pen_note})", "", *self.log[-2:], *([progress] if progress else [])] + lines)[:4000], color=CORE.GOLD)
        first.set_image(url="attachment://pitch.png")
        embeds.insert(0, first)
        try:
            if self.message is None:
                self.message = await self.channel.send(embeds=embeds, files=files, **({"view": again} if again else {}))
            else:
                await self.message.edit(content=None, embeds=embeds, attachments=files, view=again)
            if again is not None:
                again.message = self.message
        except discord.HTTPException:
            log.exception("Could not show the end of a Champions League game")


def progress_line(u: dict, result: dict) -> str:
    """One line on where the run stands after a game."""
    me = u["me"]
    if result["done"]:
        if result["prize"] == "won":
            return "🌍 **You won the Champions League!**"
        if result["prize"] == "runner":
            return "🌍 **You lost the final: runner-up.**"
        return f"🌍 **You are out of the Champions League** ({STAGES[STAGE_CODES.index(result['out'])] if result['out'] in STAGE_CODES else 'groups'}). The rest has been played: {u['teams'][u['winner']]['name']} won it."
    if result["stage"] == 0:
        place = rank_group(u, group_of(u, me)).index(me)
        if u["md"] >= 6:
            if u["out"]:
                return f"🌍 You finished {ORDINALS[place]} in your group and are out."
            return f"🌍 You finished {ORDINALS[place]} in your group and go through to the Round of 16!"
        return f"🌍 Group stage: {ORDINALS[place]} after {u['md']} of 6 games"
    if result["through"] is True:
        return f"🌍 You go through to the {STAGES[u['stage']]}!" if u["stage"] <= 4 else "🌍 You win!"
    if result["through"] is False:
        return f"🌍 You are out in the {STAGES[result['stage']]}."
    return "🌍 First leg played. The second leg is next."


class NextGameView(discord.ui.View):
    """Under a finished game: play the next one, or look at the groups and the bracket."""

    def __init__(self, user_id: int, u: dict):
        super().__init__(timeout=900)
        self.user_id = user_id
        self.message = None
        game = next_game(u) if u["state"] == "playing" else None
        if game is not None:
            button = discord.ui.Button(label=f"Next: {game['label']}"[:80], emoji="🌍", style=discord.ButtonStyle.success)
            button.callback = self.play_pressed
            self.add_item(button)
        groups = discord.ui.Button(label="Groups", emoji="📊", style=discord.ButtonStyle.secondary)
        groups.callback = self.groups_pressed
        self.add_item(groups)
        if u["stage"] >= 1:
            bracket = discord.ui.Button(label="Bracket", emoji="🏆", style=discord.ButtonStyle.secondary)
            bracket.callback = self.bracket_pressed
            self.add_item(bracket)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your match. Use /{GROUP} matchday to play yours.", ephemeral=True)
            return False
        return True

    async def play_pressed(self, interaction: discord.Interaction):
        await play_next(interaction)

    async def groups_pressed(self, interaction: discord.Interaction):
        await show_groups(interaction)

    async def bracket_pressed(self, interaction: discord.Interaction):
        await show_bracket(interaction)

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------


async def start_blocked(interaction: discord.Interaction, run: dict):
    """/season start while you have a Champions League place or run (the command has already deferred)."""
    uid = interaction.user.id
    if run["state"] == "playing":
        await interaction.followup.send(
            f"You are in the Champions League ({note_for(run)}). Finish it with /{GROUP} matchday, or give it up with /{GROUP} abandon, before you start a new season.", ephemeral=True
        )
        return

    async def yes(inter: discord.Interaction):
        await season_skip(uid, "skipped")
        await inter.response.edit_message(content=f"Champions League skipped. Start your new season with /{S.GROUP} start.", view=None)

    text = (
        "🌍 You're eligible to play the Champions League! Do you want to start a new league anyway? "
        f"You skip the Champions League and **lose its rewards** ({prize_text()})."
    )
    await interaction.followup.send(text, view=S.ConfirmView(uid, yes, text), ephemeral=True)


async def season_skip(uid: int, code: str) -> bool:
    """Drop your Champions League place or run and say so in the history. False when there was nothing to drop."""

    def drop(data, p, extra):
        u = data.get("ucl")
        if u is None or u["state"] == "done":
            return False
        data["ucl"] = None
        set_history(data, code)
        return True

    return await S.season_edit(uid, drop)


async def start_run(uid: int, run_id: str) -> str | None:
    """Make the draw for an invited run. Returns None when it worked, or the reason it didn't."""
    _player, season = await S.load_season(uid)
    u = season["ucl"]
    if u is None or u["id"] != run_id or u["state"] != "invited":
        return "This Champions League place isn't there any more."
    rng = random.Random()
    others = await pick_others(u, TEAMS - len(u["qual"]), rng)
    if others is None:
        return "There aren't enough clubs for the draw yet. Try again after more clubs have been added."
    drawn = build_draw(u, others, rng)

    def save(data, p, extra):
        now = data.get("ucl")
        if now is None or now["id"] != run_id or now["state"] != "invited":
            return False
        data["ucl"] = drawn
        return True

    return None if await S.season_edit(uid, save) else "This Champions League place isn't there any more."


def redraw_price(u: dict) -> int:
    """0 for the first redraw of a run, REDRAW_COST for the second."""
    return 0 if u.get("redraws", 0) == 0 else REDRAW_COST


def can_redraw(u: dict) -> bool:
    """Up to MAX_REDRAWS redraws per run (the first free, the second REDRAW_COST), until the first game is played (nothing played, nothing paid, no weather rolled)."""
    return bool(
        u["state"] == "playing" and u.get("redraws", 0) < MAX_REDRAWS and u["md"] == 0 and u["stage"] == 0 and not u["log"] and u["out"] is None
        and u["weather"] is None and u["coins"] == 0
    )


async def redraw_run(uid: int, run_id: str) -> str | None:
    """Throw the draw away and make a new one (same qualifiers, same run). Returns None when it worked, or the reason it didn't."""
    if uid in D.MATCHES or uid in D.PENDING:
        return "You're in a match right now. Finish it first."
    _player, season = await S.load_season(uid)
    u = season["ucl"]
    if u is None or u["id"] != run_id or u["state"] != "playing":
        return "This Champions League isn't there any more."
    if u.get("redraws", 0) >= MAX_REDRAWS:
        return "You already used both redraws."
    if not can_redraw(u):
        return "You can only redraw before you play your first game."
    price = redraw_price(u)
    used = u.get("redraws", 0)
    rng = random.Random()
    others = await pick_others(u, TEAMS - len(u["qual"]), rng)
    if others is None:
        return "There aren't enough clubs for a new draw."
    drawn = build_draw(u, others, rng)
    drawn["redraws"] = used + 1
    if price and not await CORE.charge_coins(uid, price):
        return f"A second redraw costs {CORE.coins_text(price)} and you don't have enough."

    def save(data, p, extra):
        now = data.get("ucl")
        if now is None or now["id"] != run_id or not can_redraw(now) or now.get("redraws", 0) != used:
            return False
        data["ucl"] = drawn
        return True

    if await S.season_edit(uid, save):
        return None
    if price:  # it didn't go through: the coins come back
        await CORE.pay_coins(uid, price)
    return "You can only redraw before you play your first game, and only twice."


class RedrawConfirmView(discord.ui.View):
    """'Are you sure?' for a redraw (it can't be undone; the second one costs coins)."""

    def __init__(self, user_id: int, run_id: str, parent=None):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.run_id = run_id
        self.parent = parent  # the groups message that has the Redraw button

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your Champions League.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes, redraw", emoji="🔄", style=discord.ButtonStyle.danger)
    async def yes_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="🔄 Making a new draw...", view=None)
        problem = await redraw_run(self.user_id, self.run_id)
        if problem:
            await interaction.edit_original_response(content=problem)
            return
        _p, season = await S.load_season(self.user_id)
        used = season["ucl"]["redraws"]
        paid = f" {CORE.coins_text(REDRAW_COST)} taken." if used == 2 else ""
        await interaction.edit_original_response(content="🔄 Done! Here is your new draw. " + ("That was your last redraw." + paid if used >= MAX_REDRAWS else "You can still redraw once more for " + CORE.coins_text(REDRAW_COST) + " with /champions groups."))
        if self.parent is not None:  # the old picture can't be redrawn again
            try:
                await self.parent.edit(view=None)
            except discord.HTTPException:
                pass
        _player, season = await S.load_season(self.user_id)
        u = season["ucl"]
        logos = await logos_for(u)
        data = await asyncio.to_thread(render_groups, u, logos, "The new draw")
        embed = discord.Embed(title="🔄 The new draw", description=f"You are in **Group {chr(65 + group_of(u, u['me']))}**. This is your draw now.", color=CORE.GOLD)
        embed.set_image(url="attachment://groups.png")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename="groups.png"))

    @discord.ui.button(label="Keep this draw", style=discord.ButtonStyle.secondary)
    async def no_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="👍 Kept. Nothing changed and nothing was taken.", view=None)


class RedrawView(discord.ui.View):
    """Under /champions groups until the first game is played: one free redraw of the whole draw."""

    def __init__(self, user_id: int, run_id: str, price: int = 0):
        super().__init__(timeout=900)
        self.user_id = user_id
        self.run_id = run_id
        self.message = None
        self.redraw_button.label = "Redraw (free)" if not price else f"Redraw ({CORE.coins_text(REDRAW_COST)})"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your Champions League.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Redraw (free)", emoji="🔄", style=discord.ButtonStyle.primary)
    async def redraw_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        _player, season = await S.load_season(self.user_id)
        u = season["ucl"]
        if u is None or u["id"] != self.run_id or not can_redraw(u):
            await interaction.response.send_message("You can only redraw before you play your first game, and only twice per run.", ephemeral=True)
            return
        price = redraw_price(u)
        balance = int(_player.money)
        if price:
            cost = f"This is your **second** redraw, so it costs **{CORE.coins_text(price)}** (you have {CORE.coins_text(balance)}). It's the last one."
        else:
            cost = f"This one is **free**. You can do one more after it for {CORE.coins_text(REDRAW_COST)}."
        await interaction.response.send_message(
            f"🔄 **Redraw the whole draw?**\n{cost}\nThe new draw replaces this one, and you can't go back to it.",
            view=RedrawConfirmView(self.user_id, self.run_id, self.message),
            ephemeral=True,
        )


class InviteView(discord.ui.View):
    """The first time: play the Champions League (the draw is made) or skip it."""

    def __init__(self, user_id: int, run_id: str):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.run_id = run_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your Champions League.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Play the Champions League", emoji="🌍", style=discord.ButtonStyle.success)
    async def play_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="🌍 Making the draw...", view=None)
        problem = await start_run(self.user_id, self.run_id)
        if problem:
            await interaction.edit_original_response(content=problem)
            return
        _player, season = await S.load_season(self.user_id)
        u = season["ucl"]
        logos = await logos_for(u)
        data = await asyncio.to_thread(render_groups, u, logos, "The draw")
        embed = discord.Embed(
            title="🌍 The Champions League draw",
            description=f"32 clubs, 8 groups. You are in **Group {chr(65 + group_of(u, u['me']))}**: six games, home and away, and the top two go through. Every game costs {COST} {S.ENERGY_EMOJI}.\n{prize_text()}",
            color=CORE.GOLD,
        )
        embed.set_image(url="attachment://groups.png")
        view = NextGameView(self.user_id, u)
        await interaction.edit_original_response(content=None, embed=embed, attachments=[discord.File(io.BytesIO(data), filename="groups.png")], view=view)
        view.message = await interaction.original_response()

    @discord.ui.button(label="Skip it (lose the rewards)", style=discord.ButtonStyle.danger)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await season_skip(self.user_id, "skipped")
        await interaction.response.edit_message(content="Champions League skipped. You can start a new season now.", view=None)


async def play_next(interaction: discord.Interaction):
    """/champions matchday and the Next game button: check everything, then set up the match like a Season one."""
    s = await S.load_settings()
    uid = interaction.user.id

    async def reply(text: str, **kwargs):
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True, **kwargs)
        else:
            await interaction.response.send_message(text, ephemeral=True, **kwargs)

    if not s["enabled"]:
        await reply("Season is switched off right now.")
        return
    running = D.MATCHES.get(uid)
    stuck_note = ""
    if isinstance(running, S.SeasonMatch) and running.stuck():
        await running.cancel(stuck=True)
        stuck_note = "Your last match looked stuck, so it was cancelled and your energy was given back.\n\n"
    if uid in D.MATCHES:
        await reply("You're in a match right now. Finish it first.")
        return
    if uid in D.PENDING:
        await reply("You are already setting up a match.")
        return
    _player, season = await S.load_season(uid)
    u = season["ucl"]
    if u is None:
        await reply("You aren't in the Champions League. Finish a season in the top 5 (or win the Season cup) to qualify.")
        return
    if u["state"] == "invited":
        await reply(f"🌍 **You qualified for the Champions League!** 32 clubs, 8 groups, {MAX_GAMES} games at most, {COST} {S.ENERGY_EMOJI} a game.\n{prize_text()}\nPlay it, or skip it?", view=InviteView(uid, u["id"]))
        return
    if u["state"] == "done":
        await reply(f"Your Champions League is over ({note_for(u)}). Qualify again by finishing a season in the top 5 or winning the cup.")
        return
    D.PENDING.add(uid)
    state = {"handed": False}
    try:
        await S.open_matchday(interaction, s, uid, stuck_note, state, ucl=True)
    finally:
        if not state["handed"]:
            D.PENDING.discard(uid)
            S.PICKS.pop(uid, None)


async def _load_run(interaction: discord.Interaction, ephemeral: bool):
    await interaction.response.defer(ephemeral=ephemeral)
    _player, season = await S.load_season(interaction.user.id)
    u = season["ucl"]
    if u is None or u["state"] == "invited":
        text = "You aren't in the Champions League yet. Finish a season in the top 5 (or win the Season cup) to qualify." if u is None else f"You qualified! Start it with /{GROUP} matchday."
        await interaction.followup.send(text, ephemeral=True)
        return None
    return u


async def show_groups(interaction: discord.Interaction):
    u = await _load_run(interaction, False)
    if u is None:
        return
    logos = await logos_for(u)
    data = await asyncio.to_thread(render_groups, u, logos, note_for(u))
    embed = discord.Embed(description=f"You are in **Group {chr(65 + group_of(u, u['me']))}**.", color=CORE.GOLD)
    embed.set_image(url="attachment://groups.png")
    if can_redraw(u):
        embed.set_footer(text="You haven't played yet, so you can redraw once for free." if not redraw_price(u) else f"You haven't played yet, so you can redraw once more for {CORE.coins_text(REDRAW_COST)}.")
        view = RedrawView(interaction.user.id, u["id"], redraw_price(u))
        view.message = await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename="groups.png"), view=view, wait=True)
        return
    await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename="groups.png"))


async def show_bracket(interaction: discord.Interaction):
    u = await _load_run(interaction, False)
    if u is None:
        return
    if u["stage"] == 0:
        await interaction.followup.send(f"The knockouts start after the group stage. See the groups with /{GROUP} groups.", ephemeral=True)
        return
    logos = await logos_for(u)
    data = await asyncio.to_thread(render_bracket, u, logos, note_for(u))
    embed = discord.Embed(color=CORE.GOLD)
    embed.set_image(url="attachment://bracket.png")
    embed.set_footer(text=prize_text())
    await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename="bracket.png"))


async def show_tie(interaction: discord.Interaction):
    u = await _load_run(interaction, True)
    if u is None:
        return
    logos = await logos_for(u)
    data = await asyncio.to_thread(render_tie, u, logos)
    game = next_game(u)
    text = f"**{game['label']}** against **{game['team']['name']}** ({D.DIFF_NAME[game['team']['diff']]}). {game['note']}".strip() if game else note_for(u)
    embed = discord.Embed(description=text, color=CORE.GOLD)
    embed.set_image(url="attachment://champions_tie.png")
    embed.set_footer(text=prize_text())
    await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename="champions_tie.png"), ephemeral=True)


class ChampionsCog(commands.GroupCog, name=GROUP):
    """The Champions League."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="matchday", description="Play your next Champions League game (costs 5 Season energy)")
    async def matchday(self, interaction: discord.Interaction):
        await play_next(interaction)

    @app_commands.command(name="groups", description="The eight Champions League groups with every club logo")
    async def groups(self, interaction: discord.Interaction):
        await show_groups(interaction)

    @app_commands.command(name="bracket", description="The Champions League knockout rounds")
    async def bracket(self, interaction: discord.Interaction):
        await show_bracket(interaction)

    @app_commands.command(name="tie", description="Your next Champions League game and your path so far")
    async def tie(self, interaction: discord.Interaction):
        await show_tie(interaction)

    @app_commands.command(name="abandon", description="Give up your Champions League place or run (no rewards)")
    async def abandon(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if uid in D.MATCHES:
            await interaction.response.send_message("You're in a match right now. Finish it first.", ephemeral=True)
            return
        _player, season = await S.load_season(uid)
        u = season["ucl"]
        if u is None or u["state"] == "done":
            await interaction.response.send_message("You don't have a Champions League place or run to give up.", ephemeral=True)
            return

        async def yes(inter: discord.Interaction):
            if uid in S.PICKS:
                await S.cancel_pick(uid, "This match was cancelled because you gave up the Champions League. Nothing was charged.")
            await season_skip(uid, "abandoned")
            await inter.response.edit_message(content=f"Champions League given up. You can start a new season with /{S.GROUP} start.", view=None)

        text = "Give up your Champions League? You get **no rewards** and the run is lost."
        await interaction.response.send_message(text, view=S.ConfirmView(uid, yes, text), ephemeral=True)


async def setup(bot):
    await bot.add_cog(ChampionsCog(bot))
