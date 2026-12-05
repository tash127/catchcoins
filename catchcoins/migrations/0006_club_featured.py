from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0005_clubfamily_club_family_enabled"),
    ]

    operations = [
        migrations.AddField(
            model_name="club",
            name="featured",
            field=models.BooleanField(
                default=False,
                help_text="Featured clubs pay extra coins when guessed correctly in /guesstheclub.",
            ),
        ),
    ]
