from django.contrib import admin

from .models import Society


@admin.register(Society)
class SocietyAdmin(admin.ModelAdmin):
    list_display = ('name', 'short_code', 'contact_email', 'is_active', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'short_code', 'contact_email')
    readonly_fields = ('created_at', 'updated_at')
