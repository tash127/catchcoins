from django.apps import AppConfig


class CatchCoinsConfig(AppConfig):
    name = "catchcoins"
    default_auto_field = "django.db.models.BigAutoField"
    dpy_package = "catchcoins.catchcoins_ext"
