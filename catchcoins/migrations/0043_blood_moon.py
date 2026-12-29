# Blood Moon: a switch in the spawn settings (admin panel). While it is on, the clubs on the Sacrifice Altar spawn 3 times more often.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0042_dark_void'),
    ]

    operations = [
        migrations.AddField(
            model_name='spawnsettings',
            name='blood_moon',
            field=models.BooleanField(default=False, help_text='Blood Moon: while this is ticked, the clubs on the Sacrifice Altar (the running bounties) spawn 3 times more often, and their natural spawns get a red background. Untick it to end the event.'),
        ),
    ]
