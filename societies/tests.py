from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.roles import assign_single_role

from .models import Society

User = get_user_model()


class SocietyTestBase(TestCase):
    """Shared helpers for Society tests using generic test-only records."""

    def create_role_user(self, username, role, society=None):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.edu',
            password='StrongPassword!23',
        )
        assign_single_role(user, role)
        if society is not None:
            user.profile.society = society
            user.profile.save(update_fields=['society'])
        return user

    def setUp(self):
        self.society_a = Society.objects.create(
            name='Test Society Alpha',
            short_code='ALPHA',
            contact_email='alpha@example.edu',
        )
        self.society_b = Society.objects.create(
            name='Test Society Beta',
            short_code='BETA',
            contact_email='beta@example.edu',
        )
        self.admin = self.create_role_user('admin_soc', GROUP_ADMIN)
        self.incharge = self.create_role_user('incharge_soc', GROUP_INCHARGE)
        self.coord_a = self.create_role_user('coord_a', GROUP_COORDINATOR, society=self.society_a)
        self.coord_b = self.create_role_user('coord_b', GROUP_COORDINATOR, society=self.society_b)
        self.unassigned_coord = self.create_role_user('society1_legacy', GROUP_COORDINATOR, society=None)


class SocietyModelAndDuplicateTests(SocietyTestBase):
    def test_normalization_on_save(self):
        soc = Society.objects.create(
            name='  Test   Society   Gamma  ',
            short_code='  gam  ',
            contact_email='  GAMMA@Example.EDU  ',
        )
        self.assertEqual(soc.name, 'Test Society Gamma')
        self.assertEqual(soc.short_code, 'GAM')
        self.assertEqual(soc.contact_email, 'gamma@example.edu')

    def test_case_insensitive_duplicate_name_blocked_by_db(self):
        with self.assertRaises(IntegrityError):
            Society.objects.create(name='test society alpha', short_code='UNIQUE1')

    def test_case_insensitive_duplicate_code_blocked_by_db(self):
        with self.assertRaises(IntegrityError):
            Society.objects.create(name='Unique Society Name', short_code='alpha')

    def test_multiple_coordinators_can_share_one_society(self):
        extra_coord = self.create_role_user('coord_a2', GROUP_COORDINATOR, society=self.society_a)
        self.assertEqual(self.society_a.coordinators.count(), 2)
        self.assertIn(extra_coord.profile, self.society_a.coordinators.all())


class SocietyCrudAndFilterTests(SocietyTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_admin_can_create_society(self):
        response = self.client.post(
            reverse('society_create'),
            {
                'name': 'Test Society Delta',
                'short_code': 'delta',
                'description': 'Generic test record',
                'contact_email': 'delta@example.edu',
                'contact_phone': '9000000000',
            },
        )
        created = Society.objects.get(short_code='DELTA')
        self.assertRedirects(response, reverse('society_detail', args=[created.pk]))
        self.assertTrue(created.is_active)

    def test_duplicate_society_rejected_by_form(self):
        response = self.client.post(
            reverse('society_create'),
            {'name': 'TEST SOCIETY ALPHA', 'short_code': 'NEWCODE'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'A society with this name already exists.')

        code_response = self.client.post(
            reverse('society_create'),
            {'name': 'Different Name', 'short_code': 'alpha'},
        )
        self.assertEqual(code_response.status_code, 200)
        self.assertContains(code_response, 'A society with this short code already exists.')

    def test_admin_can_edit_society_without_false_duplicate_error(self):
        response = self.client.post(
            reverse('society_edit', args=[self.society_a.pk]),
            {
                'name': 'Test Society Alpha',
                'short_code': 'ALPHA',
                'description': 'Updated description',
                'contact_email': 'updated@example.edu',
                'contact_phone': '',
            },
        )
        self.assertRedirects(response, reverse('society_detail', args=[self.society_a.pk]))
        self.society_a.refresh_from_db()
        self.assertEqual(self.society_a.description, 'Updated description')

    def test_admin_can_deactivate_and_preserve_coordinator_links(self):
        get_response = self.client.get(reverse('society_toggle_active', args=[self.society_a.pk]))
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post(
            reverse('society_toggle_active', args=[self.society_a.pk]),
            {'next': 'detail'},
        )
        self.assertRedirects(post_response, reverse('society_detail', args=[self.society_a.pk]))

        self.society_a.refresh_from_db()
        self.coord_a.profile.refresh_from_db()
        self.assertFalse(self.society_a.is_active)
        self.assertEqual(self.coord_a.profile.society_id, self.society_a.pk)

    def test_society_list_search_and_status_filter(self):
        self.society_b.is_active = False
        self.society_b.save(update_fields=['is_active'])

        active_res = self.client.get(reverse('society_list'), {'status': 'active'})
        self.assertContains(active_res, 'Test Society Alpha')
        self.assertNotContains(active_res, 'Test Society Beta')

        inactive_res = self.client.get(reverse('society_list'), {'status': 'inactive'})
        self.assertContains(inactive_res, 'Test Society Beta')
        self.assertNotContains(inactive_res, 'Test Society Alpha')

        search_res = self.client.get(reverse('society_list'), {'q': 'ALPHA'})
        self.assertContains(search_res, 'Test Society Alpha')
        self.assertNotContains(search_res, 'Test Society Beta')


class SocietyPermissionsAndIsolationTests(SocietyTestBase):
    def test_anonymous_redirected_to_login(self):
        for url in (
            reverse('society_list'),
            reverse('society_create'),
            reverse('my_society'),
            reverse('society_detail', args=[self.society_a.pk]),
            reverse('society_edit', args=[self.society_a.pk]),
        ):
            response = self.client.get(url)
            self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_incharge_can_view_all_but_cannot_manage(self):
        self.client.force_login(self.incharge)
        self.assertEqual(self.client.get(reverse('society_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('society_detail', args=[self.society_a.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('society_detail', args=[self.society_b.pk])).status_code, 200)

        self.assertEqual(self.client.get(reverse('society_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('society_edit', args=[self.society_a.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('society_toggle_active', args=[self.society_a.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('my_society')).status_code, 403)

    def test_coordinator_restricted_to_own_society_only(self):
        self.client.force_login(self.coord_a)
        # /societies/my/ redirects cleanly to their assigned society.
        self.assertRedirects(
            self.client.get(reverse('my_society')),
            reverse('society_detail', args=[self.society_a.pk]),
        )
        # Own society detail succeeds.
        self.assertEqual(self.client.get(reverse('society_detail', args=[self.society_a.pk])).status_code, 200)
        # Other society, directory, and admin actions return 403.
        self.assertEqual(self.client.get(reverse('society_detail', args=[self.society_b.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('society_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('society_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('society_edit', args=[self.society_a.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('society_toggle_active', args=[self.society_a.pk])).status_code, 403)

    def test_unassigned_coordinator_fails_closed(self):
        self.client.force_login(self.unassigned_coord)
        my_res = self.client.get(reverse('my_society'))
        self.assertEqual(my_res.status_code, 200)
        self.assertContains(my_res, 'No Society Assigned Yet')
        self.assertEqual(self.client.get(reverse('society_detail', args=[self.society_a.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('society_detail', args=[self.society_b.pk])).status_code, 403)


class CoordinatorAssignmentValidationTests(SocietyTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_creating_coordinator_requires_active_society(self):
        missing_res = self.client.post(
            reverse('user_create'),
            {
                'username': 'no_soc_coord',
                'email': 'nosoc@example.edu',
                'role': GROUP_COORDINATOR,
                'password1': 'EventKit#2026!',
                'password2': 'EventKit#2026!',
            },
        )
        self.assertEqual(missing_res.status_code, 200)
        self.assertFalse(User.objects.filter(username='no_soc_coord').exists())

        self.society_b.is_active = False
        self.society_b.save(update_fields=['is_active'])

        inactive_res = self.client.post(
            reverse('user_create'),
            {
                'username': 'inactive_soc_coord',
                'email': 'inact@example.edu',
                'role': GROUP_COORDINATOR,
                'society': self.society_b.pk,
                'password1': 'EventKit#2026!',
                'password2': 'EventKit#2026!',
            },
        )
        self.assertEqual(inactive_res.status_code, 200)
        self.assertFalse(User.objects.filter(username='inactive_soc_coord').exists())

        valid_res = self.client.post(
            reverse('user_create'),
            {
                'username': 'valid_coord',
                'email': 'validc@example.edu',
                'role': GROUP_COORDINATOR,
                'society': self.society_a.pk,
                'password1': 'EventKit#2026!',
                'password2': 'EventKit#2026!',
            },
        )
        self.assertRedirects(valid_res, reverse('user_list'))
        created = User.objects.get(username='valid_coord')
        self.assertEqual(created.profile.society_id, self.society_a.pk)

    def test_existing_unassigned_coordinator_can_be_assigned_later(self):
        response = self.client.post(
            reverse('user_edit', args=[self.unassigned_coord.pk]),
            {
                'first_name': 'Legacy',
                'last_name': 'Coordinator',
                'email': 'society1_legacy@example.edu',
                'is_active': 'on',
                'role': GROUP_COORDINATOR,
                'society': self.society_a.pk,
            },
        )
        self.assertRedirects(response, reverse('user_list'))
        self.unassigned_coord.profile.refresh_from_db()
        self.assertEqual(self.unassigned_coord.profile.society_id, self.society_a.pk)

    def test_cannot_newly_assign_inactive_society_on_edit(self):
        self.society_b.is_active = False
        self.society_b.save(update_fields=['is_active'])

        res = self.client.post(
            reverse('user_edit', args=[self.coord_a.pk]),
            {
                'first_name': 'Coord',
                'last_name': 'A',
                'email': 'coord_a@example.edu',
                'is_active': 'on',
                'role': GROUP_COORDINATOR,
                'society': self.society_b.pk,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.coord_a.profile.refresh_from_db()
        self.assertEqual(self.coord_a.profile.society_id, self.society_a.pk)

    def test_editing_coordinator_whose_own_society_is_inactive_still_works(self):
        self.society_a.is_active = False
        self.society_a.save(update_fields=['is_active'])

        res = self.client.post(
            reverse('user_edit', args=[self.coord_a.pk]),
            {
                'first_name': 'Updated',
                'last_name': 'Name',
                'email': 'coord_a@example.edu',
                'is_active': 'on',
                'role': GROUP_COORDINATOR,
                'society': self.society_a.pk,
            },
        )
        self.assertRedirects(res, reverse('user_list'))
        self.coord_a.refresh_from_db()
        self.assertEqual(self.coord_a.first_name, 'Updated')
        self.assertEqual(self.coord_a.profile.society_id, self.society_a.pk)

    def test_switching_coordinator_to_incharge_clears_society(self):
        res = self.client.post(
            reverse('user_edit', args=[self.coord_a.pk]),
            {
                'first_name': 'Now',
                'last_name': 'Incharge',
                'email': 'coord_a@example.edu',
                'is_active': 'on',
                'role': GROUP_INCHARGE,
                'society': self.society_a.pk,
            },
        )
        self.assertRedirects(res, reverse('user_list'))
        self.coord_a.profile.refresh_from_db()
        self.assertIsNone(self.coord_a.profile.society_id)
