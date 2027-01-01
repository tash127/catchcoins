# Update 5: Altar page 3 (legacy bounties), the Income Token as a club pass reward, and managers needing 5 shards.

import django.core.validators
from django.db import migrations, models


def five_shards(apps, schema_editor):
    """Every manager now needs 5 shards (the starter ignores the number)."""
    apps.get_model("catchcoins", "Manager").objects.all().update(shards_needed=5)


def no_op(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0044_special_events'),
    ]

    operations = [
        migrations.AlterField(
            model_name='bounty',
            name='kind',
            field=models.CharField(choices=[('normal', 'Normal (base, legacy or featured copies)'), ('shiny', 'Shiny copies'), ('special', 'Prismatic copies'), ('legacy', 'Legacy club, normal copies (page 3)'), ('legshiny', 'Legacy club, shiny copies (page 3)')], max_length=10),
        ),
        migrations.AlterField(
            model_name='clubpasstier',
            name='item',
            field=models.CharField(blank=True, choices=[('club_pack', 'Club Pack'), ('legacy_pack', 'Legacy Pack'), ('shiny_pack', 'Shiny Pack'), ('prismatic_pack', 'Prismatic Pack'), ('cosmic_pack', 'Cosmic Pack'), ('blood_chest', 'Blood Moon Chest'), ('quest_reroll', 'Quest Reroll'), ('streak_revive', 'Streak Revive Token'), ('spotlight_token', 'Spotlight Club Token'), ('lottery_ticket', 'Lottery Ticket'), ('gold_ticket', 'Gold Lottery Ticket'), ('penalty_pass', 'Penalty Pass'), ('rc_ticket', 'Red Card Run Ticket'), ('rc_extreme_ticket', 'Extreme Run Ticket'), ('attack_chest', 'Attack Chest'), ('shard_box', 'Manager Shard Box'), ('attack_chest_plus', 'Attack Chest Plus'), ('attack_chest_ultra', 'Ultra Attack Chest'), ('attack_token', 'Attack Token'), ('hp_token', 'HP Token'), ('odyssey_charm', 'Odyssey Charm'), ('charm_slot', 'Extra Charm Slot'), ('arena_skin', 'Arena Skin'), ('income_token', 'Income Token')], help_text="Item reward: which shop item (it goes into the player's inventory).", max_length=20),
        ),
        migrations.AlterField(
            model_name='manager',
            name='shards_needed',
            field=models.PositiveSmallIntegerField(default=5, help_text='How many shards a player collects to unlock him. Ignored for the starter.', validators=[django.core.validators.MinValueValidator(1)]),
        ),
        migrations.RunPython(five_shards, no_op),
    ]
