from django import forms
from django.contrib import admin
from django.utils.safestring import mark_safe

from .models import AgentSettings, Auction, AuctionSettings, BankSettings, Bounty, BountyListing, BountyStock, Club, ClubCountry, ClubFamily, ClubOwnership, ClubPass, ClubPassTier, DerbyReward, DerbySettings, LeagueLogo, Manager, MarketSettings, RedCardPrize, RedCardSettings, SeasonSettings, ShopItem, SpawnSettings, SpecialEvents, SpotlightClub, FindSettings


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
    list_display = ("name", "family", "country", "is_legacy", "featured", "is_secret", "enabled")
    list_editable = ("family", "country", "is_legacy", "featured", "is_secret", "enabled")
    list_filter = ("enabled", "featured", "is_secret", "is_legacy", "family", "country")
    list_select_related = ("family", "country")
    search_fields = ("name", "alternative_names")


@admin.register(ClubOwnership)
class ClubOwnershipAdmin(admin.ModelAdmin):
    list_display = ("player", "club", "count", "shiny_count", "prismatic_count", "cosmic_count", "eclipse_count", "supernova_count", "darkvoid_count", "obtained_at")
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



# Which fields of a tier matter for each reward type. The other fields are hidden in the form
# (their values are kept, the bot just ignores them).
PASS_TIER_SHOWS = {
    "club": ["club", "club_variant", "club_quantity", "emoji", "compensation_coins"],
    "coins": ["coins", "image", "emoji"],
    "item": ["item", "item_quantity", "image", "emoji", "compensation_coins"],
    "fragment": ["fragment_logo", "fragment_piece", "image", "emoji", "compensation_coins"],
    "frame": ["frame", "emoji", "compensation_coins"],
}
PASS_TIER_FIELDS = ["club", "club_variant", "club_quantity", "coins", "item", "item_quantity", "fragment_logo", "fragment_piece", "frame", "image", "emoji", "compensation_coins"]

PASS_TIER_SCRIPT = """<script>
(function () {
  if (window.__passTierAdmin) { window.__passTierAdmin(); return; }
  var SHOW = %s, ALL = %s;
  function apply(sel) {
    var row = sel.closest(".inline-related");
    if (!row) return;
    var keep = SHOW[sel.value] || [];
    ALL.forEach(function (name) {
      var el = row.querySelector(".form-row.field-" + name);
      if (el) el.style.display = keep.indexOf(name) >= 0 ? "" : "none";
    });
  }
  function all() { document.querySelectorAll('select[name$="-reward_type"]').forEach(apply); }
  window.__passTierAdmin = all;
  document.addEventListener("change", function (e) {
    if (e.target && e.target.matches && e.target.matches('select[name$="-reward_type"]')) apply(e.target);
  });
  document.addEventListener("formset:added", all);
  document.addEventListener("click", function (e) {
    if (e.target && e.target.closest && e.target.closest(".add-row")) setTimeout(all, 60);
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", all); else all();
})();
</script>"""


class RewardTypeSelect(forms.Select):
    """The reward type dropdown. It also carries the little script that hides the fields of the other reward types."""

    def render(self, name, value, attrs=None, renderer=None):
        html = super().render(name, value, attrs, renderer)
        if name.endswith("-0-reward_type") or "__prefix__" in name:  # once per page is enough, the script guards itself
            import json

            html += mark_safe(PASS_TIER_SCRIPT % (json.dumps(PASS_TIER_SHOWS), json.dumps(PASS_TIER_FIELDS)))
        return html


class ClubPassTierForm(forms.ModelForm):
    class Meta:
        model = ClubPassTier
        fields = "__all__"
        widgets = {"reward_type": RewardTypeSelect}


class ClubPassTierInline(admin.StackedInline):
    model = ClubPassTier
    form = ClubPassTierForm
    extra = 0
    min_num = 10
    validate_min = True
    autocomplete_fields = ("club", "fragment_logo")
    # one field per row so the script can hide a field together with its label
    fields = (
        ("position", "reward_type"),
        "club",
        "club_variant",
        "club_quantity",
        "coins",
        "item",
        "item_quantity",
        "fragment_logo",
        "fragment_piece",
        "frame",
        "image",
        "emoji",
        "compensation_coins",
    )


@admin.register(ClubPass)
class ClubPassAdmin(admin.ModelAdmin):
    list_display = ("name", "enabled", "ends_at", "xp_per_tier", "tier_count")
    inlines = (ClubPassTierInline,)

    @admin.display(description="Tiers")
    def tier_count(self, obj):
        return obj.tiers.count()


@admin.register(AuctionSettings)
class AuctionSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "channel_id", "bot_auctions", "ping_role_id")

    def has_add_permission(self, request):
        return not AuctionSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MarketSettings)
class MarketSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "channel_id", "ping_role_id")

    def has_add_permission(self, request):
        return not MarketSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AgentSettings)
class AgentSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "channel_id", "next_due", "price_shiny", "price_prismatic", "price_cosmic", "price_eclipse", "price_supernova")

    def has_add_permission(self, request):
        return not AgentSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SpawnSettings)
class SpawnSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "channel_id", "next_due")

    def has_add_permission(self, request):
        return not SpawnSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SpecialEvents)
class SpecialEventsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "blood_moon", "blue_hour", "singularity_night")

    def has_add_permission(self, request):
        return not SpecialEvents.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Auction)
class AuctionAdmin(admin.ModelAdmin):
    list_display = ("club", "tier", "seller", "start_price", "target_price", "bid", "bidder", "bid_count", "status", "is_bot", "ends_at")
    list_filter = ("status", "is_bot", "tier")
    list_select_related = ("club", "seller", "bidder")
    raw_id_fields = ("seller", "bidder", "club")
    search_fields = ("club__name",)

    # Auctions hold clubs and coins, so they are only changed by the bot. This page is for looking.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BankSettings)
class BankSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "channel_id", "last_post_date")

    def has_add_permission(self, request):
        return not BankSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RedCardSettings)
class RedCardSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "enabled", "normal_red_cards", "extreme_red_cards", "normal_cooldown_minutes", "extreme_daily_limit")

    def has_add_permission(self, request):
        return not RedCardSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RedCardPrize)
class RedCardPrizeAdmin(admin.ModelAdmin):
    list_display = ("__str__", "mode", "reward_type", "coins", "item", "item_quantity", "weight", "enabled")
    list_editable = ("mode", "weight", "enabled")
    list_filter = ("mode", "reward_type", "enabled")
    search_fields = ("name",)


@admin.register(Manager)
class ManagerAdmin(admin.ModelAdmin):
    list_display = ("name", "starter", "enabled", "shards_needed", "hp_boost", "atk_boost")
    list_editable = ("enabled", "shards_needed", "hp_boost", "atk_boost")
    list_filter = ("enabled", "starter")
    search_fields = ("name",)
    fields = ("name", "image", ("starter", "enabled"), "shards_needed", ("hp_boost", "atk_boost"))


class DerbyRewardInline(admin.TabularInline):
    model = DerbyReward
    extra = 1
    fields = ("outcome", "coins", "item", "item_quantity")


@admin.register(DerbySettings)
class DerbySettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "enabled", "cooldown_minutes", "roulette_cooldown_minutes", "roulette_friend_cooldown_minutes", "odyssey_cooldown_hours", "turn_seconds")
    inlines = (DerbyRewardInline,)

    def has_add_permission(self, request):
        return not DerbySettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SeasonSettings)
class SeasonSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "enabled", "opponent_hp_percent", "turns_each", "energy_max", "energy_cost", "win_coins", "draw_coins", "loss_coins", "injuries_per_season", "weather_enabled")

    def has_add_permission(self, request):
        return not SeasonSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FindSettings)
class FindSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "enabled", "boxes", "prismatic_boxes", "shiny_boxes", "normal_boxes", "bomb_boxes", "picks")

    def has_add_permission(self, request):
        return not FindSettings.objects.exists()  # one row only

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Bounty)
class BountyAdmin(admin.ModelAdmin):
    list_display = ("club", "kind", "filled", "needed", "active", "created", "last_sacrificed")
    list_filter = ("kind", "active")
    search_fields = ("club__name",)
    autocomplete_fields = ("club",)


@admin.register(BountyStock)
class BountyStockAdmin(admin.ModelAdmin):
    list_display = ("club", "tier", "seller_id", "created")
    list_filter = ("tier",)
    search_fields = ("club__name",)
    autocomplete_fields = ("club",)


@admin.register(BountyListing)
class BountyListingAdmin(admin.ModelAdmin):
    list_display = ("club", "stock", "created", "updated")
    search_fields = ("club__name",)
    autocomplete_fields = ("club",)
