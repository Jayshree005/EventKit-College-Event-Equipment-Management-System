"""Helpers for creating and checking EventKit Django Groups and Permissions."""

from django.contrib.auth.models import Group, Permission

from .constants import (
    ALL_ROLE_GROUPS,
    GROUP_ADMIN,
    ROLE_DASHBOARD_MAP,
    ROLE_PERMISSION_MAP,
)


def sync_role_groups():
    """Ensure the three EventKit role Groups exist with their exact Permissions.

    This function is safe to run repeatedly (idempotent).
    """
    results = {}
    for group_name, codenames in ROLE_PERMISSION_MAP.items():
        group, created = Group.objects.get_or_create(name=group_name)
        permissions = list(
            Permission.objects.filter(
                content_type__app_label='accounts',
                codename__in=codenames,
            )
        )
        # Keep only the exact EventKit permissions mapped to this role.
        group.permissions.set(permissions)
        results[group_name] = {
            'created': created,
            'permission_count': len(permissions),
        }
    return results


def get_user_role(user):
    """Return the user's primary EventKit role Group name, or None."""
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return GROUP_ADMIN

    user_group_names = set(user.groups.values_list('name', flat=True))
    for role_name in ALL_ROLE_GROUPS:
        if role_name in user_group_names:
            return role_name
    return None


def user_has_role(user, *allowed_roles):
    """Return True if the user is a superuser or belongs to any allowed role."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    return role in allowed_roles


def assign_single_role(user, role_name):
    """Assign exactly one EventKit role Group, removing any older EventKit roles."""
    if role_name not in ALL_ROLE_GROUPS:
        raise ValueError(f'Invalid EventKit role: {role_name}')

    eventkit_groups = Group.objects.filter(name__in=ALL_ROLE_GROUPS)
    user.groups.remove(*eventkit_groups)
    target_group, _ = Group.objects.get_or_create(name=role_name)
    user.groups.add(target_group)


def get_dashboard_url_name(user):
    """Return the URL name for the user's default dashboard after login."""
    role = get_user_role(user)
    if role in ROLE_DASHBOARD_MAP:
        return ROLE_DASHBOARD_MAP[role]
    return 'no_role'
