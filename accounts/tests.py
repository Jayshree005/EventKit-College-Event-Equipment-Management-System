import os
import re
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.management import call_command, CommandError
from django.test import TestCase
from django.test.utils import override_settings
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
        self.assertTrue(user.check_password('EventKit#2026!'))
        self.assertIsNone(user.profile.society)
        self.assertEqual(user.profile.registration_status, 'PENDING')
        self.assertEqual(get_user_role(user), None)

    def test_public_signup_cannot_assign_privileged_role(self):
        self.client.post(reverse('signup'), {
            'username': 'public_admin_attempt',
            'first_name': 'Public',
            'last_name': 'Attempt',
            'email': 'public-attempt@example.edu',
            'department': '',
            'phone': '',
            'role': GROUP_ADMIN,
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })

        user = User.objects.get(username='public_admin_attempt')
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.profile.registration_status, 'PENDING')
        self.assertIsNone(get_user_role(user))

    def test_public_signup_rejects_invalid_email_and_duplicate_username(self):
        existing = self.create_role_user(
            'existing_signup_user',
            role=GROUP_COORDINATOR,
            email='existing@example.edu',
        )
        invalid_email_response = self.client.post(reverse('signup'), {
            'username': 'invalid_email_user',
            'first_name': 'Invalid',
            'last_name': 'Email',
            'email': 'not-an-email',
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })
        duplicate_username_response = self.client.post(reverse('signup'), {
            'username': existing.username,
            'first_name': 'Duplicate',
            'last_name': 'Username',
            'email': 'another@example.edu',
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })
        duplicate_email_response = self.client.post(reverse('signup'), {
            'username': 'duplicate_email_user',
            'first_name': 'Duplicate',
            'last_name': 'Email',
            'email': 'EXISTING@example.edu',
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })

        self.assertEqual(invalid_email_response.status_code, 200)
        self.assertIn('email', invalid_email_response.context['form'].errors)
        self.assertEqual(duplicate_username_response.status_code, 200)
        self.assertIn('username', duplicate_username_response.context['form'].errors)
        self.assertEqual(duplicate_email_response.status_code, 200)
        self.assertIn('email', duplicate_email_response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='invalid_email_user').exists())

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
        pending_login = self.client.post(reverse('login'), {
            'username': target.username,
            'password': 'EventKit#2026!',
        })
        self.assertEqual(pending_login.status_code, 200)
        self.assertContains(pending_login, 'awaiting approval or inactive')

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
        self.client.logout()
        approved_login = self.client.post(reverse('login'), {
            'username': target.username,
            'password': 'EventKit#2026!',
        })
        self.assertRedirects(approved_login, reverse('society_dashboard'))

    def test_admin_rejects_pending_registration_and_keeps_account_inactive(self):
        self.client.post(reverse('signup'), {
            'username': 'reject_me',
            'first_name': 'Reject',
            'last_name': 'Me',
            'email': 'reject@example.edu',
            'department': '',
            'phone': '',
            'password1': 'EventKit#2026!',
            'password2': 'EventKit#2026!',
        })
        target = User.objects.get(username='reject_me')
        admin = self.create_role_user('reject_admin', role=GROUP_ADMIN)
        self.client.force_login(admin)

        response = self.client.post(
            reverse('reject_registration', args=[target.pk]),
        )

        self.assertRedirects(response, reverse('pending_registrations'))
        target.refresh_from_db()
        self.assertFalse(target.is_active)
        self.assertEqual(target.profile.registration_status, 'REJECTED')
        self.assertIsNone(get_user_role(target))
        self.client.logout()
        rejected_login = self.client.post(reverse('login'), {
            'username': target.username,
            'password': 'EventKit#2026!',
        })
        self.assertEqual(rejected_login.status_code, 200)
        self.assertContains(rejected_login, 'awaiting approval or inactive')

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

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_reset_email_link_changes_password(self):
        user = self.create_role_user(
            'reset_email_user',
            role=GROUP_COORDINATOR,
            email='reset@example.edu',
        )

        response = self.client.post(
            reverse('password_reset'),
            {'email': user.email},
        )

        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        reset_match = re.search(
            r'http://testserver(?P<path>/accounts/reset/[^\s]+)',
            mail.outbox[0].body,
        )
        self.assertIsNotNone(reset_match)
        reset_path = reset_match.group('path')
        confirmation_response = self.client.get(reset_path)
        self.assertEqual(confirmation_response.status_code, 302)
        set_password_path = confirmation_response.url
        self.assertTrue(set_password_path.endswith('/set-password/'))
        self.assertEqual(self.client.get(set_password_path).status_code, 200)

        response = self.client.post(set_password_path, {
            'new_password1': 'ResetPassword!2027',
            'new_password2': 'ResetPassword!2027',
        })

        self.assertRedirects(response, reverse('password_reset_complete'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('ResetPassword!2027'))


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

    def test_admin_can_create_another_admin_account_from_the_website(self):
        response = self.client.post(
            reverse('user_create'),
            {
                'username': 'additional_admin',
                'first_name': 'Additional',
                'last_name': 'Admin',
                'email': 'additional.admin@example.edu',
                'role': GROUP_ADMIN,
                'password1': 'BlueSky!9081Ridge',
                'password2': 'BlueSky!9081Ridge',
            },
        )

        self.assertRedirects(response, reverse('user_list'))
        created = User.objects.get(username='additional_admin')
        self.assertTrue(created.check_password('BlueSky!9081Ridge'))
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertEqual(get_user_role(created), GROUP_ADMIN)

        self.client.force_login(created)
        self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('user_list')).status_code, 200)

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
        self.assertEqual(
            self.client.post(
                reverse('user_create'),
                {
                    'username': 'unauthorized_admin',
                    'email': 'unauthorized@example.edu',
                    'role': GROUP_ADMIN,
                    'password1': 'Unauthorized#2027!',
                    'password2': 'Unauthorized#2027!',
                },
            ).status_code,
            403,
        )
        self.assertFalse(User.objects.filter(username='unauthorized_admin').exists())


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


class CreateInitialAdminCommandTests(TestCase):
    bootstrap_variables = (
        'BOOTSTRAP_ADMIN_USERNAME',
        'BOOTSTRAP_ADMIN_EMAIL',
        'BOOTSTRAP_ADMIN_PASSWORD',
    )

    def set_bootstrap_environment(self, **values):
        original = {
            name: os.environ.get(name)
            for name in self.bootstrap_variables
        }

        def restore_environment():
            for name, value in original.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

        self.addCleanup(restore_environment)
        for name in self.bootstrap_variables:
            os.environ.pop(name, None)
        os.environ.update(values)

    def run_bootstrap_command(self):
        output = StringIO()
        call_command('create_initial_admin', stdout=output)
        return output.getvalue()

    def test_absent_variables_skip_without_database_access(self):
        self.set_bootstrap_environment()

        with (
            patch(
                'accounts.management.commands.create_initial_admin.get_user_model'
            ) as get_user_model_mock,
            patch(
                'django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection',
                side_effect=AssertionError('Unexpected database access'),
            ),
        ):
            output = self.run_bootstrap_command()

        self.assertIn('skipped', output.lower())
        get_user_model_mock.assert_not_called()

    def test_partial_variables_raise_command_error_without_database_access(self):
        self.set_bootstrap_environment(BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin')

        with (
            patch(
                'accounts.management.commands.create_initial_admin.get_user_model'
            ) as get_user_model_mock,
            patch(
                'django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection',
                side_effect=AssertionError('Unexpected database access'),
            ),
        ):
            with self.assertRaisesMessage(CommandError, 'All three'):
                self.run_bootstrap_command()

        get_user_model_mock.assert_not_called()

    @override_settings(DEBUG=False)
    def test_valid_credentials_create_superuser_with_hashed_password(self):
        password = 'BlueSky!9081Ridge'
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='bootstrap@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD=password,
        )

        with patch(
            'django.db.backends.sqlite3.base.DatabaseWrapper.vendor',
            'postgresql',
        ):
            output = self.run_bootstrap_command()

        admin = User.objects.get(username='bootstrap_admin')
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.check_password(password))
        self.assertNotEqual(admin.password, password)
        self.assertIn('created', output.lower())

    @override_settings(DEBUG=False)
    def test_weak_password_is_rejected_without_creating_user(self):
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='bootstrap@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD='short',
        )

        with patch(
            'django.db.backends.sqlite3.base.DatabaseWrapper.vendor',
            'postgresql',
        ):
            with self.assertRaisesMessage(CommandError, 'password policy'):
                self.run_bootstrap_command()

        self.assertFalse(User.objects.filter(username='bootstrap_admin').exists())

    @override_settings(DEBUG=False)
    def test_whitespace_only_password_is_rejected(self):
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='bootstrap@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD='        ',
        )

        with patch(
            'django.db.backends.sqlite3.base.DatabaseWrapper.vendor',
            'postgresql',
        ):
            with self.assertRaisesMessage(CommandError, 'All three'):
                self.run_bootstrap_command()

        self.assertFalse(User.objects.filter(username='bootstrap_admin').exists())

    @override_settings(DEBUG=False)
    def test_existing_superuser_is_unchanged_on_rerun(self):
        existing_admin = User.objects.create_superuser(
            username='bootstrap_admin',
            email='original@example.edu',
            password='ExistingAdmin#2027',
        )
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='changed@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD='DifferentPassword#2028',
        )

        with patch(
            'django.db.backends.sqlite3.base.DatabaseWrapper.vendor',
            'postgresql',
        ):
            output = self.run_bootstrap_command()

        existing_admin.refresh_from_db()
        self.assertEqual(existing_admin.email, 'original@example.edu')
        self.assertTrue(existing_admin.check_password('ExistingAdmin#2027'))
        self.assertFalse(existing_admin.check_password('DifferentPassword#2028'))
        self.assertIn('No changes made', output)

    @override_settings(DEBUG=False)
    def test_existing_non_superuser_username_raises_command_error(self):
        existing_user = User.objects.create_user(
            username='bootstrap_admin',
            email='member@example.edu',
            password='ExistingMember#2027',
        )
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='bootstrap@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD='BlueSky!9081Ridge',
        )

        with patch(
            'django.db.backends.sqlite3.base.DatabaseWrapper.vendor',
            'postgresql',
        ):
            with self.assertRaisesMessage(CommandError, 'non-superuser'):
                self.run_bootstrap_command()

        existing_user.refresh_from_db()
        self.assertFalse(existing_user.is_superuser)
        self.assertTrue(existing_user.check_password('ExistingMember#2027'))

    def test_debug_true_refuses_creation_before_database_access(self):
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='bootstrap@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD='BlueSky!9081Ridge',
        )

        with (
            override_settings(DEBUG=True),
            patch(
                'django.db.backends.sqlite3.base.DatabaseWrapper.vendor',
                'postgresql',
            ),
            patch(
                'accounts.management.commands.create_initial_admin.get_user_model'
            ) as get_user_model_mock,
        ):
            with self.assertRaisesMessage(CommandError, 'DEBUG=False'):
                self.run_bootstrap_command()

        get_user_model_mock.assert_not_called()

    @override_settings(DEBUG=False)
    def test_sqlite_refuses_creation_before_database_access(self):
        self.set_bootstrap_environment(
            BOOTSTRAP_ADMIN_USERNAME='bootstrap_admin',
            BOOTSTRAP_ADMIN_EMAIL='bootstrap@example.edu',
            BOOTSTRAP_ADMIN_PASSWORD='BlueSky!9081Ridge',
        )

        with patch(
            'accounts.management.commands.create_initial_admin.get_user_model'
        ) as get_user_model_mock:
            with self.assertRaisesMessage(CommandError, 'only allowed on PostgreSQL'):
                self.run_bootstrap_command()

        get_user_model_mock.assert_not_called()
