from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.roles import assign_single_role

from .models import Category, Equipment

User = get_user_model()


class InventoryTestBase(TestCase):
    """Shared helpers using generic test-only records in an isolated test DB."""

    def create_role_user(self, username, role=None):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.edu',
            password='StrongPassword!23',
        )
        if role:
            assign_single_role(user, role)
        return user

    def setUp(self):
        self.cat_alpha = Category.objects.create(name='Test Category Alpha')
        self.cat_beta = Category.objects.create(name='Test Category Beta')

        self.item_active = Equipment.objects.create(
            asset_code='EQ-001',
            name='Test Item One',
            category=self.cat_alpha,
            description='Generic active test item',
            total_quantity=10,
            maintenance_quantity=2,
            condition=Equipment.CONDITION_GOOD,
            storage_location='Room A',
            is_active=True,
        )
        self.item_inactive = Equipment.objects.create(
            asset_code='EQ-002',
            name='Test Item Two',
            category=self.cat_beta,
            description='Generic inactive test item',
            total_quantity=4,
            maintenance_quantity=1,
            condition=Equipment.CONDITION_NEEDS_REPAIR,
            storage_location='Room B',
            is_active=False,
        )

        self.admin = self.create_role_user('inv_admin', GROUP_ADMIN)
        self.incharge = self.create_role_user('inv_incharge', GROUP_INCHARGE)
        self.coord = self.create_role_user('inv_coord', GROUP_COORDINATOR)
        self.norole = self.create_role_user('inv_norole', None)


class InventoryModelConstraintTests(InventoryTestBase):
    def test_normalization_and_usable_quantity(self):
        cat = Category.objects.create(name='  Test   Category   Gamma  ')
        self.assertEqual(cat.name, 'Test Category Gamma')

        item = Equipment.objects.create(
            asset_code='  eq - 003  ',
            name='  Test   Item   Three  ',
            category=cat,
            total_quantity=7,
            maintenance_quantity=3,
            storage_location='  Shelf   2  ',
        )
        self.assertEqual(item.asset_code, 'EQ - 003')
        self.assertEqual(item.name, 'Test Item Three')
        self.assertEqual(item.storage_location, 'Shelf 2')
        self.assertEqual(item.usable_quantity, 4)

    def test_zero_stock_is_allowed(self):
        item = Equipment.objects.create(
            asset_code='EQ-ZERO',
            name='Zero Stock Test Item',
            category=self.cat_alpha,
            total_quantity=0,
            maintenance_quantity=0,
        )
        self.assertEqual(item.usable_quantity, 0)

    def test_case_insensitive_duplicate_category_blocked_by_db(self):
        with self.assertRaises(IntegrityError):
            Category.objects.create(name='test category alpha')

    def test_case_insensitive_duplicate_asset_code_blocked_by_db(self):
        with self.assertRaises(IntegrityError):
            Equipment.objects.create(
                asset_code='eq-001',
                name='Different Item Name',
                category=self.cat_alpha,
                total_quantity=1,
            )

    def test_case_insensitive_duplicate_name_per_category_blocked_by_db(self):
        with self.assertRaises(IntegrityError):
            Equipment.objects.create(
                asset_code='EQ-UNIQUE',
                name='test item one',
                category=self.cat_alpha,
                total_quantity=1,
            )

    def test_maintenance_gt_total_blocked_by_clean_and_db_constraint(self):
        invalid_item = Equipment(
            asset_code='EQ-BAD',
            name='Invalid Qty Item',
            category=self.cat_alpha,
            total_quantity=2,
            maintenance_quantity=5,
        )
        with self.assertRaises(ValidationError):
            invalid_item.full_clean()

        with self.assertRaises(IntegrityError):
            Equipment.objects.create(
                asset_code='EQ-BAD-DB',
                name='Invalid Qty DB Item',
                category=self.cat_alpha,
                total_quantity=2,
                maintenance_quantity=5,
            )

    def test_category_protected_from_deletion_when_equipment_exists(self):
        with self.assertRaises(ProtectedError):
            self.cat_alpha.delete()


class InventoryCrudAndFilterTests(InventoryTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.incharge)

    def test_incharge_can_create_edit_and_toggle_category(self):
        create_res = self.client.post(
            reverse('category_create'),
            {'name': 'Test Category Delta', 'description': 'Generic test'},
        )
        self.assertRedirects(create_res, reverse('category_list'))
        cat = Category.objects.get(name='Test Category Delta')

        dup_res = self.client.post(
            reverse('category_create'),
            {'name': 'test category delta', 'description': ''},
        )
        self.assertEqual(dup_res.status_code, 200)
        self.assertContains(dup_res, 'A category with this name already exists.')

        edit_res = self.client.post(
            reverse('category_edit', args=[cat.pk]),
            {'name': 'Test Category Delta', 'description': 'Updated'},
        )
        self.assertRedirects(edit_res, reverse('category_list'))
        cat.refresh_from_db()
        self.assertEqual(cat.description, 'Updated')

        self.assertEqual(self.client.get(reverse('category_toggle_active', args=[cat.pk])).status_code, 405)
        self.assertRedirects(
            self.client.post(reverse('category_toggle_active', args=[cat.pk])),
            reverse('category_list'),
        )
        cat.refresh_from_db()
        self.assertFalse(cat.is_active)

    def test_incharge_can_create_edit_and_deactivate_equipment(self):
        create_res = self.client.post(
            reverse('equipment_create'),
            {
                'asset_code': 'eq-010',
                'name': 'Test Item Ten',
                'category': self.cat_alpha.pk,
                'total_quantity': 8,
                'maintenance_quantity': 2,
                'condition': Equipment.CONDITION_FAIR,
                'storage_location': 'Shelf C',
                'description': 'Generic test entry',
            },
        )
        created = Equipment.objects.get(asset_code='EQ-010')
        self.assertRedirects(create_res, reverse('equipment_detail', args=[created.pk]))
        self.assertEqual(created.usable_quantity, 6)

        edit_res = self.client.post(
            reverse('equipment_edit', args=[created.pk]),
            {
                'asset_code': 'EQ-010',
                'name': 'Test Item Ten',
                'category': self.cat_alpha.pk,
                'total_quantity': 8,
                'maintenance_quantity': 3,
                'condition': Equipment.CONDITION_GOOD,
                'storage_location': 'Shelf C',
                'description': 'Updated description',
            },
        )
        self.assertRedirects(edit_res, reverse('equipment_detail', args=[created.pk]))
        created.refresh_from_db()
        self.assertEqual(created.usable_quantity, 5)

        self.assertEqual(self.client.get(reverse('equipment_toggle_active', args=[created.pk])).status_code, 405)
        toggle_res = self.client.post(
            reverse('equipment_toggle_active', args=[created.pk]),
            {'next': 'detail'},
        )
        self.assertRedirects(toggle_res, reverse('equipment_detail', args=[created.pk]))
        created.refresh_from_db()
        self.assertFalse(created.is_active)

    def test_equipment_form_rejects_duplicates_and_invalid_quantities(self):
        bad_qty_res = self.client.post(
            reverse('equipment_create'),
            {
                'asset_code': 'EQ-NEW',
                'name': 'Brand New Item',
                'category': self.cat_alpha.pk,
                'total_quantity': 3,
                'maintenance_quantity': 4,
                'condition': Equipment.CONDITION_GOOD,
            },
        )
        self.assertEqual(bad_qty_res.status_code, 200)
        self.assertContains(bad_qty_res, 'Maintenance quantity cannot exceed total quantity.')

        dup_code_res = self.client.post(
            reverse('equipment_create'),
            {
                'asset_code': 'eq-001',
                'name': 'Unique Name',
                'category': self.cat_alpha.pk,
                'total_quantity': 1,
                'maintenance_quantity': 0,
                'condition': Equipment.CONDITION_GOOD,
            },
        )
        self.assertEqual(dup_code_res.status_code, 200)
        self.assertContains(dup_code_res, 'An equipment item with this asset code already exists.')

        dup_name_res = self.client.post(
            reverse('equipment_create'),
            {
                'asset_code': 'EQ-UNIQUE-2',
                'name': 'test item one',
                'category': self.cat_alpha.pk,
                'total_quantity': 1,
                'maintenance_quantity': 0,
                'condition': Equipment.CONDITION_GOOD,
            },
        )
        self.assertEqual(dup_name_res.status_code, 200)
        self.assertContains(dup_name_res, 'An equipment item with this name already exists in this category.')

    def test_inactive_category_rules(self):
        self.cat_beta.is_active = False
        self.cat_beta.save(update_fields=['is_active'])

        # Cannot newly assign an inactive category to a new equipment item.
        res = self.client.post(
            reverse('equipment_create'),
            {
                'asset_code': 'EQ-INCAT',
                'name': 'Blocked Inactive Cat Item',
                'category': self.cat_beta.pk,
                'total_quantity': 1,
                'maintenance_quantity': 0,
                'condition': Equipment.CONDITION_GOOD,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(Equipment.objects.filter(asset_code='EQ-INCAT').exists())

        # Editing an item ALREADY linked to that inactive category still works.
        edit_res = self.client.post(
            reverse('equipment_edit', args=[self.item_inactive.pk]),
            {
                'asset_code': self.item_inactive.asset_code,
                'name': self.item_inactive.name,
                'category': self.cat_beta.pk,
                'total_quantity': 5,
                'maintenance_quantity': 1,
                'condition': Equipment.CONDITION_FAIR,
                'storage_location': 'Room B Updated',
                'description': 'Still editable',
            },
        )
        self.assertRedirects(edit_res, reverse('equipment_detail', args=[self.item_inactive.pk]))
        self.item_inactive.refresh_from_db()
        self.assertEqual(self.item_inactive.total_quantity, 5)

    def test_search_and_filters(self):
        res_active = self.client.get(reverse('equipment_list'), {'status': 'active'})
        self.assertContains(res_active, 'Test Item One')
        self.assertNotContains(res_active, 'Test Item Two')

        res_inactive = self.client.get(reverse('equipment_list'), {'status': 'inactive'})
        self.assertContains(res_inactive, 'Test Item Two')
        self.assertNotContains(res_inactive, 'Test Item One')

        res_search = self.client.get(reverse('equipment_list'), {'q': 'EQ-001'})
        self.assertContains(res_search, 'Test Item One')
        self.assertNotContains(res_search, 'Test Item Two')

        res_cat = self.client.get(reverse('equipment_list'), {'category': self.cat_beta.pk})
        self.assertContains(res_cat, 'Test Item Two')
        self.assertNotContains(res_cat, 'Test Item One')

        res_cond = self.client.get(
            reverse('equipment_list'),
            {'condition': Equipment.CONDITION_NEEDS_REPAIR},
        )
        self.assertContains(res_cond, 'Test Item Two')
        self.assertNotContains(res_cond, 'Test Item One')


class InventoryPermissionsTests(InventoryTestBase):
    def test_anonymous_redirected_to_login(self):
        for url in (
            reverse('equipment_list'),
            reverse('equipment_create'),
            reverse('equipment_detail', args=[self.item_active.pk]),
            reverse('equipment_edit', args=[self.item_active.pk]),
            reverse('category_list'),
            reverse('category_create'),
        ):
            response = self.client.get(url)
            self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_admin_has_full_equipment_access(self):
        self.client.force_login(self.admin)
        for url in (
            reverse('equipment_list'),
            reverse('equipment_create'),
            reverse('equipment_detail', args=[self.item_active.pk]),
            reverse('equipment_detail', args=[self.item_inactive.pk]),
            reverse('equipment_edit', args=[self.item_active.pk]),
            reverse('category_list'),
            reverse('category_create'),
        ):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_coordinator_can_view_active_only_and_cannot_modify(self):
        self.client.force_login(self.coord)

        list_res = self.client.get(reverse('equipment_list'))
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, 'Test Item One')
        self.assertNotContains(list_res, 'Test Item Two')

        # Even passing ?status=inactive must NOT expose inactive items.
        trick_res = self.client.get(reverse('equipment_list'), {'status': 'inactive'})
        self.assertContains(trick_res, 'Test Item One')
        self.assertNotContains(trick_res, 'Test Item Two')

        self.assertEqual(self.client.get(reverse('equipment_detail', args=[self.item_active.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('equipment_detail', args=[self.item_inactive.pk])).status_code, 403)

        for denied_get in (
            reverse('equipment_create'),
            reverse('equipment_edit', args=[self.item_active.pk]),
            reverse('category_list'),
            reverse('category_create'),
            reverse('category_edit', args=[self.cat_alpha.pk]),
        ):
            self.assertEqual(self.client.get(denied_get).status_code, 403)

        for denied_post in (
            reverse('equipment_create'),
            reverse('equipment_edit', args=[self.item_active.pk]),
            reverse('equipment_toggle_active', args=[self.item_active.pk]),
            reverse('category_create'),
            reverse('category_toggle_active', args=[self.cat_alpha.pk]),
        ):
            self.assertEqual(self.client.post(denied_post, {}).status_code, 403)

    def test_active_item_in_deactivated_category_stays_visible_to_coordinator(self):
        self.cat_alpha.is_active = False
        self.cat_alpha.save(update_fields=['is_active'])

        self.client.force_login(self.coord)
        res = self.client.get(reverse('equipment_list'))
        self.assertContains(res, 'Test Item One')
        self.assertContains(res, 'Test Category Alpha')

    def test_unassigned_user_blocked_from_all_equipment_pages(self):
        self.client.force_login(self.norole)
        self.assertEqual(self.client.get(reverse('equipment_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('equipment_detail', args=[self.item_active.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('category_list')).status_code, 403)
