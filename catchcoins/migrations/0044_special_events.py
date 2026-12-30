# Update 3: Special events switches (Blood Moon moves here, plus Blue Hour and Singularity Night), Cosmic Pack / Blood Moon Chest as pass rewards,
# and the Transfer Agent's new schedule (2 visits a day between 13:00 and 23:00).

import django.core.validators
from django.db import migrations, models


def move_blood_moon(apps, schema_editor):
    """Keep the Blood Moon switch as it was."""
    Spawn = apps.get_model("catchcoins", "SpawnSettings")
    Events = apps.get_model("catchcoins", "SpecialEvents")
    old = Spawn.objects.first()
    Events.objects.get_or_create(pk=1, defaults={"blood_moon": bool(old and old.blood_moon)})


def new_hours(apps, schema_editor):
    Agent = apps.get_model("catchcoins", "AgentSettings")
    Agent.objects.filter(earliest_hour=8, latest_hour=12).update(earliest_hour=13, latest_hour=23)


def no_op(apps, schema_editor):
    pass


def move_back(apps, schema_editor):
    Spawn = apps.get_model("catchcoins", "SpawnSettings")
    Events = apps.get_model("catchcoins", "SpecialEvents")
    row = Events.objects.first()
    if row is not None:
        Spawn.objects.update(blood_moon=bool(row.blood_moon))


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0043_blood_moon'),
    ]

    operations = [
        migrations.CreateModel(
            name='SpecialEvents',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('blood_moon', models.BooleanField(default=False, help_text='Blood Moon: the clubs on the Sacrifice Altar (the running bounties) are 3 times as likely to turn up, and they appear on a red background.')),
                ('blue_hour', models.BooleanField(default=False, help_text='Blue Hour: shiny clubs are 3 times as likely to turn up (spawns, guess modes, packs and everything else that rolls a version).')),
                ('singularity_night', models.BooleanField(default=False, help_text='Singularity Night: the 3 rarest versions are twice as likely: cosmic 1 in 75, eclipse 1 in 250, supernova 1 in 500.')),
            ],
            options={
                'verbose_name': 'special events',
                'verbose_name_plural': 'special events',
            },
        ),
        migrations.RunPython(move_blood_moon, move_back),
        migrations.RemoveField(
            model_name='spawnsettings',
            name='blood_moon',
        ),
        migrations.AddField(
            model_name='agentsettings',
            name='min_gap_minutes',
            field=models.PositiveIntegerField(default=180, help_text='The least time between the END of one visit and the START of the next one on the same day.'),
        ),
        migrations.AddField(
            model_name='agentsettings',
            name='visits_per_day',
            field=models.PositiveIntegerField(default=2, help_text='How many times he visits each day (1 to 4). If they do not fit in the hours above, he visits less often.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(4)]),
        ),
        migrations.AlterField(
            model_name='agentsettings',
            name='earliest_hour',
            field=models.PositiveIntegerField(default=13, help_text='His visits start from this hour (UK time, 0 to 23).', validators=[django.core.validators.MaxValueValidator(23)]),
        ),
        migrations.AlterField(
            model_name='agentsettings',
            name='latest_hour',
            field=models.PositiveIntegerField(default=23, help_text='...and every visit is over by this hour (UK time, 1 to 24). The times in between are random.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(24)]),
        ),
        migrations.AlterField(
            model_name='clubpasstier',
            name='item',
            field=models.CharField(blank=True, choices=[('club_pack', 'Club Pack'), ('legacy_pack', 'Legacy Pack'), ('shiny_pack', 'Shiny Pack'), ('prismatic_pack', 'Prismatic Pack'), ('cosmic_pack', 'Cosmic Pack'), ('blood_chest', 'Blood Moon Chest'), ('quest_reroll', 'Quest Reroll'), ('streak_revive', 'Streak Revive Token'), ('spotlight_token', 'Spotlight Club Token'), ('lottery_ticket', 'Lottery Ticket'), ('gold_ticket', 'Gold Lottery Ticket'), ('penalty_pass', 'Penalty Pass'), ('rc_ticket', 'Red Card Run Ticket'), ('rc_extreme_ticket', 'Extreme Run Ticket'), ('attack_chest', 'Attack Chest'), ('shard_box', 'Manager Shard Box'), ('attack_chest_plus', 'Attack Chest Plus'), ('attack_chest_ultra', 'Ultra Attack Chest'), ('attack_token', 'Attack Token'), ('hp_token', 'HP Token'), ('odyssey_charm', 'Odyssey Charm'), ('charm_slot', 'Extra Charm Slot'), ('arena_skin', 'Arena Skin')], help_text="Item reward: which shop item (it goes into the player's inventory).", max_length=20),
        ),
        migrations.AlterField(
            model_name='shopitem',
            name='key',
            field=models.CharField(choices=[('club_pack', 'Club Pack'), ('legacy_pack', 'Legacy Pack'), ('shiny_pack', 'Shiny Pack'), ('prismatic_pack', 'Prismatic Pack'), ('cosmic_pack', 'Cosmic Pack'), ('blood_chest', 'Blood Moon Chest'), ('lottery_ticket', 'Lottery Ticket'), ('gold_ticket', 'Gold Lottery Ticket'), ('quest_reroll', 'Quest Reroll'), ('streak_revive', 'Streak Revive Token'), ('family_fragment', 'League Fragment'), ('xp_boost', 'XP Boost'), ('penalty_pass', 'Penalty Pass'), ('redcard_run', 'Red Card Run'), ('redcard_extreme', 'Extreme Extra Try'), ('attack_chest', 'Attack Chest'), ('shard_box', 'Manager Shard Box'), ('attack_chest_plus', 'Attack Chest Plus'), ('attack_chest_ultra', 'Ultra Attack Chest'), ('attack_token', 'Attack Token'), ('hp_token', 'HP Token'), ('odyssey_charm', 'Odyssey Charm'), ('charm_slot', 'Extra Charm Slot'), ('arena_skin', 'Arena Skin'), ('energy_refill', 'Season Energy Refill'), ('energy_pack', 'Small Energy Pack'), ('big_energy_pack', 'Big Energy Pack')], help_text='Which shop item this changes. Add one row per item you want to change.', max_length=30, unique=True),
        ),
        migrations.RunPython(new_hours, no_op),
    ]
