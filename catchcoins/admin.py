from django.contrib import admin

from .models import Club, ClubCountry, ClubFamily, ClubOwnership, LeagueLogo, SpotlightClub


@admin.register(ClubFamily)
class ClubFamilyAdmin(admin.ModelAdmin):
    list_display = ("name", "position")
    list_editable = ("position",)
    search_fields = ("name",)


@admin.register(ClubCountry)
class ClubCountryAdmin(admin.ModelAdmin):
    list_display = ("name", "position")
    list_editable = ("position",)
    search_fields = ("name",)


@admin.register(LeagueLogo)
class LeagueLogoAdmin(admin.ModelAdmin):
    list_display = ("name", "family")
    list_select_related = ("family",)
    search_fields = ("name",)


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ("name", "family", "country", "is_legacy", "featured", "enabled")
    list_editable = ("family", "country", "is_legacy", "featured", "enabled")
    list_filter = ("enabled", "featured", "is_legacy", "family", "country")
    list_select_related = ("family", "country")
    search_fields = ("name", "alternative_names")


@admin.register(ClubOwnership)
class ClubOwnershipAdmin(admin.ModelAdmin):
    list_display = ("player", "club", "count", "shiny_count", "prismatic_count", "cosmic_count", "obtained_at")
    list_select_related = ("player", "club")
    raw_id_fields = ("player",)
    search_fields = ("club__name",)


@admin.register(SpotlightClub)
class SpotlightClubAdmin(admin.ModelAdmin):
    list_display = ("club", "price", "position", "enabled")
    list_editable = ("price", "position", "enabled")
    list_select_related = ("club",)
    autocomplete_fields = ("club",)
