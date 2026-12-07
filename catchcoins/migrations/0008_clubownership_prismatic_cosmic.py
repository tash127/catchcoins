from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catchcoins", "0007_clubownership_shiny_count"),
    ]

    operations = [
        migrations.AddField(
            model_name="clubownership",
            name="prismatic_count",
            field=models.PositiveIntegerField(
                default=0,
                help_text="How many of this club's copies are the prismatic variant.",
            ),
        ),
        migrations.AddField(
            model_name="clubownership",
            name="cosmic_count",
            field=models.PositiveIntegerField(
                default=0,
                help_text="How many of this club's copies are the cosmic variant.",
            ),
        ),
    ]
