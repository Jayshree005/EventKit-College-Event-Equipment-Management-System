from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_roles_after_migrate(sender, **kwargs):
    """Ensure EventKit role Groups and Permissions exist after migrations."""
    # Ensure auth.create_permissions has created accounts permissions first.
    from django.contrib.auth.management import create_permissions

    from .roles import sync_role_groups

    create_permissions(sender, verbosity=0)
    sync_role_groups()


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        # Register UserProfile creation signal.
        from . import signals  # noqa: F401

        post_migrate.connect(
            _sync_roles_after_migrate,
            sender=self,
            dispatch_uid='accounts_sync_role_groups_after_migrate',
        )
