"""Server-side authorization decorators and society isolation helpers."""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from .constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from .roles import user_has_role


def role_required(*allowed_roles):
    """Allow access only to authenticated users with one of the allowed roles.

    - Anonymous users are redirected to the login page.
    - Authenticated users without the required role receive HTTP 403 Forbidden.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not user_has_role(request.user, *allowed_roles):
                raise PermissionDenied('You do not have permission to access this page.')
            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator


def eventkit_permission_required(codename):
    """Allow access only to authenticated users holding an accounts.<codename> perm."""
    full_perm = f'accounts.{codename}'

    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not (request.user.is_superuser or request.user.has_perm(full_perm)):
                raise PermissionDenied('You do not have permission to perform this action.')
            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator


def has_society_access(user, society):
    """Check whether `user` may view or act on `society`'s private records.

    - Unauthenticated users or missing society records are always denied.
    - Admin (and superuser) and Equipment In-charge can view all societies.
    - Society Coordinators may access ONLY their own assigned society.
      Fails closed (returns False) if no society is linked to the profile yet.
    """
    if not user or not user.is_authenticated or society is None:
        return False

    if user_has_role(user, GROUP_ADMIN, GROUP_INCHARGE):
        return True

    if user_has_role(user, GROUP_COORDINATOR):
        profile = getattr(user, 'profile', None)
        assigned_society_id = getattr(profile, 'society_id', None)
        target_society_id = getattr(society, 'pk', None)
        if assigned_society_id is None or target_society_id is None:
            return False
        return assigned_society_id == target_society_id

    return False
