from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.permissions import eventkit_permission_required, role_required
from accounts.roles import user_has_role

from .forms import CategoryForm, EquipmentForm
from .models import Category, Equipment


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def equipment_list_view(request):
    """List equipment inventory with search and filters.

    - Admin and Equipment In-charge can view active and inactive equipment.
    - Society Coordinators can view active equipment ONLY.
    """
    can_manage = user_has_role(request.user, GROUP_ADMIN, GROUP_INCHARGE)
    query = request.GET.get('q', '').strip()
    category_filter = request.GET.get('category', '').strip()
    condition_filter = request.GET.get('condition', '').strip()
    status_filter = request.GET.get('status', '').strip() if can_manage else 'active'

    items = Equipment.objects.select_related('category').order_by('name', 'asset_code')
    categories = (
        Category.objects.order_by('name')
        if can_manage
        else Category.objects.filter(is_active=True).order_by('name')
    )

    if not can_manage:
        items = items.filter(is_active=True)
    elif status_filter == 'active':
        items = items.filter(is_active=True)
    elif status_filter == 'inactive':
        items = items.filter(is_active=False)

    if query:
        items = items.filter(
            Q(name__icontains=query)
            | Q(asset_code__icontains=query)
            | Q(description__icontains=query)
        )

    if category_filter.isdigit():
        items = items.filter(category_id=int(category_filter))

    valid_conditions = {choice[0] for choice in Equipment.CONDITION_CHOICES}
    if condition_filter in valid_conditions:
        items = items.filter(condition=condition_filter)

    context = {
        'equipment_items': items,
        'categories': categories,
        'condition_choices': Equipment.CONDITION_CHOICES,
        'search_query': query,
        'selected_category': category_filter,
        'selected_condition': condition_filter,
        'selected_status': status_filter if can_manage else '',
        'can_manage': can_manage,
    }
    return render(request, 'inventory/equipment_list.html', context)


@role_required(GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR)
def equipment_detail_view(request, equipment_id):
    """View details for a single equipment item.

    Inactive equipment returns HTTP 403 Forbidden for Society Coordinators.
    """
    can_manage = user_has_role(request.user, GROUP_ADMIN, GROUP_INCHARGE)
    equipment = get_object_or_404(Equipment.objects.select_related('category'), pk=equipment_id)

    if not equipment.is_active and not can_manage:
        raise PermissionDenied('You do not have permission to view inactive equipment.')

    from borrowing.services import get_available_quantity
    from django.utils import timezone

    today = timezone.localdate()
    available_quantity = get_available_quantity(
        equipment,
        today,
        today,
    )

    return render(
        request,
        'inventory/equipment_detail.html',
        {
            'equipment': equipment,
            'can_manage': can_manage,
            'available_quantity': available_quantity,
            'can_submit_requests': (
                request.user.is_superuser
                or request.user.has_perm('accounts.submit_requests')
            ),
            'can_submit_requests': (
                request.user.is_superuser
                or request.user.has_perm('accounts.submit_requests')
            ),
        },
    )


@eventkit_permission_required('manage_equipment')
def equipment_create_view(request):
    """Admin and Equipment In-charge view to add a new equipment item."""
    if request.method == 'POST':
        form = EquipmentForm(request.POST)
        if form.is_valid():
            equipment = form.save()
            messages.success(request, f"Equipment '{equipment.name}' ({equipment.asset_code}) added.")
            return redirect('equipment_detail', equipment_id=equipment.pk)
    else:
        form = EquipmentForm()

    has_active_categories = Category.objects.filter(is_active=True).exists()
    return render(
        request,
        'inventory/equipment_form.html',
        {
            'form': form,
            'page_heading': 'Add Equipment',
            'page_subtext': 'Register an equipment item with its unique asset code and stock counts.',
            'submit_label': 'Add Equipment',
            'is_edit': False,
            'has_active_categories': has_active_categories,
        },
    )


@eventkit_permission_required('manage_equipment')
def equipment_edit_view(request, equipment_id):
    """Admin and Equipment In-charge view to edit an existing equipment item."""
    equipment = get_object_or_404(Equipment.objects.select_related('category'), pk=equipment_id)

    if request.method == 'POST':
        form = EquipmentForm(request.POST, instance=equipment)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f"Equipment '{updated.name}' updated.")
            return redirect('equipment_detail', equipment_id=updated.pk)
    else:
        form = EquipmentForm(instance=equipment)

    return render(
        request,
        'inventory/equipment_form.html',
        {
            'form': form,
            'equipment': equipment,
            'page_heading': f'Edit Equipment: {equipment.name}',
            'page_subtext': 'Update details, stock quantities, or general condition.',
            'submit_label': 'Save Changes',
            'is_edit': True,
            'has_active_categories': True,
        },
    )


@require_POST
@eventkit_permission_required('manage_equipment')
def equipment_toggle_active_view(request, equipment_id):
    """POST-only endpoint to deactivate or reactivate an equipment record."""
    equipment = get_object_or_404(Equipment, pk=equipment_id)
    equipment.is_active = not equipment.is_active
    equipment.save(update_fields=['is_active', 'updated_at'])

    status_label = 'reactivated' if equipment.is_active else 'deactivated'
    messages.success(request, f"Equipment '{equipment.name}' {status_label}. Record preserved.")

    if request.POST.get('next') == 'detail':
        return redirect('equipment_detail', equipment_id=equipment.pk)
    return redirect('equipment_list')


@eventkit_permission_required('manage_equipment')
def category_list_view(request):
    """Admin and Equipment In-charge list of equipment categories."""
    categories = Category.objects.annotate(item_count=Count('equipment_items')).order_by('name')
    return render(request, 'inventory/category_list.html', {'categories': categories})


@eventkit_permission_required('manage_equipment')
def category_create_view(request):
    """Admin and Equipment In-charge view to create a new category."""
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(request, f"Category '{category.name}' created.")
            return redirect('category_list')
    else:
        form = CategoryForm()

    return render(
        request,
        'inventory/category_form.html',
        {
            'form': form,
            'page_heading': 'Create Category',
            'page_subtext': 'Organize equipment into reusable, duplicate-free categories.',
            'submit_label': 'Create Category',
            'is_edit': False,
        },
    )


@eventkit_permission_required('manage_equipment')
def category_edit_view(request, category_id):
    """Admin and Equipment In-charge view to edit an existing category."""
    category = get_object_or_404(Category, pk=category_id)

    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f"Category '{updated.name}' updated.")
            return redirect('category_list')
    else:
        form = CategoryForm(instance=category)

    return render(
        request,
        'inventory/category_form.html',
        {
            'form': form,
            'category': category,
            'page_heading': f'Edit Category: {category.name}',
            'page_subtext': 'Update the category name or description.',
            'submit_label': 'Save Changes',
            'is_edit': True,
        },
    )


@require_POST
@eventkit_permission_required('manage_equipment')
def category_toggle_active_view(request, category_id):
    """POST-only endpoint to deactivate or reactivate a category."""
    category = get_object_or_404(Category, pk=category_id)
    category.is_active = not category.is_active
    category.save(update_fields=['is_active', 'updated_at'])

    status_label = 'reactivated' if category.is_active else 'deactivated'
    messages.success(
        request,
        f"Category '{category.name}' {status_label}. Existing equipment links are preserved.",
    )
    return redirect('category_list')
