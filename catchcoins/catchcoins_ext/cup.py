"""The Season cup: a 32-team knockout played between the league matchdays.

This file sits next to season.py and is loaded by it (when a season has a cup). It reaches the rest of the Clubs Dex through CORE.

How it works
- A season that starts gets a cup (the admin panel can switch that off). 32 teams: every club of your league (you and the opponents, with their
  league difficulty) and random non-legacy clubs of the same family that aren't in your league (easy bots) to make it 32. The draw is random.
- Five rounds: Preliminary, Round of 16, Quarter-final, Semi-final, Final. Each round is played after a set matchday (38-matchday season: 6, 13, 20, 27, 34).
  When the matchday is reached, your next /season matchday is the cup tie. The other ties of the round are simulated when you have played yours.
- A cup match is a normal Season match (no home advantage, no injuries, the weather still applies). If nobody is wiped out in time it is a draw and
  a penalty shootout decides it. Goals in the bracket are the clubs a side wiped out (3 for a win).
- Once you are out the later rounds are simulated as the matchdays go by, so the whole cup always finishes within the season.
- Prizes (admin panel): a round win pays coins and club packs, the cup pays coins, an attack chest plus and a prismatic pack (instead of the round prize),
  a loss pays a few coins.
- Seasons that were already running when the cup came in don't have one.
"""

import asyncio
import io
import logging
import random
import time

import discord
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from catchcoins.models import Club
from settings.models import settings

CORE = globals()["CORE"]  # put in by the main file before this file runs
S = CORE.load_sibling("season")
D = S.D
A = S.A
log = logging.getLogger("catchcoins")

OLD_WEIGHT = 2.0  # the oldest club is this many times as likely as the newest to be picked for the cup
TEAMS = 32
ROUNDS = ("Preliminary round", "Round of 16", "Quarter-final", "Semi-final", "Final")
ROUND_LABELS = ("Preliminary", "Round of 16", "Quarter-final", "Semi-final", "Final")
TIES = (16, 8, 4, 2, 1)  # ties in each round
SLOT_SHARES = (6, 13, 20, 27, 34)  # matchdays of a 38-matchday season after which each round is played (other sizes scale)
PEN_KICKS = 5  # kicks each before sudden death
PEN_SCORE_CHANCE = 0.9  # a shot the keeper didn't dive for goes in this often
PEN_SECONDS = 45  # time to pick a direction (then it is picked for you)
PEN_PAUSE = 2  # a short pause after the last kick so the result can be read
SHOOT_WORDS = ("left", "the middle", "right")

BG = (32, 33, 41)
CARD = (43, 46, 56)
TEXT = (242, 242, 247)
SOFT = (158, 164, 184)
GOLD = (247, 199, 64)
GREEN = (77, 191, 115)
RED = (217, 77, 77)
LINE = (70, 74, 90)
EDGE = (58, 62, 76)
HOLE = (90, 95, 112)


# ---------------------------------------------------------------------------
# The cup itself: making it, the rounds, the simulated ties
# ---------------------------------------------------------------------------


def slots_for(total: int) -> list:
    """The matchday after which each round is played (always rising, never the last matchday)."""
    slots: list = []
    for share in SLOT_SHARES:
        day = max(1, min(total - 1, round(total * share / 38)))
        if slots and day <= slots[-1]:
            day = slots[-1] + 1
        slots.append(day)
    return slots


def blank_tie(a=None, b=None) -> dict:
    return {"a": a, "b": b, "sa": None, "sb": None, "pa": None, "pb": None, "w": None}


def build_cup(entries: list, total: int, rng) -> dict:
    """A cup from 32 team entries (exactly one with lg == 0, you). The Preliminary round is a seeded draw: every outside club (lg None) is paired
    with a league club (you included), the league clubs left over are paired with each other, and the 16 ties are then shuffled across the bracket."""
    teams = [dict(t) for t in entries]
    league = [t for t in teams if t.get("lg") is not None]
    outside = [t for t in teams if t.get("lg") is None]
    if len(outside) <= len(league) and (len(league) - len(outside)) % 2 == 0:
        rng.shuffle(league)
        rng.shuffle(outside)
        pairs = [[league[i], outside[i]] for i in range(len(outside))]
        rest = league[len(outside):]
        pairs += [[rest[i], rest[i + 1]] for i in range(0, len(rest), 2)]
        rng.shuffle(pairs)
        for pair in pairs:
            rng.shuffle(pair)
        teams = [t for pair in pairs for t in pair]
    else:
        rng.shuffle(teams)
    me = next(i for i, t in enumerate(teams) if t.get("lg") == 0)
    ties = [[blank_tie(2 * i, 2 * i + 1) for i in range(TIES[0])]] + [[blank_tie() for _ in range(n)] for n in TIES[1:]]
    return {"teams": teams, "me": me, "ties": ties, "slots": slots_for(total), "round": 0, "out": None, "winner": None, "weather": None}


def older_first(pool: list, count: int, rng) -> list:
    """`count` clubs from the pool without repeats. Clubs added earlier (a lower id: your top divisions) are somewhat more likely: the oldest weigh
    OLD_WEIGHT times the newest, on a smooth slope, so every club can still be picked."""
    ordered = sorted(pool, key=lambda c: c.pk)
    n = len(ordered)
    keyed = []
    for rank, club in enumerate(ordered):
        weight = 1.0 + (OLD_WEIGHT - 1.0) * (1 - rank / max(1, n - 1))
        keyed.append((rng.random() ** (1.0 / weight), club))  # weighted draw without replacement
    keyed.sort(key=lambda kc: -kc[0])
    return [club for _, club in keyed[:count]]


async def make_cup(cur: dict, squad: list, s: dict, rng=None) -> dict | None:
    """The cup of a season that is about to start. `squad` = your Season club ids (the first one is your logo). None when the cup is switched off
    or the family has too few clubs to fill it."""
    if not s.get("cup_enabled", True):
        return None
    rng = rng or random.Random()
    league = [
        {"club": t["club"], "name": t["name"], "diff": t["diff"], "legacy": bool(t.get("legacy")), "lg": i + 1, "rate": None}
        for i, t in enumerate(cur["teams"])
    ]
    need = TEAMS - len(league) - 1
    if need < 0:
        return None
    first_club = squad[0]
    taken = {t["club"] for t in league} | set(squad)
    pool = [c for c in await S.family_clubs(cur["family"]) if not c.is_legacy and c.pk not in taken]
    if len(pool) < need:
        return None
    outsiders = [
        {"club": c.pk, "name": c.name, "diff": "easy", "legacy": False, "lg": None, "rate": round(S.TIER_RATING["easy"] + rng.gauss(0, S.RATING_SPREAD), 1)}
        for c in older_first(pool, need, rng)
    ]
    me = {"club": first_club, "name": "You", "diff": None, "legacy": False, "lg": 0, "rate": None}
    return build_cup([me] + league + outsiders, S.matchdays_for(S.size_of(cur)), rng)


def clean_cup(raw) -> dict | None:
    """A saved cup, or None when it isn't a complete one."""
    if not isinstance(raw, dict):
        return None
    teams_raw, ties_raw, slots = raw.get("teams"), raw.get("ties"), raw.get("slots")
    if not isinstance(teams_raw, list) or len(teams_raw) != TEAMS or not isinstance(ties_raw, list) or [len(r) if isinstance(r, list) else -1 for r in ties_raw] != list(TIES):
        return None
    if not (isinstance(slots, list) and len(slots) == 5 and all(isinstance(v, int) and not isinstance(v, bool) for v in slots)):
        return None
    teams = []
    for t in teams_raw:
        if not isinstance(t, dict):
            return None
        club = t.get("club")
        lg = t.get("lg")
        rate = t.get("rate")
        teams.append(
            {
                "club": club if isinstance(club, int) and not isinstance(club, bool) else None,
                "name": str(t.get("name") or "?")[:100],
                "diff": t.get("diff") if t.get("diff") in S.DIFFICULTIES else None,
                "legacy": bool(t.get("legacy")),
                "lg": lg if isinstance(lg, int) and not isinstance(lg, bool) and 0 <= lg < 30 else None,
                "rate": float(rate) if isinstance(rate, (int, float)) and not isinstance(rate, bool) else None,
            }
        )
    me = raw.get("me")
    if not isinstance(me, int) or isinstance(me, bool) or not 0 <= me < TEAMS or teams[me]["lg"] != 0:
        return None
    index = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < TEAMS else None
    count = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 100 else None
    ties = []
    for round_ties in ties_raw:
        cleaned = []
        for t in round_ties:
            if not isinstance(t, dict):
                return None
            cleaned.append({"a": index(t.get("a")), "b": index(t.get("b")), "sa": count(t.get("sa")), "sb": count(t.get("sb")), "pa": count(t.get("pa")), "pb": count(t.get("pb")), "w": index(t.get("w"))})
        ties.append(cleaned)
    rnd, out, winner = raw.get("round"), raw.get("out"), raw.get("winner")
    if not isinstance(rnd, int) or isinstance(rnd, bool) or not 0 <= rnd <= 5:
        return None
    out = out if isinstance(out, int) and not isinstance(out, bool) and 0 <= out <= 4 else None
    weather = raw.get("weather")
    weather = {"round": weather["round"], "kind": weather["kind"]} if isinstance(weather, dict) and isinstance(weather.get("round"), int) and weather.get("kind") in S.WEATHER else None
    return {"teams": teams, "me": me, "ties": ties, "slots": list(slots), "round": rnd, "out": out, "winner": index(winner), "weather": weather}


def due(cur: dict) -> int | None:
    """The round you have to play next (its matchday has come and you are still in the cup), or None."""
    cup = cur.get("cup")
    if not cup or cup["out"] is not None or cup["round"] >= 5:
        return None
    return cup["round"] if cur["day"] >= cup["slots"][cup["round"]] else None


def my_tie(cup: dict, rnd: int) -> dict | None:
    me = cup["me"]
    return next((t for t in cup["ties"][rnd] if me in (t["a"], t["b"])), None)


def opponent_of(cup: dict, rnd: int) -> int | None:
    tie = my_tie(cup, rnd)
    if tie is None:
        return None
    other = tie["b"] if tie["a"] == cup["me"] else tie["a"]
    return other


def strength(cur: dict, cup: dict, idx: int) -> float:
    team = cup["teams"][idx]
    lg = team.get("lg")
    if lg and cur.get("rates") and cur.get("form"):
        return S.strength_of(cur, lg)
    if team.get("rate") is not None:
        return float(team["rate"])
    return float(S.TIER_RATING.get(team.get("diff") or "easy", S.TIER_RATING["easy"]))


def sim_tie(cur: dict, cup: dict, a: int, b: int, rng) -> tuple:
    """(goals a, goals b, penalties a, penalties b, winner) of a tie nobody plays: on neutral ground, from the two strengths."""
    strength_a, strength_b = strength(cur, cup, a), strength(cur, cup, b)
    result = S.sim_result(strength_a - S.SIM_HOME, strength_b, rng)
    if result == "D":
        goals = rng.choice((0, 0, 1, 1, 1, 2, 2, 3))
        a_wins = rng.random() < 1 / (1 + 10 ** (-(strength_a - strength_b) / 400))
        high, low = rng.choice(((5, 4), (4, 3), (3, 2), (4, 2), (5, 3), (3, 1)))
        return goals, goals, (high if a_wins else low), (low if a_wins else high), (a if a_wins else b)
    won = rng.choices((1, 2, 3), (4, 4, 2))[0]
    lost = rng.randrange(0, won)
    return (won, lost, None, None, a) if result == "A" else (lost, won, None, None, b)


def play_round(cur: dict, cup: dict, rng, mine: tuple | None = None):
    """Finish the current round: simulate every tie but yours. `mine` = (your goals, their goals, your penalties, their penalties) when you played your tie.
    Puts the winners into the next round, and marks you out if you lost."""
    rnd = cup["round"]
    me = cup["me"]
    for tie in cup["ties"][rnd]:
        if tie["w"] is not None:
            continue
        a, b = tie["a"], tie["b"]
        if me in (a, b) and cup["out"] is None:
            if mine is None:
                return  # your tie hasn't been played, so the round can't finish
            mine_goals, their_goals, mine_pens, their_pens = mine
            you_win = mine_goals > their_goals or (mine_goals == their_goals and (mine_pens or 0) > (their_pens or 0))
            if a == me:
                tie["sa"], tie["sb"], tie["pa"], tie["pb"] = mine_goals, their_goals, mine_pens, their_pens
            else:
                tie["sa"], tie["sb"], tie["pa"], tie["pb"] = their_goals, mine_goals, their_pens, mine_pens
            other = b if a == me else a
            tie["w"] = me if you_win else other
            if not you_win:
                cup["out"] = rnd
        else:
            tie["sa"], tie["sb"], tie["pa"], tie["pb"], tie["w"] = sim_tie(cur, cup, a, b, rng)
    winners = [t["w"] for t in cup["ties"][rnd]]
    if rnd < 4:
        for i, tie in enumerate(cup["ties"][rnd + 1]):
            tie["a"], tie["b"] = winners[2 * i], winners[2 * i + 1]
    else:
        cup["winner"] = winners[0]
    cup["round"] = rnd + 1


def catch_up(cur: dict, rng):
    """Once you are out of the cup, play its rounds as their matchdays come."""
    cup = cur.get("cup")
    while cup and cup["round"] < 5 and cup["out"] is not None and cur["day"] >= cup["slots"][cup["round"]]:
        play_round(cur, cup, rng)


def prepare_round(data: dict, sid: str, rnd: int, s: dict, rng) -> str | None:
    """Fix the weather of a cup round the first time it is opened (so opening the pick screen again gives the same one). Returns the weather,
    or None when this isn't the season or round that was asked for (runs inside season_edit)."""
    cur = data["current"]
    if cur is None or cur["id"] != sid or not cur.get("cup"):
        return None
    cup = cur["cup"]
    if cup["round"] != rnd or cup["out"] is not None:
        return None
    weather = cup.get("weather")
    if not (isinstance(weather, dict) and weather.get("round") == rnd):
        kind = S.roll_weather(cup["slots"][rnd], S.matchdays_for(S.size_of(cur)), rng) if s["weather_enabled"] else "clear"
        cup["weather"] = {"round": rnd, "kind": kind}
    return cup["weather"]["kind"]


def result_code(cup: dict | None) -> str | None:
    """How the cup went for you, for the history ('won', or the round you went out in), None for a season without one."""
    if not cup:
        return None
    if cup["winner"] == cup["me"]:
        return "won"
    if cup["out"] is not None:
        return ["r32", "r16", "qf", "sf", "final"][cup["out"]]
    return None


RESULT_TEXT = {"won": "🏆 Won the cup", "r32": "Out in the Preliminary round", "r16": "Out in the Round of 16", "qf": "Out in the Quarter-final", "sf": "Out in the Semi-final", "final": "🥈 Lost the final"}


def result_text(cup: dict | None) -> str | None:
    code = result_code(cup)
    return RESULT_TEXT.get(code) if code else None


def pen_text(own, other) -> str:
    return f" ({own}-{other} on penalties)" if own is not None and other is not None else ""


def next_text(cur: dict) -> str | None:
    """'Cup, Round of 16: Napoli (Extreme)' when the next thing you play is a cup tie."""
    rnd = due(cur)
    if rnd is None:
        return None
    opp = opponent_of(cur["cup"], rnd)
    if opp is None:
        return f"Cup, {ROUNDS[rnd]}"
    team = cur["cup"]["teams"][opp]
    return f"Cup, {ROUNDS[rnd]}: {team['name']} ({D.DIFF_NAME[team['diff'] or 'easy']})"


def header_note(cur: dict) -> str:
    cup = cur["cup"]
    if cup["winner"] is not None:
        return "You won the cup!" if cup["winner"] == cup["me"] else f"{cup['teams'][cup['winner']]['name']} won the cup"
    if cup["out"] is not None:
        return f"You are out ({ROUND_LABELS[cup['out']]}). The rest is played as the season goes on"
    rnd = cup["round"]
    return f"{ROUNDS[rnd]} is next, played after matchday {cup['slots'][rnd]}"


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------

_FONTS: dict = {}


def font(size: int):
    if size not in _FONTS:
        for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"):
            try:
                _FONTS[size] = ImageFont.truetype(path, size)
                break
            except OSError:
                continue
        else:
            _FONTS[size] = CORE.get_font(size)
    return _FONTS[size]


async def load_logos(cup: dict) -> dict:
    """team index -> its club picture (an RGBA image cut to the logo), for the clubs whose picture can be read."""
    ids = {t["club"] for t in cup["teams"] if t.get("club")}
    clubs = {c.pk: c async for c in Club.objects.filter(pk__in=ids)}

    def read() -> dict:
        out: dict = {}
        for idx, team in enumerate(cup["teams"]):
            club = clubs.get(team.get("club"))
            if club is None:
                continue
            try:
                image = Image.open(io.BytesIO(CORE.read_image(club))).convert("RGBA")
                box = image.getchannel("A").getbbox()
                if box:
                    image = image.crop(box)
                image.thumbnail((256, 256), Image.LANCZOS)
                out[idx] = image
            except Exception:
                log.warning("Could not read a cup club picture", exc_info=True)
        return out

    return await asyncio.to_thread(read)


def is_dark(image: Image.Image) -> bool:
    pixels = [(r * 0.3 + g * 0.59 + b * 0.11) for r, g, b, a in image.resize((48, 48)).getdata() if a > 128]
    return bool(pixels) and sum(pixels) / len(pixels) < 70


class Badges:
    """A club logo at a size with no plate behind it: dark logos get a thin light outline, yours a gold one, knocked-out clubs fade."""

    def __init__(self, logos: dict):
        self.logos = logos
        self.cache: dict = {}
        self.dark: dict = {}

    def get(self, idx: int | None, size: int, you: bool = False, dim: bool = False) -> Image.Image | None:
        if idx is None:
            return None
        logo = self.logos.get(idx)
        key = (idx, size, you, dim)
        if key in self.cache:
            return self.cache[key]
        box = size * 3
        if logo is None:  # no picture: a plain grey disc
            tile = Image.new("RGBA", (box, box), (0, 0, 0, 0))
            ImageDraw.Draw(tile).ellipse([box * 0.1, box * 0.1, box * 0.9, box * 0.9], fill=(96, 102, 124, 255))
            tile = tile.resize((size, size), Image.LANCZOS)
        else:
            lg = logo.copy()
            pad = int(box * 0.08)
            lg.thumbnail((box - 2 * pad, box - 2 * pad), Image.LANCZOS)
            tile = Image.new("RGBA", (box, box), (0, 0, 0, 0))
            ox, oy = (box - lg.width) // 2, (box - lg.height) // 2
            if idx not in self.dark:
                self.dark[idx] = is_dark(logo)
            colour = GOLD if you else ((236, 238, 244) if self.dark[idx] else None)
            if colour:
                alpha = Image.new("L", (box, box), 0)
                alpha.paste(lg.getchannel("A"), (ox, oy))
                alpha = alpha.filter(ImageFilter.MaxFilter(max(3, box // 22) * 2 + 1)).filter(ImageFilter.GaussianBlur(1.2))
                halo = Image.new("RGBA", (box, box), colour + (255,))
                halo.putalpha(alpha)
                tile.alpha_composite(halo)
            tile.alpha_composite(lg, (ox, oy))
            tile = tile.resize((size, size), Image.LANCZOS)
        if dim:
            tile.putalpha(tile.getchannel("A").point(lambda v: int(v * 0.35)))
        self.cache[key] = tile
        return tile


def rrect(d, box, radius, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, radius, fill=fill, outline=outline, width=width)


def ctext(d, xy, text, size, fill):
    d.text(xy, text, font=font(size), fill=fill, anchor="mm")


def draw_trophy(d, cx: int, cy: int):
    gold, dark = (247, 199, 64), (205, 160, 40)
    d.ellipse([cx - 150, cy - 120, cx + 150, cy + 120], fill=(36, 37, 46))
    d.polygon([(cx - 48, cy - 70), (cx + 48, cy - 70), (cx + 40, cy - 10), (cx + 18, cy + 14), (cx - 18, cy + 14), (cx - 40, cy - 10)], fill=gold)
    d.arc([cx - 76, cy - 62, cx - 34, cy - 14], 90, 270, fill=gold, width=8)
    d.arc([cx + 34, cy - 62, cx + 76, cy - 14], -90, 90, fill=gold, width=8)
    d.rectangle([cx - 8, cy + 12, cx + 8, cy + 44], fill=dark)
    d.polygon([(cx - 34, cy + 44), (cx + 34, cy + 44), (cx + 42, cy + 66), (cx - 42, cy + 66)], fill=gold)
    d.polygon([(cx - 34, cy + 66), (cx + 34, cy + 66), (cx + 34, cy + 76), (cx - 34, cy + 76)], fill=dark)
    ctext(d, (cx, cy - 34), "*", 46, (255, 236, 170))


def score_text(score, pens) -> str:
    if score is None:
        return ""
    return f"{score} ({pens})" if pens is not None else str(score)


def render_bracket(cup: dict, logos: dict, note: str, prize: str) -> bytes:
    """The whole cup: 16 clubs on each side, narrowing to the final in the middle. Runs in a thread."""
    badges = Badges(logos)
    width, height = 1600, 1000
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 84], fill=(24, 25, 32))
    d.text((40, 42), "SEASON CUP", font=font(34), fill=TEXT, anchor="lm")
    d.text((width - 40, 42), note, font=font(18), fill=SOFT, anchor="rm")
    colw, cardw, cardh, logo = 172, 140, 98, 44
    top = 120
    avail = height - top - 40
    me, ties = cup["me"], cup["ties"]
    pos: dict = {}
    for side in "LR":
        for rnd in range(4):
            half = len(ties[rnd]) // 2
            ids = list(range(0, half)) if side == "L" else list(range(half, len(ties[rnd])))
            x = 28 + rnd * colw if side == "L" else width - 28 - cardw - rnd * colw
            for k, ti in enumerate(ids):
                pos[(rnd, ti)] = (x, top + avail / len(ids) * k + avail / len(ids) / 2, side)
    fcx, fw, fh = width // 2, 200, 130
    pos[(4, 0)] = (fcx - fw // 2, top + avail / 2 + 120, "C")

    def link(rnd, ti, colour, w):
        x, y, side = pos[(rnd, ti)]
        x2, y2, side2 = pos[(rnd + 1, ti // 2)]
        if side2 == "C":
            start = (x + cardw, y) if side == "L" else (x, y)
            stop = (x2, y2) if side == "L" else (x2 + fw, y2)
            elbow = start[0] + (28 if side == "L" else -28)
            points = [start, (elbow, start[1]), (elbow, y2), stop]
        else:
            start = (x + cardw, y) if side == "L" else (x, y)
            stop = (x2, y2) if side == "L" else (x2 + cardw, y2)
            mid = (start[0] + stop[0]) / 2
            points = [start, (mid, start[1]), (mid, stop[1]), stop]
        d.line(points, fill=colour, width=w, joint="curve")

    for rnd in range(4):
        for ti in range(len(ties[rnd])):
            link(rnd, ti, LINE, 3)
    for rnd in range(4):
        for ti, tie in enumerate(ties[rnd]):
            if me in (tie["a"], tie["b"]) and tie["w"] == me:
                link(rnd, ti, GOLD, 4)

    def tie_card(tie, x, y, w, h):
        mine = me in (tie["a"], tie["b"])
        x0, y0 = int(x), int(y - h / 2)
        rrect(d, [x0, y0, x0 + w, y0 + h], 12, fill=CARD, outline=GOLD if mine else EDGE, width=3 if mine else 2)
        for row, (idx, score, pens) in enumerate(((tie["a"], tie["sa"], tie["pa"]), (tie["b"], tie["sb"], tie["pb"]))):
            ry = y0 + h * (0.25 + 0.5 * row)
            if idx is None:
                d.ellipse([x0 + 12, ry - logo / 2 + 2, x0 + 8 + logo, ry + logo / 2 - 2], outline=LINE, width=2)
                ctext(d, (x0 + 10 + logo / 2, ry), "?", 16, HOLE)
                continue
            lost = tie["w"] is not None and tie["w"] != idx
            badge = badges.get(idx, logo, you=idx == me, dim=lost)
            img.paste(badge, (x0 + 10, int(ry - logo / 2)), badge)
            if score is not None:
                d.text((x0 + w - 14, ry), score_text(score, pens), font=font(20 if pens is None else 16), fill=SOFT if lost else TEXT, anchor="rm")

    for (rnd, ti), (x, y, side) in pos.items():
        if rnd < 4:
            tie_card(ties[rnd][ti], x, y, cardw, cardh)
    names = ("PRELIMINARY", "ROUND OF 16", "QUARTER-FINAL", "SEMI-FINAL")
    for side in "LR":
        for rnd in range(4):
            x = (28 + rnd * colw if side == "L" else width - 28 - cardw - rnd * colw) + cardw / 2
            ctext(d, (x, 100), names[rnd], 13, GOLD if rnd == cup["round"] else SOFT)
    ctext(d, (fcx, 100), "FINAL", 13, GOLD if cup["round"] == 4 else SOFT)
    draw_trophy(d, fcx, top + avail // 2 - 120)
    fx, fy, _ = pos[(4, 0)]
    tie_card(ties[4][0], fx, fy, fw, fh)
    ctext(d, (fcx, int(fy + fh / 2 + 18)), prize, 12, SOFT)
    d.ellipse([40, height - 34, 58, height - 16], outline=GOLD, width=3)
    d.text((68, height - 25), "You", font=font(14), fill=SOFT, anchor="lm")
    d.text((120, height - 25), "Faded logo = knocked out        (5) = penalty shootout score", font=font(14), fill=SOFT, anchor="lm")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def render_tie(cup: dict, logos: dict, cur: dict) -> bytes:
    """Your own cup tie (the next one, or where you went out) and your path through the rounds. Runs in a thread."""
    badges = Badges(logos)
    me = cup["me"]
    width, height = 1100, 560
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    won = cup["winner"] == me
    out = cup["out"]
    shown = 4 if won else (out if out is not None else min(cup["round"], 4))
    tie = my_tie(cup, shown)
    opp = opponent_of(cup, shown)
    d.rectangle([0, 0, width, 76], fill=(24, 25, 32))
    d.text((36, 38), "YOUR CUP TIE", font=font(30), fill=TEXT, anchor="lm")
    slot = cup["slots"][shown]
    d.text((width - 36, 38), f"{ROUNDS[shown]}  -  played after matchday {slot}", font=font(18), fill=SOFT, anchor="rm")
    cx = width // 2
    mine_badge = badges.get(me, 180, you=True)
    img.paste(mine_badge, (cx - 340, 110), mine_badge)
    if opp is not None:
        other = badges.get(opp, 180)
        img.paste(other, (cx + 160, 110), other)
    played = tie is not None and tie["w"] is not None
    if played:
        mine_goals, their_goals = (tie["sa"], tie["sb"]) if tie["a"] == me else (tie["sb"], tie["sa"])
        mine_pens, their_pens = (tie["pa"], tie["pb"]) if tie["a"] == me else (tie["pb"], tie["pa"])
        ctext(d, (cx, 190), f"{mine_goals} - {their_goals}", 54, TEXT)
        if mine_pens is not None:
            ctext(d, (cx, 240), f"{mine_pens}-{their_pens} on penalties", 18, SOFT)
    else:
        ctext(d, (cx, 200), "VS", 54, TEXT)
    ctext(d, (cx - 250, 316), "YOU", 22, GOLD)
    if opp is not None:
        diff = cup["teams"][opp]["diff"] or "easy"
        rgb = S.DIFF_RGB[diff]
        rrect(d, [cx + 190, 298, cx + 310, 332], 17, fill=tuple(int(v * 0.4) for v in rgb), outline=rgb, width=2)
        ctext(d, (cx + 250, 315), D.DIFF_NAME[diff].upper(), 16, rgb)
    if won:
        chip, colour = "You won the cup!", GOLD
    elif out is not None:
        chip, colour = f"Knocked out in the {ROUND_LABELS[out]}", RED
    elif cur["day"] >= slot:
        chip, colour = "Ready: play it with /season matchday", GREEN
    else:
        left = slot - cur["day"]
        chip, colour = f"Not played yet  -  {left} matchday{'s' if left != 1 else ''} to go", SOFT
    rrect(d, [cx - 220, 352, cx + 220, 402], 25, fill=CARD, outline=EDGE, width=2)
    ctext(d, (cx, 377), chip, 17, colour)
    d.text((36, 438), "YOUR PATH", font=font(14), fill=SOFT, anchor="lm")
    cell, gap, x = 196, 14, 36
    for rnd in range(5):
        t = my_tie(cup, rnd)
        decided = t is not None and t["w"] is not None
        current = (not decided) and out is None and cup["winner"] is None and rnd == cup["round"]
        lost = decided and t["w"] != me
        rrect(d, [x, 462, x + cell, 540], 14, fill=CARD, outline=GOLD if current else (RED if lost else EDGE), width=3 if current or lost else 2)
        d.text((x + 14, 478), ROUND_LABELS[rnd].upper(), font=font(11), fill=GOLD if current else SOFT, anchor="lm")
        if decided:
            other_idx = t["b"] if t["a"] == me else t["a"]
            g1, g2 = (t["sa"], t["sb"]) if t["a"] == me else (t["sb"], t["sa"])
            p1, p2 = (t["pa"], t["pb"]) if t["a"] == me else (t["pb"], t["pa"])
            badge = badges.get(other_idx, 34, dim=lost)
            img.paste(badge, (x + 14, 492), badge)
            label = f"{g1}-{g2}" + (f" ({p1}-{p2})" if p1 is not None else "")
            d.text((x + 58, 509), label, font=font(16), fill=RED if lost else GREEN, anchor="lm")
        elif current and t is not None:
            other_idx = t["b"] if t["a"] == me else t["a"]
            badge = badges.get(other_idx, 34)
            img.paste(badge, (x + 14, 492), badge)
            d.text((x + 58, 509), "Next", font=font(16), fill=GOLD, anchor="lm")
        else:
            d.ellipse([x + 14, 492, x + 48, 526], outline=LINE, width=2)
            ctext(d, (x + 31, 509), "?", 16, HOLE)
            d.text((x + 58, 509), "Out" if out is not None and rnd > out else "Waiting", font=font(14), fill=(110, 115, 135), anchor="lm")
        x += cell + gap
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def prize_line(s: dict) -> str:
    bits = [f"{int(s['cup_win_coins']):,} coins"]
    if int(s["cup_win_chests"]):
        bits.append(f"{int(s['cup_win_chests'])} attack chest plus")
    if int(s["cup_win_prismatic_packs"]):
        bits.append(f"{int(s['cup_win_prismatic_packs'])} prismatic pack")
    return "Prize: " + " + ".join(bits)


# ---------------------------------------------------------------------------
# Prizes and saving a result
# ---------------------------------------------------------------------------


def cup_prizes(rnd: int, won: bool, s: dict) -> dict:
    """What a played tie pays: {"coins": n, "items": {key: amount}}."""
    if not won:
        return {"coins": int(s["cup_loss_coins"]), "items": {}}
    if rnd == 4:
        items = {}
        if int(s["cup_win_chests"]):
            items["attack_chest_plus"] = int(s["cup_win_chests"])
        if int(s["cup_win_prismatic_packs"]):
            items["prismatic_pack"] = int(s["cup_win_prismatic_packs"])
        return {"coins": int(s["cup_win_coins"]), "items": items}
    items = {"club_pack": int(s["cup_round_packs"])} if int(s["cup_round_packs"]) else {}
    return {"coins": int(s["cup_round_coins"]), "items": items}


def apply_cup_result(season: dict, sid: str, rnd: int, mine: tuple, rng) -> dict | None:
    """Put your played cup tie into the cup (runs inside season_edit). None when this isn't the season or round the match was for, or it was already saved."""
    cur = season["current"]
    if cur is None or cur["id"] != sid or not cur.get("cup"):
        return None
    cup = cur["cup"]
    if cup["round"] != rnd or cup["out"] is not None:
        return None
    play_round(cur, cup, rng, mine)
    catch_up(cur, rng)
    tie = my_tie(cup, rnd)
    won = tie["w"] == cup["me"]
    return {"round": rnd, "won": won, "winner": cup["winner"] == cup["me"], "cup": cup}


# ---------------------------------------------------------------------------
# The penalty shootout (a draw is settled by it)
# ---------------------------------------------------------------------------


class KickView(discord.ui.View):
    """Left, middle or right: where you shoot, or where your keeper dives."""

    def __init__(self, user_id: int, future: asyncio.Future):
        super().__init__(timeout=PEN_SECONDS + 5)
        self.user_id = user_id
        self.future = future
        for index, (label, emoji) in enumerate((("Left", "⬅️"), ("Middle", "⬆️"), ("Right", "➡️"))):
            button = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.primary)
            button.callback = self.pressed(index)
            self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your match.", ephemeral=True)
            return False
        return True

    def pressed(self, index: int):
        async def callback(interaction: discord.Interaction):
            if not self.future.done():
                self.future.set_result(index)
            await interaction.response.defer()

        return callback


def shootout_over(mine: int, theirs: int, taken_mine: int, taken_theirs: int) -> bool:
    """True when the shootout is decided: nobody can catch up in the first five kicks, or one side leads after both have kicked in sudden death."""
    if taken_mine >= PEN_KICKS and taken_theirs >= PEN_KICKS:
        return taken_mine == taken_theirs and mine != theirs
    left_mine, left_theirs = max(0, PEN_KICKS - taken_mine), max(0, PEN_KICKS - taken_theirs)
    return mine > theirs + left_theirs or theirs > mine + left_mine


def shootout_embed(title: str, text: str, history_me: list, history_them: list, mine: int, theirs: int, opponent: str) -> discord.Embed:
    dots = lambda hist: " ".join("⚽" if scored else "❌" for scored in hist) or "-"
    embed = discord.Embed(title=title, description=text, color=CORE.GOLD)
    embed.add_field(name="You", value=f"**{mine}**  {dots(history_me)}", inline=False)
    embed.add_field(name=opponent, value=f"**{theirs}**  {dots(history_them)}", inline=False)
    return embed


async def run_shootout(match, rng=None) -> tuple:
    """Play the penalty shootout in the match message. Returns (your penalties, their penalties). Never stalls: no answer in time picks for you."""
    rng = rng or random.Random()
    uid = match.info["user_id"]
    opponent = match.battle.sides[1].name
    mine = theirs = 0
    hist_me: list = []
    hist_them: list = []
    loop = asyncio.get_running_loop()

    async def show(embed: discord.Embed, view=None):
        match.last_activity = time.monotonic()
        try:
            if match.message is None:
                match.message = await match.channel.send(embed=embed, view=view)
            else:
                await match.message.edit(content=None, embed=embed, attachments=[], view=view)
        except discord.HTTPException:
            log.warning("Could not show the penalty shootout", exc_info=True)

    async def ask(title: str, text: str) -> int:
        future = loop.create_future()
        await show(shootout_embed(title, text, hist_me, hist_them, mine, theirs, opponent), KickView(uid, future))
        try:
            return await asyncio.wait_for(future, PEN_SECONDS)
        except asyncio.TimeoutError:
            return rng.randrange(3)

    kicks_me = kicks_them = 0
    while True:
        # your kick: the bot's keeper picks a side at random
        shot = await ask("🥅 Penalty shootout", f"Your kick, number {kicks_me + 1}! Where do you shoot?")
        keeper = rng.randrange(3)
        scored = shot != keeper and rng.random() < PEN_SCORE_CHANCE
        kicks_me += 1
        hist_me.append(scored)
        mine += int(scored)
        note = f"You shot {SHOOT_WORDS[shot]} and the keeper went {SHOOT_WORDS[keeper]}: " + ("**GOAL!**" if scored else "**saved or missed!**")
        if shootout_over(mine, theirs, kicks_me, kicks_them):
            await show(shootout_embed("🥅 Penalty shootout", note, hist_me, hist_them, mine, theirs, opponent))
            break
        # their kick: you choose where your keeper dives
        dive = await ask("🥅 Penalty shootout", f"{note}\n\nTheir kick, number {kicks_them + 1}! Where does your keeper dive?")
        shot = rng.randrange(3)
        scored = shot != dive and rng.random() < PEN_SCORE_CHANCE
        kicks_them += 1
        hist_them.append(scored)
        theirs += int(scored)
        note = f"They shot {SHOOT_WORDS[shot]} and your keeper dived {SHOOT_WORDS[dive]}: " + ("**they score.**" if scored else "**no goal!**")
        if shootout_over(mine, theirs, kicks_me, kicks_them):
            await show(shootout_embed("🥅 Penalty shootout", note, hist_me, hist_them, mine, theirs, opponent))
            break
    await asyncio.sleep(PEN_PAUSE)
    return mine, theirs


# ---------------------------------------------------------------------------
# The match
# ---------------------------------------------------------------------------


class CupMatch(S.SeasonMatch):
    """A Season match that is a cup tie: no home advantage or injuries, a shootout after a draw, and the result goes into the cup bracket."""

    def __init__(self, battle, user, images: dict, infos: list, seconds: int, channel, info: dict, s: dict):
        super().__init__(battle, user, images, infos, seconds, channel, info, s)
        self.cost = int(s["cup_energy_cost"])

    def title(self) -> str:
        return f"Season Cup - {ROUNDS[self.info['round']]} - vs {self.battle.sides[1].name}"

    def snapshot(self) -> dict:
        snap = super().snapshot()
        snap["heading"] = "SEASON CUP"
        return snap

    def reward_footer(self) -> str:
        s = self.s
        rnd = self.info["round"]
        prize = cup_prizes(rnd, True, s)
        extra = " + chest and prismatic pack" if rnd == 4 else (" + a club pack" if prize["items"] else "")
        win = f"{prize['coins']:,} {settings.currency_name or ''}".strip() + extra
        note = ""
        if self.info.get("weather") and self.info["weather"] != "clear":
            note = f" · {S.WEATHER[self.info['weather']][0]} {S.WEATHER[self.info['weather']][1]}"
        turns = (self.battle.round_limit or A.SEASON_ROUND_LIMIT) // 2
        return f"Win {win} · Loss {int(s['cup_loss_coins'])} {settings.currency_name or ''}".strip() + f" · a draw goes to penalties · {turns} turns each{note}"

    async def finish(self):
        if self.finish_started:
            return
        self.finish_started = True
        b = self.battle
        self.done = True
        self.cancel_timer()
        uid = self.info["user_id"]
        rnd = self.info["round"]
        s = self.s
        quick = b.result in ("resign", "timeout")
        wiped_them = len(b.sides[1].clubs) - len(b.sides[1].alive_clubs())  # clubs you wiped out
        wiped_me = len(b.sides[0].clubs) - len(b.sides[0].alive_clubs())
        pens_me = pens_them = None
        if b.draw:
            goals_me = goals_them = min(wiped_them, wiped_me)
            try:
                pens_me, pens_them = await run_shootout(self)
            except Exception:
                log.exception("The cup penalty shootout failed")
                pens_me, pens_them = (5, 4) if random.random() < 0.5 else (4, 5)
        if D.MATCHES.get(uid) is self:
            D.MATCHES.pop(uid, None)
        you_win = (b.winner == 0) if not b.draw else (pens_me or 0) > (pens_them or 0)
        if not b.draw:  # a goal is a club wiped out, and the winner wiped them all
            goals_me, goals_them = (len(b.sides[1].clubs), wiped_me) if you_win else (wiped_them, len(b.sides[0].clubs))
        sid = self.info["sid"]
        rng = random.Random()
        result = None
        try:
            result = await S.season_edit(uid, lambda data, p, extra: apply_cup_result(data, sid, rnd, (goals_me, goals_them, pens_me, pens_them), rng))
        except Exception:
            log.exception("Could not save a cup result")
        self.settled = result is not None
        prizes = cup_prizes(rnd, you_win, s) if result is not None else {"coins": 0, "items": {}}
        lines: list = []
        if result is not None:
            coins = 0 if (quick and not you_win) else prizes["coins"]
            await D.pay_reward(uid, coins, list(prizes["items"].items()))
            if coins:
                lines.append(f"🪙 {CORE.coins_text(coins)}")
            for key, amount in prizes["items"].items():
                lines.append(f"🎁 {S.item_name(key, amount)}")
        else:
            lines.append("This season doesn't exist any more, so the result was not saved.")
        pen_note = pen_text(pens_me, pens_them)
        if you_win:
            headline = "🏆 You are the cup winners" if rnd == 4 else "✅ You go through"
        else:
            headline = "😔 You are out of the cup"
        score = f"{goals_me}-{goals_them}{pen_note}"
        pitch = await asyncio.to_thread(D.render_pitch, self.snapshot(), self.cache)
        embed = discord.Embed(title=self.title(), description="\n".join([f"**{headline}!** ({score})", "", *self.log[-2:]] + lines)[:4000], color=CORE.GOLD)
        embed.set_image(url="attachment://pitch.png")
        files = [discord.File(io.BytesIO(pitch), filename="pitch.png")]
        embeds = [embed]
        if result is not None:
            try:
                _player, season = await S.load_season(uid)
                cur = season["current"]
                if cur is not None and cur.get("cup"):
                    logos = await load_logos(cur["cup"])
                    data = await asyncio.to_thread(render_bracket, cur["cup"], logos, header_note(cur), prize_line(s))
                    files.append(discord.File(io.BytesIO(data), filename="cup.png"))
                    bracket = discord.Embed(color=discord.Color.green() if you_win else discord.Color.red())
                    bracket.set_image(url="attachment://cup.png")
                    bracket.set_footer(text=S.next_fixture_text(cur))
                    embeds.append(bracket)
            except Exception:
                log.exception("Could not draw the cup bracket after a match")
        next_cup = None
        window_open = False
        if result is not None:
            try:
                _p2, season2 = await S.load_season(uid)
                if season2["current"] is not None:
                    next_cup = S.cup_due_name(season2["current"])
                    window_open = season2["current"].get("window") == "open"
            except Exception:
                log.exception("Could not look up the next cup round")
        again = S.NextMatchView(uid, cup=True, next_cup=next_cup) if result is not None else None
        try:
            if self.message is None:
                self.message = await self.channel.send(content=S.cup_next_line(next_cup, window_open), embeds=embeds, files=files, **({"view": again} if again else {}))
            else:
                await self.message.edit(content=S.cup_next_line(next_cup, window_open), embeds=embeds, attachments=files, view=again)
            if again is not None:
                again.message = self.message
        except discord.HTTPException:
            log.exception("Could not show the end of a cup match")


# ---------------------------------------------------------------------------
# The commands: /season brackets and /season cup
# ---------------------------------------------------------------------------


async def show_cup(interaction: discord.Interaction, whole: bool):
    """/season brackets (whole=True: every tie with all 32 logos) and /season cup (your own tie and path)."""
    await interaction.response.defer(ephemeral=not whole)  # the whole cup is public like the league table, your own tie is private
    s = await S.load_settings()
    _player, season = await S.load_season(interaction.user.id)
    cur = season["current"]
    if cur is None:
        await interaction.followup.send(f"You don't have a season going. Start one with /{S.GROUP} start.", ephemeral=True)
        return
    cup = cur.get("cup")
    if not cup:
        await interaction.followup.send("This season has no cup. Seasons that start after the cup came in have one.", ephemeral=True)
        return
    logos = await load_logos(cup)
    if whole:
        data = await asyncio.to_thread(render_bracket, cup, logos, header_note(cur), prize_line(s))
        name = "brackets.png"
        text = None
    else:
        data = await asyncio.to_thread(render_tie, cup, logos, cur)
        name = "cup_tie.png"
        rnd = due(cur)
        opp = opponent_of(cup, min(cup["round"], 4)) if cup["out"] is None and cup["winner"] is None else None
        if opp is not None:
            team = cup["teams"][opp]
            text = f"**{ROUNDS[min(cup['round'], 4)]}** against **{team['name']}** ({D.DIFF_NAME[team['diff'] or 'easy']})."
            text += " It is your next match: /season matchday." if rnd is not None else f" It is played after matchday {cup['slots'][cup['round']]}."
        else:
            text = result_text(cup)
    embed = discord.Embed(description=text, color=CORE.GOLD)
    embed.set_image(url=f"attachment://{name}")
    embed.set_footer(text=prize_line(s))
    await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=name), ephemeral=not whole)
