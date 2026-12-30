"""Signals to keep UserProfile and role Groups consistent."""

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import UserProfile


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid='accounts_ensure_user_profile')
def ensure_user_profile(sender, instance, created, **kwargs):
    """Automatically create one UserProfile for every new User without duplicates."""
    if created:
        UserProfile.objects.get_or_create(user=instance)
