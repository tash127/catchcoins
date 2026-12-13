import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


DEFAULT_REWARDS = (
    ("easy", 250, "", 0), ("easy", 0, "club_pack", 1), ("easy", 0, "lottery_ticket", 1),
    ("hard", 500, "", 0), ("hard", 0, "club_pack", 2), ("hard", 0, "gold_ticket", 1),
    ("extreme", 1000, "", 0), ("extreme", 0, "club_pack", 5), ("extreme", 0, "shiny_pack", 1),
    ("friend_win", 750, "", 0), ("friend_win", 0, "gold_ticket", 2), ("friend_win", 0, "legacy_pack", 1),
    ("loss", 100, "", 0), ("loss", 0, "lottery_ticket", 1),
)


def seed_derby(apps, schema_editor):
    """Create the settings row with the starting rewards (only if there is no settings row yet)."""
    DerbySettings = apps.get_model("catchcoins", "DerbySettings")
    DerbyReward = apps.get_model("catchcoins", "DerbyReward")
    if DerbySettings.objects.exists():
        return
    config = DerbySettings.objects.create()
    for outcome, coins, item, quantity in DEFAULT_REWARDS:
        DerbyReward.objects.create(config=config, outcome=outcome, coins=coins, item=item, item_quantity=quantity or 1)


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0021_quests_and_run_tickets'),
    ]

    operations = [
        migrations.CreateModel(
            name='DerbySettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('enabled', models.BooleanField(default=True, help_text='Untick to switch /derbyclash off.')),
                ('cooldown_minutes', models.PositiveIntegerField(default=15, help_text='Minutes a player waits after a match (against the bot or a friend) before the next one.')),
                ('turn_seconds', models.PositiveIntegerField(default=60, help_text='Seconds a player has to pick an attack. Three turns in a row without a pick counts as a resign.', validators=[django.core.validators.MinValueValidator(10)])),
            ],
            options={
                'verbose_name': 'derby clash settings',
                'verbose_name_plural': 'derby clash settings',
            },
        ),
        migrations.CreateModel(
            name='Manager',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(help_text="The manager's name, shown under his picture.", max_length=60, unique=True)),
                ('image', models.ImageField(help_text='His picture. It is cropped to fill a square box, so keep his face in the middle.', upload_to='catchcoins/managers/')),
                ('enabled', models.BooleanField(default=True, help_text='Untick to stop shards for him from dropping. Players who already own him keep him.')),
                ('starter', models.BooleanField(default=False, help_text='Tick for the manager every player starts with (no shards needed). Only one manager can be the starter: ticking this un-ticks the others. If no manager is the starter, players get a plain built-in one.')),
                ('shards_needed', models.PositiveSmallIntegerField(default=4, help_text='How many shards a player collects to unlock him. Ignored for the starter.', validators=[django.core.validators.MinValueValidator(1)])),
                ('hp_boost', models.PositiveIntegerField(default=0, help_text='HP added to every club of the squad in Derby Clash while he is your manager (for example 20).')),
                ('atk_boost', models.PositiveIntegerField(default=0, help_text='Damage added to every hit your clubs make in Derby Clash while he is your manager (for example 3).')),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.AlterField(
            model_name='shopitem',
            name='key',
            field=models.CharField(choices=[('club_pack', 'Club pack'), ('legacy_pack', 'Legacy pack'), ('shiny_pack', 'Shiny pack'), ('prismatic_pack', 'Prismatic pack'), ('lottery_ticket', 'Lottery ticket'), ('gold_ticket', 'Gold lottery ticket'), ('quest_reroll', 'Quest reroll'), ('streak_revive', 'Streak revive token'), ('family_fragment', 'League fragment'), ('xp_boost', 'XP boost'), ('penalty_pass', 'Penalty pass'), ('redcard_run', 'Red Card Run'), ('redcard_extreme', 'Extreme extra try'), ('attack_chest', 'Attack chest'), ('shard_box', 'Manager shard box')], help_text='Which shop item this changes. Add one row per item you want to change.', max_length=30, unique=True),
        ),
        migrations.AlterField(
            model_name='shopitem',
            name='position',
            field=models.IntegerField(blank=True, help_text='Where it appears in the shop (lower first). The normal order uses 10, 20, 30... in this order: club pack, legacy pack, shiny pack, prismatic pack, lottery ticket, gold ticket, quest reroll, streak revive, league fragment, XP boost, penalty pass, Red Card Run, Extreme extra try, Attack chest, Manager shard box. Leave blank to keep its normal spot.', null=True),
        ),
        migrations.CreateModel(
            name='DerbyReward',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('outcome', models.CharField(choices=[('easy', 'Win against the Easy bot'), ('hard', 'Win against the Hard bot'), ('extreme', 'Win against the Extreme bot'), ('friend_win', 'Win against a friend'), ('loss', 'Lose a match (against the bot or a friend)')], help_text='When this reward is given.', max_length=12)),
                ('coins', models.PositiveIntegerField(default=0, help_text='Coins to give (0 for none).')),
                ('item', models.CharField(blank=True, choices=[('club_pack', 'Club pack'), ('legacy_pack', 'Legacy pack'), ('shiny_pack', 'Shiny pack'), ('prismatic_pack', 'Prismatic pack'), ('lottery_ticket', 'Lottery ticket'), ('gold_ticket', 'Gold lottery ticket'), ('attack_chest', 'Attack chest'), ('shard_box', 'Manager shard box'), ('rc_ticket', 'Red Card Run ticket'), ('rc_extreme_ticket', 'Extreme run ticket')], help_text="A stored item to give (it goes into the player's inventory). Leave blank for none.", max_length=20)),
                ('item_quantity', models.PositiveIntegerField(default=1, help_text='How many of the item.')),
                ('config', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='rewards', to='catchcoins.derbysettings')),
            ],
            options={
                'ordering': ['outcome', 'id'],
            },
        ),
        migrations.RunPython(seed_derby, migrations.RunPython.noop),
    ]
