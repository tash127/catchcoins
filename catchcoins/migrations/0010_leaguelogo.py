import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0009_clubcountry_club_country"),
    ]

    operations = [
        migrations.CreateModel(
            name="LeagueLogo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "name",
                    models.CharField(
                        help_text="Name of the whole logo, shown on its gallery page and in messages (e.g. Serie A).",
                        max_length=100,
                    ),
                ),
                (
                    "image",
                    models.ImageField(
                        help_text="The league logo. It is cut into 16 fragments (4 x 4) that players find at random.",
                        upload_to="catchcoins/logos/",
                    ),
                ),
                (
                    "family",
                    models.OneToOneField(
                        blank=True,
                        help_text="The family this logo belongs to (its page is the last one of that family in /club gallery). Leave empty for the logo of the Other clubs group (use only one).",
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="league_logo",
                        to="catchcoins.clubfamily",
                    ),
                ),
            ],
        ),
    ]
