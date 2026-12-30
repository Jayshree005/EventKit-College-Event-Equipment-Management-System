from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import UserProfile

User = get_user_model()


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'EventKit Profile'
    fields = ('society', 'phone', 'department', 'updated_at')
    readonly_fields = ('updated_at',)


class EventKitUserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = ('username', 'email', 'first_name', 'last_name', 'is_active', 'is_superuser')


admin.site.unregister(User)
admin.site.register(User, EventKitUserAdmin)
