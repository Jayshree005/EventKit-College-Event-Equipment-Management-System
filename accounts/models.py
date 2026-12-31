from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """Stores extra EventKit metadata for each built-in Django User account."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    society = models.ForeignKey(
        'societies.Society',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='coordinators',
    )
    phone = models.CharField(max_length=20, blank=True)
    department = models.CharField(max_length=120, blank=True)
    registration_status = models.CharField(
        max_length=20,
        choices=[
            ('PENDING', 'Pending Approval'),
            ('APPROVED', 'Approved'),
            ('REJECTED', 'Rejected'),
        ],
        default='APPROVED',
    )
    requested_society = models.ForeignKey(
        'societies.Society',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registration_requests',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'
        permissions = [
            ('manage_accounts', 'Can create, edit, and deactivate EventKit accounts'),
            ('manage_societies', 'Can create, edit, and deactivate college societies'),
            ('view_all_societies', 'Can view all societies and their coordinator lists'),
            ('view_all_dashboards', 'Can view Admin, In-charge, and Society dashboards'),
            ('manage_equipment', 'Can manage equipment categories and inventory'),
            ('review_requests', 'Can approve or reject borrowing requests'),
            ('issue_receive_equipment', 'Can issue and receive borrowed equipment'),
            ('submit_requests', 'Can submit equipment borrowing requests'),
            ('view_own_society_history', 'Can view borrowing history for own society'),
            ('view_all_history', 'Can view borrowing history across all societies'),
        ]

    def __str__(self):
        return f'Profile for {self.user.username}'
