"""Shared role group and permission constants for EventKit."""

GROUP_ADMIN = 'Admin'
GROUP_INCHARGE = 'Equipment In-charge'
GROUP_COORDINATOR = 'Society Coordinator'

ALL_ROLE_GROUPS = (
    GROUP_ADMIN,
    GROUP_INCHARGE,
    GROUP_COORDINATOR,
)

# Custom permission codenames declared on UserProfile.Meta.permissions.
ROLE_PERMISSION_MAP = {
    GROUP_ADMIN: (
        'manage_accounts',
        'manage_societies',
        'view_all_societies',
        'view_all_dashboards',
        'manage_equipment',
        'review_requests',
        'issue_receive_equipment',
        'submit_requests',
        'view_own_society_history',
        'view_all_history',
    ),
    GROUP_INCHARGE: (
        'view_all_societies',
        'manage_equipment',
        'review_requests',
        'issue_receive_equipment',
        'view_all_history',
    ),
    GROUP_COORDINATOR: (
        'submit_requests',
        'view_own_society_history',
    ),
}

# Dashboard route names mapped by role.
ROLE_DASHBOARD_MAP = {
    GROUP_ADMIN: 'admin_dashboard',
    GROUP_INCHARGE: 'incharge_dashboard',
    GROUP_COORDINATOR: 'society_dashboard',
}
