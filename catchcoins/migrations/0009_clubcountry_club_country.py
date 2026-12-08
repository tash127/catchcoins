import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0008_clubownership_prismatic_cosmic"),
    ]

    operations = [
        migrations.CreateModel(
            name="ClubCountry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "name",
                    models.CharField(
                        help_text="Name of the country, e.g. Portugal. Players never see this.",
                        max_length=100,
                        unique=True,
                    ),
                ),
                (
                    "position",
                    models.PositiveIntegerField(
                        default=0,
                        help_text="Countries with lower numbers come first inside the Other clubs group.",
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "club countries",
                "ordering": ["position", "name"],
            },
        ),
        migrations.AddField(
            model_name="club",
            name="country",
            field=models.ForeignKey(
                blank=True,
                help_text="Only used to keep clubs from the same country together in the Other clubs group. Players never see it.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="clubs",
                to="catchcoins.clubcountry",
            ),
        ),
    ]
