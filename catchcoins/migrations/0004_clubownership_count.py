from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0003_club_is_legacy"),
    ]

    operations = [
        migrations.AddField(
            model_name="clubownership",
            name="count",
            field=models.PositiveIntegerField(
                default=1, help_text="How many times this player has caught this club."
            ),
        ),
    ]
