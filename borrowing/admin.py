from django.contrib import admin

from .models import BorrowingRequest, BorrowingRequestItem


class BorrowingRequestItemInline(admin.TabularInline):
    model = BorrowingRequestItem
    extra = 0
    readonly_fields = ('issued_quantity', 'returned_quantity')


@admin.register(BorrowingRequest)
class BorrowingRequestAdmin(admin.ModelAdmin):
    list_display = (
        'event_name',
        'society',
        'needed_from',
        'needed_until',
        'status',
        'requested_by',
        'requested_at',
    )
    list_filter = ('status', 'society')
    search_fields = ('event_name', 'society__name', 'requested_by__username')
    inlines = (BorrowingRequestItemInline,)
