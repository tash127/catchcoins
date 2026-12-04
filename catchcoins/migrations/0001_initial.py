from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Club",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(help_text="The correct club name.", max_length=100)),
                (
                    "image",
                    models.ImageField(
                        help_text="The picture players have to identify (e.g. the club badge).",
                        upload_to="catchcoins/clubs/",
                    ),
                ),
                (
                    "alternative_names",
                    models.TextField(
                        blank=True,
                        help_text="Other accepted answers, separated by commas or new lines (e.g. Man United, Manchester Utd).",
                    ),
                ),
            ],
        ),
    ]
