from django.db import migrations

# The rewards the first Derby Clash migration (0022) put in the admin panel, and the ones that replace them now (Medium is new).
# A difficulty is only changed if its rows still match the old ones exactly, so rewards you edited yourself are left alone.
# (coins, item, quantity): a coins row has item "" and quantity 1.
OLD = {
    "hard": {(500, "", 1), (0, "club_pack", 2), (0, "gold_ticket", 1)},
    "extreme": {(1000, "", 1), (0, "club_pack", 5), (0, "shiny_pack", 1)},
}
NEW = {
    "medium": [(300, "", 1), (0, "club_pack", 1), (0, "gold_ticket", 1)],
    "hard": [(500, "", 1), (0, "club_pack", 3), (0, "gold_ticket", 1), (0, "legacy_pack", 1)],
    "extreme": [(1250, "", 1), (0, "club_pack", 3), (0, "shiny_pack", 1), (0, "gold_ticket", 1)],
}


def update_rewards(apps, schema_editor):
    DerbySettings = apps.get_model("catchcoins", "DerbySettings")
    DerbyReward = apps.get_model("catchcoins", "DerbyReward")
    config = DerbySettings.objects.first()
    if config is None:
        return  # no settings row: the built-in rewards are used and they are already the new ones
    for outcome, rows in NEW.items():
        current = list(DerbyReward.objects.filter(config=config, outcome=outcome))
        have = {(r.coins, r.item, r.item_quantity) for r in current}
        if current and (outcome not in OLD or have != OLD[outcome]):
            continue  # you changed it by hand (or it is already new): leave it
        if not current and not DerbyReward.objects.filter(config=config).exists():
            continue  # no reward rows at all: the built-in rewards are used
        DerbyReward.objects.filter(config=config, outcome=outcome).delete()
        for coins, item, quantity in rows:
            DerbyReward.objects.create(config=config, outcome=outcome, coins=coins, item=item, item_quantity=quantity)


class Migration(migrations.Migration):

    dependencies = [
        ("catchcoins", "0025_spawns_and_medium_derby"),
    ]

    operations = [
        migrations.RunPython(update_rewards, migrations.RunPython.noop),
    ]
