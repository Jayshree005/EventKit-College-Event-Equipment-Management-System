from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from inventory.models import Equipment

from .models import BorrowingRequest, BorrowingRequestItem
from .services import validate_request_availability


class BorrowingRequestForm(forms.ModelForm):
    class Meta:
        model = BorrowingRequest
        fields = ('event_name', 'purpose', 'needed_from', 'needed_until')
        widgets = {
            'event_name': forms.TextInput(attrs={'class': 'form-input'}),
            'purpose': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3}),
            'needed_from': forms.DateInput(attrs={'class': 'form-input', 'type': 'date'}),
            'needed_until': forms.DateInput(attrs={'class': 'form-input', 'type': 'date'}),
        }

    def clean(self):
        cleaned = super().clean()
        needed_from = cleaned.get('needed_from')
        needed_until = cleaned.get('needed_until')
        if needed_from and needed_until:
            if needed_from < timezone.localdate():
                self.add_error('needed_from', 'Borrowing start date cannot be in the past.')
            elif needed_until < needed_from:
                self.add_error('needed_until', 'End date cannot be earlier than start date.')
            else:
                duration = (needed_until - needed_from).days + 1
                if duration > getattr(settings, 'MAX_BORROW_DAYS', 14):
                    self.add_error(
                        'needed_until',
                        'Borrowing duration cannot exceed 14 calendar days.',
                    )
        return cleaned


class BorrowingRequestItemForm(forms.ModelForm):
    equipment = forms.ModelChoiceField(
        queryset=Equipment.objects.filter(is_active=True, category__is_active=True).select_related('category'),
        empty_label='-- Select equipment --',
    )

    class Meta:
        model = BorrowingRequestItem
        fields = ('equipment', 'quantity')
        widgets = {
            'equipment': forms.Select(attrs={'class': 'form-select'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-input', 'min': 1}),
        }

    def clean_quantity(self):
        quantity = self.cleaned_data['quantity']
        if quantity < 1:
            raise ValidationError('Quantity must be at least 1.')
        return quantity


class EquipmentIssueForm(forms.Form):
    issue_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3}),
    )

    def __init__(self, *args, items, **kwargs):
        super().__init__(*args, **kwargs)
        self.quantity_field_names = []

        for item in items:
            approved_quantity = item.approved_quantity or 0
            remaining_quantity = max(approved_quantity - item.issued_quantity, 0)
            if remaining_quantity == 0:
                continue

            field_name = f'issue_quantity_{item.pk}'
            self.fields[field_name] = forms.IntegerField(
                required=False,
                min_value=1,
                max_value=remaining_quantity,
                label=(
                    f'{item.equipment.name} quantity '
                    f'(approved: {approved_quantity}; already issued: {item.issued_quantity})'
                ),
                widget=forms.NumberInput(attrs={
                    'class': 'form-input',
                    'min': 1,
                    'max': remaining_quantity,
                }),
            )
            self.quantity_field_names.append(field_name)

    @property
    def quantity_fields(self):
        return [self[name] for name in self.quantity_field_names]

    def clean(self):
        cleaned = super().clean()
        if not any(
            cleaned.get(field_name) is not None
            for field_name in self.quantity_field_names
        ):
            raise ValidationError('Enter at least one equipment quantity to issue.')
        return cleaned


class BaseBorrowingItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        entries = []
        seen = set()
        duplicate = False
        for form_index, form in enumerate(self.forms):
            if not hasattr(form, 'cleaned_data') or form.cleaned_data.get('DELETE'):
                continue
            if not form.cleaned_data:
                continue
            equipment = form.cleaned_data.get('equipment')
            quantity = form.cleaned_data.get('quantity')
            if equipment is None or quantity is None:
                continue
            if equipment.pk in seen:
                duplicate = True
                form.add_error('equipment', 'Duplicate equipment entries are not allowed.')
            seen.add(equipment.pk)
            entries.append({
                'equipment': equipment,
                'quantity': quantity,
                'form_index': form_index,
            })

        if duplicate:
            return
        if not entries:
            raise ValidationError('Add at least one equipment item.')

        needed_from = getattr(self.instance, 'needed_from', None)
        needed_until = getattr(self.instance, 'needed_until', None)
        if needed_from and needed_until:
            errors = validate_request_availability(
                entries,
                needed_from,
                needed_until,
                exclude_request=None,
            )
            for form_index, error in errors.items():
                self.forms[form_index].add_error('quantity', error)


BorrowingRequestItemFormSet = inlineformset_factory(
    BorrowingRequest,
    BorrowingRequestItem,
    form=BorrowingRequestItemForm,
    formset=BaseBorrowingItemFormSet,
    fields=('equipment', 'quantity'),
    extra=3,
    min_num=0,
    validate_min=False,
    can_delete=False,
)
