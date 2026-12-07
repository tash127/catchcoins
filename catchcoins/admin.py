from django.contrib import admin

from .models import Club, ClubFamily, ClubOwnership


@admin.register(ClubFamily)
class ClubFamilyAdmin(admin.ModelAdmin):
    list_display = ("name", "position")
    list_editable = ("position",)
    search_fields = ("name",)


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ("name", "family", "is_legacy", "featured", "enabled")
    list_editable = ("family", "is_legacy", "featured", "enabled")
    list_filter = ("enabled", "featured", "is_legacy", "family")
    list_select_related = ("family",)
    search_fields = ("name", "alternative_names")


@admin.register(ClubOwnership)
class ClubOwnershipAdmin(admin.ModelAdmin):
    list_display = ("player", "club", "count", "shiny_count", "prismatic_count", "cosmic_count", "obtained_at")
    list_select_related = ("player", "club")
    raw_id_fields = ("player",)
    search_fields = ("club__name",)
