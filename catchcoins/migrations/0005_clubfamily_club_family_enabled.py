import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0004_clubownership_count"),
    ]

    operations = [
        migrations.CreateModel(
            name="ClubFamily",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "name",
                    models.CharField(
                        help_text="Name of the family, e.g. Italy, England or National Teams.",
                        max_length=100,
                        unique=True,
                    ),
                ),
                (
                    "position",
                    models.PositiveIntegerField(
                        default=0,
                        help_text="Families with lower numbers are shown first in the collection.",
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "club families",
                "ordering": ["position", "name"],
            },
        ),
        migrations.AddField(
            model_name="club",
            name="enabled",
            field=models.BooleanField(
                default=True,
                help_text="Untick to hide this club from the game, packs and collection without deleting it.",
            ),
        ),
        migrations.AddField(
            model_name="club",
            name="family",
            field=models.ForeignKey(
                blank=True,
                help_text="Optional group this club belongs to. Only changes how it is shown in the collection.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="clubs",
                to="catchcoins.clubfamily",
            ),
        ),
    ]
