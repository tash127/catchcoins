# Generated for the Small Energy Pack

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0036_season_extras_find'),
    ]

    operations = [
        migrations.AlterField(
            model_name='shopitem',
            name='key',
            field=models.CharField(choices=[('club_pack', 'Club Pack'), ('legacy_pack', 'Legacy Pack'), ('shiny_pack', 'Shiny Pack'), ('prismatic_pack', 'Prismatic Pack'), ('lottery_ticket', 'Lottery Ticket'), ('gold_ticket', 'Gold Lottery Ticket'), ('quest_reroll', 'Quest Reroll'), ('streak_revive', 'Streak Revive Token'), ('family_fragment', 'League Fragment'), ('xp_boost', 'XP Boost'), ('penalty_pass', 'Penalty Pass'), ('redcard_run', 'Red Card Run'), ('redcard_extreme', 'Extreme Extra Try'), ('attack_chest', 'Attack Chest'), ('shard_box', 'Manager Shard Box'), ('attack_chest_plus', 'Attack Chest Plus'), ('attack_chest_ultra', 'Ultra Attack Chest'), ('attack_token', 'Attack Token'), ('hp_token', 'HP Token'), ('odyssey_charm', 'Odyssey Charm'), ('charm_slot', 'Extra Charm Slot'), ('arena_skin', 'Arena Skin'), ('energy_refill', 'Season Energy Refill'), ('energy_pack', 'Small Energy Pack')], help_text='Which shop item this changes. Add one row per item you want to change.', max_length=30, unique=True),
        ),
        migrations.AlterField(
            model_name='shopitem',
            name='limit',
            field=models.PositiveIntegerField(blank=True, help_text='Only for the League Fragment and the Quest Reroll (how many a player can buy / use per week) and the Red Card Run, Extreme Extra Try and Small Energy Pack (how many a player can buy per day). Leave blank for the normal limit.', null=True),
        ),
    ]
