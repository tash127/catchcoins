from django.db import migrations, models


def copy_cooldown(apps, schema_editor):
    """Roulette against a friend starts with the same length the shared roulette cooldown had."""
    DerbySettings = apps.get_model("catchcoins", "DerbySettings")
    for row in DerbySettings.objects.all():
        row.roulette_friend_cooldown_minutes = row.roulette_cooldown_minutes
        row.save(update_fields=["roulette_friend_cooldown_minutes"])


class Migration(migrations.Migration):

    dependencies = [
        ("catchcoins", "0027_derby_update"),
    ]

    operations = [
        migrations.AddField(
            model_name="derbysettings",
            name="roulette_friend_cooldown_minutes",
            field=models.PositiveIntegerField(default=30, help_text="Minutes a player waits after a /derbyclash roulette match against a friend before the next one. Separate from roulette against the bot."),
        ),
        migrations.AlterField(
            model_name="derbysettings",
            name="roulette_cooldown_minutes",
            field=models.PositiveIntegerField(default=30, help_text="Minutes a player waits after a /derbyclash roulette match against the bot before the next one. Roulette has its own cooldown, separate from the normal matches and from roulette against a friend."),
        ),
        migrations.RunPython(copy_cooldown, migrations.RunPython.noop),
    ]
