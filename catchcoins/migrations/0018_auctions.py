import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catchcoins", "0017_shop_items"),
    ]

    operations = [
        migrations.CreateModel(
            name="AuctionSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "channel_id",
                    models.BigIntegerField(
                        blank=True,
                        help_text="The channel where every auction, bid and result is posted. Set it in Discord with /auction channel (or type the channel's ID here). Nobody can list a club until a channel is set.",
                        null=True,
                    ),
                ),
                (
                    "bot_auctions",
                    models.BooleanField(
                        default=True,
                        help_text="Tick to run the weekly bot auction: every Monday the bot puts a random prismatic or cosmic club up for auction (starts at 100 coins, runs 7 days). Untick to stop new ones.",
                    ),
                ),
            ],
            options={
                "verbose_name": "auction settings",
                "verbose_name_plural": "auction settings",
            },
        ),
        migrations.CreateModel(
            name="Auction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "tier",
                    models.CharField(
                        default="normal",
                        help_text="Which copy of the club is for sale: normal, shiny, prismatic, cosmic or eclipse.",
                        max_length=10,
                    ),
                ),
                ("start_price", models.PositiveIntegerField(default=100, help_text="The lowest first bid, in coins.")),
                (
                    "target_price",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="The price the seller hopes to get. It is only shown to bidders as a guide; reaching it doesn't end the auction.",
                        null=True,
                    ),
                ),
                (
                    "bid",
                    models.PositiveIntegerField(
                        default=0, help_text="The highest bid so far (these coins are held until the auction ends)."
                    ),
                ),
                ("bid_count", models.PositiveIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("active", "Running"),
                            ("sold", "Sold"),
                            ("ended", "Ended with no bids"),
                            ("cancelled", "Withdrawn by the seller"),
                        ],
                        db_index=True,
                        default="active",
                        max_length=10,
                    ),
                ),
                ("is_bot", models.BooleanField(default=False, help_text="Is this the weekly bot auction?")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "ends_at",
                    models.DateTimeField(
                        help_text="When it ends by itself: the highest bidder wins, or the club goes back to the seller if nobody bid. Player auctions last at most a month (the seller can end them sooner), the bot auction a week."
                    ),
                ),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                (
                    "channel_id",
                    models.BigIntegerField(blank=True, help_text="Where the auction message was posted.", null=True),
                ),
                (
                    "message_id",
                    models.BigIntegerField(blank=True, help_text="The auction message in that channel.", null=True),
                ),
                (
                    "bidder",
                    models.ForeignKey(
                        blank=True,
                        help_text="Who is winning right now. They get the club when the auction ends.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="auctions_leading",
                        to="bd_models.player",
                    ),
                ),
                (
                    "club",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="auctions", to="catchcoins.club"
                    ),
                ),
                (
                    "seller",
                    models.ForeignKey(
                        blank=True,
                        help_text="Who listed it. Empty for the weekly bot auction.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="auctions_listed",
                        to="bd_models.player",
                    ),
                ),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
    ]
