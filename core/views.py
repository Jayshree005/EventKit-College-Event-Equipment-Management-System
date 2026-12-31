import io

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.permissions import role_required
from accounts.roles import get_dashboard_url_name, get_user_role
from borrowing.models import BorrowingRequest
from borrowing.services import get_available_quantity
from inventory.csv_import import import_equipment_csv
from inventory.csv_validation import DEFAULT_REQUIRED_COLUMNS, validate_equipment_csv
from inventory.models import Equipment
from societies.models import Society

from .forms import CSVValidationUploadForm


def landing_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'core/landing.html')


@role_required(GROUP_ADMIN)
def csv_validation_view(request):
    report = None
    if request.method == 'POST':
        form = CSVValidationUploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = form.cleaned_data['csv_file']
            try:
                csv_text = uploaded_file.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                form.add_error('csv_file', 'The uploaded CSV must use UTF-8 encoding.')
            else:
                report = validate_equipment_csv(io.StringIO(csv_text, newline=''))
                report['filename'] = uploaded_file.name
    else:
        form = CSVValidationUploadForm()

    return render(
        request,
        'core/csv_validation.html',
        {
            'form': form,
            'report': report,
            'required_columns': DEFAULT_REQUIRED_COLUMNS,
        },
    )


@role_required(GROUP_ADMIN)
def csv_import_view(request):
    report = None
    if request.method == 'POST':
        form = CSVValidationUploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = form.cleaned_data['csv_file']
            try:
                csv_text = uploaded_file.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                form.add_error('csv_file', 'The uploaded CSV must use UTF-8 encoding.')
            else:
                report = import_equipment_csv(io.StringIO(csv_text, newline=''))
                report['filename'] = uploaded_file.name
    else:
        form = CSVValidationUploadForm()

    return render(
        request,
        'core/csv_import.html',
        {
            'form': form,
            'report': report,
            'required_columns': DEFAULT_REQUIRED_COLUMNS,
        },
    )


def _base_dashboard_context(request):
    """Build real, role-scoped dashboard summaries with no demo records."""
    role = get_user_role(request.user)
    today = timezone.localdate()

    if role == GROUP_COORDINATOR:
        profile = getattr(request.user, 'profile', None)
        society = getattr(profile, 'society', None)
        borrowing_queryset = BorrowingRequest.objects.filter(society=society) if society else BorrowingRequest.objects.none()
    else:
        borrowing_queryset = BorrowingRequest.objects.all()

    equipment_queryset = Equipment.objects.filter(is_active=True)
    total_equipment = sum(item.total_quantity for item in equipment_queryset)
    usable_equipment = sum(item.usable_quantity for item in equipment_queryset)
    available_equipment = sum(
        get_available_quantity(item, today, today)
        for item in equipment_queryset
    )
    overdue_count = 0
    overdue_requests = borrowing_queryset.filter(
        status__in=[
            BorrowingRequest.STATUS_ISSUED,
            BorrowingRequest.STATUS_PARTIALLY_RETURNED,
        ],
        needed_until__lt=today,
    ).prefetch_related('items')
    for borrowing_request in overdue_requests:
        if any(
            max(item.issued_quantity - item.returned_quantity, 0) > 0
            for item in borrowing_request.items.all()
        ):
            overdue_count += 1

    if role == GROUP_ADMIN:
        from django.contrib.auth import get_user_model
        society_count = Society.objects.count()
        user_count = get_user_model().objects.count()
    else:
        society_count = 0
        user_count = 0

    summary_cards = [
        {
            'key': 'total',
            'label': 'Total Equipment',
            'value': total_equipment,
            'note': 'Total units in active inventory',
            'accent': 'emerald',
        },
        {
            'key': 'available',
            'label': 'Available Equipment',
            'value': available_equipment,
            'note': 'Available for today after reservations',
            'accent': 'green',
        },
        {
            'key': 'approved',
            'label': 'Approved Requests',
            'value': borrowing_queryset.filter(status=BorrowingRequest.STATUS_APPROVED).count(),
            'note': 'Approved and awaiting future issue',
            'accent': 'teal',
        },
        {
            'key': 'pending',
            'label': 'Pending Requests',
            'value': borrowing_queryset.filter(status=BorrowingRequest.STATUS_PENDING).count(),
            'note': 'Awaiting review',
            'accent': 'amber',
        },
        {
            'key': 'rejected',
            'label': 'Rejected Requests',
            'value': borrowing_queryset.filter(status=BorrowingRequest.STATUS_REJECTED).count(),
            'note': 'No longer reserving stock',
            'accent': 'red',
        },
        {
            'key': 'overdue',
            'label': 'Overdue Requests',
            'value': overdue_count,
            'note': 'Outstanding issued units past due date',
            'accent': 'red',
        },
    ]
    if role == GROUP_ADMIN:
        summary_cards.extend([
            {
                'key': 'societies',
                'label': 'Societies',
                'value': society_count,
                'note': 'Registered societies',
                'accent': 'emerald',
            },
            {
                'key': 'users',
                'label': 'Users',
                'value': user_count,
                'note': 'Registered accounts',
                'accent': 'teal',
            },
        ])
    recent_requests = (
        borrowing_queryset.select_related('society', 'requested_by')
        .prefetch_related('items__equipment')
        .order_by('-requested_at')[:10]
    )

    return {
        'today': timezone.localdate(),
        'usable_equipment': usable_equipment,
        'summary_cards': summary_cards,
        'recent_requests': recent_requests,
    }


@login_required
def dashboard_redirect_view(request):
    """Redirect the authenticated user to the dashboard matching their role."""
    return redirect(get_dashboard_url_name(request.user))


@role_required(GROUP_ADMIN)
def admin_dashboard_view(request):
    """Admin dashboard with full system overview and role-dashboard links."""
    context = _base_dashboard_context(request)
    context['dashboard_role_label'] = 'Admin Dashboard'
    context['dashboard_subtitle'] = 'Full system access, account management, and oversight'
    return render(request, 'core/dashboard_admin.html', context)


@role_required(GROUP_ADMIN, GROUP_INCHARGE)
def incharge_dashboard_view(request):
    """Equipment In-charge dashboard (also accessible to Admin)."""
    context = _base_dashboard_context(request)
    context['dashboard_role_label'] = 'Equipment In-charge Dashboard'
    context['dashboard_subtitle'] = 'Inventory management, approvals, issue, and return tracking'
    return render(request, 'core/dashboard_incharge.html', context)


@role_required(GROUP_ADMIN, GROUP_COORDINATOR)
def society_dashboard_view(request):
    """Society Coordinator dashboard (also accessible to Admin)."""
    context = _base_dashboard_context(request)
    profile = getattr(request.user, 'profile', None)
    context['assigned_society'] = getattr(profile, 'society', None)
    context['dashboard_role_label'] = 'Society Coordinator Dashboard'
    context['dashboard_subtitle'] = 'Borrowing requests and history for your assigned society'
    return render(request, 'core/dashboard_society.html', context)
