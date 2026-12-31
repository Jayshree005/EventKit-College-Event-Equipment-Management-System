"""Template context processor exposing the signed-in user's EventKit role."""

from .constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from .roles import get_dashboard_url_name, get_user_role, user_has_role


def role_context(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {
            'eventkit_role': None,
            'eventkit_home_url': 'login',
            'can_manage_accounts': False,
            'can_manage_societies': False,
            'can_view_all_societies': False,
            'can_manage_equipment': False,
            'can_view_equipment': False,
            'can_access_incharge': False,
            'can_access_society': False,
            'can_submit_requests': False,
            'can_review_requests': False,
            'can_manage_accounts': False,
        }

    return {
        'eventkit_role': get_user_role(user),
        'eventkit_home_url': get_dashboard_url_name(user),
        'can_manage_accounts': user.is_superuser or user.has_perm('accounts.manage_accounts'),
        'can_manage_societies': user.is_superuser or user.has_perm('accounts.manage_societies'),
        'can_view_all_societies': user.is_superuser or user.has_perm('accounts.view_all_societies'),
        'can_manage_equipment': user.is_superuser or user.has_perm('accounts.manage_equipment'),
        'can_view_equipment': user_has_role(user, GROUP_ADMIN, GROUP_INCHARGE, GROUP_COORDINATOR),
        'can_access_incharge': user_has_role(user, GROUP_ADMIN, GROUP_INCHARGE),
        'can_access_society': user_has_role(user, GROUP_ADMIN, GROUP_COORDINATOR),
        'can_submit_requests': user.is_superuser or user.has_perm('accounts.submit_requests'),
        'can_review_requests': user.is_superuser or user.has_perm('accounts.review_requests'),
    }
