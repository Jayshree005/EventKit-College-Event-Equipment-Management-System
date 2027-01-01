
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Create the initial production Superuser securely."

    def handle(self, *args, **options):
        username = os.environ.get("BOOTSTRAP_ADMIN_USERNAME", "").strip()
        email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip()
        password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")

        if not any((username, email, password)):
            self.stdout.write(
                self.style.WARNING(
                    "Admin bootstrap skipped: no credentials configured."
                )
            )
            return

        if not all((username, email, password.strip())):
            raise CommandError(
                "All three BOOTSTRAP_ADMIN environment variables "
                "must be configured."
            )

        if settings.DEBUG:
            raise CommandError(
                "Initial Admin bootstrap requires DEBUG=False."
            )

        if connection.vendor != "postgresql":
            raise CommandError(
                "Initial Admin bootstrap is only allowed on PostgreSQL."
            )

        User = get_user_model()

        existing_user = User.objects.filter(username=username).first()

        if existing_user:
            if existing_user.is_superuser:
                self.stdout.write(
                    self.style.SUCCESS(
                        "Initial Superuser already exists. No changes made."
                    )
                )
                return

            raise CommandError(
                "This username already belongs to a non-superuser account."
            )

        try:
            validate_password(
                password,
                user=User(username=username, email=email),
            )
        except ValidationError as exc:
            raise CommandError(
                "Bootstrap password policy validation failed: "
                + " ".join(exc.messages)
            ) from exc

        User.objects.create_superuser(
            username=username,
            email=email,
            password=password,
        )

        self.stdout.write(
            self.style.SUCCESS("Initial production Superuser created.")
        )
