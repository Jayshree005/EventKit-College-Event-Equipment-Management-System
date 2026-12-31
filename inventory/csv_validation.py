import csv


DEFAULT_REQUIRED_COLUMNS = (
    'asset_code',
    'name',
    'category',
    'total_quantity',
    'maintenance_quantity',
    'condition',
    'storage_location',
    'is_active',
)

VALID_CONDITIONS = {'GOOD', 'FAIR', 'NEEDS_REPAIR', 'DAMAGED'}


def validate_equipment_csv(file_handle, required_columns=DEFAULT_REQUIRED_COLUMNS):
    required_columns = [
        column.strip().lower()
        for column in required_columns
        if column.strip()
    ]
    report = {
        'total_rows': 0,
        'valid_rows': 0,
        'invalid_rows': 0,
        'duplicate_count': 0,
        'duplicate_rows': [],
        'categories': set(),
        'condition_counts': {},
        'active_counts': {'active': 0, 'inactive': 0},
        'file_errors': [],
        'rows': [],
    }
    if not required_columns:
        report['file_errors'].append('At least one required column must be supplied.')
        return report

    reader = csv.reader(file_handle, strict=True)
    try:
        raw_headers = next(reader)
    except StopIteration:
        report['file_errors'].append('CSV has no header row.')
        return report
    except UnicodeDecodeError as exc:
        report['file_errors'].append(f'CSV is not valid UTF-8: {exc}')
        return report
    except csv.Error as exc:
        report['file_errors'].append(f'CSV parsing failed: {exc}')
        return report

    headers = [(header or '').strip().lower() for header in raw_headers]
    header_errors = []
    if not headers or not any(headers):
        header_errors.append('CSV has no header row.')

    seen_headers = set()
    for header in headers:
        if not header:
            header_errors.append('CSV contains an empty column name.')
        elif header in seen_headers:
            header_errors.append(f'Duplicate column name: {header}.')
        seen_headers.add(header)

    missing_columns = [
        column for column in required_columns if column not in headers
    ]
    if missing_columns:
        header_errors.append(
            'Missing required column(s): ' + ', '.join(missing_columns)
        )
    report['file_errors'].extend(header_errors)

    seen_asset_codes = {}
    try:
        for row_number, values in enumerate(reader, start=2):
            report['total_rows'] += 1
            row_errors = [f'CSV header error: {error}' for error in header_errors]
            if len(values) != len(headers):
                row_errors.append(
                    f'Malformed row: expected {len(headers)} column(s), '
                    f'found {len(values)}.'
                )

            row = {
                header: (values[index] or '').strip()
                for index, header in enumerate(headers)
                if header and index < len(values)
            }

            for column in required_columns:
                if column in headers and not row.get(column):
                    row_errors.append(f'missing {column}')

            total_quantity = None
            maintenance_quantity = None
            if row.get('total_quantity'):
                try:
                    total_quantity = int(row['total_quantity'])
                    if total_quantity < 0:
                        row_errors.append('total_quantity must be non-negative')
                except ValueError:
                    row_errors.append('total_quantity must be an integer')
            if row.get('maintenance_quantity'):
                try:
                    maintenance_quantity = int(row['maintenance_quantity'])
                    if maintenance_quantity < 0:
                        row_errors.append('maintenance_quantity must be non-negative')
                except ValueError:
                    row_errors.append('maintenance_quantity must be an integer')
            if (
                total_quantity is not None
                and maintenance_quantity is not None
                and maintenance_quantity > total_quantity
            ):
                row_errors.append(
                    'maintenance_quantity cannot exceed total_quantity'
                )

            condition = row.get('condition', '').upper().replace(' ', '_')
            if condition:
                if condition not in VALID_CONDITIONS:
                    row_errors.append(
                        'condition must be one of GOOD, FAIR, NEEDS_REPAIR, DAMAGED'
                    )
                else:
                    counts = report['condition_counts']
                    counts[condition] = counts.get(condition, 0) + 1

            active_value = row.get('is_active', '').lower()
            if active_value in ('1', 'true', 'yes', 'active'):
                report['active_counts']['active'] += 1
            elif active_value in ('0', 'false', 'no', 'inactive'):
                report['active_counts']['inactive'] += 1
            elif active_value:
                row_errors.append(
                    'is_active must be true/false, 1/0, yes/no, or active/inactive'
                )

            asset_code = row.get('asset_code', '').upper()
            if asset_code:
                if asset_code in seen_asset_codes:
                    duplicate = (
                        f'row {row_number}: duplicate asset_code {asset_code} '
                        f'(first seen on row {seen_asset_codes[asset_code]})'
                    )
                    report['duplicate_rows'].append(duplicate)
                    row_errors.append(
                        f'duplicate asset_code {asset_code} '
                        f'(first seen on row {seen_asset_codes[asset_code]})'
                    )
                else:
                    seen_asset_codes[asset_code] = row_number

            if row.get('category'):
                report['categories'].add(row['category'].upper())

            report['rows'].append({
                'row_number': row_number,
                'asset_code': row.get('asset_code', ''),
                'errors': row_errors,
            })
            if row_errors:
                report['invalid_rows'] += 1
            else:
                report['valid_rows'] += 1
    except UnicodeDecodeError as exc:
        report['file_errors'].append(f'CSV is not valid UTF-8: {exc}')
    except csv.Error as exc:
        report['file_errors'].append(f'CSV parsing failed: {exc}')

    report['duplicate_count'] = len(report['duplicate_rows'])
    return report
