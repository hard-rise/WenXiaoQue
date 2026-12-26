from django.contrib import admin

from .models import (
    Analysis,
    APICall,
    Article,
    BudgetMonth,
    BudgetWeek,
    Delivery,
    Favorite,
    FeaturedEdition,
    FeaturedEntry,
    Issue,
    IssueItem,
    ItemAssessment,
    ItemReading,
    Run,
    Source,
    Subscription,
    Topic,
)


class EvidenceAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class SourceAdmin(admin.ModelAdmin):
    list_display = ("name", "enabled", "last_success_at", "last_error")

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Source, SourceAdmin)
for model in (
    Topic,
    Article,
    Run,
    Analysis,
    Issue,
    IssueItem,
    ItemAssessment,
    ItemReading,
    FeaturedEdition,
    FeaturedEntry,
    Subscription,
    Favorite,
    Delivery,
    APICall,
    BudgetMonth,
    BudgetWeek,
):
    admin.site.register(model, EvidenceAdmin)
admin.site.site_header = "闻小鹊数据管理"
