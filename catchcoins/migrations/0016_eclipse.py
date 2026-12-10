import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catchcoins", "0015_lottery_items_goldengloves"),
    ]

    operations = [
        migrations.AddField(
            model_name="clubownership",
            name="eclipse_count",
            field=models.PositiveIntegerField(
                default=0, help_text="How many of this club's copies are the eclipse variant."
            ),
        ),
        migrations.AlterField(
            model_name="clubpass",
            name="xp_per_tier",
            field=models.PositiveIntegerField(
                default=100,
                help_text="XP needed for each tier. Every club a player receives gives 1 XP (legacy or shiny 2, prismatic or cosmic 3, eclipse 4).",
                validators=[django.core.validators.MinValueValidator(1)],
            ),
        ),
        migrations.AlterField(
            model_name="clubpasstier",
            name="club_variant",
            field=models.CharField(
                choices=[
                    ("normal", "Normal"),
                    ("shiny", "Shiny"),
                    ("prismatic", "Prismatic"),
                    ("cosmic", "Cosmic"),
                    ("eclipse", "Eclipse"),
                ],
                default="normal",
                help_text="Club reward: which version the player gets (duplicates are fine).",
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="clubpasstier",
            name="frame",
            field=models.CharField(
                blank=True,
                choices=[
                    ("shiny", "Shiny"),
                    ("legacy", "Legacy"),
                    ("prismatic", "Prismatic"),
                    ("cosmic", "Cosmic"),
                    ("eclipse", "Eclipse"),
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
                ],
                help_text="Frame reward: which showcase frame the player unlocks.",
                max_length=20,
            ),
        ),
    ]
