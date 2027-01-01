from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.permissions import (
    eventkit_permission_required,
    has_society_access,
    role_required,
)
from accounts.roles import get_user_role

from inventory.models import Equipment
from societies.models import Society

from .forms import (
    BorrowingRequestForm,
    BorrowingRequestItemFormSet,
    EquipmentIssueForm,
)
from .models import (
    BorrowingRequest,
    BorrowingRequestItem,
    EquipmentIssue,
    EquipmentReturn,
)
from .services import get_available_quantity


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def request_list_view(request):
    requests = BorrowingRequest.objects.select_related(
        'society', 'requested_by', 'reviewed_by'
    ).prefetch_related('items__equipment')

    if not request.user.is_superuser:
        role = get_user_role(request.user)
        if role == GROUP_COORDINATOR:
            profile = getattr(request.user, 'profile', None)
            society = getattr(profile, 'society', None)
            if society is None:
                raise PermissionDenied('No society is assigned to this account.')
            requests = requests.filter(society=society)

    status = request.GET.get('status', '').strip()
    search = request.GET.get('q', '').strip()
    society_id = request.GET.get('society', '').strip()
    if (
        society_id.isdigit()
        and (request.user.is_superuser or request.user.has_perm('accounts.view_all_societies'))
    ):
        society = Society.objects.filter(pk=int(society_id)).first()
        if society:
            requests = requests.filter(society=society)
    valid_statuses = {choice[0] for choice in BorrowingRequest.STATUS_CHOICES}
    if status in valid_statuses:
        requests = requests.filter(status=status)
    if search:
        requests = requests.filter(
            Q(event_name__icontains=search)
            | Q(society__name__icontains=search)
            | Q(society__short_code__icontains=search)
            | Q(items__equipment__name__icontains=search)
            | Q(items__equipment__asset_code__icontains=search)
        ).distinct()

    return render(
        request,
        'borrowing/request_list.html',
        {
            'borrowing_requests': requests,
            'status_choices': BorrowingRequest.STATUS_CHOICES,
            'selected_status': status,
            'search_query': search,
        },
    )


@eventkit_permission_required('submit_requests')
@role_required(GROUP_COORDINATOR)
def request_create_view(request):
    profile = getattr(request.user, 'profile', None)
    society = getattr(profile, 'society', None)
    if society is None:
        raise PermissionDenied('No society is assigned to this account.')
    if not society.is_active:
        raise PermissionDenied('The assigned society is inactive.')

    if request.method == 'POST':
        form = BorrowingRequestForm(request.POST)
        formset = BorrowingRequestItemFormSet(request.POST, instance=BorrowingRequest())
        if form.is_valid():
            form.instance.society = society
            form.instance.requested_by = request.user
            formset.instance = form.instance
            if formset.is_valid():
                conflicts = {}
                with transaction.atomic():
                    # Recheck under the transaction immediately before save.
                    # select_for_update() provides row locking on supporting
                    # databases; SQLite does not implement row-level locking.
                    for form_index, item_form in enumerate(formset.forms):
                        if not hasattr(item_form, 'cleaned_data'):
                            continue
                        cleaned = item_form.cleaned_data
                        if cleaned.get('DELETE') or not cleaned:
                            continue
                        equipment = cleaned.get('equipment')
                        quantity = cleaned.get('quantity')
                        if equipment is None or quantity is None:
                            continue
                        locked_equipment = Equipment.objects.select_for_update().get(
                            pk=equipment.pk
                        )
                        available = get_available_quantity(
                            locked_equipment,
                            form.cleaned_data['needed_from'],
                            form.cleaned_data['needed_until'],
                        )
                        if quantity > available:
                            conflicts[form_index] = (
                                f'Only {available} unit(s) of {locked_equipment.name} '
                                f'are available for the selected period.'
                            )

                    if not conflicts:
                        borrowing_request = form.save()
                        formset.instance = borrowing_request
                        formset.save()

                if conflicts:
                    for form_index, error in conflicts.items():
                        formset.forms[form_index].add_error('quantity', error)
                else:
                    messages.success(request, 'Borrowing request submitted.')
                    return redirect(
                        'borrowing_request_detail',
                        request_id=borrowing_request.pk,
                    )
    else:
        form = BorrowingRequestForm()
        formset = BorrowingRequestItemFormSet(instance=BorrowingRequest())
        equipment_id = request.GET.get('equipment')
        if equipment_id:
            equipment = Equipment.objects.filter(
                pk=equipment_id,
                is_active=True,
                category__is_active=True,
            ).first()
            if equipment:
                formset.forms[0].initial = {'equipment': equipment}

    return render(
        request,
        'borrowing/request_form.html',
        {'form': form, 'formset': formset, 'society': society},
    )


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def request_detail_view(request, request_id):
    borrowing_request = get_object_or_404(
        BorrowingRequest.objects.select_related(
            'society', 'requested_by', 'reviewed_by'
        ).prefetch_related('items__equipment'),
        pk=request_id,
    )
    if not has_society_access(request.user, borrowing_request.society):
        raise PermissionDenied('You do not have permission to view this request.')

    can_review = request.user.is_superuser or request.user.has_perm('accounts.review_requests')
    can_issue = request.user.is_superuser or request.user.has_perm('accounts.issue_receive_equipment')
    can_cancel = (
        borrowing_request.status in (
            BorrowingRequest.STATUS_PENDING,
            BorrowingRequest.STATUS_APPROVED,
        )
        and (
            can_review
            or (
                request.user.is_authenticated
                and borrowing_request.requested_by_id == request.user.pk
            )
        )
    )
    issue_form = None
    if can_issue and borrowing_request.status in (
        BorrowingRequest.STATUS_APPROVED,
        BorrowingRequest.STATUS_ISSUED,
        BorrowingRequest.STATUS_PARTIALLY_RETURNED,
    ):
        issue_form = EquipmentIssueForm(items=borrowing_request.items.all())

    return render(
        request,
        'borrowing/request_detail.html',
        {
            'borrowing_request': borrowing_request,
            'can_review': can_review,
            'can_issue': can_issue,
            'can_cancel': can_cancel,
            'issue_form': issue_form,
        },
    )


@eventkit_permission_required('review_requests')
@role_required(GROUP_ADMIN, GROUP_INCHARGE)
def review_queue_view(request):
    requests = BorrowingRequest.objects.filter(
        status=BorrowingRequest.STATUS_PENDING
    ).select_related(
        'society', 'requested_by'
    ).prefetch_related('items__equipment')
    availability_by_request = {}
    for borrowing_request in requests:
        availability_by_request[borrowing_request.pk] = [
            {
                'equipment': item.equipment,
                'requested': item.quantity,
                'available': get_available_quantity(
                    item.equipment,
                    borrowing_request.needed_from,
                    borrowing_request.needed_until,
                    exclude_request=borrowing_request,
                ),
            }
            for item in borrowing_request.items.all()
        ]
    return render(
        request,
        'borrowing/review_queue.html',
        {
            'borrowing_requests': requests,
            'availability_by_request': availability_by_request,
        },
    )


@require_POST
@eventkit_permission_required('review_requests')
@role_required(GROUP_ADMIN, GROUP_INCHARGE)
def request_approve_view(request, request_id):
    with transaction.atomic():
        borrowing_request = get_object_or_404(
            BorrowingRequest.objects.select_for_update().prefetch_related(
                'items__equipment'
            ),
            pk=request_id,
        )
        if borrowing_request.status != BorrowingRequest.STATUS_PENDING:
            messages.error(request, 'Only pending requests can be approved.')
            return redirect('borrowing_request_detail', request_id=request_id)

        conflicts = []
        for item in borrowing_request.items.select_related('equipment'):
            equipment = Equipment.objects.select_for_update().get(pk=item.equipment_id)
            available = get_available_quantity(
                equipment,
                borrowing_request.needed_from,
                borrowing_request.needed_until,
                exclude_request=borrowing_request,
            )
            if item.quantity > available:
                conflicts.append(
                    f'{equipment.name}: requested {item.quantity}, available {available}'
                )

        if conflicts:
            messages.error(
                request,
                'Approval conflict: ' + '; '.join(conflicts),
            )
            return redirect('borrowing_request_detail', request_id=request_id)

        for item in borrowing_request.items.all():
            item.approved_quantity = item.quantity
            item.save(update_fields=['approved_quantity'])
        borrowing_request.status = BorrowingRequest.STATUS_APPROVED
        borrowing_request.reviewed_by = request.user
        borrowing_request.reviewed_at = timezone.now()
        borrowing_request.save(
            update_fields=['status', 'reviewed_by', 'reviewed_at', 'updated_at']
        )

    messages.success(request, 'Borrowing request approved.')
    return redirect('borrowing_request_detail', request_id=request_id)


@require_POST
@eventkit_permission_required('review_requests')
@role_required(GROUP_ADMIN, GROUP_INCHARGE)
def request_reject_view(request, request_id):
    reason = request.POST.get('rejection_reason', '').strip()
    if not reason:
        messages.error(request, 'A rejection reason is required.')
        return redirect('borrowing_request_detail', request_id=request_id)

    with transaction.atomic():
        borrowing_request = get_object_or_404(
            BorrowingRequest.objects.select_for_update(),
            pk=request_id,
        )
        if borrowing_request.status != BorrowingRequest.STATUS_PENDING:
            messages.error(request, 'Only pending requests can be rejected.')
            return redirect('borrowing_request_detail', request_id=request_id)

        borrowing_request.status = BorrowingRequest.STATUS_REJECTED
        borrowing_request.rejection_reason = reason
        borrowing_request.reviewed_by = request.user
        borrowing_request.reviewed_at = timezone.now()
        borrowing_request.save(
            update_fields=[
                'status',
                'rejection_reason',
                'reviewed_by',
                'reviewed_at',
                'updated_at',
            ]
        )
    messages.success(request, 'Borrowing request rejected.')
    return redirect('borrowing_request_detail', request_id=request_id)


def _can_cancel_request(user, borrowing_request):
    """Apply one ownership/authorization rule to cancellation actions."""
    if not has_society_access(user, borrowing_request.society):
        return False
    if user.is_superuser or user.has_perm('accounts.review_requests'):
        return True
    return borrowing_request.requested_by_id == user.pk


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def request_cancel_confirm_view(request, request_id):
    borrowing_request = get_object_or_404(BorrowingRequest, pk=request_id)
    if not _can_cancel_request(request.user, borrowing_request):
        raise PermissionDenied('You do not have permission to cancel this request.')
    if borrowing_request.status not in (
        BorrowingRequest.STATUS_PENDING,
        BorrowingRequest.STATUS_APPROVED,
    ):
        messages.error(request, 'This request can no longer be cancelled.')
        return redirect('borrowing_request_detail', request_id=request_id)
    return render(
        request,
        'borrowing/request_confirm_cancel.html',
        {'borrowing_request': borrowing_request},
    )


@require_POST
@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def request_cancel_view(request, request_id):
    reason = request.POST.get('cancellation_reason', '').strip()
    with transaction.atomic():
        borrowing_request = get_object_or_404(
            BorrowingRequest.objects.select_for_update().select_related('society'),
            pk=request_id,
        )
        if not _can_cancel_request(request.user, borrowing_request):
            raise PermissionDenied('You do not have permission to cancel this request.')

        if borrowing_request.status not in (
            BorrowingRequest.STATUS_PENDING,
            BorrowingRequest.STATUS_APPROVED,
        ):
            messages.error(request, 'This request can no longer be cancelled.')
            return redirect('borrowing_request_detail', request_id=request_id)

        borrowing_request.status = BorrowingRequest.STATUS_CANCELLED
        borrowing_request.cancellation_reason = reason
        borrowing_request.save(
            update_fields=['status', 'cancellation_reason', 'updated_at']
        )
    messages.success(request, 'Borrowing request cancelled. Its reservation is released.')
    return redirect('borrowing_request_detail', request_id=request_id)


@require_POST
@eventkit_permission_required('issue_receive_equipment')
@role_required(GROUP_ADMIN, GROUP_INCHARGE)
def issue_request_view(request, request_id):
    """Issue approved quantities for a borrowing request."""
    with transaction.atomic():
        borrowing_request = get_object_or_404(
            BorrowingRequest.objects.select_for_update().select_related('society'),
            pk=request_id,
        )
        if borrowing_request.status not in (
            BorrowingRequest.STATUS_APPROVED,
            BorrowingRequest.STATUS_ISSUED,
            BorrowingRequest.STATUS_PARTIALLY_RETURNED,
        ):
            messages.error(request, 'Only approved or issued requests can receive equipment.')
            return redirect('borrowing_request_detail', request_id=request_id)

        items = list(
            borrowing_request.items.select_related('equipment').select_for_update()
        )
        issue_form = EquipmentIssueForm(request.POST, items=items)
        if not issue_form.is_valid():
            errors = []
            for field_name, field_errors in issue_form.errors.items():
                label = issue_form.fields[field_name].label if field_name in issue_form.fields else ''
                error = ' '.join(field_errors)
                errors.append(f'{label}: {error}' if label else error)
            messages.error(request, 'Issue conflict: ' + '; '.join(errors))
            return redirect('borrowing_request_detail', request_id=request_id)

        selected_items = [
            (item, issue_form.cleaned_data.get(f'issue_quantity_{item.pk}'))
            for item in items
        ]
        selected_items = [
            (item, quantity)
            for item, quantity in selected_items
            if quantity is not None
        ]
        available_items = []
        conflicts = []
        for item, quantity in selected_items:
            equipment = Equipment.objects.select_for_update().get(pk=item.equipment_id)
            available = get_available_quantity(
                equipment,
                borrowing_request.needed_from,
                borrowing_request.needed_until,
                exclude_request=borrowing_request,
            )
            if quantity > available:
                conflicts.append(
                    f'{equipment.name}: only {available} unit(s) are available.'
                )
                continue

            available_items.append((item, equipment, quantity))

        if conflicts:
            messages.error(request, 'Issue conflict: ' + '; '.join(conflicts))
            return redirect('borrowing_request_detail', request_id=request_id)

        for item, equipment, quantity in available_items:
            EquipmentIssue.objects.create(
                request=borrowing_request,
                request_item=item,
                quantity=quantity,
                issued_by=request.user,
                notes=issue_form.cleaned_data['issue_notes'],
            )
            item.issued_quantity += quantity
            item.save(update_fields=['issued_quantity'])

        borrowing_request.status = BorrowingRequest.STATUS_ISSUED
        borrowing_request.save(update_fields=['status', 'updated_at'])

    messages.success(request, 'Equipment issued and recorded.')
    return redirect('borrowing_request_detail', request_id=request_id)


@role_required(GROUP_ADMIN, GROUP_INCHARGE)
@eventkit_permission_required('issue_receive_equipment')
def return_request_view(request, request_id):
    """Display and process returns against issued quantities."""
    borrowing_request = get_object_or_404(
        BorrowingRequest.objects.select_related('society').prefetch_related(
            'items__equipment',
            'equipment_issues__equipment_returns',
        ),
        pk=request_id,
    )
    if borrowing_request.status not in (
        BorrowingRequest.STATUS_ISSUED,
        BorrowingRequest.STATUS_PARTIALLY_RETURNED,
    ):
        messages.error(request, 'This request has no issued equipment available for return.')
        return redirect('borrowing_request_detail', request_id=request_id)

    if request.method == 'POST':
        try:
            issue_id = int(request.POST.get('issue_id', '0'))
            quantity = int(request.POST.get('return_quantity', '0'))
        except (TypeError, ValueError):
            messages.error(request, 'Invalid return data.')
            return redirect('borrowing_request_detail', request_id=request_id)

        condition = request.POST.get('return_condition', EquipmentReturn.CONDITION_GOOD)
        valid_conditions = {choice[0] for choice in EquipmentReturn.CONDITION_CHOICES}
        if condition not in valid_conditions:
            messages.error(request, 'Invalid return condition.')
            return redirect('borrowing_request_detail', request_id=request_id)

        with transaction.atomic():
            issue = get_object_or_404(
                EquipmentIssue.objects.select_for_update().select_related(
                    'request',
                    'request_item',
                    'request_item__equipment',
                ),
                pk=issue_id,
                request=borrowing_request,
            )
            returned_quantity = sum(
                return_record.quantity
                for return_record in issue.equipment_returns.select_for_update()
            )
            outstanding = issue.quantity - returned_quantity
            if quantity < 1 or quantity > outstanding:
                messages.error(
                    request,
                    f'Return quantity must be between 1 and {outstanding}.',
                )
                return redirect('borrowing_request_detail', request_id=request_id)

            EquipmentReturn.objects.create(
                issue=issue,
                quantity=quantity,
                received_by=request.user,
                condition=condition,
                notes=request.POST.get('return_notes', '').strip(),
            )

            item = issue.request_item
            item.returned_quantity += quantity
            item.save(update_fields=['returned_quantity'])

            if condition in (
                EquipmentReturn.CONDITION_DAMAGED,
                EquipmentReturn.CONDITION_LOST,
            ):
                equipment = Equipment.objects.select_for_update().get(
                    pk=item.equipment_id
                )
                equipment.maintenance_quantity = min(
                    equipment.total_quantity,
                    equipment.maintenance_quantity + quantity,
                )
                equipment.save(update_fields=['maintenance_quantity', 'updated_at'])

            request_items = list(
                BorrowingRequestItem.objects.filter(request=borrowing_request)
            )
            all_items_issued_and_returned = all(
                request_item.approved_quantity is not None
                and request_item.issued_quantity >= request_item.approved_quantity
                and request_item.issued_quantity == request_item.returned_quantity
                for request_item in request_items
            )
            borrowing_request.status = (
                BorrowingRequest.STATUS_COMPLETED
                if all_items_issued_and_returned
                else BorrowingRequest.STATUS_PARTIALLY_RETURNED
            )
            borrowing_request.save(update_fields=['status', 'updated_at'])

        messages.success(request, 'Equipment return recorded.')
        return redirect('borrowing_request_detail', request_id=request_id)

    outstanding_by_issue = {}
    for issue in borrowing_request.equipment_issues.all():
        returned = sum(
            return_record.quantity
            for return_record in issue.equipment_returns.all()
        )
        outstanding_by_issue[issue.pk] = max(issue.quantity - returned, 0)

    return render(
        request,
        'borrowing/return_request.html',
        {
            'borrowing_request': borrowing_request,
            'outstanding_by_issue': outstanding_by_issue,
        },
    )


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def borrowing_history_view(request):
    requests = BorrowingRequest.objects.select_related(
        'society', 'requested_by'
    ).prefetch_related('items__equipment')
    role = get_user_role(request.user)
    if role == GROUP_COORDINATOR:
        profile = getattr(request.user, 'profile', None)
        society = getattr(profile, 'society', None)
        if society is None:
            raise PermissionDenied('No society is assigned to this account.')
        requests = requests.filter(society=society)
    return render(
        request,
        'borrowing/history.html',
        {'borrowing_requests': requests.order_by('-updated_at')},
    )


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def overdue_view(request):
    today = timezone.localdate()
    requests = BorrowingRequest.objects.filter(
        status__in=[
            BorrowingRequest.STATUS_ISSUED,
            BorrowingRequest.STATUS_PARTIALLY_RETURNED,
        ],
        needed_until__lt=today,
    ).select_related('society', 'requested_by').prefetch_related('items')

    role = get_user_role(request.user)
    if role == GROUP_COORDINATOR:
        profile = getattr(request.user, 'profile', None)
        society = getattr(profile, 'society', None)
        if society is None:
            raise PermissionDenied('No society is assigned to this account.')
        requests = requests.filter(society=society)

    overdue_rows = []
    for borrowing_request in requests:
        outstanding = sum(
            max(item.issued_quantity - item.returned_quantity, 0)
            for item in borrowing_request.items.all()
        )
        if outstanding > 0:
            overdue_rows.append({
                'request': borrowing_request,
                'outstanding': outstanding,
                'days': (today - borrowing_request.needed_until).days,
            })
    return render(
        request,
        'borrowing/overdue.html',
        {'overdue_rows': overdue_rows},
    )
