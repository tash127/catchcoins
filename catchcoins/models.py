from django.db import models


class Club(models.Model):
    name = models.CharField(max_length=100, help_text="The correct club name.")
    image = models.ImageField(
        upload_to="catchcoins/clubs/", help_text="The picture players have to identify (e.g. the club badge)."
    )
    alternative_names = models.TextField(
        blank=True,
        help_text="Other accepted answers, separated by commas or new lines (e.g. Man United, Manchester Utd).",
    )

    def __str__(self):
        return self.name
