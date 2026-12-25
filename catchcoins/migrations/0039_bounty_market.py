# Generated for the bounty market (/bounty market) and the 5-day bounty replacement

from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


def start_the_clock(apps, schema_editor):
    """Bounties that already have copies in them start their 5 days now, so none is replaced the moment this update lands."""
    Bounty = apps.get_model("catchcoins", "Bounty")
    Bounty.objects.filter(active=True, filled__gt=0).update(last_sacrificed=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0038_bingo_card'),
    ]

    operations = [
        migrations.AddField(
            model_name='bounty',
            name='last_sacrificed',
            field=models.DateTimeField(blank=True, help_text='When a copy was last given to this bounty. 5 days without one and a new bounty replaces it.', null=True),
        ),
        migrations.CreateModel(
            name='BountyStock',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('tier', models.CharField(help_text='normal, shiny or prismatic', max_length=12)),
                ('seller_id', models.BigIntegerField(db_index=True, help_text="Discord ID of the player who sacrificed it (they can't buy it back).")),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('club', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='bounty_stock', to='catchcoins.club')),
            ],
            options={
                'verbose_name_plural': 'bounty market stock',
                'ordering': ['-created', 'id'],
            },
        ),
        migrations.RunPython(start_the_clock, migrations.RunPython.noop),
    ]
