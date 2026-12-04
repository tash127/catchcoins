from django.contrib import admin

from .models import Club, ClubOwnership


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ("name", "is_legacy")
    list_editable = ("is_legacy",)
    list_filter = ("is_legacy",)
    search_fields = ("name", "alternative_names")


@admin.register(ClubOwnership)
class ClubOwnershipAdmin(admin.ModelAdmin):
    list_display = ("player", "club", "count", "obtained_at")
    list_select_related = ("player", "club")
    raw_id_fields = ("player",)
    search_fields = ("club__name",)
