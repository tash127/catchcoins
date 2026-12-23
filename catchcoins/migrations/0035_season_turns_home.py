import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0034_season_settings'),
    ]

    operations = [
        migrations.AddField(
            model_name='seasonsettings',
            name='turns_each',
            field=models.PositiveIntegerField(default=15, help_text='Attacks each side gets in a match. If nobody is wiped out by then it is a draw (15 = 30 attacks in total).', validators=[django.core.validators.MinValueValidator(1)]),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='home_damage_bonus',
            field=models.PositiveIntegerField(default=5, help_text='Home advantage: extra damage every hit does when the home side attacks.'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='home_guard_bonus',
            field=models.PositiveIntegerField(default=5, help_text='Home advantage: damage taken from every hit is this much lower for the home side.'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='home_player_too',
            field=models.BooleanField(default=False, help_text="Tick to give the player the home advantage too when the match is at home. Unticked, only the league's bots get it."),
        ),
    ]
