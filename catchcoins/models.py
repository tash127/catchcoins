from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class ClubFamily(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True,
        help_text="Name of the family, e.g. Italy, England or National Teams.",
    )
    position = models.PositiveIntegerField(
        default=0,
        help_text="Families with lower numbers are shown first in the collection.",
    )

    class Meta:
        ordering = ["position", "name"]
        verbose_name_plural = "club families"

    def __str__(self):
        return self.name


class ClubCountry(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True,
        help_text="Name of the country, e.g. Portugal. Players never see this.",
    )
    position = models.PositiveIntegerField(
        default=0,
        help_text="Countries with lower numbers come first inside the Other clubs group.",
    )

    class Meta:
        ordering = ["position", "name"]
        verbose_name_plural = "club countries"

    def __str__(self):
        return self.name


class LeagueLogo(models.Model):
    name = models.CharField(
        max_length=100,
        help_text="Name of the whole logo, shown on its gallery page and in messages (e.g. Serie A).",
    )
    image = models.ImageField(
        upload_to="catchcoins/logos/",
        help_text="The league logo. It is cut into 16 fragments (4 x 4) that players find at random.",
    )
    family = models.OneToOneField(
        ClubFamily,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="league_logo",
        help_text="The family this logo belongs to (its page is the last one of that family in /club gallery). "
        "Leave empty for the logo of the Other clubs group (use only one).",
    )

    def __str__(self):
        return self.name


class Club(models.Model):
    name = models.CharField(max_length=100, help_text="The correct club name.")
    image = models.ImageField(
        upload_to="catchcoins/clubs/", help_text="The picture players have to identify (e.g. the club badge)."
    )
    alternative_names = models.TextField(
        blank=True,
        help_text="Other accepted answers, separated by commas or new lines (e.g. Man United, Manchester Utd).",
    )
    is_legacy = models.BooleanField(
        default=False,
        help_text="Tick for old/legendary logos. Only changes how the club is shown in the collection.",
    )
    family = models.ForeignKey(
        ClubFamily,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="clubs",
        help_text="Optional group this club belongs to. Only changes how it is shown in the collection.",
    )
    country = models.ForeignKey(
        ClubCountry,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="clubs",
        help_text="Only used to keep clubs from the same country together in the Other clubs group. Players never see it.",
    )
    enabled = models.BooleanField(
        default=True,
        help_text="Untick to hide this club from the game, packs and collection without deleting it.",
    )
    featured = models.BooleanField(
        default=False,
        help_text="Featured clubs pay extra coins when guessed correctly in /guesstheclub.",
    )
    is_secret = models.BooleanField(
        default=False,
        help_text="Secret clubs only come from natural spawns and the guess-the-club games. They are left out of packs, the shop, scouting, "
        "the lottery, puzzles, rewards and Derby Clash (a purple border marks them in the gallery).",
    )

    def __str__(self):
        return self.name


class ClubOwnership(models.Model):
    player = models.ForeignKey("bd_models.Player", on_delete=models.CASCADE, related_name="club_ownerships")
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="ownerships")
    obtained_at = models.DateTimeField(auto_now_add=True)
    count = models.PositiveIntegerField(default=1, help_text="How many times this player has caught this club.")
    shiny_count = models.PositiveIntegerField(
        default=0, help_text="How many of this club's catches were the shiny variant."
    )
    prismatic_count = models.PositiveIntegerField(
        default=0, help_text="How many of this club's copies are the prismatic variant."
    )
    cosmic_count = models.PositiveIntegerField(
        default=0, help_text="How many of this club's copies are the cosmic variant."
    )
    eclipse_count = models.PositiveIntegerField(
        default=0, help_text="How many of this club's copies are the eclipse variant."
    )
    supernova_count = models.PositiveIntegerField(
        default=0, help_text="How many of this club's copies are the supernova variant."
    )
    darkvoid_count = models.PositiveIntegerField(
        default=0, help_text="How many of this club's copies are the Dark Void variant (only from the bounty market)."
    )
    last_gained_at = models.DateTimeField(null=True, blank=True, help_text="When this player last gained a copy of this club (used by /club last).")
    last_tier = models.CharField(max_length=12, blank=True, default="", help_text="The version of the copy gained last.")
    last_source = models.CharField(max_length=24, blank=True, default="", help_text="How that copy was gained (catch, pack...).")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["player", "club"], name="catchcoins_unique_player_club")]

    def __str__(self):
        return f"{self.player_id} - {self.club}"


class SpotlightClub(models.Model):
    club = models.OneToOneField(
        Club,
        on_delete=models.CASCADE,
        related_name="spotlight",
        help_text="The club to put in the SPOTLIGHT CLUBS section of /club shop.",
    )
    price = models.PositiveIntegerField(default=1000, help_text="What this club costs in coins.")
    enabled = models.BooleanField(
        default=True,
        help_text="Untick to take it out of the shop without deleting it. Players keep what they bought.",
    )
    position = models.PositiveIntegerField(
        default=0,
        help_text="Spotlight clubs with lower numbers are shown first (the shop shows at most 15).",
    )

    class Meta:
        ordering = ["position", "id"]
        verbose_name_plural = "spotlight clubs"

    def __str__(self):
        return f"{self.club} ({self.price})"



SHOP_ITEM_CHOICES = [
    ("club_pack", "Club Pack"),
    ("legacy_pack", "Legacy Pack"),
    ("shiny_pack", "Shiny Pack"),
    ("prismatic_pack", "Prismatic Pack"),
    ("cosmic_pack", "Cosmic Pack"),
    ("blood_chest", "Blood Moon Chest"),
    ("lottery_ticket", "Lottery Ticket"),
    ("gold_ticket", "Gold Lottery Ticket"),
    ("quest_reroll", "Quest Reroll"),
    ("streak_revive", "Streak Revive Token"),
    ("family_fragment", "League Fragment"),
    ("xp_boost", "XP Boost"),
    ("penalty_pass", "Penalty Pass"),
    ("redcard_run", "Red Card Run"),
    ("redcard_extreme", "Extreme Extra Try"),
    ("attack_chest", "Attack Chest"),
    ("shard_box", "Manager Shard Box"),
    ("attack_chest_plus", "Attack Chest Plus"),
    ("attack_chest_ultra", "Ultra Attack Chest"),
    ("attack_token", "Attack Token"),
    ("hp_token", "HP Token"),
    ("odyssey_charm", "Odyssey Charm"),
    ("charm_slot", "Extra Charm Slot"),
    ("arena_skin", "Arena Skin"),
    ("energy_refill", "Season Energy Refill"),
    ("energy_pack", "Small Energy Pack"),
    ("big_energy_pack", "Big Energy Pack"),
]


class ShopItem(models.Model):
    """Optional changes to one of the fixed items in /club shop. Anything left blank keeps the bot's built-in value."""

    key = models.CharField(
        max_length=30,
        unique=True,
        choices=SHOP_ITEM_CHOICES,
        help_text="Which shop item this changes. Add one row per item you want to change.",
    )
    enabled = models.BooleanField(
        default=True,
        help_text="Untick to take the item out of /club shop. Players keep what they already bought.",
    )
    price = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="New price in coins. Leave blank to keep the normal price.",
    )
    position = models.IntegerField(
        null=True,
        blank=True,
        help_text="Where it appears in the shop (lower first). The normal order uses 10, 20, 30... in this order: club pack, legacy pack, shiny pack, prismatic pack, lottery ticket, gold ticket, quest reroll, streak revive, league fragment, XP Boost, penalty pass, Red Card Run, Extreme Extra Try, Attack Chest, Manager Shard Box. Leave blank to keep its normal spot.",
    )
    limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Only for the League Fragment and the Quest Reroll (how many a player can buy / use per week) and the Red Card Run, Extreme Extra Try, Small Energy Pack, Big Energy Pack and Season Energy Refill (how many a player can buy per day). Leave blank for the normal limit.",
    )
    sale_price = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Sale price in coins. It replaces the price above until the sale ends. Leave blank for no sale.",
    )
    sale_ends = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the sale stops. Leave blank to run it until you remove the sale price.",
    )
    name = models.CharField(
        max_length=60,
        blank=True,
        help_text="A different name for the item in the shop. Leave blank for the normal name.",
    )
    description = models.CharField(
        max_length=100,
        blank=True,
        help_text="A different one-line description in the shop. Leave blank for the normal text.",
    )

    class Meta:
        ordering = ["position", "key"]
        verbose_name = "shop item"
        verbose_name_plural = "shop items"

    def __str__(self):
        return self.get_key_display()

    @property
    def sale_active(self) -> bool:
        return self.sale_price is not None and (self.sale_ends is None or self.sale_ends > timezone.now())


PASS_REWARD_TYPES = [
    ("club", "A club"),
    ("coins", "Coins"),
    ("item", "A shop item (pack or token)"),
    ("fragment", "A league logo fragment"),
    ("frame", "A showcase frame"),
]
PASS_VARIANTS = [
    ("normal", "Normal"),
    ("shiny", "Shiny"),
    ("prismatic", "Prismatic"),
    ("cosmic", "Cosmic"),
    ("eclipse", "Eclipse"),
    ("supernova", "Supernova"),
]
PASS_ITEMS = [
    ("club_pack", "Club Pack"),
    ("legacy_pack", "Legacy Pack"),
    ("shiny_pack", "Shiny Pack"),
    ("prismatic_pack", "Prismatic Pack"),
    ("cosmic_pack", "Cosmic Pack"),
    ("blood_chest", "Blood Moon Chest"),
    ("quest_reroll", "Quest Reroll"),
    ("streak_revive", "Streak Revive Token"),
    ("spotlight_token", "Spotlight Club Token"),
    ("lottery_ticket", "Lottery Ticket"),
    ("gold_ticket", "Gold Lottery Ticket"),
    ("penalty_pass", "Penalty Pass"),
    ("rc_ticket", "Red Card Run Ticket"),
    ("rc_extreme_ticket", "Extreme Run Ticket"),
    ("attack_chest", "Attack Chest"),
    ("shard_box", "Manager Shard Box"),
    ("attack_chest_plus", "Attack Chest Plus"),
    ("attack_chest_ultra", "Ultra Attack Chest"),
    ("attack_token", "Attack Token"),
    ("hp_token", "HP Token"),
    ("odyssey_charm", "Odyssey Charm"),
    ("charm_slot", "Extra Charm Slot"),
    ("arena_skin", "Arena Skin"),
    ("income_token", "Income Token"),
]
PASS_FRAMES = [
    ("shiny", "Shiny"),
    ("legacy", "Legacy"),
    ("prismatic", "Prismatic"),
    ("cosmic", "Cosmic"),
    ("eclipse", "Eclipse"),
    ("supernova", "Supernova"),
    ("questmaster", "Quest Master"),
    ("hotstreak", "Hot streak"),
    ("pitch", "Pitch"),
    ("midnight", "Midnight"),
    ("rosegold", "Rose gold"),
    ("hattrick", "Hat-trick"),
    ("collector_silver", "Collector silver"),
    ("collector_gold", "Collector gold"),
    ("puzzlemaster", "Puzzle master"),
    ("stainedglass", "Stained glass"),
    ("goldengloves", "Golden gloves"),
    ("aurora", "Aurora"),
    ("lava", "Lava"),
    ("artdeco", "Art deco"),
    ("blossom", "Cherry blossom"),
    ("frost", "Frost"),
    ("circuit", "Circuit"),
]


class ClubPass(models.Model):
    name = models.CharField(max_length=100, help_text="Name of the pass, shown at the top of /club pass.")
    enabled = models.BooleanField(
        default=False,
        help_text="Tick to make this pass live. Only ONE pass can be live at a time. XP starts counting the moment it is live. "
        "When you untick it (or its end date passes), players get the rewards they already unlocked "
        "the next time they type /club pass.",
    )
    ends_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Optional end date and time. Leave empty for a pass that never ends.",
    )
    xp_per_tier = models.PositiveIntegerField(
        default=100,
        validators=[MinValueValidator(1)],
        help_text="XP needed for each tier. Every club a player receives gives 1 XP "
        "(legacy or shiny 2, prismatic or cosmic 3, eclipse 4, supernova 5).",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "club pass"
        verbose_name_plural = "club passes"

    def __str__(self):
        return self.name

    def is_live(self) -> bool:
        return self.enabled and (self.ends_at is None or self.ends_at > timezone.now())

    def clean(self):
        if self.enabled and ClubPass.objects.filter(enabled=True).exclude(pk=self.pk).exists():
            raise ValidationError(
                {"enabled": "Another pass is already live. Untick it first (its players keep their unlocked rewards)."}
            )


class ClubPassTier(models.Model):
    club_pass = models.ForeignKey(ClubPass, on_delete=models.CASCADE, related_name="tiers")
    position = models.PositiveIntegerField(
        default=0,
        help_text="Order of the tiers (1 is the first). Leave 0 to add this tier at the end.",
    )
    reward_type = models.CharField(
        max_length=10,
        choices=PASS_REWARD_TYPES,
        default="coins",
        help_text="What this tier gives. Fill in only the fields for that type.",
    )
    club = models.ForeignKey(
        "catchcoins.Club",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pass_tiers",
        help_text="Club reward: which club (pick the legacy club itself for a legacy one).",
    )
    club_variant = models.CharField(
        max_length=10,
        choices=PASS_VARIANTS,
        default="normal",
        help_text="Club reward: which version the player gets (duplicates are fine).",
    )
    club_quantity = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Club reward: how many copies of that club the player gets (each copy gives club pass XP).",
    )
    coins = models.PositiveIntegerField(default=0, help_text="Coins reward: how many coins.")
    item = models.CharField(
        max_length=20,
        choices=PASS_ITEMS,
        blank=True,
        help_text="Item reward: which shop item (it goes into the player's inventory).",
    )
    item_quantity = models.PositiveIntegerField(default=1, help_text="Item reward: how many.")
    fragment_logo = models.ForeignKey(
        "catchcoins.LeagueLogo",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pass_tiers",
        help_text="Fragment reward: which league logo.",
    )
    fragment_piece = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(16)],
        help_text="Fragment reward: which piece, 1 to 16 (left to right, top to bottom). Everyone gets this same piece.",
    )
    frame = models.CharField(
        max_length=20,
        choices=PASS_FRAMES,
        blank=True,
        help_text="Frame reward: which showcase frame the player unlocks.",
    )
    image = models.ImageField(
        upload_to="catchcoins/pass/",
        blank=True,
        help_text="Picture shown for coins, items and fragments in the pass picture (clubs and frames draw themselves). "
        "Leave empty for a simple built-in icon.",
    )
    emoji = models.CharField(
        max_length=16,
        blank=True,
        help_text="Emoji shown for this reward in text lists and messages (leave empty for a default).",
    )
    compensation_coins = models.PositiveIntegerField(
        default=0,
        help_text="Coins given instead when the reward can't be given (for example the player already has that frame, "
        "fragment, token or the Penalty Pass). 0 means nothing.",
    )

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.club_pass} - tier {self.position}"

    def clean(self):
        kind = self.reward_type
        problems = {}
        if kind == "club" and self.club_id is None:
            problems["club"] = "Pick a club."
        if kind == "coins" and not self.coins:
            problems["coins"] = "Enter how many coins."
        if kind == "item":
            if not self.item:
                problems["item"] = "Pick an item."
            if not self.item_quantity:
                problems["item_quantity"] = "Enter how many."
        if kind == "fragment":
            if self.fragment_logo_id is None:
                problems["fragment_logo"] = "Pick a league logo."
            if not self.fragment_piece:
                problems["fragment_piece"] = "Enter a piece from 1 to 16."
        if kind == "frame" and not self.frame:
            problems["frame"] = "Pick a frame."
        if problems:
            raise ValidationError(problems)

    def save(self, *args, **kwargs):
        if not self.position:
            last = (
                ClubPassTier.objects.filter(club_pass_id=self.club_pass_id).order_by("-position").values_list("position", flat=True).first()
            )
            self.position = (last or 0) + 1
        super().save(*args, **kwargs)


class AuctionSettings(models.Model):
    """The settings of /auction. There is only one row."""

    channel_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="The channel where every auction, bid and result is posted. Set it in Discord with /auction channel "
        "(or type the channel's ID here). Nobody can list a club until a channel is set.",
    )
    bot_auctions = models.BooleanField(
        default=True,
        help_text="Tick to run the weekly bot auctions: every Monday a random cosmic club, and every Thursday a random "
        "prismatic club (plus a 1 in 4 chance of a random eclipse club). Each starts at 100 coins and runs 7 days, "
        "ending at midnight UK time. Untick to stop new ones.",
    )
    ping_role_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="A role that is pinged when a new club is listed and when a weekly bot auction starts (not for bids or results). "
        "Set it in Discord with /auction pingrole, or type the role's ID here. Leave blank for no ping.",
    )

    class Meta:
        verbose_name = "auction settings"
        verbose_name_plural = "auction settings"

    def __str__(self):
        return "Auction settings"


class BankSettings(models.Model):
    """The settings of /bank. There is only one row."""

    channel_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="The channel where the bank posts today's interest rate at midnight (UK time). Set it in Discord with /bank channel "
        "(or type the channel's ID here). Leave blank to post nothing.",
    )
    last_post_date = models.CharField(
        max_length=10,
        blank=True,
        default="",
        help_text="The UK date of the last rate message (filled in by the bot, so a restart never posts it twice).",
    )

    def __str__(self):
        return "Bank settings"

    class Meta:
        verbose_name = "bank settings"
        verbose_name_plural = "bank settings"


class SeasonSettings(models.Model):
    """The settings of /season (the football league mode). There is only one row. Every number here can be changed at any time."""

    enabled = models.BooleanField(default=True, help_text="Untick to switch /season off.")
    opponent_hp_percent = models.PositiveIntegerField(
        default=100,
        validators=[MinValueValidator(10)],
        help_text="The HP of every opponent club as a percent of normal (100 = no change, 110 = +10%). Opponents never get managers or tokens.",
    )
    energy_max = models.PositiveIntegerField(default=30, validators=[MinValueValidator(1)], help_text="The most Season energy a player can hold.")
    energy_cost = models.PositiveIntegerField(default=5, help_text="Season energy a match costs (taken when it starts).")
    energy_minutes = models.PositiveIntegerField(default=5, validators=[MinValueValidator(1)], help_text="Minutes it takes to get 1 energy back.")
    win_coins = models.PositiveIntegerField(default=50, help_text="Coins for winning a match you play.")
    draw_coins = models.PositiveIntegerField(default=25, help_text="Coins for a draw.")
    loss_coins = models.PositiveIntegerField(default=10, help_text="Coins for a loss (none if you resign or run out of time).")
    last_place_coins = models.PositiveIntegerField(default=500, help_text="End of season coins for finishing 20th.")
    place_step_coins = models.PositiveIntegerField(default=500, help_text="Every place higher than 20th pays this much more (2nd place = last place coins + 18 steps).")
    first_place_coins = models.PositiveIntegerField(default=25000, help_text="End of season coins for winning the league (instead of the step amount).")
    finish_chests = models.PositiveIntegerField(default=3, help_text="Attack Chests everyone who finishes a season gets.")
    finish_fragments = models.PositiveIntegerField(default=1, help_text="League fragments (of the league played) everyone who finishes gets.")
    fragment_done_coins = models.PositiveIntegerField(default=5000, help_text="Coins instead of a fragment if the player owns every fragment of every league.")
    top10_shiny_packs = models.PositiveIntegerField(default=5, help_text="Shiny packs for finishing in the top 10 (the prizes stack).")
    top6_chest_plus = models.PositiveIntegerField(default=3, help_text="Attack Chest Plus for finishing in the top 6 (the prizes stack).")
    top3_prismatic_packs = models.PositiveIntegerField(default=1, help_text="Prismatic packs for finishing in the top 3 (the prizes stack).")
    turns_each = models.PositiveIntegerField(
        default=15,
        validators=[MinValueValidator(1)],
        help_text="Attacks each side gets in a match. If nobody is wiped out by then it is a draw (15 = 30 attacks in total).",
    )
    home_damage_bonus = models.PositiveIntegerField(default=5, help_text="Home advantage: extra damage every hit does when the home side attacks.")
    home_guard_bonus = models.PositiveIntegerField(default=5, help_text="Home advantage: damage taken from every hit is this much lower for the home side.")
    home_player_too = models.BooleanField(
        default=False,
        help_text="Tick to give the player the home advantage too when the match is at home. Unticked, only the league's bots get it.",
    )
    legendary_cooldown = models.PositiveSmallIntegerField(
        default=4,
        validators=[MinValueValidator(1)],
        help_text="In a Season match a legendary attack can be used once every this many turns (3 in every other mode).",
    )
    injuries_per_season = models.PositiveSmallIntegerField(
        default=2,
        help_text="How many matchdays of a season one of the player's clubs is injured (random days, never two in a row). 0 switches injuries off.",
    )
    injury_hp_percent = models.PositiveSmallIntegerField(
        default=50,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="An injured club starts the match with this percent of its HP, and can't be the starter.",
    )
    weather_enabled = models.BooleanField(default=True, help_text="Untick to switch the match weather off (every match is clear).")
    rain_damage_cut = models.PositiveSmallIntegerField(default=5, help_text="Rain: starter and common attacks do this much less damage.")
    wind_damage_cut = models.PositiveSmallIntegerField(default=5, help_text="Wind: attacks that hit several clubs do this much less damage to each club.")
    frost_extra_cooldown = models.PositiveSmallIntegerField(default=1, help_text="Frost: legendary attacks wait this many more turns.")
    heat_hp_loss = models.PositiveSmallIntegerField(default=10, help_text="Heat: every club starts the match with this much less HP.")
    cup_enabled = models.BooleanField(default=True, help_text="Untick to stop new seasons from getting a cup. Seasons that already have one finish it.")
    cup_energy_cost = models.PositiveIntegerField(default=5, help_text="Season energy a cup match costs (taken when it starts).")
    cup_round_coins = models.PositiveIntegerField(default=500, help_text="Coins for winning a cup round (every round except the final).")
    cup_round_packs = models.PositiveIntegerField(default=1, help_text="Club packs for winning a cup round (every round except the final).")
    cup_loss_coins = models.PositiveIntegerField(default=100, help_text="Coins for losing a cup match (and so leaving the cup, the final included).")
    cup_win_coins = models.PositiveIntegerField(default=3500, help_text="Coins for winning the cup (the final). This replaces the round prize.")
    cup_win_chests = models.PositiveIntegerField(default=1, help_text="Attack Chest Plus for winning the cup.")
    cup_win_prismatic_packs = models.PositiveIntegerField(default=1, help_text="Prismatic packs for winning the cup.")

    class Meta:
        verbose_name = "season settings"
        verbose_name_plural = "season settings"

    def __str__(self):
        return "Season settings"


class FindSettings(models.Model):
    """The settings of /find club (the box-picking game). There is only one row."""

    enabled = models.BooleanField(default=True, help_text="Untick to switch /find off.")
    boxes = models.PositiveSmallIntegerField(
        default=16,
        validators=[MinValueValidator(4), MaxValueValidator(25)],
        help_text="How many boxes the board has (16 = a 4x4 grid; at most 25).",
    )
    prismatic_boxes = models.PositiveSmallIntegerField(default=1, help_text="Boxes with a prismatic club.")
    shiny_boxes = models.PositiveSmallIntegerField(default=1, help_text="Boxes with a shiny club.")
    normal_boxes = models.PositiveSmallIntegerField(default=3, help_text="Boxes with a normal club.")
    bomb_boxes = models.PositiveSmallIntegerField(default=1, help_text="Boxes with a bomb. A bomb loses everything found in the run and ends it. The other boxes are empty.")
    picks = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1)], help_text="How many boxes a player opens in one run.")

    class Meta:
        verbose_name = "find settings"
        verbose_name_plural = "find settings"

    def __str__(self):
        return "Find settings"


class AgentSettings(models.Model):
    """The Transfer Agent (/transferagent channel): once a day he visits one channel with 3 clubs for sale. There is only one row.
    The prices, odds and stock below are copied into each visit when it is posted, so a change here shows up from the next visit."""

    channel_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="The channel the Transfer Agent visits once a day. Set it in Discord with /transferagent channel (run it with no channel to turn him off), or type the channel's ID here.",
    )
    next_due = models.DateTimeField(null=True, blank=True, help_text="When the next visit is due. The bot fills this in by itself.")
    expires_at = models.DateTimeField(null=True, blank=True, help_text="When the current visit ends. The bot fills this in by itself.")
    message_id = models.BigIntegerField(null=True, blank=True, help_text="The current visit's message. The bot fills this in by itself.")
    offers = models.JSONField(default=list, blank=True, help_text="The 3 clubs of the current visit, their prices and what is left. The bot fills this in by itself.")
    earliest_hour = models.PositiveIntegerField(default=13, validators=[MaxValueValidator(23)], help_text="His visits start from this hour (UK time, 0 to 23).")
    latest_hour = models.PositiveIntegerField(default=23, validators=[MinValueValidator(1), MaxValueValidator(24)], help_text="...and every visit is over by this hour (UK time, 1 to 24). The times in between are random.")
    open_minutes = models.PositiveIntegerField(default=120, validators=[MinValueValidator(1)], help_text="How many minutes he stays before he leaves.")
    visits_per_day = models.PositiveIntegerField(default=2, validators=[MinValueValidator(1), MaxValueValidator(4)], help_text="How many times he visits each day (1 to 4). If they do not fit in the hours above, he visits less often.")
    min_gap_minutes = models.PositiveIntegerField(default=180, help_text="The least time between the END of one visit and the START of the next one on the same day.")
    stock_shiny = models.PositiveIntegerField(default=3, validators=[MinValueValidator(1)], help_text="How many copies the shiny card has (every player can still buy it once).")
    stock_other = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)], help_text="How many copies every other card has (prismatic, cosmic, eclipse, supernova).")
    price_shiny = models.PositiveIntegerField(default=1000, help_text="Coins for a shiny club.")
    price_prismatic = models.PositiveIntegerField(default=2000, help_text="Coins for a prismatic club.")
    price_cosmic = models.PositiveIntegerField(default=3000, help_text="Coins for a cosmic club.")
    price_eclipse = models.PositiveIntegerField(default=5000, help_text="Coins for an eclipse club.")
    price_supernova = models.PositiveIntegerField(default=10000, help_text="Coins for a supernova club.")
    odds_shiny = models.PositiveIntegerField(default=450, help_text="How likely a card is shiny. The 5 numbers are weights: only how big they are compared to each other matters (450 of 960 is about 47%). A visit has at most 1 shiny card.")
    odds_prismatic = models.PositiveIntegerField(default=300, help_text="Weight for prismatic.")
    odds_cosmic = models.PositiveIntegerField(default=170, help_text="Weight for cosmic.")
    odds_eclipse = models.PositiveIntegerField(default=25, help_text="Weight for eclipse (much rarer).")
    odds_supernova = models.PositiveIntegerField(default=15, help_text="Weight for supernova (the rarest).")

    class Meta:
        verbose_name = "Transfer Agent settings"
        verbose_name_plural = "Transfer Agent settings"

    def __str__(self):
        return "Transfer Agent settings"


class SpawnSettings(models.Model):
    """The settings of the natural club spawns (/adminclub spawnchannel). There is only one row."""

    channel_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="The one channel where a club spawns by itself every 30 minutes (only if someone sent a message there in that time). "
        "Set it in Discord with /adminclub spawnchannel (run it with no channel to turn spawns off), or type the channel's ID here.",
    )
    next_due = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the next spawn is due. The bot fills this in by itself.",
    )
    message_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="The last spawn message, so it can be closed if the bot restarts. The bot fills this in by itself.",
    )

    class Meta:
        verbose_name = "spawn settings"
        verbose_name_plural = "spawn settings"

    def __str__(self):
        return "Natural spawn settings"


class SpecialEvents(models.Model):
    """The switches of the special events (admin panel: Special events). There is only one row. Tick a box to start an event, untick it to end it."""

    blood_moon = models.BooleanField(
        default=False,
        help_text="Blood Moon: the clubs on the Sacrifice Altar (the running bounties) are 3 times as likely to turn up, and they appear on a red background.",
    )
    blue_hour = models.BooleanField(
        default=False,
        help_text="Blue Hour: shiny clubs are 3 times as likely to turn up (spawns, guess modes, packs and everything else that rolls a version).",
    )
    singularity_night = models.BooleanField(
        default=False,
        help_text="Singularity Night: the 3 rarest versions are twice as likely: cosmic 1 in 75, eclipse 1 in 250, supernova 1 in 500.",
    )

    class Meta:
        verbose_name = "special events"
        verbose_name_plural = "special events"

    def __str__(self):
        return "Special events"


class Auction(models.Model):
    ACTIVE = "active"
    SOLD = "sold"
    ENDED = "ended"
    CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (ACTIVE, "Running"),
        (SOLD, "Sold"),
        (ENDED, "Ended with no bids"),
        (CANCELLED, "Withdrawn by the seller"),
    ]

    seller = models.ForeignKey(
        "bd_models.Player",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="auctions_listed",
        help_text="Who listed it. Empty for the weekly bot auction.",
    )
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="auctions")
    tier = models.CharField(
        max_length=10,
        default="normal",
        help_text="Which copy of the club is for sale: normal, shiny, prismatic, cosmic, eclipse or supernova.",
    )
    start_price = models.PositiveIntegerField(default=100, help_text="The lowest first bid, in coins.")
    target_price = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="The price the seller hopes to get. It is only shown to bidders as a guide; reaching it doesn't end the auction.",
    )
    bid = models.PositiveIntegerField(default=0, help_text="The highest bid so far (these coins are held until the auction ends).")
    bidder = models.ForeignKey(
        "bd_models.Player",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="auctions_leading",
        help_text="Who is winning right now. They get the club when the auction ends.",
    )
    bid_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=ACTIVE, db_index=True)
    is_bot = models.BooleanField(default=False, help_text="Is this the weekly bot auction?")
    copy_taken = models.BooleanField(
        default=True,
        help_text="Old auctions took the copy out of the seller's collection when they were listed. New ones leave it there until it sells "
        "(the copy is taken when the auction ends with a winner). The bot fills this in by itself.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    ends_at = models.DateTimeField(
        help_text="When it ends by itself: the highest bidder wins, or the club goes back to the seller if nobody bid. "
        "Player auctions last at most a month (the seller can end them sooner), the bot auction a week."
    )
    finished_at = models.DateTimeField(null=True, blank=True)
    channel_id = models.BigIntegerField(null=True, blank=True, help_text="Where the auction message was posted.")
    message_id = models.BigIntegerField(null=True, blank=True, help_text="The auction message in that channel.")

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.club} ({self.tier}) - {self.get_status_display()}"


RED_CARD_MODES = [
    ("normal", "Normal run only"),
    ("extreme", "Extreme run only"),
    ("both", "Both runs"),
]
RED_CARD_PRIZE_TYPES = [
    ("coins", "Coins"),
    ("item", "A shop item (pack, ticket or token)"),
    ("random_club", "A random club (chosen like /guesstheclub)"),
]
RED_CARD_ITEMS = [
    ("club_pack", "Club Pack"),
    ("legacy_pack", "Legacy Pack"),
    ("shiny_pack", "Shiny Pack"),
    ("lottery_ticket", "Lottery Ticket"),
    ("gold_ticket", "Gold Lottery Ticket"),
    ("spotlight_token", "Spotlight Club Token"),
    ("rc_ticket", "Red Card Run Ticket"),
    ("rc_extreme_ticket", "Extreme Run Ticket"),
]


class RedCardSettings(models.Model):
    """The settings of /redcard. There is only one row."""

    enabled = models.BooleanField(default=True, help_text="Untick to switch /redcard off.")
    normal_red_cards = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(9)],
        help_text="How many of the 10 cards are red cards in /redcard run.",
    )
    extreme_red_cards = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(9)],
        help_text="How many of the 10 cards are red cards in extreme /redcard runs.",
    )
    normal_cooldown_minutes = models.PositiveIntegerField(
        default=180,
        help_text="Minutes a player waits after a /redcard run before the next one (180 = 3 hours).",
    )
    extreme_daily_limit = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="How many extreme /redcard runs a player can start per day (the day resets at midnight, UK time).",
    )
    red_card_image = models.ImageField(
        upload_to="catchcoins/redcard/",
        blank=True,
        help_text="The picture of the red card (shown when a red card is turned over). Leave empty for a drawn one.",
    )
    card_back_image = models.ImageField(
        upload_to="catchcoins/redcard/",
        blank=True,
        help_text="The back of a face-down card in /redcard run. Leave empty for a drawn one.",
    )
    extreme_card_back_image = models.ImageField(
        upload_to="catchcoins/redcard/",
        blank=True,
        help_text="The back of a face-down card in extreme /redcard runs. Leave empty to use the normal card back.",
    )

    class Meta:
        verbose_name = "red card run settings"
        verbose_name_plural = "red card run settings"

    def __str__(self):
        return "Red card run settings"


class RedCardPrize(models.Model):
    """One prize that can be behind a card in /redcard run and extreme /redcard run."""

    name = models.CharField(
        max_length=100,
        blank=True,
        help_text="Optional name shown under the card (for example Mega pot). Leave empty to use the automatic name. "
        "Not used for random clubs: their card shows the club's own name.",
    )
    enabled = models.BooleanField(default=True, help_text="Untick to stop this prize from appearing without deleting it.")
    mode = models.CharField(
        max_length=10,
        choices=RED_CARD_MODES,
        default="normal",
        help_text="Which run this prize can appear in.",
    )
    weight = models.PositiveIntegerField(
        default=10,
        validators=[MinValueValidator(1)],
        help_text="How often it shows up compared with the other prizes of that run. A prize with weight 20 shows up twice as "
        "often as one with weight 10.",
    )
    reward_type = models.CharField(
        max_length=12,
        choices=RED_CARD_PRIZE_TYPES,
        default="coins",
        help_text="What this prize gives. Fill in only the fields for that type. A random club needs nothing else: the bot "
        "picks it from ALL enabled clubs with the same odds as /guesstheclub (legacy, featured and shiny/prismatic/cosmic/eclipse "
        "copies are as likely as when a club spawns). Its weight decides how many cards hold a club.",
    )
    coins = models.PositiveIntegerField(default=0, help_text="Coins prize: how many coins.")
    item = models.CharField(
        max_length=20,
        choices=RED_CARD_ITEMS,
        blank=True,
        help_text="Item prize: which shop item (it goes into the player's inventory).",
    )
    item_quantity = models.PositiveIntegerField(default=1, help_text="Item prize: how many.")
    image = models.ImageField(
        upload_to="catchcoins/redcard/",
        blank=True,
        help_text="Picture shown on the card when it is turned over. Leave empty for a simple built-in picture (random clubs draw themselves).",
    )
    emoji = models.CharField(
        max_length=16,
        blank=True,
        help_text="Emoji shown for this prize in text and messages (leave empty for a default).",
    )
    compensation_coins = models.PositiveIntegerField(
        default=0,
        help_text="Coins given instead when the prize can't be given (for example the player already holds a Spotlight token). 0 means nothing.",
    )

    class Meta:
        ordering = ["mode", "-weight", "id"]

    def __str__(self):
        return self.name or f"{self.get_reward_type_display()} prize #{self.pk}"

    def clean(self):
        kind = self.reward_type
        problems = {}
        if kind == "coins" and not self.coins:
            problems["coins"] = "Enter how many coins."
        if kind == "item":
            if not self.item:
                problems["item"] = "Pick an item."
            if not self.item_quantity:
                problems["item_quantity"] = "Enter how many."
        if problems:
            raise ValidationError(problems)


DERBY_OUTCOMES = [
    ("easy", "Win against the Easy bot"),
    ("medium", "Win against the Medium bot"),
    ("hard", "Win against the Hard bot"),
    ("extreme", "Win against the Extreme bot"),
    ("friend_win", "Win against a friend"),
    ("loss", "Lose a match (against the bot or a friend)"),
]
DERBY_REWARD_ITEMS = [
    ("club_pack", "Club Pack"),
    ("legacy_pack", "Legacy Pack"),
    ("shiny_pack", "Shiny Pack"),
    ("prismatic_pack", "Prismatic Pack"),
    ("lottery_ticket", "Lottery Ticket"),
    ("gold_ticket", "Gold Lottery Ticket"),
    ("attack_chest", "Attack Chest"),
    ("shard_box", "Manager Shard Box"),
    ("rc_ticket", "Red Card Run Ticket"),
    ("rc_extreme_ticket", "Extreme Run Ticket"),
    ("attack_chest_plus", "Attack Chest Plus"),
    ("attack_chest_ultra", "Ultra Attack Chest"),
    ("attack_token", "Attack Token"),
    ("hp_token", "HP Token"),
    ("odyssey_charm", "Odyssey Charm"),
    ("charm_slot", "Extra Charm Slot"),
    ("arena_skin", "Arena Skin"),
]


class Manager(models.Model):
    """A manager players can collect shards for and put in charge in Derby Clash."""

    name = models.CharField(max_length=60, unique=True, help_text="The manager's name, shown under his picture.")
    image = models.ImageField(
        upload_to="catchcoins/managers/",
        help_text="His picture. It is cropped to fill a square box, so keep his face in the middle.",
    )
    enabled = models.BooleanField(
        default=True,
        help_text="Untick to stop shards for him from dropping. Players who already own him keep him.",
    )
    starter = models.BooleanField(
        default=False,
        help_text="Tick for the manager every player starts with (no shards needed). Only one manager can be the starter: "
        "ticking this un-ticks the others. If no manager is the starter, players get a plain built-in one.",
    )
    shards_needed = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1)],
        help_text="How many shards a player collects to unlock him. Ignored for the starter.",
    )
    hp_boost = models.PositiveIntegerField(
        default=0,
        help_text="HP added to every club of the squad in Derby Clash while he is your manager (for example 20).",
    )
    atk_boost = models.PositiveIntegerField(
        default=0,
        help_text="Damage added to every hit your clubs make in Derby Clash while he is your manager (for example 3).",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.starter:
            Manager.objects.exclude(pk=self.pk).filter(starter=True).update(starter=False)


class DerbySettings(models.Model):
    """The settings of /derbyclash. There is only one row."""

    enabled = models.BooleanField(default=True, help_text="Untick to switch /derbyclash off.")
    cooldown_minutes = models.PositiveIntegerField(
        default=15,
        help_text="Minutes a player waits after a match (against the bot or a friend) before the next one.",
    )
    turn_seconds = models.PositiveIntegerField(
        default=60,
        validators=[MinValueValidator(10)],
        help_text="Seconds a player has to pick an attack. Three turns in a row without a pick counts as a resign.",
    )
    roulette_cooldown_minutes = models.PositiveIntegerField(
        default=30,
        help_text="Minutes a player waits after a /derbyclash roulette match against the bot before the next one. "
        "Roulette has its own cooldown, separate from the normal matches and from roulette against a friend.",
    )
    roulette_friend_cooldown_minutes = models.PositiveIntegerField(
        default=30,
        help_text="Minutes a player waits after a /derbyclash roulette match against a friend before the next one. "
        "Separate from roulette against the bot.",
    )
    odyssey_cooldown_hours = models.PositiveIntegerField(
        default=24,
        help_text="Hours a player waits to start a new /derbyclash odyssey after the last one ended (won, lost or resigned).",
    )

    class Meta:
        verbose_name = "derby clash settings"
        verbose_name_plural = "derby clash settings"

    def __str__(self):
        return "Derby clash settings"


class DerbyReward(models.Model):
    """One reward line for a Derby Clash result. A result can have as many lines as you like."""

    config = models.ForeignKey(DerbySettings, related_name="rewards", on_delete=models.CASCADE)
    outcome = models.CharField(max_length=12, choices=DERBY_OUTCOMES, help_text="When this reward is given.")
    coins = models.PositiveIntegerField(default=0, help_text="Coins to give (0 for none).")
    item = models.CharField(
        max_length=20,
        choices=DERBY_REWARD_ITEMS,
        blank=True,
        help_text="A stored item to give (it goes into the player's inventory). Leave blank for none.",
    )
    item_quantity = models.PositiveIntegerField(default=1, help_text="How many of the item.")

    class Meta:
        ordering = ["outcome", "id"]

    def __str__(self):
        parts = []
        if self.coins:
            parts.append(f"{self.coins} coins")
        if self.item:
            parts.append(f"{self.item_quantity}x {self.get_item_display()}")
        return f"{self.get_outcome_display()}: " + (", ".join(parts) or "nothing")

    def clean(self):
        if not self.coins and not self.item:
            raise ValidationError("Give some coins, an item, or delete this line.")



class Bounty(models.Model):
    """One /club bounty: a club the server is collecting copies of. Players sacrifice copies for coins until it is full."""

    NORMAL = "normal"
    SHINY = "shiny"
    SPECIAL = "special"
    LEGACY = "legacy"
    LEGACY_SHINY = "legshiny"
    KIND_CHOICES = [
        (NORMAL, "Normal (base, legacy or featured copies)"),
        (SHINY, "Shiny copies"),
        (SPECIAL, "Prismatic copies"),
        (LEGACY, "Legacy club, normal copies (page 3)"),
        (LEGACY_SHINY, "Legacy club, shiny copies (page 3)"),
    ]

    club = models.ForeignKey(Club, related_name="bounties", on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    needed = models.PositiveSmallIntegerField(help_text="How many copies fill the bounty.")
    filled = models.PositiveSmallIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
    active = models.BooleanField(default=True, help_text="Untick to take this bounty away (a new one replaces it).")
    last_sacrificed = models.DateTimeField(null=True, blank=True, help_text="When a copy was last given to this bounty. 5 days without one and a new bounty replaces it.")

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "bounties"

    def __str__(self):
        return f"{self.club} ({self.kind}, {self.filled}/{self.needed})"


class BountyStock(models.Model):
    """Old bounty market stock (one row per sacrificed copy). Not used any more: migration 0042 turned these rows into BountyListing rows."""

    club = models.ForeignKey(Club, related_name="bounty_stock", on_delete=models.CASCADE)
    tier = models.CharField(max_length=12, help_text="normal, shiny or prismatic")
    seller_id = models.BigIntegerField(db_index=True, help_text="Discord ID of the player who sacrificed it.")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "id"]
        verbose_name_plural = "old bounty market stock (not used)"

    def __str__(self):
        return f"{self.club} ({self.tier}) from {self.seller_id}"


class BountyListing(models.Model):
    """One club for sale in /bounty market as a Dark Void copy. Sacrificing a copy of the club puts it up with 3 copies shared by everyone."""

    club = models.OneToOneField(Club, related_name="bounty_listing", on_delete=models.CASCADE)
    stock = models.PositiveSmallIntegerField(default=3, help_text="Copies left (shared by everyone). The listing goes when it reaches 0.")
    buyers = models.JSONField(default=list, blank=True, help_text="Discord IDs of the players who bought from this listing (one copy each). The bot fills this in by itself.")
    announced = models.BooleanField(default=True, help_text="Has the new-listing message been posted in the market channel? The bot fills this in by itself.")
    message_channel_id = models.BigIntegerField(null=True, blank=True, help_text="The channel of the new-listing message (the bot fills this in by itself).")
    message_id = models.BigIntegerField(null=True, blank=True, help_text="The new-listing message (the bot fills this in by itself).")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated", "id"]
        verbose_name_plural = "bounty market listings"

    def __str__(self):
        return f"{self.club} x{self.stock}"


class MarketSettings(models.Model):
    """The Dark Void Market announcements (/sacrifice marketchannel, /sacrifice marketpingrole). There is only one row."""

    channel_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="The channel where a message with a Buy button is posted when a club enters the Dark Void Market. Set it in Discord with "
        "/sacrifice marketchannel (run it with no channel to turn the messages off), or type the channel's ID here.",
    )
    ping_role_id = models.BigIntegerField(
        null=True,
        blank=True,
        help_text="A role that is pinged by those messages. Set it in Discord with /sacrifice marketpingrole, or type the role's ID here. Leave blank for no ping.",
    )

    class Meta:
        verbose_name = "market settings"
        verbose_name_plural = "market settings"

    def __str__(self):
        return "Dark Void Market settings"


class BingoCard(models.Model):
    """A player's Collection Bingo card (/bingo card): the 25 tiles, what is ticked, and the prizes waiting for /bingo claim."""

    player = models.OneToOneField("bd_models.Player", on_delete=models.CASCADE, related_name="bingo_card")
    data = models.JSONField(default=dict, blank=True, help_text="The card, its ticks, the waiting prizes and the reroll count. Better not to edit by hand.")
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Bingo card of {self.player_id}"
