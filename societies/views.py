from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR
from accounts.permissions import eventkit_permission_required, has_society_access
from accounts.roles import user_has_role

from .forms import SocietyForm
from .models import Society


@eventkit_permission_required('view_all_societies')
def society_list_view(request):
    """Directory of all societies for Admin and Equipment In-charge."""
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()

    societies = Society.objects.annotate(coordinator_count=Count('coordinators')).order_by('name')

    if query:
        societies = societies.filter(
            Q(name__icontains=query)
            | Q(short_code__icontains=query)
            | Q(contact_email__icontains=query)
        )

    if status_filter == 'active':
        societies = societies.filter(is_active=True)
    elif status_filter == 'inactive':
        societies = societies.filter(is_active=False)

    context = {
        'societies': societies,
        'search_query': query,
        'selected_status': status_filter,
    }
    return render(request, 'societies/society_list.html', context)


@eventkit_permission_required('manage_societies')
def society_create_view(request):
    """Admin-only view to create a new society."""
    if request.method == 'POST':
        form = SocietyForm(request.POST)
        if form.is_valid():
            society = form.save()
            messages.success(request, f"Society '{society.name}' ({society.short_code}) created.")
            return redirect('society_detail', society_id=society.pk)
    else:
        form = SocietyForm()

    return render(
        request,
        'societies/society_form.html',
        {
            'form': form,
            'page_heading': 'Create Society',
            'page_subtext': 'Register a college society before assigning Society Coordinators.',
            'submit_label': 'Create Society',
            'is_edit': False,
        },
    )


@login_required
def society_detail_view(request, society_id):
    """View a single society.

    - Admin and Equipment In-charge may view any society.
    - Society Coordinators may view ONLY their own assigned society.
    """
    society = get_object_or_404(Society, pk=society_id)
    if not has_society_access(request.user, society):
        raise PermissionDenied('You do not have permission to view this society.')

    coordinators = (
        society.coordinators.select_related('user')
        .order_by('user__username')
    )
    return render(
        request,
        'societies/society_detail.html',
        {
            'society': society,
            'coordinators': coordinators,
        },
    )


@eventkit_permission_required('manage_societies')
def society_edit_view(request, society_id):
    """Admin-only view to edit an existing society."""
    society = get_object_or_404(Society, pk=society_id)

    if request.method == 'POST':
        form = SocietyForm(request.POST, instance=society)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f"Society '{updated.name}' updated.")
            return redirect('society_detail', society_id=updated.pk)
    else:
        form = SocietyForm(instance=society)

    return render(
        request,
        'societies/society_form.html',
        {
            'form': form,
            'society': society,
            'page_heading': f'Edit Society: {society.name}',
            'page_subtext': 'Update society details. Use deactivate/reactivate to change status.',
            'submit_label': 'Save Changes',
            'is_edit': True,
        },
    )


@require_POST
@eventkit_permission_required('manage_societies')
def society_toggle_active_view(request, society_id):
    """Admin-only POST endpoint to deactivate or reactivate a society."""
    society = get_object_or_404(Society, pk=society_id)
    society.is_active = not society.is_active
    society.save(update_fields=['is_active', 'updated_at'])

    status_label = 'reactivated' if society.is_active else 'deactivated'
    messages.success(request, f"Society '{society.name}' {status_label}. Existing links are preserved.")

    next_page = request.POST.get('next', 'list')
    if next_page == 'detail':
        return redirect('society_detail', society_id=society.pk)
    return redirect('society_list')


@login_required
def my_society_view(request):
    """Shortcut for a Society Coordinator to view their own assigned society."""
    if user_has_role(request.user, GROUP_ADMIN):
        return redirect('society_list')

    if not user_has_role(request.user, GROUP_COORDINATOR):
        raise PermissionDenied('Only Society Coordinators have an assigned society page.')

    profile = getattr(request.user, 'profile', None)
    assigned_society = getattr(profile, 'society', None)
    if assigned_society is None:
        return render(request, 'societies/no_society_assigned.html')

    return redirect('society_detail', society_id=assigned_society.pk)
