from django.db import models
from django.db.models.functions import Lower


class Society(models.Model):
    """Represents a college society that can borrow event equipment."""

    name = models.CharField(max_length=150)
    short_code = models.CharField(max_length=20)
    description = models.TextField(blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Society'
        verbose_name_plural = 'Societies'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                name='unique_society_name_ci',
                violation_error_message='A society with this name already exists.',
            ),
            models.UniqueConstraint(
                Lower('short_code'),
                name='unique_society_short_code_ci',
                violation_error_message='A society with this short code already exists.',
            ),
        ]

    def clean(self):
        if self.name:
            self.name = ' '.join(self.name.split())
        if self.short_code:
            self.short_code = ' '.join(self.short_code.split()).upper()
        if self.contact_email:
            self.contact_email = self.contact_email.strip().lower()
        if self.contact_phone:
            self.contact_phone = self.contact_phone.strip()

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.short_code})'
