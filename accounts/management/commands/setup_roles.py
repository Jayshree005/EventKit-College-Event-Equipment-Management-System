from django.core.management.base import BaseCommand

from accounts.roles import sync_role_groups


class Command(BaseCommand):
    help = 'Create or update EventKit role Groups and their Permissions.'

    def handle(self, *args, **options):
        results = sync_role_groups()
        for group_name, info in results.items():
            status = 'Created' if info['created'] else 'Updated'
            self.stdout.write(
                self.style.SUCCESS(
                    f"{status} group '{group_name}' ({info['permission_count']} permissions)."
                )
            )
