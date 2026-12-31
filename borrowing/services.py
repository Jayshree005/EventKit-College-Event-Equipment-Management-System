from .models import BorrowingRequest, BorrowingRequestItem


RESERVING_STATUSES = (
    BorrowingRequest.STATUS_PENDING,
    BorrowingRequest.STATUS_APPROVED,
    BorrowingRequest.STATUS_ISSUED,
    BorrowingRequest.STATUS_PARTIALLY_RETURNED,
)


def reserved_quantity(equipment, needed_from, needed_until, exclude_request=None):
    """Return quantity reserved for an inclusive borrowing date period.

    Pending, approved and issued requests reserve stock. Rejected and
    cancelled requests do not reserve stock. A request may be excluded when
    recalculating availability for its own approval.
    """
    items = BorrowingRequestItem.objects.filter(
        equipment=equipment,
        request__status__in=RESERVING_STATUSES,
        request__needed_from__lte=needed_until,
        request__needed_until__gte=needed_from,
    ).select_related('request')

    if exclude_request is not None:
        items = items.exclude(request_id=exclude_request.pk)

    total = 0
    for item in items:
        if item.request.status == BorrowingRequest.STATUS_PENDING:
            total += item.quantity
        elif item.request.status == BorrowingRequest.STATUS_APPROVED:
            total += item.approved_quantity if item.approved_quantity is not None else item.quantity
        elif item.request.status == BorrowingRequest.STATUS_ISSUED:
            total += item.issued_quantity
        elif item.request.status == BorrowingRequest.STATUS_PARTIALLY_RETURNED:
            total += max(item.issued_quantity - item.returned_quantity, 0)
    return total


def get_available_quantity(equipment, needed_from, needed_until, exclude_request=None):
    """Calculate reusable equipment availability for an inclusive date period."""
    return max(
        equipment.usable_quantity
        - reserved_quantity(
            equipment,
            needed_from,
            needed_until,
            exclude_request=exclude_request,
        ),
        0,
    )


def validate_request_availability(items, needed_from, needed_until, exclude_request=None):
    """Validate and return availability for a list of request item data.

    `items` must contain dictionaries or objects with `equipment` and `quantity`.
    Each equipment quantity is validated independently.
    """
    seen = set()
    errors = {}

    for index, item in enumerate(items):
        equipment = getattr(item, 'equipment', item.get('equipment') if isinstance(item, dict) else None)
        quantity = getattr(item, 'quantity', item.get('quantity') if isinstance(item, dict) else None)
        form_index = item.get('form_index', index) if isinstance(item, dict) else index
        if equipment is None:
            continue
        equipment_id = equipment.pk
        if equipment_id in seen:
            errors[form_index] = 'Duplicate equipment entries are not allowed.'
            continue
        seen.add(equipment_id)

        try:
            quantity = int(quantity)
        except (TypeError, ValueError):
            continue
        if quantity < 1:
            continue

        available = get_available_quantity(
            equipment,
            needed_from,
            needed_until,
            exclude_request=exclude_request,
        )
        if quantity > available:
            errors[form_index] = (
                f'Only {available} unit(s) of {equipment.name} are available '
                f'for {needed_from} through {needed_until}.'
            )
    return errors
