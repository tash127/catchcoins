# Update 5b: Dark Void Market announcements (channel, ping role, and the fields that remember what was already announced).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catchcoins', '0045_altar_legacy_income_token_manager_shards'),
    ]

    operations = [
        migrations.CreateModel(
            name='MarketSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('channel_id', models.BigIntegerField(blank=True, help_text="The channel where a message with a Buy button is posted when a club enters the Dark Void Market. Set it in Discord with /sacrifice marketchannel (run it with no channel to turn the messages off), or type the channel's ID here.", null=True)),
                ('ping_role_id', models.BigIntegerField(blank=True, help_text="A role that is pinged by those messages. Set it in Discord with /sacrifice marketpingrole, or type the role's ID here. Leave blank for no ping.", null=True)),
            ],
            options={
                'verbose_name': 'market settings',
                'verbose_name_plural': 'market settings',
            },
        ),
        migrations.AddField(
            model_name='bountylisting',
            name='announced',
            field=models.BooleanField(default=True, help_text='Has the new-listing message been posted in the market channel? The bot fills this in by itself.'),
        ),
        migrations.AddField(
            model_name='bountylisting',
            name='message_channel_id',
            field=models.BigIntegerField(blank=True, help_text='The channel of the new-listing message (the bot fills this in by itself).', null=True),
        ),
        migrations.AddField(
            model_name='bountylisting',
            name='message_id',
            field=models.BigIntegerField(blank=True, help_text='The new-listing message (the bot fills this in by itself).', null=True),
        ),
    ]
