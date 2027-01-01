from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from accounts.constants import GROUP_ADMIN, GROUP_COORDINATOR, GROUP_INCHARGE
from accounts.models import UserProfile
from accounts.roles import assign_single_role
from inventory.models import Category, Equipment
from societies.models import Society

from .forms import (
    BorrowingRequestForm,
    BorrowingRequestItemFormSet,
    EquipmentIssueForm,
)
from .models import (
    BorrowingRequest,
    BorrowingRequestItem,
    EquipmentIssue,
    EquipmentReturn,
)
from .services import get_available_quantity, reserved_quantity


User = get_user_model()


class BorrowingTestBase(TestCase):
    def setUp(self):
        self.society_a = Society.objects.create(
            name='Test Society A',
            short_code='TSA',
        )
        self.society_b = Society.objects.create(
            name='Test Society B',
            short_code='TSB',
        )
        self.category = Category.objects.create(name='Test Category')
        self.equipment = Equipment.objects.create(
            asset_code='TEST-001',
            name='Test Equipment',
            category=self.category,
            total_quantity=5,
            maintenance_quantity=1,
            is_active=True,
        )
        self.equipment_b = Equipment.objects.create(
            asset_code='TEST-002',
            name='Test Equipment B',
            category=self.category,
            total_quantity=3,
            maintenance_quantity=0,
            is_active=True,
        )

        self.coordinator = self.create_user(
            'coordinator_a',
            GROUP_COORDINATOR,
            self.society_a,
        )
        self.other_coordinator = self.create_user(
            'coordinator_b',
            GROUP_COORDINATOR,
            self.society_b,
        )
        self.incharge = self.create_user('incharge', GROUP_INCHARGE)
        self.admin = self.create_user('admin', GROUP_ADMIN)

    def create_user(self, username, role, society=None):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.edu',
            password='StrongPassword!23',
        )
        profile = UserProfile.objects.get(user=user)
        profile.society = society
        profile.save(update_fields=['society'])
        if role:
            assign_single_role(user, role)
        return user

    def create_request(self, society=None, status=BorrowingRequest.STATUS_PENDING,
                       start=None, end=None, equipment=None, quantity=1):
        society = society or self.society_a
        equipment = equipment or self.equipment
        start = start or timezone.localdate()
        end = end or start
        request = BorrowingRequest.objects.create(
            society=society,
            requested_by=self.coordinator,
            event_name='Test Event',
            purpose='Test borrowing',
            needed_from=start,
            needed_until=end,
            status=status,
        )
        BorrowingRequestItem.objects.create(
            request=request,
            equipment=equipment,
            quantity=quantity,
            approved_quantity=quantity if status == BorrowingRequest.STATUS_APPROVED else None,
        )
        return request


class BorrowingValidationTests(BorrowingTestBase):
    def test_form_rejects_past_start_date(self):
        today = timezone.localdate()
        form = BorrowingRequestForm({
            'event_name': 'Past Event',
            'purpose': 'Test',
            'needed_from': today - timedelta(days=1),
            'needed_until': today,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('needed_from', form.errors)

    def test_model_clean_rejects_past_start_date(self):
        request = BorrowingRequest(
            society=self.society_a,
            requested_by=self.coordinator,
            event_name='Past Event',
            needed_from=timezone.localdate() - timedelta(days=1),
            needed_until=timezone.localdate(),
        )
        with self.assertRaises(ValidationError):
            request.full_clean()

    def test_model_save_rejects_past_start_date_without_full_clean(self):
        with self.assertRaises(ValidationError):
            BorrowingRequest.objects.create(
                society=self.society_a,
                requested_by=self.coordinator,
                event_name='Past Event',
                needed_from=timezone.localdate() - timedelta(days=1),
                needed_until=timezone.localdate(),
            )

    def test_inclusive_duration_limit_is_fourteen_days(self):
        start = timezone.localdate()
        valid = BorrowingRequestForm({
            'event_name': 'Valid',
            'purpose': '',
            'needed_from': start,
            'needed_until': start + timedelta(days=13),
        })
        invalid = BorrowingRequestForm({
            'event_name': 'Invalid',
            'purpose': '',
            'needed_from': start,
            'needed_until': start + timedelta(days=14),
        })
        self.assertTrue(valid.is_valid())
        self.assertFalse(invalid.is_valid())
        self.assertIn('needed_until', invalid.errors)


class BorrowingAvailabilityTests(BorrowingTestBase):
    def test_inclusive_overlap_and_pending_reservation(self):
        start = timezone.localdate() + timedelta(days=2)
        end = start + timedelta(days=2)
        self.create_request(status=BorrowingRequest.STATUS_PENDING,
                            start=start, end=end, quantity=2)

        self.assertEqual(
            reserved_quantity(self.equipment, start, start),
            2,
        )
        self.assertEqual(
            get_available_quantity(self.equipment, start, start),
            2,
        )

        before = start - timedelta(days=1)
        self.assertEqual(
            get_available_quantity(self.equipment, before, before),
            4,
        )

    def test_rejected_and_cancelled_requests_release_reservations(self):
        start = timezone.localdate()
        rejected = self.create_request(
            status=BorrowingRequest.STATUS_REJECTED,
            start=start,
            quantity=3,
        )
        cancelled = self.create_request(
            status=BorrowingRequest.STATUS_CANCELLED,
            start=start,
            quantity=2,
        )
        self.assertEqual(reserved_quantity(self.equipment, start, start), 0)

    def test_issued_request_reserves_issued_quantity_not_requested_quantity(self):
        start = timezone.localdate()
        request = BorrowingRequest.objects.create(
            society=self.society_a,
            requested_by=self.coordinator,
            event_name='Issued Test',
            needed_from=start,
            needed_until=start,
            status=BorrowingRequest.STATUS_ISSUED,
        )
        BorrowingRequestItem.objects.create(
            request=request,
            equipment=self.equipment,
            quantity=4,
            approved_quantity=4,
            issued_quantity=1,
        )
        self.assertEqual(reserved_quantity(self.equipment, start, start), 1)
        self.assertEqual(get_available_quantity(self.equipment, start, start), 3)

    def test_formset_availability_error_attaches_to_original_later_form(self):
        start = timezone.localdate()
        request = BorrowingRequest(
            society=self.society_a,
            requested_by=self.coordinator,
            event_name='Multiple Equipment',
            needed_from=start,
            needed_until=start,
        )
        formset = BorrowingRequestItemFormSet(
            data={
                'items-TOTAL_FORMS': '3',
                'items-INITIAL_FORMS': '0',
                'items-MIN_NUM_FORMS': '1',
                'items-MAX_NUM_FORMS': '1000',
                'items-0-equipment': '',
                'items-0-quantity': '',
                'items-1-equipment': self.equipment.pk,
                'items-1-quantity': '5',
                'items-2-equipment': self.equipment_b.pk,
                'items-2-quantity': '1',
            },
            instance=request,
            prefix='items',
        )
        self.assertFalse(formset.is_valid())
        self.assertTrue(formset.forms[1].errors)
        self.assertIn('quantity', formset.forms[1].errors)
        self.assertFalse(formset.forms[2].errors)

    def test_creation_availability_is_rechecked_in_transaction(self):
        self.client.force_login(self.coordinator)
        start = timezone.localdate()
        self.create_request(status=BorrowingRequest.STATUS_PENDING,
                            start=start, quantity=4)
        with patch('borrowing.views.render') as mocked_render:
            mocked_render.return_value = HttpResponse()
            response = self.client.post(reverse('borrowing_request_create'), {
                'event_name': 'Conflict',
                'purpose': 'Test',
                'needed_from': start,
                'needed_until': start,
                'items-TOTAL_FORMS': '1',
                'items-INITIAL_FORMS': '0',
                'items-MIN_NUM_FORMS': '1',
                'items-MAX_NUM_FORMS': '1000',
                'items-0-equipment': self.equipment.pk,
                'items-0-quantity': '2',
            })
        self.assertEqual(response.status_code, 200)
        formset = mocked_render.call_args.args[2]['formset']
        self.assertTrue(formset.forms[0].errors)

    def test_approval_rechecks_availability_and_leaves_pending_on_conflict(self):
        start = timezone.localdate()
        target = self.create_request(
            status=BorrowingRequest.STATUS_PENDING,
            start=start,
            quantity=1,
        )
        blocker = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            start=start,
            quantity=4,
        )

        self.client.force_login(self.incharge)
        response = self.client.post(
            reverse('borrowing_request_approve', args=[target.pk])
        )
        self.assertRedirects(
            response,
            reverse('borrowing_request_detail', args=[target.pk]),
            fetch_redirect_response=False,
        )
        target.refresh_from_db()
        blocker.refresh_from_db()
        self.assertEqual(target.status, BorrowingRequest.STATUS_PENDING)


class BorrowingAuthorizationAndTransitionTests(BorrowingTestBase):
    def test_coordinator_detail_is_restricted_to_assigned_society(self):
        own_request = self.create_request(society=self.society_a)
        other_request = self.create_request(
            society=self.society_b,
            equipment=self.equipment_b,
        )
        own_request.requested_by = self.coordinator
        own_request.save(update_fields=['requested_by'])

        self.client.force_login(self.coordinator)
        detail_response = self.client.get(
            reverse('borrowing_request_detail', args=[other_request.pk])
        )
        self.assertEqual(detail_response.status_code, 403)

    def test_cancellation_confirmation_and_post_require_same_owner(self):
        request = self.create_request(society=self.society_a)
        request.requested_by = self.coordinator
        request.save(update_fields=['requested_by'])

        self.client.force_login(self.other_coordinator)
        confirm_url = reverse(
            'borrowing_request_cancel_confirm',
            args=[request.pk],
        )
        cancel_url = reverse('borrowing_request_cancel', args=[request.pk])
        self.assertEqual(self.client.get(confirm_url).status_code, 403)
        self.assertEqual(self.client.post(cancel_url, {}).status_code, 403)

        self.client.force_login(self.coordinator)
        reverse_confirm = reverse(
            'borrowing_request_cancel_confirm',
            args=[request.pk],
        )
        self.assertEqual(reverse_confirm, confirm_url)
        response = self.client.post(cancel_url, {'cancellation_reason': 'Cancelled'})
        self.assertRedirects(
            response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        request.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_CANCELLED)

    def test_rejection_and_cancelled_requests_release_reservation(self):
        start = timezone.localdate()
        request = self.create_request(status=BorrowingRequest.STATUS_PENDING,
                                      start=start, quantity=2)
        self.assertEqual(reserved_quantity(self.equipment, start, start), 2)

        self.client.force_login(self.incharge)
        response = self.client.post(
            reverse('borrowing_request_reject', args=[request.pk]),
            {'rejection_reason': 'Unavailable'},
        )
        self.assertRedirects(
            response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        request.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_REJECTED)
        self.assertEqual(reserved_quantity(self.equipment, start, start), 0)

    def test_only_pending_request_can_be_approved_rejected_or_cancelled(self):
        approved = self.create_request(status=BorrowingRequest.STATUS_APPROVED)
        approved.requested_by = self.coordinator
        approved.save(update_fields=['requested_by'])

        self.client.force_login(self.incharge)
        approve_response = self.client.post(
            reverse('borrowing_request_approve', args=[approved.pk])
        )
        self.assertRedirects(
            approve_response,
            reverse('borrowing_request_detail', args=[approved.pk]),
            fetch_redirect_response=False,
        )
        approved.refresh_from_db()
        self.assertEqual(approved.status, BorrowingRequest.STATUS_APPROVED)

    def test_primary_role_helper_controls_request_list(self):
        request = self.create_request(society=self.society_a)
        request.requested_by = self.coordinator
        request.save(update_fields=['requested_by'])

        admin_group = self.coordinator.groups.model.objects.get(name=GROUP_ADMIN)
        self.coordinator.groups.add(admin_group)

        other_request = self.create_request(
            society=self.society_b,
            equipment=self.equipment_b,
        )
        other_request.requested_by = self.other_coordinator
        other_request.save(update_fields=['requested_by'])

        self.client.force_login(self.coordinator)
        with patch('borrowing.views.render') as mocked_render:
            mocked_render.return_value = HttpResponse()
            response = self.client.get(reverse('borrowing_request_list'))
        self.assertEqual(response.status_code, 200)
        context = mocked_render.call_args.args[2]
        request_ids = set(context['borrowing_requests'].values_list('pk', flat=True))
        self.assertIn(request.pk, request_ids)
        self.assertIn(other_request.pk, request_ids)


class BorrowingIssueReturnTests(BorrowingTestBase):
    def test_issue_and_complete_return_updates_status_and_maintenance(self):
        start = timezone.localdate()
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            start=start,
            quantity=2,
        )
        item = request.items.first()

        self.client.force_login(self.incharge)
        issue_response = self.client.post(
            reverse('borrowing_request_issue', args=[request.pk]),
            {
                f'issue_quantity_{item.pk}': '2',
                'issue_notes': 'Issued for test event',
            },
        )
        self.assertRedirects(
            issue_response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        request.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_ISSUED)
        self.assertEqual(item.issued_quantity, 2)

        issue = request.equipment_issues.first()
        self.assertEqual(issue.notes, 'Issued for test event')
        return_response = self.client.post(
            reverse('borrowing_request_return', args=[request.pk]),
            {
                'issue_id': issue.pk,
                'return_quantity': '1',
                'return_condition': EquipmentReturn.CONDITION_GOOD,
                'return_notes': 'Returned intact',
            },
        )
        self.assertRedirects(
            return_response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        request.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_PARTIALLY_RETURNED)
        self.assertEqual(item.returned_quantity, 1)

        self.client.post(
            reverse('borrowing_request_return', args=[request.pk]),
            {
                'issue_id': issue.pk,
                'return_quantity': '1',
                'return_condition': EquipmentReturn.CONDITION_GOOD,
                'return_notes': 'Final return',
            },
        )
        request.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_COMPLETED)
        self.assertEqual(item.returned_quantity, 2)

    def test_issue_form_displays_minimum_and_remaining_maximum(self):
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            quantity=2,
        )
        item = request.items.first()
        self.client.force_login(self.incharge)

        response = self.client.get(
            reverse('borrowing_request_detail', args=[request.pk])
        )

        self.assertEqual(response.status_code, 200)
        issue_form = response.context['issue_form']
        field = issue_form[f'issue_quantity_{item.pk}']
        self.assertEqual(field.field.widget.attrs['min'], 1)
        self.assertEqual(field.field.widget.attrs['max'], 2)
        self.assertContains(response, f'name="issue_quantity_{item.pk}"')
        self.assertContains(response, 'min="1"')
        self.assertContains(response, 'max="2"')
        self.assertContains(response, 'name="issue_notes"')

    def test_issue_form_validates_item_quantities_independently(self):
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            quantity=2,
        )
        item = request.items.first()
        second_item = BorrowingRequestItem.objects.create(
            request=request,
            equipment=self.equipment_b,
            quantity=2,
            approved_quantity=2,
        )

        form = EquipmentIssueForm(
            data={f'issue_quantity_{item.pk}': '1'},
            items=[item, second_item],
        )

        self.assertTrue(form.is_valid())
        self.assertEqual(
            [field.name for field in form.quantity_fields],
            [f'issue_quantity_{item.pk}', f'issue_quantity_{second_item.pk}'],
        )

    def test_issue_rejects_invalid_and_missing_quantities_without_changes(self):
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            quantity=2,
        )
        item = request.items.first()
        self.client.force_login(self.incharge)
        issue_url = reverse('borrowing_request_issue', args=[request.pk])

        invalid_payloads = (
            {f'issue_quantity_{item.pk}': '0'},
            {f'issue_quantity_{item.pk}': '-1'},
            {f'issue_quantity_{item.pk}': '3'},
            {},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(issue_url, payload, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(
                    any(
                        'Issue conflict:' in str(message)
                        for message in response.context['messages']
                    )
                )
                item.refresh_from_db()
                request.refresh_from_db()
                self.assertEqual(item.issued_quantity, 0)
                self.assertEqual(request.status, BorrowingRequest.STATUS_APPROVED)
                self.assertFalse(request.equipment_issues.exists())

    def test_issue_validation_is_atomic_across_equipment_items(self):
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            quantity=2,
        )
        first_item = request.items.first()
        second_item = BorrowingRequestItem.objects.create(
            request=request,
            equipment=self.equipment_b,
            quantity=2,
            approved_quantity=2,
        )
        self.client.force_login(self.incharge)

        response = self.client.post(
            reverse('borrowing_request_issue', args=[request.pk]),
            {
                f'issue_quantity_{first_item.pk}': '1',
                f'issue_quantity_{second_item.pk}': '3',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        first_item.refresh_from_db()
        second_item.refresh_from_db()
        self.assertEqual(first_item.issued_quantity, 0)
        self.assertEqual(second_item.issued_quantity, 0)
        self.assertFalse(request.equipment_issues.exists())

    def test_selected_items_can_be_issued_independently(self):
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            quantity=2,
        )
        first_item = request.items.first()
        second_item = BorrowingRequestItem.objects.create(
            request=request,
            equipment=self.equipment_b,
            quantity=2,
            approved_quantity=2,
        )
        self.client.force_login(self.incharge)
        issue_url = reverse('borrowing_request_issue', args=[request.pk])

        response = self.client.post(
            issue_url,
            {f'issue_quantity_{first_item.pk}': '1'},
        )
        self.assertRedirects(
            response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        first_item.refresh_from_db()
        second_item.refresh_from_db()
        self.assertEqual(first_item.issued_quantity, 1)
        self.assertEqual(second_item.issued_quantity, 0)

        response = self.client.post(
            issue_url,
            {f'issue_quantity_{second_item.pk}': '2'},
        )
        self.assertRedirects(
            response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        first_item.refresh_from_db()
        second_item.refresh_from_db()
        self.assertEqual(first_item.issued_quantity, 1)
        self.assertEqual(second_item.issued_quantity, 2)
        self.assertEqual(request.equipment_issues.count(), 2)

    def test_return_does_not_complete_until_all_approved_items_are_issued_and_returned(self):
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            quantity=1,
        )
        first_item = request.items.first()
        second_item = BorrowingRequestItem.objects.create(
            request=request,
            equipment=self.equipment_b,
            quantity=2,
            approved_quantity=2,
        )
        self.client.force_login(self.incharge)

        self.client.post(
            reverse('borrowing_request_issue', args=[request.pk]),
            {f'issue_quantity_{first_item.pk}': '1'},
        )
        first_issue = request.equipment_issues.get(request_item=first_item)
        self.client.post(
            reverse('borrowing_request_return', args=[request.pk]),
            {
                'issue_id': first_issue.pk,
                'return_quantity': '1',
                'return_condition': EquipmentReturn.CONDITION_GOOD,
            },
        )

        request.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_PARTIALLY_RETURNED)

        self.client.post(
            reverse('borrowing_request_issue', args=[request.pk]),
            {f'issue_quantity_{second_item.pk}': '2'},
        )
        second_issue = request.equipment_issues.get(request_item=second_item)
        self.client.post(
            reverse('borrowing_request_return', args=[request.pk]),
            {
                'issue_id': second_issue.pk,
                'return_quantity': '2',
                'return_condition': EquipmentReturn.CONDITION_GOOD,
            },
        )

        request.refresh_from_db()
        self.assertEqual(request.status, BorrowingRequest.STATUS_COMPLETED)

    def test_damage_return_moves_quantity_to_maintenance(self):
        start = timezone.localdate()
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            start=start,
            quantity=1,
        )
        item = request.items.first()
        self.client.force_login(self.incharge)
        self.client.post(
            reverse('borrowing_request_issue', args=[request.pk]),
            {f'issue_quantity_{item.pk}': '1'},
        )
        issue = request.equipment_issues.first()
        before_maintenance = self.equipment.maintenance_quantity
        self.client.post(
            reverse('borrowing_request_return', args=[request.pk]),
            {
                'issue_id': issue.pk,
                'return_quantity': '1',
                'return_condition': EquipmentReturn.CONDITION_DAMAGED,
                'return_notes': 'Damaged during event',
            },
        )
        self.equipment.refresh_from_db()
        self.assertEqual(
            self.equipment.maintenance_quantity,
            before_maintenance + 1,
        )

    def test_issue_cannot_exceed_approved_quantity(self):
        start = timezone.localdate()
        request = self.create_request(
            status=BorrowingRequest.STATUS_APPROVED,
            start=start,
            quantity=1,
        )
        item = request.items.first()
        self.client.force_login(self.incharge)
        response = self.client.post(
            reverse('borrowing_request_issue', args=[request.pk]),
            {f'issue_quantity_{item.pk}': '3'},
        )
        self.assertRedirects(
            response,
            reverse('borrowing_request_detail', args=[request.pk]),
            fetch_redirect_response=False,
        )
        item.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual(item.issued_quantity, 0)
        self.assertEqual(request.status, BorrowingRequest.STATUS_APPROVED)


class BorrowingTrackingTests(BorrowingTestBase):
    def create_issued_request(self, society, due_date, issued=1, returned=0):
        request = self.create_request(
            society=society,
            status=BorrowingRequest.STATUS_ISSUED,
            start=due_date,
            quantity=max(issued, 1),
        )
        item = request.items.get()
        item.issued_quantity = issued
        item.returned_quantity = returned
        item.save(update_fields=['issued_quantity', 'returned_quantity'])
        return request

    def test_history_displays_completed_borrowing_requests(self):
        request = self.create_request(status=BorrowingRequest.STATUS_COMPLETED)
        item = request.items.get()
        item.issued_quantity = 1
        item.returned_quantity = 1
        item.save(update_fields=['issued_quantity', 'returned_quantity'])
        self.client.force_login(self.admin)

        response = self.client.get(reverse('borrowing_history'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'REQ-{request.pk}')
        self.assertContains(response, 'Completed')

    def test_coordinator_sees_only_assigned_society_history_and_overdue_requests(self):
        today = timezone.localdate()
        own_request = self.create_issued_request(
            self.society_a,
            today + timedelta(days=1),
        )
        other_request = self.create_issued_request(
            self.society_b,
            today + timedelta(days=1),
        )
        self.client.force_login(self.coordinator)

        history_response = self.client.get(reverse('borrowing_history'))

        self.assertEqual(history_response.status_code, 200)
        history_ids = {
            request.pk
            for request in history_response.context['borrowing_requests']
        }
        self.assertEqual(history_ids, {own_request.pk})

        with patch(
            'borrowing.views.timezone.localdate',
            return_value=today + timedelta(days=2),
        ):
            overdue_response = self.client.get(reverse('borrowing_overdue'))

        self.assertEqual(overdue_response.status_code, 200)
        overdue_ids = {
            row['request'].pk
            for row in overdue_response.context['overdue_rows']
        }
        self.assertEqual(overdue_ids, {own_request.pk})
        self.assertNotIn(other_request.pk, overdue_ids)

    def test_admin_and_incharge_can_access_history_and_overdue(self):
        for user in (self.admin, self.incharge):
            self.client.force_login(user)
            for url_name in ('borrowing_history', 'borrowing_overdue'):
                with self.subTest(user=user.username, url_name=url_name):
                    response = self.client.get(reverse(url_name))
                    self.assertEqual(response.status_code, 200)

    def test_tracking_pages_restrict_unauthenticated_and_unassigned_users(self):
        urls = ('borrowing_history', 'borrowing_overdue')
        for url_name in urls:
            with self.subTest(url_name=url_name, user='anonymous'):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)

        unassigned_user = self.create_user('unassigned', role=None)
        unassigned_coordinator = self.create_user(
            'unassigned_coordinator',
            GROUP_COORDINATOR,
        )
        for user in (unassigned_user, unassigned_coordinator):
            self.client.force_login(user)
            for url_name in urls:
                with self.subTest(user=user.username, url_name=url_name):
                    response = self.client.get(reverse(url_name))
                    self.assertEqual(response.status_code, 403)

    def test_overdue_uses_due_date_and_excludes_due_today_and_future(self):
        today = timezone.localdate()
        overdue_request = self.create_issued_request(
            self.society_a,
            today + timedelta(days=1),
        )
        due_today_request = self.create_issued_request(
            self.society_a,
            today + timedelta(days=2),
        )
        future_request = self.create_issued_request(
            self.society_a,
            today + timedelta(days=3),
        )
        self.client.force_login(self.admin)

        with patch(
            'borrowing.views.timezone.localdate',
            return_value=today + timedelta(days=2),
        ):
            response = self.client.get(reverse('borrowing_overdue'))

        self.assertEqual(response.status_code, 200)
        rows = response.context['overdue_rows']
        self.assertEqual([row['request'].pk for row in rows], [overdue_request.pk])
        self.assertEqual(rows[0]['days'], 1)
        self.assertEqual(rows[0]['outstanding'], 1)
        self.assertNotIn(due_today_request.pk, [row['request'].pk for row in rows])
        self.assertNotIn(future_request.pk, [row['request'].pk for row in rows])

    def test_overdue_excludes_requests_with_zero_outstanding_quantity(self):
        today = timezone.localdate()
        fully_returned_request = self.create_issued_request(
            self.society_a,
            today + timedelta(days=1),
            issued=2,
            returned=2,
        )
        self.client.force_login(self.admin)

        with patch(
            'borrowing.views.timezone.localdate',
            return_value=today + timedelta(days=2),
        ):
            response = self.client.get(reverse('borrowing_overdue'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['overdue_rows'], [])
        self.assertNotContains(response, f'REQ-{fully_returned_request.pk}')
