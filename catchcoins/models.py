from django.db import models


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
