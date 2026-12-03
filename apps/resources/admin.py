from django.contrib import admin

from . import models


@admin.register(models.ResourceCategory)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "display_order", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(models.ResourceFeature)
class FeatureAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")


@admin.register(models.Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "category", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("name", "code")
