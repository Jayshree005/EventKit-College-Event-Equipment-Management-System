from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from inventory.csv_validation import DEFAULT_REQUIRED_COLUMNS, validate_equipment_csv


class Command(BaseCommand):
    help = 'Validate an actual EventKit equipment CSV without creating database records.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--file',
            dest='csv_file',
            default='data.csv',
            help='CSV path. Relative paths resolve from the project directory.',
        )
        parser.add_argument(
            '--required-columns',
            nargs='+',
            default=list(DEFAULT_REQUIRED_COLUMNS),
            help='Column names required in every row.',
        )

    def handle(self, *args, **options):
        csv_file = Path(options['csv_file'])
        if not csv_file.is_absolute():
            csv_file = Path(settings.BASE_DIR) / csv_file
        if not csv_file.exists():
            raise CommandError(f'CSV file does not exist: {csv_file}')
        if not csv_file.is_file():
            raise CommandError(f'CSV path is not a file: {csv_file}')

        required_columns = [
            column.strip().lower()
            for column in options['required_columns']
            if column.strip()
        ]
        if not required_columns:
            raise CommandError('At least one required column must be supplied.')

        try:
            with csv_file.open('r', encoding='utf-8-sig', newline='') as handle:
                report = validate_equipment_csv(handle, required_columns)
        except UnicodeDecodeError as exc:
            raise CommandError(f'CSV is not valid UTF-8: {exc}') from exc
        if report['file_errors']:
            raise CommandError('; '.join(report['file_errors']))

        self.stdout.write(self.style.SUCCESS(f'CSV file: {csv_file}'))
        self.stdout.write(f"Total data rows: {report['total_rows']}")
        self.stdout.write(f"Valid rows: {report['valid_rows']}")
        self.stdout.write(f"Invalid rows: {report['invalid_rows']}")
        self.stdout.write(f"Duplicate asset codes: {report['duplicate_count']}")
        self.stdout.write(f"Distinct categories: {len(report['categories'])}")
        if report['condition_counts']:
            self.stdout.write(
                'Conditions: '
                + ', '.join(
                    f'{condition}={count}'
                    for condition, count in sorted(report['condition_counts'].items())
                )
            )
        self.stdout.write(
            'Active status: '
            f"active={report['active_counts']['active']}, "
            f"inactive={report['active_counts']['inactive']}"
        )

        for duplicate in report['duplicate_rows']:
            self.stdout.write(self.style.WARNING(duplicate))
        for row in report['rows']:
            if row['errors']:
                self.stdout.write(self.style.ERROR(
                    f"row {row['row_number']}: " + '; '.join(row['errors'])
                ))

        if report['invalid_rows']:
            raise CommandError(
                'CSV validation completed with errors; no database records were changed.'
            )
