from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catchcoins", "0016_eclipse"),
    ]

    operations = [
        migrations.CreateModel(
            name="ShopItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "key",
                    models.CharField(
                        choices=[
                            ("club_pack", "Club pack"),
                            ("legacy_pack", "Legacy pack"),
                            ("shiny_pack", "Shiny pack"),
                            ("prismatic_pack", "Prismatic pack"),
                            ("lottery_ticket", "Lottery ticket"),
                            ("gold_ticket", "Gold lottery ticket"),
                            ("quest_reroll", "Quest reroll"),
                            ("streak_revive", "Streak revive token"),
                            ("family_fragment", "League fragment"),
                            ("xp_boost", "XP boost"),
                            ("penalty_pass", "Penalty pass"),
                        ],
                        help_text="Which shop item this changes. Add one row per item you want to change.",
                        max_length=30,
                        unique=True,
                    ),
                ),
                (
                    "enabled",
                    models.BooleanField(
                        default=True,
                        help_text="Untick to take the item out of /club shop. Players keep what they already bought.",
                    ),
                ),
                (
                    "price",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="New price in coins. Leave blank to keep the normal price.",
                        null=True,
                    ),
                ),
                (
                    "position",
                    models.IntegerField(
                        blank=True,
                        help_text="Where it appears in the shop (lower first). The normal order uses 10, 20, 30... in this order: club pack, legacy pack, shiny pack, prismatic pack, lottery ticket, gold ticket, quest reroll, streak revive, league fragment, XP boost, penalty pass. Leave blank to keep its normal spot.",
                        null=True,
                    ),
                ),
                (
                    "limit",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="Only for the League fragment and the Quest reroll: how many a player can buy / use per week. Leave blank for the normal limit.",
                        null=True,
                    ),
                ),
                (
                    "sale_price",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="Sale price in coins. It replaces the price above until the sale ends. Leave blank for no sale.",
                        null=True,
                    ),
                ),
                (
                    "sale_ends",
                    models.DateTimeField(
                        blank=True,
                        help_text="When the sale stops. Leave blank to run it until you remove the sale price.",
                        null=True,
                    ),
                ),
                (
                    "name",
                    models.CharField(
                        blank=True,
                        help_text="A different name for the item in the shop. Leave blank for the normal name.",
                        max_length=60,
                    ),
                ),
                (
                    "description",
                    models.CharField(
                        blank=True,
                        help_text="A different one-line description in the shop. Leave blank for the normal text.",
                        max_length=100,
                    ),
                ),
            ],
            options={
                "verbose_name": "shop item",
                "verbose_name_plural": "shop items",
                "ordering": ["position", "key"],
            },
        ),
    ]
