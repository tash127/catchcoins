from django.contrib import admin

from .models import Club, ClubCountry, ClubFamily, ClubOwnership, ClubPass, ClubPassTier, LeagueLogo, ShopItem, SpotlightClub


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
    list_display = ("player", "club", "count", "shiny_count", "prismatic_count", "cosmic_count", "eclipse_count", "obtained_at")
    list_select_related = ("player", "club")
    raw_id_fields = ("player",)
    search_fields = ("club__name",)


@admin.register(ShopItem)
class ShopItemAdmin(admin.ModelAdmin):
    list_display = ("key", "enabled", "price", "sale_price", "sale_ends", "position", "limit", "name")
    list_editable = ("enabled", "price", "sale_price", "sale_ends", "position", "limit")
    fieldsets = (
        (None, {"fields": ("key", "enabled")}),
        ("Price", {"fields": ("price", ("sale_price", "sale_ends"))}),
        ("Shop display", {"fields": ("position", "name", "description")}),
        ("Limits", {"fields": ("limit",)}),
    )


@admin.register(SpotlightClub)
class SpotlightClubAdmin(admin.ModelAdmin):
    list_display = ("club", "price", "position", "enabled")
    list_editable = ("price", "position", "enabled")
    list_select_related = ("club",)
    autocomplete_fields = ("club",)



class ClubPassTierInline(admin.StackedInline):
    model = ClubPassTier
    extra = 0
    min_num = 10
    validate_min = True
    autocomplete_fields = ("club", "fragment_logo")
    fields = (
        ("position", "reward_type"),
        ("club", "club_variant", "club_quantity"),
        "coins",
        ("item", "item_quantity"),
        ("fragment_logo", "fragment_piece"),
        "frame",
        ("image", "emoji"),
        "compensation_coins",
    )


@admin.register(ClubPass)
class ClubPassAdmin(admin.ModelAdmin):
    list_display = ("name", "enabled", "ends_at", "xp_per_tier", "tier_count")
    inlines = (ClubPassTierInline,)

    @admin.display(description="Tiers")
    def tier_count(self, obj):
        return obj.tiers.count()
