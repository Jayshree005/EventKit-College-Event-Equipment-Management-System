# EventKit Technical Architecture

## Runtime

EventKit uses Django's monolithic MVT architecture. Templates render server-side
HTML, views contain request handling, models represent persistent records, and
services centralize cross-model availability logic.

## Applications

- `accounts`: Django users, profiles, role groups, and permissions.
- `societies`: society directory and coordinator relationships.
- `inventory`: categories and equipment.
- `borrowing`: request header, item records, and availability services.
- `core`: dashboard aggregation.

## Authorization

The role helpers in `accounts/roles.py` and the decorators in
`accounts/permissions.py` are authoritative. Coordinators receive only their assigned
society's records. Admin and Equipment In-charge receive wider access according to
their existing permission maps.

## Availability

`borrowing/services.py` centralizes inclusive date-overlap calculations. Pending,
approved, and issued request items reserve quantity. Rejected and cancelled requests
release quantity. Approval rechecks each request item inside a transaction.

On SQLite, `select_for_update()` does not provide row-level locking. Availability
rechecks remain part of the transaction, but deployment requires an explicit SQLite
concurrency limitation in the assessment.
