from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0002_clubownership"),
    ]

    operations = [
        migrations.AddField(
            model_name="club",
            name="is_legacy",
            field=models.BooleanField(
                default=False,
                help_text="Tick for old/legendary logos. Only changes how the club is shown in the collection.",
            ),
        ),
    ]
