# Season cup settings, max Season energy 30, the Big Energy Pack and a daily limit on the Season Energy Refill

import django.core.validators
from django.db import migrations, models


def energy_to_30(apps, schema_editor):
    """The max Season energy goes from 25 to 30 for everyone, also where the admin panel's saved row still says 25."""
    SeasonSettings = apps.get_model("catchcoins", "SeasonSettings")
    SeasonSettings.objects.filter(energy_max=25).update(energy_max=30)


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0039_bounty_market'),
    ]

    operations = [
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_enabled',
            field=models.BooleanField(default=True, help_text='Untick to stop new seasons from getting a cup. Seasons that already have one finish it.'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_energy_cost',
            field=models.PositiveIntegerField(default=5, help_text='Season energy a cup match costs (taken when it starts).'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_loss_coins',
            field=models.PositiveIntegerField(default=100, help_text='Coins for losing a cup match (and so leaving the cup, the final included).'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_round_coins',
            field=models.PositiveIntegerField(default=500, help_text='Coins for winning a cup round (every round except the final).'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_round_packs',
            field=models.PositiveIntegerField(default=1, help_text='Club packs for winning a cup round (every round except the final).'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_win_chests',
            field=models.PositiveIntegerField(default=1, help_text='Attack Chest Plus for winning the cup.'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_win_coins',
            field=models.PositiveIntegerField(default=3500, help_text='Coins for winning the cup (the final). This replaces the round prize.'),
        ),
        migrations.AddField(
            model_name='seasonsettings',
            name='cup_win_prismatic_packs',
            field=models.PositiveIntegerField(default=1, help_text='Prismatic packs for winning the cup.'),
        ),
        migrations.AlterField(
            model_name='seasonsettings',
            name='energy_max',
            field=models.PositiveIntegerField(default=30, help_text='The most Season energy a player can hold.', validators=[django.core.validators.MinValueValidator(1)]),
        ),
        migrations.AlterField(
            model_name='shopitem',
            name='key',
            field=models.CharField(choices=[('club_pack', 'Club Pack'), ('legacy_pack', 'Legacy Pack'), ('shiny_pack', 'Shiny Pack'), ('prismatic_pack', 'Prismatic Pack'), ('lottery_ticket', 'Lottery Ticket'), ('gold_ticket', 'Gold Lottery Ticket'), ('quest_reroll', 'Quest Reroll'), ('streak_revive', 'Streak Revive Token'), ('family_fragment', 'League Fragment'), ('xp_boost', 'XP Boost'), ('penalty_pass', 'Penalty Pass'), ('redcard_run', 'Red Card Run'), ('redcard_extreme', 'Extreme Extra Try'), ('attack_chest', 'Attack Chest'), ('shard_box', 'Manager Shard Box'), ('attack_chest_plus', 'Attack Chest Plus'), ('attack_chest_ultra', 'Ultra Attack Chest'), ('attack_token', 'Attack Token'), ('hp_token', 'HP Token'), ('odyssey_charm', 'Odyssey Charm'), ('charm_slot', 'Extra Charm Slot'), ('arena_skin', 'Arena Skin'), ('energy_refill', 'Season Energy Refill'), ('energy_pack', 'Small Energy Pack'), ('big_energy_pack', 'Big Energy Pack')], help_text='Which shop item this changes. Add one row per item you want to change.', max_length=30, unique=True),
        ),
        migrations.AlterField(
            model_name='shopitem',
            name='limit',
            field=models.PositiveIntegerField(blank=True, help_text='Only for the League Fragment and the Quest Reroll (how many a player can buy / use per week) and the Red Card Run, Extreme Extra Try, Small Energy Pack, Big Energy Pack and Season Energy Refill (how many a player can buy per day). Leave blank for the normal limit.', null=True),
        ),
        migrations.RunPython(energy_to_30, migrations.RunPython.noop),
    ]
