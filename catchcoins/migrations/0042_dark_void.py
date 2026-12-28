# Dark Void: a new club version (only from the bounty market), the bounty market listings with shared stock, and bounties that only take prismatic copies

from django.db import migrations, models
import django.db.models.deletion


def stock_to_listings(apps, schema_editor):
    """Every club with copies waiting in the old market becomes one listing of at most 3 Dark Void copies. The old rows go."""
    BountyStock = apps.get_model("catchcoins", "BountyStock")
    BountyListing = apps.get_model("catchcoins", "BountyListing")
    counts = {}
    for club_id in BountyStock.objects.values_list("club_id", flat=True):
        counts[club_id] = counts.get(club_id, 0) + 1
    for club_id, amount in counts.items():
        BountyListing.objects.get_or_create(club_id=club_id, defaults={"stock": min(3, amount), "buyers": []})
    BountyStock.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0041_transfer_agent'),
    ]

    operations = [
        migrations.AddField(
            model_name='clubownership',
            name='darkvoid_count',
            field=models.PositiveIntegerField(default=0, help_text="How many of this club's copies are the Dark Void variant (only from the bounty market)."),
        ),
        migrations.AlterField(
            model_name='bounty',
            name='kind',
            field=models.CharField(choices=[('normal', 'Normal (base, legacy or featured copies)'), ('shiny', 'Shiny copies'), ('special', 'Prismatic copies')], max_length=10),
        ),
        migrations.AlterModelOptions(
            name='bountystock',
            options={'ordering': ['-created', 'id'], 'verbose_name_plural': 'old bounty market stock (not used)'},
        ),
        migrations.AlterField(
            model_name='bountystock',
            name='seller_id',
            field=models.BigIntegerField(db_index=True, help_text='Discord ID of the player who sacrificed it.'),
        ),
        migrations.CreateModel(
            name='BountyListing',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('stock', models.PositiveSmallIntegerField(default=3, help_text='Copies left (shared by everyone). The listing goes when it reaches 0.')),
                ('buyers', models.JSONField(blank=True, default=list, help_text='Discord IDs of the players who bought from this listing (one copy each). The bot fills this in by itself.')),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('updated', models.DateTimeField(auto_now=True)),
                ('club', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='bounty_listing', to='catchcoins.club')),
            ],
            options={
                'verbose_name_plural': 'bounty market listings',
                'ordering': ['-updated', 'id'],
            },
        ),
        migrations.RunPython(stock_to_listings, migrations.RunPython.noop),
    ]
