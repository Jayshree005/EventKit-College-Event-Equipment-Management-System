from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower


class Category(models.Model):
    """Groups event equipment into consistent, reusable categories."""

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Category'
        verbose_name_plural = 'Categories'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                name='unique_category_name_ci',
                violation_error_message='A category with this name already exists.',
            ),
        ]

    def _normalize_fields(self):
        if self.name:
            self.name = ' '.join(self.name.split())

    def clean(self):
        self._normalize_fields()

    def save(self, *args, **kwargs):
        self._normalize_fields()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Equipment(models.Model):
    """Tracks an event equipment record and its overall stock & condition."""

    CONDITION_GOOD = 'GOOD'
    CONDITION_FAIR = 'FAIR'
    CONDITION_NEEDS_REPAIR = 'NEEDS_REPAIR'
    CONDITION_DAMAGED = 'DAMAGED'

    CONDITION_CHOICES = [
        (CONDITION_GOOD, 'Good'),
        (CONDITION_FAIR, 'Fair'),
        (CONDITION_NEEDS_REPAIR, 'Needs Repair'),
        (CONDITION_DAMAGED, 'Damaged'),
    ]

    asset_code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='equipment_items',
    )
    description = models.TextField(blank=True)
    total_quantity = models.PositiveIntegerField(default=0)
    maintenance_quantity = models.PositiveIntegerField(
        default=0,
        help_text='Units currently damaged or unavailable for borrowing.',
    )
    condition = models.CharField(
        'General Condition',
        max_length=20,
        choices=CONDITION_CHOICES,
        default=CONDITION_GOOD,
        help_text='Overall condition of this equipment record (not individual units).',
    )
    storage_location = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Equipment'
        verbose_name_plural = 'Equipment'
        ordering = ['name', 'asset_code']
        constraints = [
            models.UniqueConstraint(
                Lower('asset_code'),
                name='unique_equipment_asset_code_ci',
                violation_error_message='An equipment item with this asset code already exists.',
            ),
            models.UniqueConstraint(
                Lower('name'),
                'category',
                name='unique_equipment_name_per_category_ci',
                violation_error_message='An equipment item with this name already exists in this category.',
            ),
            models.CheckConstraint(
                condition=Q(maintenance_quantity__lte=F('total_quantity')),
                name='equipment_maintenance_lte_total',
                violation_error_message='Maintenance quantity cannot exceed total quantity.',
            ),
        ]

    @property
    def usable_quantity(self):
        """Units available for normal borrowing before active reservations."""
        return max(self.total_quantity - self.maintenance_quantity, 0)

    def _normalize_fields(self):
        if self.asset_code:
            self.asset_code = ' '.join(self.asset_code.split()).upper()
        if self.name:
            self.name = ' '.join(self.name.split())
        if self.storage_location:
            self.storage_location = ' '.join(self.storage_location.split())

    def clean(self):
        self._normalize_fields()
        if (
            self.total_quantity is not None
            and self.maintenance_quantity is not None
            and self.maintenance_quantity > self.total_quantity
        ):
            raise ValidationError(
                {'maintenance_quantity': 'Maintenance quantity cannot exceed total quantity.'}
            )

    def save(self, *args, **kwargs):
        self._normalize_fields()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.asset_code})'
