from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .constants import ALL_ROLE_GROUPS, GROUP_COORDINATOR
from .forms import (
    AdminPasswordResetForm,
    AdminUserCreationForm,
    AdminUserUpdateForm,
    CoordinatorApprovalForm,
    EventKitLoginForm,
    PublicCoordinatorSignupForm,
)
from .permissions import eventkit_permission_required
from .roles import assign_single_role, get_dashboard_url_name, get_user_role

User = get_user_model()


class EventKitLoginView(LoginView):
    """Login view that redirects every user to their role-specific dashboard."""

    template_name = 'accounts/login.html'
    authentication_form = EventKitLoginForm
    redirect_authenticated_user = True

    def get_success_url(self):
        return reverse(get_dashboard_url_name(self.request.user))


class EventKitLogoutView(LogoutView):
    """POST-only logout view (Django enforces POST to prevent logout CSRF)."""

    http_method_names = ['post', 'options']


def public_signup_view(request):
    """Create a pending, inactive Society Coordinator account."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = PublicCoordinatorSignupForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                'Registration submitted. An Administrator must approve and assign your society.',
            )
            return redirect('login')
    else:
        form = PublicCoordinatorSignupForm()
    return render(request, 'accounts/signup.html', {'form': form})


@eventkit_permission_required('manage_accounts')
def pending_registration_list_view(request):
    users = User.objects.select_related('profile').filter(
        profile__registration_status='PENDING'
    ).order_by('-date_joined')
    return render(
        request,
        'accounts/pending_registrations.html',
        {'pending_users': users},
    )


@eventkit_permission_required('manage_accounts')
def coordinator_registration_approve_view(request, user_id):
    target = get_object_or_404(
        User.objects.select_related('profile'),
        pk=user_id,
    )
    profile = target.profile
    if profile.registration_status != 'PENDING':
        messages.error(request, 'This registration is no longer pending.')
        return redirect('pending_registrations')

    if request.method == 'POST':
        form = CoordinatorApprovalForm(request.POST)
        if form.is_valid():
            society = form.cleaned_data['society']
            with transaction.atomic():
                profile.society = society
                profile.registration_status = 'APPROVED'
                profile.requested_society = None
                profile.save(
                    update_fields=[
                        'society',
                        'registration_status',
                        'requested_society',
                        'updated_at',
                    ]
                )
                target.is_active = True
                target.save(update_fields=['is_active'])
                assign_single_role(target, GROUP_COORDINATOR)
            messages.success(
                request,
                f"Registration '{target.username}' approved as a coordinator.",
            )
            return redirect('pending_registrations')
    else:
        form = CoordinatorApprovalForm()
    return render(
        request,
        'accounts/approve_registration.html',
        {'target': target, 'form': form},
    )


@require_POST
@eventkit_permission_required('manage_accounts')
def coordinator_registration_reject_view(request, user_id):
    target = get_object_or_404(
        User.objects.select_related('profile'),
        pk=user_id,
    )
    profile = target.profile
    if profile.registration_status != 'PENDING':
        messages.error(request, 'This registration is no longer pending.')
        return redirect('pending_registrations')
    profile.registration_status = 'REJECTED'
    profile.save(update_fields=['registration_status', 'updated_at'])
    target.is_active = False
    target.save(update_fields=['is_active'])
    messages.success(request, f"Registration '{target.username}' rejected.")
    return redirect('pending_registrations')


@login_required
def no_role_view(request):
    """Safe fail-closed page when a user has no EventKit role Group assigned."""
    role = get_user_role(request.user)
    if role is not None:
        return redirect(get_dashboard_url_name(request.user))
    return render(request, 'accounts/no_role.html')


@eventkit_permission_required('manage_accounts')
def user_list_view(request):
    """Admin-only list of all EventKit user accounts with search & role filter."""
    query = request.GET.get('q', '').strip()
    role_filter = request.GET.get('role', '').strip()

    users = User.objects.select_related('profile', 'profile__society').prefetch_related('groups').order_by('username')

    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )

    if role_filter in ALL_ROLE_GROUPS:
        users = users.filter(groups__name=role_filter).distinct()

    user_rows = [
        {
            'user': user,
            'role': get_user_role(user) or 'Unassigned',
        }
        for user in users
    ]

    context = {
        'user_rows': user_rows,
        'role_choices': ALL_ROLE_GROUPS,
        'search_query': query,
        'selected_role': role_filter,
    }
    return render(request, 'accounts/user_list.html', context)


@eventkit_permission_required('manage_accounts')
def user_create_view(request):
    """Admin-only view to create a new EventKit user account."""
    if request.method == 'POST':
        form = AdminUserCreationForm(request.POST)
        if form.is_valid():
            new_user = form.save()
            messages.success(
                request,
                f"Account '{new_user.username}' created with role '{form.cleaned_data['role']}'.",
            )
            return redirect('user_list')
    else:
        form = AdminUserCreationForm()

    return render(
        request,
        'accounts/user_form.html',
        {
            'form': form,
            'page_heading': 'Create User Account',
            'page_subtext': (
                'Admins can create accounts directly. Public coordinator '
                'registrations require Admin approval.'
            ),
            'submit_label': 'Create Account',
            'is_edit': False,
        },
    )


@eventkit_permission_required('manage_accounts')
def user_edit_view(request, user_id):
    """Admin-only view to update a user's details, role Group, and active flag."""
    target_user = get_object_or_404(User.objects.select_related('profile'), pk=user_id)

    if request.method == 'POST':
        form = AdminUserUpdateForm(request.POST, instance=target_user, acting_user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, f"Account '{target_user.username}' updated.")
            return redirect('user_list')
    else:
        form = AdminUserUpdateForm(instance=target_user, acting_user=request.user)

    return render(
        request,
        'accounts/user_form.html',
        {
            'form': form,
            'target_user': target_user,
            'page_heading': f'Edit Account: {target_user.username}',
            'page_subtext': 'Update profile details, EventKit role, or account status.',
            'submit_label': 'Save Changes',
            'is_edit': True,
        },
    )


@eventkit_permission_required('manage_accounts')
def user_password_reset_view(request, user_id):
    """Admin-only view to set a new validated password for an account."""
    target_user = get_object_or_404(User, pk=user_id)

    if request.method == 'POST':
        form = AdminPasswordResetForm(target_user, request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, f"Password updated for '{target_user.username}'.")
            return redirect('user_list')
    else:
        form = AdminPasswordResetForm(target_user)

    return render(
        request,
        'accounts/user_password_form.html',
        {
            'form': form,
            'target_user': target_user,
        },
    )


@require_POST
@eventkit_permission_required('manage_accounts')
def user_toggle_active_view(request, user_id):
    """Admin-only POST endpoint to deactivate or reactivate a user account."""
    target_user = get_object_or_404(User, pk=user_id)

    if target_user.pk == request.user.pk:
        messages.error(request, 'You cannot deactivate your own account.')
        return redirect('user_list')

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])

    status_label = 'reactivated' if target_user.is_active else 'deactivated'
    messages.success(request, f"Account '{target_user.username}' {status_label}.")
    return redirect('user_list')
