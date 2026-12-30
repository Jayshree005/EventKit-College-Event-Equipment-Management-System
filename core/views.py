from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.permissions import role_required
from accounts.roles import get_dashboard_url_name


def _base_dashboard_context():
    """Shared Milestone 2 placeholder cards and clearly labelled demo-only rows."""
    summary_cards = [
        {
            'key': 'total',
            'label': 'Total Equipment',
            'value': '—',
            'note': 'Live inventory count in Milestone 9',
            'accent': 'emerald',
        },
        {
            'key': 'available',
            'label': 'Available Equipment',
            'value': '—',
            'note': 'Calculated from stock in Milestone 9',
            'accent': 'green',
        },
        {
            'key': 'borrowed',
            'label': 'Borrowed Equipment',
            'value': '—',
            'note': 'Currently issued items in Milestone 9',
            'accent': 'teal',
        },
        {
            'key': 'pending',
            'label': 'Pending Requests',
            'value': '—',
            'note': 'Awaiting approval in Milestone 9',
            'accent': 'amber',
        },
        {
            'key': 'overdue',
            'label': 'Overdue Equipment',
            'value': '—',
            'note': 'Past-due returns in Milestone 9',
            'accent': 'red',
        },
    ]

    # Clearly labelled demonstration-only rows (not real college records).
    demo_activity_rows = [
        {
            'ref_id': 'DEMO-001',
            'equipment': 'Sample Equipment A (Demo)',
            'society': 'Example Society A (Demo)',
            'event': 'Demo Event 1',
            'dates': 'TBD — Placeholder',
            'status': 'pending',
            'status_label': 'Pending (Demo)',
        },
        {
            'ref_id': 'DEMO-002',
            'equipment': 'Sample Equipment B (Demo)',
            'society': 'Example Society B (Demo)',
            'event': 'Demo Event 2',
            'dates': 'TBD — Placeholder',
            'status': 'approved',
            'status_label': 'Approved (Demo)',
        },
        {
            'ref_id': 'DEMO-003',
            'equipment': 'Sample Equipment C (Demo)',
            'society': 'Example Society C (Demo)',
            'event': 'Demo Event 3',
            'dates': 'TBD — Placeholder',
            'status': 'issued',
            'status_label': 'Borrowed (Demo)',
        },
        {
            'ref_id': 'DEMO-004',
            'equipment': 'Sample Equipment D (Demo)',
            'society': 'Example Society A (Demo)',
            'event': 'Demo Event 4',
            'dates': 'TBD — Placeholder',
            'status': 'overdue',
            'status_label': 'Overdue (Demo)',
        },
        {
            'ref_id': 'DEMO-005',
            'equipment': 'Sample Equipment E (Demo)',
            'society': 'Example Society D (Demo)',
            'event': 'Demo Event 5',
            'dates': 'TBD — Placeholder',
            'status': 'returned',
            'status_label': 'Returned (Demo)',
        },
    ]

    return {
        'today': timezone.localdate(),
        'summary_cards': summary_cards,
        'demo_activity_rows': demo_activity_rows,
    }


@login_required
def dashboard_redirect_view(request):
    """Redirect the authenticated user to the dashboard matching their role."""
    return redirect(get_dashboard_url_name(request.user))


@role_required(GROUP_ADMIN)
def admin_dashboard_view(request):
    """Admin dashboard with full system overview and role-dashboard links."""
    context = _base_dashboard_context()
    context['dashboard_role_label'] = 'Admin Dashboard'
    context['dashboard_subtitle'] = 'Full system access, account management, and oversight'
    return render(request, 'core/dashboard_admin.html', context)


@role_required(GROUP_ADMIN, GROUP_INCHARGE)
def incharge_dashboard_view(request):
    """Equipment In-charge dashboard (also accessible to Admin)."""
    context = _base_dashboard_context()
    context['dashboard_role_label'] = 'Equipment In-charge Dashboard'
    context['dashboard_subtitle'] = 'Inventory management, approvals, issue, and return tracking'
    return render(request, 'core/dashboard_incharge.html', context)


@role_required(GROUP_ADMIN, GROUP_COORDINATOR)
def society_dashboard_view(request):
    """Society Coordinator dashboard (also accessible to Admin)."""
    context = _base_dashboard_context()
    profile = getattr(request.user, 'profile', None)
    context['assigned_society'] = getattr(profile, 'society', None)
    context['dashboard_role_label'] = 'Society Coordinator Dashboard'
    context['dashboard_subtitle'] = 'Borrowing requests and history for your assigned society'
    return render(request, 'core/dashboard_society.html', context)
