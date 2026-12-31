from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class BorrowingRequest(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_APPROVED = 'APPROVED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_CANCELLED = 'CANCELLED'
    STATUS_ISSUED = 'ISSUED'
    STATUS_PARTIALLY_RETURNED = 'PARTIALLY_RETURNED'
    STATUS_COMPLETED = 'COMPLETED'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_ISSUED, 'Issued'),
        (STATUS_PARTIALLY_RETURNED, 'Partially Returned'),
        (STATUS_COMPLETED, 'Completed'),
    ]

    society = models.ForeignKey(
        'societies.Society',
        on_delete=models.PROTECT,
        related_name='borrowing_requests',
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='borrowing_requests',
    )
    event_name = models.CharField(max_length=150)
    purpose = models.TextField(blank=True)
    needed_from = models.DateField()
    needed_until = models.DateField()
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_borrowing_requests',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-requested_at']
        verbose_name = 'Borrowing Request'
        verbose_name_plural = 'Borrowing Requests'

    def clean(self):
        super().clean()
        if self.needed_from and self.needed_until:
            if self.needed_from < timezone.localdate():
                raise ValidationError({'needed_from': 'Borrowing start date cannot be in the past.'})
            if self.needed_until < self.needed_from:
                raise ValidationError({'needed_until': 'End date cannot be earlier than start date.'})
            duration = (self.needed_until - self.needed_from).days + 1
            if duration > 14:
                raise ValidationError(
                    {'needed_until': 'Borrowing duration cannot exceed 14 calendar days.'}
                )

    def save(self, *args, **kwargs):
        # Django's save() does not call full_clean(). Enforce validation for
        # direct creation paths while status-only updates continue normally.
        if self._state.adding:
            self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.event_name} - {self.society.short_code}'


class BorrowingRequestItem(models.Model):
    request = models.ForeignKey(
        BorrowingRequest,
        on_delete=models.CASCADE,
        related_name='items',
    )
    equipment = models.ForeignKey(
        'inventory.Equipment',
        on_delete=models.PROTECT,
        related_name='borrowing_request_items',
    )
    quantity = models.PositiveIntegerField()
    approved_quantity = models.PositiveIntegerField(null=True, blank=True)

    # Reserved for future issue/return milestones. These fields preserve
    # item-level issuance and return history without implementing that module.
    issued_quantity = models.PositiveIntegerField(default=0)
    returned_quantity = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['equipment__name']
        constraints = [
            models.UniqueConstraint(
                fields=['request', 'equipment'],
                name='unique_equipment_per_borrowing_request',
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name='borrow_item_quantity_gte_1',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(approved_quantity__isnull=True)
                    | models.Q(approved_quantity__gte=0)
                ),
                name='borrow_item_approved_quantity_gte_0',
            ),
            models.CheckConstraint(
                condition=models.Q(issued_quantity__gte=0),
                name='borrow_item_issued_quantity_gte_0',
            ),
            models.CheckConstraint(
                condition=models.Q(returned_quantity__gte=0),
                name='borrow_item_returned_quantity_gte_0',
            ),
        ]

    def clean(self):
        super().clean()
        if self.quantity is not None and self.quantity < 1:
            raise ValidationError({'quantity': 'Quantity must be at least 1.'})
        if self.approved_quantity is not None:
            if self.approved_quantity < 0:
                raise ValidationError({'approved_quantity': 'Approved quantity cannot be negative.'})
            if self.approved_quantity > self.quantity:
                raise ValidationError({'approved_quantity': 'Approved quantity cannot exceed requested quantity.'})
        if self.issued_quantity is not None and self.issued_quantity < 0:
            raise ValidationError({'issued_quantity': 'Issued quantity cannot be negative.'})
        if self.returned_quantity is not None and self.returned_quantity < 0:
            raise ValidationError({'returned_quantity': 'Returned quantity cannot be negative.'})

    def __str__(self):
        return f'{self.request.event_name}: {self.equipment.name} x {self.quantity}'


class EquipmentIssue(models.Model):
    request = models.ForeignKey(
        BorrowingRequest,
        on_delete=models.PROTECT,
        related_name='equipment_issues',
    )
    request_item = models.ForeignKey(
        BorrowingRequestItem,
        on_delete=models.PROTECT,
        related_name='equipment_issues',
    )
    quantity = models.PositiveIntegerField()
    issued_at = models.DateTimeField(auto_now_add=True)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='equipment_issues',
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-issued_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name='equipment_issue_quantity_gte_1',
            ),
        ]

    def clean(self):
        super().clean()
        if self.quantity is not None and self.quantity < 1:
            raise ValidationError({'quantity': 'Issued quantity must be at least 1.'})
        if self.request_id and self.request_item_id:
            if self.request_item.request_id != self.request_id:
                raise ValidationError({
                    'request_item': 'Issue item must belong to the selected borrowing request.'
                })

    def __str__(self):
        return f'Issue {self.pk}: {self.request_item.equipment.name} x {self.quantity}'


class EquipmentReturn(models.Model):
    CONDITION_GOOD = 'GOOD'
    CONDITION_FAIR = 'FAIR'
    CONDITION_DAMAGED = 'DAMAGED'
    CONDITION_LOST = 'LOST'

    CONDITION_CHOICES = [
        (CONDITION_GOOD, 'Good'),
        (CONDITION_FAIR, 'Fair'),
        (CONDITION_DAMAGED, 'Damaged'),
        (CONDITION_LOST, 'Lost'),
    ]

    issue = models.ForeignKey(
        EquipmentIssue,
        on_delete=models.PROTECT,
        related_name='equipment_returns',
    )
    quantity = models.PositiveIntegerField()
    returned_at = models.DateTimeField(auto_now_add=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='equipment_returns',
    )
    condition = models.CharField(
        max_length=20,
        choices=CONDITION_CHOICES,
        default=CONDITION_GOOD,
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-returned_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name='equipment_return_quantity_gte_1',
            ),
        ]

    def clean(self):
        super().clean()
        if self.quantity is not None and self.quantity < 1:
            raise ValidationError({'quantity': 'Returned quantity must be at least 1.'})

    def __str__(self):
        return f'Return {self.pk}: {self.issue.request_item.equipment.name} x {self.quantity}'
