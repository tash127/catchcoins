import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0010_leaguelogo"),
    ]

    operations = [
        migrations.CreateModel(
            name="SpotlightClub",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "price",
                    models.PositiveIntegerField(default=1000, help_text="What this club costs in coins."),
                ),
                (
                    "enabled",
                    models.BooleanField(
                        default=True,
                        help_text="Untick to take it out of the shop without deleting it. Players keep what they bought.",
                    ),
                ),
                (
                    "position",
                    models.PositiveIntegerField(
                        default=0,
                        help_text="Spotlight clubs with lower numbers are shown first (the shop shows at most 15).",
                    ),
                ),
                (
                    "club",
                    models.OneToOneField(
                        help_text="The club to put in the SPOTLIGHT CLUBS section of /club shop.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="spotlight",
                        to="catchcoins.club",
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "spotlight clubs",
                "ordering": ["position", "id"],
            },
        ),
    ]
