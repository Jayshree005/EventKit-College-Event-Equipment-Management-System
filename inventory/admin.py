from django.contrib import admin

from .models import Category, Equipment


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    list_display = (
        'asset_code',
        'name',
        'category',
        'total_quantity',
        'maintenance_quantity',
        'condition',
        'is_active',
        'updated_at',
    )
    list_filter = ('category', 'condition', 'is_active')
    search_fields = ('asset_code', 'name', 'description', 'storage_location')
    readonly_fields = ('created_at', 'updated_at')
