import csv
import io
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from unittest.mock import patch

from accounts.constants import GROUP_ADMIN, GROUP_INCHARGE
from accounts.roles import assign_single_role
from core.forms import CSVValidationUploadForm, MAX_CSV_UPLOAD_SIZE
from inventory.models import Category, Equipment


class ProcessDataCsvTests(SimpleTestCase):
    def write_csv(self, headers, rows):
        temporary = tempfile.NamedTemporaryFile(
            mode='w',
            newline='',
            encoding='utf-8',
            suffix='.csv',
            delete=False,
        )
        with temporary:
            writer = csv.DictWriter(temporary, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        self.addCleanup(Path(temporary.name).unlink, missing_ok=True)
        return Path(temporary.name)

    def test_valid_csv_passes_without_database_records(self):
        csv_path = self.write_csv(
            [
                'asset_code',
                'name',
                'category',
                'total_quantity',
                'maintenance_quantity',
                'condition',
                'storage_location',
                'is_active',
            ],
            [{
                'asset_code': 'EQ-001',
                'name': 'Projector',
                'category': 'Audio Visual',
                'total_quantity': '3',
                'maintenance_quantity': '1',
                'condition': 'GOOD',
                'storage_location': 'Room 1',
                'is_active': 'true',
            }],
        )
        call_command(
            'process_data_csv',
            file=str(csv_path),
            stdout=io.StringIO(),
        )

    def test_missing_required_column_reports_error(self):
        csv_path = self.write_csv(
            ['name', 'category'],
            [{'name': 'Chair', 'category': 'Furniture'}],
        )
        with self.assertRaises(CommandError):
            call_command(
                'process_data_csv',
                file=str(csv_path),
                stdout=io.StringIO(),
            )

    def test_invalid_quantity_and_duplicate_asset_code_are_reported(self):
        csv_path = self.write_csv(
            [
                'asset_code',
                'name',
                'category',
                'total_quantity',
                'maintenance_quantity',
                'condition',
                'storage_location',
                'is_active',
            ],
            [
                {
                    'asset_code': 'EQ-1',
                    'name': 'One',
                    'category': 'Test',
                    'total_quantity': '2',
                    'maintenance_quantity': '1',
                    'condition': 'GOOD',
                    'storage_location': 'Room',
                    'is_active': 'true',
                },
                {
                    'asset_code': 'eq-1',
                    'name': 'Two',
                    'category': 'Test',
                    'total_quantity': '1',
                    'maintenance_quantity': '3',
                    'condition': 'BAD',
                    'storage_location': '',
                    'is_active': 'unknown',
                },
            ],
        )
        with self.assertRaises(CommandError):
            call_command(
                'process_data_csv',
                file=str(csv_path),
                stdout=io.StringIO(),
            )


class CSVValidationUploadFormTests(SimpleTestCase):
    def test_rejects_non_csv_file_extension(self):
        form = CSVValidationUploadForm(
            data={},
            files={
                'csv_file': SimpleUploadedFile('inventory.txt', b'asset_code'),
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn('.csv extension', str(form.errors['csv_file']))

    def test_rejects_files_larger_than_upload_limit(self):
        form = CSVValidationUploadForm(
            data={},
            files={
                'csv_file': SimpleUploadedFile(
                    'inventory.csv',
                    b'x' * (MAX_CSV_UPLOAD_SIZE + 1),
                ),
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn('2 MiB', str(form.errors['csv_file']))


class CSVValidationPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='csv_admin',
            password='StrongPassword!23',
        )
        assign_single_role(self.admin, GROUP_ADMIN)
        self.incharge = User.objects.create_user(
            username='csv_incharge',
            password='StrongPassword!23',
        )
        assign_single_role(self.incharge, GROUP_INCHARGE)
        self.url = reverse('csv_validation')
        self.headers = [
            'asset_code',
            'name',
            'category',
            'total_quantity',
            'maintenance_quantity',
            'condition',
            'storage_location',
            'is_active',
        ]

    def make_upload(self, rows, filename='equipment.csv', headers=None):
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        writer.writerow(headers or self.headers)
        writer.writerows(rows)
        return SimpleUploadedFile(
            filename,
            output.getvalue().encode('utf-8'),
            content_type='text/csv',
        )

    def test_admin_validates_csv_without_creating_equipment(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'csv_file': self.make_upload([
                ['EQ-001', 'Projector', 'Audio Visual', '3', '1', 'GOOD', 'Room 1', 'true'],
            ])},
        )

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['total_rows'], 1)
        self.assertEqual(report['valid_rows'], 1)
        self.assertEqual(report['invalid_rows'], 0)
        self.assertEqual(Equipment.objects.count(), 0)
        self.assertContains(response, 'All rows valid')

    def test_invalid_csv_reports_row_errors_and_duplicate_records(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'csv_file': self.make_upload([
                ['EQ-001', 'Projector', 'Audio Visual', '3', '1', 'GOOD', 'Room 1', 'true'],
                ['eq-001', 'Broken', 'Audio Visual', 'two', '3', 'BAD', '', 'unknown'],
                ['EQ-002', 'Chair', 'Furniture', '1', '0', 'GOOD', 'Room 2', 'true', 'extra'],
                ['EQ-003', 'Stand', 'Furniture', '1', '2', 'GOOD', 'Room 3', 'true'],
            ])},
        )

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['total_rows'], 4)
        self.assertEqual(report['valid_rows'], 1)
        self.assertEqual(report['invalid_rows'], 3)
        self.assertEqual(report['duplicate_count'], 1)
        row_two_errors = report['rows'][1]['errors']
        self.assertTrue(any('missing storage_location' in error for error in row_two_errors))
        self.assertTrue(any('must be an integer' in error for error in row_two_errors))
        self.assertTrue(any('duplicate asset_code EQ-001' in error for error in row_two_errors))
        self.assertTrue(any('Malformed row' in error for error in report['rows'][2]['errors']))
        self.assertTrue(any(
            'cannot exceed total_quantity' in error
            for error in report['rows'][3]['errors']
        ))
        self.assertContains(response, 'Row details')
        self.assertEqual(Equipment.objects.count(), 0)

    def test_missing_required_columns_are_reported(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url,
            {'csv_file': self.make_upload(
                [['Projector', 'Audio Visual']],
                headers=['name', 'category'],
            )},
        )

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertTrue(any(
            'Missing required column(s)' in error
            for error in report['file_errors']
        ))
        self.assertEqual(report['valid_rows'], 0)
        self.assertEqual(report['invalid_rows'], 1)

    def test_csv_validation_page_is_admin_only(self):
        anonymous_response = self.client.get(self.url)
        self.assertEqual(anonymous_response.status_code, 302)
        self.assertIn('/accounts/login/', anonymous_response.url)

        self.client.force_login(self.incharge)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_upload_post_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)

        response = csrf_client.post(
            self.url,
            {'csv_file': self.make_upload([])},
        )

        self.assertEqual(response.status_code, 403)


class CSVImportPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='csv_import_admin',
            password='StrongPassword!23',
        )
        assign_single_role(self.admin, GROUP_ADMIN)
        self.incharge = User.objects.create_user(
            username='csv_import_incharge',
            password='StrongPassword!23',
        )
        assign_single_role(self.incharge, GROUP_INCHARGE)
        self.url = reverse('csv_import')
        self.headers = [
            'asset_code',
            'name',
            'category',
            'total_quantity',
            'maintenance_quantity',
            'condition',
            'storage_location',
            'is_active',
        ]
        self.category = Category.objects.create(name='Audio Equipment')
        self.existing_equipment = Equipment.objects.create(
            asset_code='MIC-001',
            name='Wireless Microphone',
            category=self.category,
            total_quantity=5,
            maintenance_quantity=1,
            condition=Equipment.CONDITION_GOOD,
            storage_location='Main Event Hall Store Room',
            is_active=True,
        )

    def make_upload(self, rows, filename='equipment.csv', headers=None):
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        writer.writerow(headers or self.headers)
        writer.writerows(rows)
        return SimpleUploadedFile(
            filename,
            output.getvalue().encode('utf-8'),
            content_type='text/csv',
        )

    def import_rows(self, rows, headers=None):
        self.client.force_login(self.admin)
        return self.client.post(
            self.url,
            {'csv_file': self.make_upload(rows, headers=headers)},
        )

    def test_existing_asset_code_is_skipped_without_changes(self):
        response = self.import_rows([[
            'mic-001',
            'Wireless Microphone',
            'audio equipment',
            '10',
            '1',
            'GOOD',
            'Audio Store Room',
            'true',
        ]])

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['created_count'], 0)
        self.assertEqual(report['skipped_count'], 1)
        self.assertEqual(report['failed_count'], 0)
        self.existing_equipment.refresh_from_db()
        self.assertEqual(self.existing_equipment.total_quantity, 5)
        self.assertEqual(
            self.existing_equipment.storage_location,
            'Main Event Hall Store Room',
        )
        self.assertEqual(Equipment.objects.count(), 1)

    def test_successful_import_creates_only_new_asset_codes(self):
        response = self.import_rows([[
            'NEW-001',
            'Microphone Stand',
            'aUdIo equipment',
            '2',
            '0',
            'Good',
            'Room 2',
            'True',
        ]], headers=[
            ' ASSET_CODE ',
            'NAME',
            'CATEGORY',
            'TOTAL_QUANTITY',
            'MAINTENANCE_QUANTITY',
            'CONDITION',
            'STORAGE_LOCATION',
            'IS_ACTIVE',
        ])

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['status'], 'success')
        self.assertEqual(report['created_count'], 1)
        self.assertEqual(report['skipped_count'], 0)
        self.assertEqual(report['failed_count'], 0)
        created = Equipment.objects.get(asset_code='NEW-001')
        self.assertEqual(created.category, self.category)
        self.assertEqual(created.condition, Equipment.CONDITION_GOOD)
        self.assertEqual(Equipment.objects.count(), 2)

    def test_missing_categories_are_created_and_matched_case_insensitively(self):
        response = self.import_rows([
            ['NEW-002', 'Stage Speaker', 'Stage Equipment', '2', '0', 'GOOD', 'Room 3', 'true'],
            ['NEW-003', 'Stage Mixer', 'stage equipment', '1', '0', 'GOOD', 'Room 3', 'true'],
        ])

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['created_count'], 2)
        self.assertEqual(report['categories_created_count'], 1)
        category = Category.objects.get(name='Stage Equipment')
        self.assertEqual(Equipment.objects.get(asset_code='NEW-002').category, category)
        self.assertEqual(Equipment.objects.get(asset_code='NEW-003').category, category)
        self.assertEqual(Category.objects.count(), 2)

    def test_duplicate_asset_codes_within_csv_abort_import(self):
        response = self.import_rows([
            ['NEW-004', 'Chair A', 'New Category', '1', '0', 'GOOD', 'Room 4', 'true'],
            ['new-004', 'Chair B', 'New Category', '1', '0', 'GOOD', 'Room 4', 'true'],
        ])

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['created_count'], 0)
        self.assertEqual(report['failed_count'], 1)
        self.assertEqual(Equipment.objects.count(), 1)
        self.assertFalse(Category.objects.filter(name='New Category').exists())

    def test_invalid_csv_aborts_without_creating_records_or_categories(self):
        response = self.import_rows([[
            'NEW-005',
            'Invalid Quantity Item',
            'Uncreated Category',
            'not-an-integer',
            '0',
            'GOOD',
            'Room 5',
            'true',
        ]])

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['created_count'], 0)
        self.assertEqual(report['failed_count'], 1)
        self.assertEqual(Equipment.objects.count(), 1)
        self.assertFalse(Category.objects.filter(name='Uncreated Category').exists())

    def test_database_write_failure_rolls_back_entire_batch(self):
        original_save = Equipment.save

        def fail_second_equipment(equipment, *args, **kwargs):
            if equipment.asset_code == 'NEW-007':
                raise IntegrityError('simulated database write failure')
            return original_save(equipment, *args, **kwargs)

        self.client.force_login(self.admin)
        with patch.object(Equipment, 'save', new=fail_second_equipment):
            with self.assertLogs('inventory.csv_import', level='ERROR'):
                response = self.client.post(
                    self.url,
                    {'csv_file': self.make_upload([
                        ['MIC-001', 'Wireless Microphone', 'Audio Equipment', '10', '1', 'GOOD', 'New Location', 'true'],
                        ['NEW-006', 'Rollback One', 'Rollback Category', '1', '0', 'GOOD', 'Room 6', 'true'],
                        ['NEW-007', 'Rollback Two', 'Rollback Category', '1', '0', 'GOOD', 'Room 6', 'true'],
                    ])},
                )

        self.assertEqual(response.status_code, 200)
        report = response.context['report']
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['created_count'], 0)
        self.assertEqual(report['skipped_count'], 1)
        self.assertEqual(report['failed_count'], 2)
        self.assertEqual(Equipment.objects.count(), 1)
        self.assertFalse(Category.objects.filter(name='Rollback Category').exists())
        self.existing_equipment.refresh_from_db()
        self.assertEqual(self.existing_equipment.total_quantity, 5)
        self.assertEqual(
            self.existing_equipment.storage_location,
            'Main Event Hall Store Room',
        )

    def test_import_page_is_admin_only_and_requires_csrf(self):
        anonymous_response = self.client.get(self.url)
        self.assertEqual(anonymous_response.status_code, 302)
        self.assertIn('/accounts/login/', anonymous_response.url)

        self.client.force_login(self.incharge)
        self.assertEqual(self.client.get(self.url).status_code, 403)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        csrf_response = csrf_client.post(
            self.url,
            {'csv_file': self.make_upload([])},
        )
        self.assertEqual(csrf_response.status_code, 403)
