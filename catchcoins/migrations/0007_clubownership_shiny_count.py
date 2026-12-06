from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0006_club_featured"),
    ]

    operations = [
        migrations.AddField(
            model_name="clubownership",
            name="shiny_count",
            field=models.PositiveIntegerField(
                default=0,
                help_text="How many of this club's catches were the shiny variant.",
            ),
        ),
    ]
