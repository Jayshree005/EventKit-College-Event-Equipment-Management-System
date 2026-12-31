import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from accounts.constants import (
    GROUP_ADMIN,
    GROUP_COORDINATOR,
    GROUP_INCHARGE,
    ROLE_PERMISSION_MAP,
)
from accounts.models import UserProfile
from accounts.permissions import has_society_access
from accounts.roles import assign_single_role, get_user_role
from societies.models import Society

User = get_user_model()


class AccountsTestBase(TestCase):
    """Shared helper to create users with specific EventKit roles in tests."""

    def create_role_user(self, username, password='StrongPassword!23', role=None, **extra):
        user = User.objects.create_user(
            username=username,
            email=extra.pop('email', f'{username}@example.edu'),
            password=password,
            **extra,
        )
        if role:
            assign_single_role(user, role)
        return user


class RoleGroupsAndProfileTests(AccountsTestBase):
    def test_role_groups_and_permissions_synced_automatically(self):
        for group_name, expected_codenames in ROLE_PERMISSION_MAP.items():
            group = Group.objects.get(name=group_name)
            actual_codenames = set(group.permissions.values_list('codename', flat=True))
            self.assertEqual(actual_codenames, set(expected_codenames))

    def test_user_profile_created_automatically_without_duplicates(self):
        user = self.create_role_user('profile_user', role=GROUP_COORDINATOR)
        self.assertEqual(UserProfile.objects.filter(user=user).count(), 1)

        # Saving the user again must never create a duplicate profile.
        user.first_name = 'Updated'
        user.save()
        self.assertEqual(UserProfile.objects.filter(user=user).count(), 1)

    def test_assign_single_role_replaces_previous_eventkit_role(self):
        user = self.create_role_user('switcher', role=GROUP_COORDINATOR)
        self.assertEqual(get_user_role(user), GROUP_COORDINATOR)

        assign_single_role(user, GROUP_INCHARGE)
        self.assertEqual(get_user_role(user), GROUP_INCHARGE)
        self.assertEqual(user.groups.count(), 1)


class AuthenticationTests(AccountsTestBase):
    def test_anonymous_users_redirected_to_login(self):
        protected_urls = [
            reverse('dashboard'),
            reverse('admin_dashboard'),
            reverse('incharge_dashboard'),
            reverse('society_dashboard'),
            reverse('no_role'),
            reverse('user_list'),
            reverse('user_create'),
        ]
        for url in protected_urls:
            response = self.client.get(url)
            self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_no_public_self_registration_routes(self):
        for path in ('/accounts/register/', '/register/'):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(reverse('signup')).status_code, 200)

    def test_public_signup_creates_inactive_pending_coordinator(self):
        response = self.client.post(reverse('signup'), {
            'username': 'pending_coord',
            'first_name': 'Pending',
            'last_name': 'Coordinator',
            'email': 'pending@example.edu',
            'department': 'Student Affairs',
            'phone': '',
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })
        self.assertRedirects(response, reverse('login'))
        user = User.objects.get(username='pending_coord')
        self.assertFalse(user.is_active)
        self.assertIsNone(user.profile.society)
        self.assertEqual(user.profile.registration_status, 'PENDING')
        self.assertEqual(get_user_role(user), None)

    def test_admin_approves_pending_registration_and_assigns_society(self):
        society = Society.objects.create(name='Pending Society', short_code='PEND')
        self.client.post(reverse('signup'), {
            'username': 'approve_me',
            'first_name': 'Approve',
            'last_name': 'Me',
            'email': 'approve@example.edu',
            'department': '',
            'phone': '',
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })
        target = User.objects.get(username='approve_me')
        admin = self.create_role_user('signup_admin', role=GROUP_ADMIN)
        self.client.force_login(admin)
        response = self.client.post(
            reverse('approve_registration', args=[target.pk]),
            {'society': society.pk},
        )
        self.assertRedirects(response, reverse('pending_registrations'))
        target.refresh_from_db()
        self.assertTrue(target.is_active)
        self.assertEqual(get_user_role(target), GROUP_COORDINATOR)
        self.assertEqual(target.profile.society, society)

    def test_login_redirects_each_role_to_correct_dashboard(self):
        cases = [
            ('admin_u', GROUP_ADMIN, 'admin_dashboard'),
            ('incharge_u', GROUP_INCHARGE, 'incharge_dashboard'),
            ('coord_u', GROUP_COORDINATOR, 'society_dashboard'),
            ('norole_u', None, 'no_role'),
        ]
        for username, role, expected_url_name in cases:
            self.create_role_user(username, role=role)
            response = self.client.post(
                reverse('login'),
                {'username': username, 'password': 'StrongPassword!23'},
            )
            self.assertRedirects(response, reverse(expected_url_name))
            self.client.logout()

    def test_invalid_login_shows_error(self):
        self.create_role_user('valid_user', role=GROUP_COORDINATOR)
        response = self.client.post(
            reverse('login'),
            {'username': 'valid_user', 'password': 'wrong-password'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter a correct username and password')

    def test_logout_requires_post_and_clears_session(self):
        self.create_role_user('logout_u', role=GROUP_INCHARGE)
        self.client.login(username='logout_u', password='StrongPassword!23')

        get_response = self.client.get(reverse('logout'))
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post(reverse('logout'))
        self.assertRedirects(post_response, reverse('login'))

        # Session must now be cleared.
        dashboard_response = self.client.get(reverse('dashboard'))
        self.assertEqual(dashboard_response.status_code, 302)


class RoleAccessControlTests(AccountsTestBase):
    def setUp(self):
        self.admin_user = self.create_role_user('admin_acc', role=GROUP_ADMIN)
        self.incharge_user = self.create_role_user('incharge_acc', role=GROUP_INCHARGE)
        self.coord_user = self.create_role_user('coord_acc', role=GROUP_COORDINATOR)
        self.norole_user = self.create_role_user('norole_acc', role=None)

    def test_admin_can_access_all_three_dashboards_and_user_management(self):
        self.client.force_login(self.admin_user)
        for url_name in ('admin_dashboard', 'incharge_dashboard', 'society_dashboard', 'user_list', 'user_create'):
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, f'Admin denied on {url_name}')

    def test_superuser_treated_as_admin(self):
        super_u = User.objects.create_superuser('super_acc', 'super@example.edu', 'StrongPassword!23')
        self.client.force_login(super_u)
        self.assertEqual(self.client.get(reverse('dashboard')).url, reverse('admin_dashboard'))
        self.assertEqual(self.client.get(reverse('user_list')).status_code, 200)

    def test_incharge_access_matrix(self):
        self.client.force_login(self.incharge_user)
        self.assertEqual(self.client.get(reverse('incharge_dashboard')).status_code, 200)
        for denied in ('admin_dashboard', 'society_dashboard', 'user_list', 'user_create'):
            response = self.client.get(reverse(denied))
            self.assertEqual(response.status_code, 403, f'In-charge should get 403 on {denied}')

    def test_coordinator_access_matrix(self):
        self.client.force_login(self.coord_user)
        self.assertEqual(self.client.get(reverse('society_dashboard')).status_code, 200)
        for denied in ('admin_dashboard', 'incharge_dashboard', 'user_list', 'user_create'):
            response = self.client.get(reverse(denied))
            self.assertEqual(response.status_code, 403, f'Coordinator should get 403 on {denied}')

    def test_unassigned_user_denied_every_dashboard_and_admin_page(self):
        self.client.force_login(self.norole_user)
        self.assertEqual(self.client.get(reverse('no_role')).status_code, 200)
        for denied in ('admin_dashboard', 'incharge_dashboard', 'society_dashboard', 'user_list'):
            self.assertEqual(self.client.get(reverse(denied)).status_code, 403)

    def test_dashboards_show_real_zero_or_numeric_summary_data(self):
        self.client.force_login(self.admin_user)
        for url_name in ('admin_dashboard', 'incharge_dashboard', 'society_dashboard'):
            response = self.client.get(reverse(url_name))
            html = response.content.decode('utf-8')
            stat_values = re.findall(r'<p class="stat-value"[^>]*>(.*?)</p>', html, re.S)
            self.assertGreaterEqual(len(stat_values), 5)
            for value in stat_values:
                self.assertTrue(value.strip().isdigit())
            self.assertIn('Live Data', html)


class AdminAccountManagementTests(AccountsTestBase):
    def setUp(self):
        self.admin_user = self.create_role_user('admin_mgr', role=GROUP_ADMIN)
        self.client.force_login(self.admin_user)

    def test_admin_can_create_user_with_hashed_password_and_role(self):
        response = self.client.post(
            reverse('user_create'),
            {
                'username': 'new_incharge',
                'first_name': 'New',
                'last_name': 'Member',
                'email': 'New.Member@example.edu',
                'role': GROUP_INCHARGE,
                'phone': '9876543210',
                'department': 'Logistics',
                'password1': 'EventKit#2026!',
                'password2': 'EventKit#2026!',
            },
        )
        self.assertRedirects(response, reverse('user_list'))

        created = User.objects.get(username='new_incharge')
        self.assertTrue(created.check_password('EventKit#2026!'))
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertEqual(created.email, 'new.member@example.edu')
        self.assertEqual(get_user_role(created), GROUP_INCHARGE)
        self.assertEqual(UserProfile.objects.filter(user=created).count(), 1)
        self.assertEqual(created.profile.department, 'Logistics')

    def test_admin_cannot_create_user_with_weak_password(self):
        response = self.client.post(
            reverse('user_create'),
            {
                'username': 'weak_user',
                'email': 'weak@example.edu',
                'role': GROUP_COORDINATOR,
                'password1': '12345',
                'password2': '12345',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='weak_user').exists())

    def test_admin_can_edit_role_and_toggle_other_account(self):
        target = self.create_role_user('target_u', role=GROUP_COORDINATOR)

        edit_response = self.client.post(
            reverse('user_edit', args=[target.pk]),
            {
                'first_name': 'Target',
                'last_name': 'User',
                'email': 'target@example.edu',
                'is_active': 'on',
                'role': GROUP_INCHARGE,
                'phone': '1234567890',
                'department': 'Stage',
            },
        )
        self.assertRedirects(edit_response, reverse('user_list'))
        target.refresh_from_db()
        self.assertEqual(get_user_role(target), GROUP_INCHARGE)
        self.assertEqual(target.profile.department, 'Stage')

        toggle_response = self.client.post(reverse('user_toggle_active', args=[target.pk]))
        self.assertRedirects(toggle_response, reverse('user_list'))
        target.refresh_from_db()
        self.assertFalse(target.is_active)

    def test_admin_cannot_deactivate_self_or_drop_own_admin_role(self):
        edit_response = self.client.post(
            reverse('user_edit', args=[self.admin_user.pk]),
            {
                'first_name': 'Admin',
                'last_name': 'Self',
                'email': 'admin_mgr@example.edu',
                'role': GROUP_COORDINATOR,
                # is_active omitted => False
            },
        )
        self.assertEqual(edit_response.status_code, 200)
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)
        self.assertEqual(get_user_role(self.admin_user), GROUP_ADMIN)

        toggle_response = self.client.post(reverse('user_toggle_active', args=[self.admin_user.pk]))
        self.assertRedirects(toggle_response, reverse('user_list'))
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

    def test_admin_can_reset_password(self):
        target = self.create_role_user('pw_user', role=GROUP_COORDINATOR)
        response = self.client.post(
            reverse('user_password_reset', args=[target.pk]),
            {
                'new_password1': 'NewSecurePass#99',
                'new_password2': 'NewSecurePass#99',
            },
        )
        self.assertRedirects(response, reverse('user_list'))
        target.refresh_from_db()
        self.assertTrue(target.check_password('NewSecurePass#99'))

    def test_non_admin_blocked_from_account_post_actions(self):
        target = self.create_role_user('other_u', role=GROUP_COORDINATOR)
        coord = self.create_role_user('attacker_coord', role=GROUP_COORDINATOR)
        self.client.force_login(coord)

        self.assertEqual(self.client.post(reverse('user_toggle_active', args=[target.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('user_edit', args=[target.pk]), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse('user_password_reset', args=[target.pk]), {}).status_code, 403)


class SocietyAccessHelperTests(AccountsTestBase):
    def test_society_access_fails_closed_for_unassigned_coordinator(self):
        society_a = Society.objects.create(name='Test Society Alpha', short_code='TSA')
        society_b = Society.objects.create(name='Test Society Beta', short_code='TSB')

        admin_u = self.create_role_user('soc_admin', role=GROUP_ADMIN)
        incharge_u = self.create_role_user('soc_incharge', role=GROUP_INCHARGE)
        coord_u = self.create_role_user('soc_coord', role=GROUP_COORDINATOR)

        # Admin and In-charge can view societies.
        self.assertTrue(has_society_access(admin_u, society_a))
        self.assertTrue(has_society_access(incharge_u, society_a))

        # Unassigned Society Coordinator must fail closed (denied).
        self.assertFalse(has_society_access(coord_u, society_a))
        self.assertFalse(has_society_access(coord_u, None))

        # Assigned Society Coordinator may access ONLY their own society.
        coord_u.profile.society = society_a
        coord_u.profile.save(update_fields=['society'])
        self.assertTrue(has_society_access(coord_u, society_a))
        self.assertFalse(has_society_access(coord_u, society_b))
