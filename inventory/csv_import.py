import csv
import logging

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from .csv_validation import validate_equipment_csv
from .models import Category, Equipment


logger = logging.getLogger(__name__)

ACTIVE_VALUES = {'1', 'true', 'yes', 'active'}


def _normalize(value):
    return ' '.join((value or '').split())


def _asset_code_key(value):
    return _normalize(value).upper().casefold()


def _category_key(value):
    return _normalize(value).casefold()


def _report(validation):
    return {
        'status': 'pending',
        'message': '',
        'total_rows': validation['total_rows'],
        'created_count': 0,
        'skipped_count': 0,
        'failed_count': 0,
        'categories_created_count': 0,
        'created_rows': [],
        'skipped_rows': [],
        'failed_rows': [],
        'file_errors': validation['file_errors'],
    }


def _failed_row(row_number, asset_code, errors):
    return {
        'row_number': row_number,
        'asset_code': asset_code,
        'errors': errors,
    }


def import_equipment_csv(file_handle):
    """Create new equipment from a validated CSV; existing assets are never changed."""
    file_handle.seek(0)
    validation = validate_equipment_csv(file_handle)
    report = _report(validation)

    if validation['file_errors'] or validation['invalid_rows']:
        report['status'] = 'failed'
        report['failed_rows'] = [
            _failed_row(row['row_number'], row['asset_code'], row['errors'])
            for row in validation['rows']
            if row['errors']
        ]
        report['failed_count'] = len(report['failed_rows'])
        report['message'] = (
            'Import stopped because CSV validation found errors. '
            'No database records were changed.'
        )
        return report

    file_handle.seek(0)
    reader = csv.reader(file_handle, strict=True)
    headers = [(header or '').strip().lower() for header in next(reader)]
    rows = []
    for row_number, values in enumerate(reader, start=2):
        data = {
            header: (values[index] or '').strip()
            for index, header in enumerate(headers)
            if header and index < len(values)
        }
        rows.append({'row_number': row_number, 'data': data})

    seen_codes = {}
    duplicate_rows = []
    for row in rows:
        asset_code = _normalize(row['data'].get('asset_code', '')).upper()
        key = asset_code.casefold()
        if key in seen_codes:
            duplicate_rows.append(_failed_row(
                row['row_number'],
                asset_code,
                [f'duplicate asset_code {asset_code} (first seen on row {seen_codes[key]})'],
            ))
        else:
            seen_codes[key] = row['row_number']

    if duplicate_rows:
        report['status'] = 'failed'
        report['failed_rows'] = duplicate_rows
        report['failed_count'] = len(duplicate_rows)
        report['message'] = (
            'Import stopped because normalized asset codes are duplicated. '
            'No database records were changed.'
        )
        return report

    rows_to_import = rows
    current_row = None
    created_categories = []
    try:
        with transaction.atomic():
            existing_codes = {
                _asset_code_key(code)
                for code in Equipment.objects.values_list('asset_code', flat=True)
            }

            new_rows = []
            for row in rows:
                data = row['data']
                asset_code = _normalize(data['asset_code']).upper()
                if _asset_code_key(asset_code) in existing_codes:
                    report['skipped_rows'].append({
                        'row_number': row['row_number'],
                        'asset_code': asset_code,
                        'reason': 'Asset code already exists; existing equipment was not changed.',
                    })
                    continue
                new_rows.append(row)
            rows_to_import = new_rows

            categories = {}
            if rows_to_import:
                categories = {
                    _category_key(category.name): category
                    for category in Category.objects.all()
                }

            for row in rows_to_import:
                current_row = row
                data = row['data']
                category_name = _normalize(data['category'])
                category_key = _category_key(category_name)
                category = categories.get(category_key)
                if category is None:
                    category = Category(name=category_name)
                    category.full_clean()
                    category.save()
                    categories[category_key] = category
                    created_categories.append(category_name)

                equipment = Equipment(
                    asset_code=_normalize(data['asset_code']).upper(),
                    name=_normalize(data['name']),
                    category=category,
                    total_quantity=int(data['total_quantity']),
                    maintenance_quantity=int(data['maintenance_quantity']),
                    condition=data['condition'].upper().replace(' ', '_'),
                    storage_location=_normalize(data['storage_location']),
                    is_active=data['is_active'].strip().lower() in ACTIVE_VALUES,
                )
                equipment.full_clean()
                equipment.save()
                report['created_rows'].append({
                    'row_number': row['row_number'],
                    'asset_code': equipment.asset_code,
                    'name': equipment.name,
                })
    except (DatabaseError, ValidationError) as exc:
        logger.exception(
            'Equipment CSV import rolled back at row %s',
            current_row['row_number'] if current_row else 'unknown',
        )
        report['status'] = 'failed'
        report['created_rows'] = []
        report['created_count'] = 0
        report['skipped_count'] = len(report['skipped_rows'])
        report['categories_created_count'] = 0
        report['failed_rows'] = []
        for row in rows_to_import:
            if row is current_row and isinstance(exc, ValidationError):
                errors = exc.messages
            elif row is current_row:
                errors = ['A database write failed; the entire batch was rolled back.']
            else:
                errors = ['Not imported because the entire batch was rolled back.']
            report['failed_rows'].append(_failed_row(
                row['row_number'],
                _normalize(row['data'].get('asset_code', '')).upper(),
                errors,
            ))
        report['failed_count'] = len(report['failed_rows'])
        report['message'] = (
            'Import failed and was rolled back. No equipment records were created.'
        )
        return report

    report['status'] = 'success'
    report['created_count'] = len(report['created_rows'])
    report['skipped_count'] = len(report['skipped_rows'])
    report['categories_created_count'] = len(created_categories)
    report['message'] = 'Import completed.'
    return report
