from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import Category, Equipment


class CategoryChoiceField(forms.ModelChoiceField):
    """Displays inactive status clearly when an existing item uses an inactive category."""

    def label_from_instance(self, obj):
        suffix = ' — Inactive' if not obj.is_active else ''
        return f'{obj.name}{suffix}'


class CategoryForm(forms.ModelForm):
    """Form for Admin and Equipment In-charge to create or edit categories."""

    class Meta:
        model = Category
        fields = ('name', 'description')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional short description'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['name'].widget.attrs.update({
            'class': 'form-input',
            'placeholder': 'Enter category name',
        })
        self.fields['description'].widget.attrs.setdefault('class', 'form-textarea')

    def clean_name(self):
        value = ' '.join(self.cleaned_data['name'].split())
        qs = Category.objects.filter(name__iexact=value)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A category with this name already exists.')
        return value


class EquipmentForm(forms.ModelForm):
    """Form for Admin and Equipment In-charge to create or edit equipment."""

    category = CategoryChoiceField(
        queryset=Category.objects.none(),
        empty_label='— Select an active category —',
    )

    class Meta:
        model = Equipment
        fields = (
            'asset_code',
            'name',
            'category',
            'total_quantity',
            'maintenance_quantity',
            'condition',
            'storage_location',
            'description',
        )
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional details or specifications'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_category_id = (
            self.instance.category_id if self.instance and self.instance.pk else None
        )

        # Active categories always appear; keep an existing item's inactive category
        # selectable so Admin/In-charge can still edit its other fields.
        if self.current_category_id:
            queryset = Category.objects.filter(
                Q(is_active=True) | Q(pk=self.current_category_id)
            ).order_by('name')
        else:
            queryset = Category.objects.filter(is_active=True).order_by('name')
        self.fields['category'].queryset = queryset

        for name, field in self.fields.items():
            if name == 'description':
                field.widget.attrs.setdefault('class', 'form-textarea')
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault('class', 'form-select')
            else:
                field.widget.attrs.setdefault('class', 'form-input')

        self.fields['asset_code'].widget.attrs.setdefault('placeholder', 'Unique asset code')
        self.fields['name'].widget.attrs.setdefault('placeholder', 'Enter equipment name')
        self.fields['storage_location'].widget.attrs.setdefault('placeholder', 'Optional room / shelf location')
        self.fields['total_quantity'].widget.attrs.setdefault('min', '0')
        self.fields['maintenance_quantity'].widget.attrs.setdefault('min', '0')

    def clean_asset_code(self):
        value = ' '.join(self.cleaned_data['asset_code'].split()).upper()
        qs = Equipment.objects.filter(asset_code__iexact=value)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('An equipment item with this asset code already exists.')
        return value

    def clean_name(self):
        return ' '.join(self.cleaned_data['name'].split())

    def clean_storage_location(self):
        return ' '.join(self.cleaned_data['storage_location'].split())

    def clean(self):
        cleaned_data = super().clean()
        name = cleaned_data.get('name')
        category = cleaned_data.get('category')
        total_qty = cleaned_data.get('total_quantity')
        maintenance_qty = cleaned_data.get('maintenance_quantity')

        if category and not category.is_active and category.pk != self.current_category_id:
            self.add_error('category', 'Inactive categories cannot be newly assigned to equipment.')

        if name and category:
            qs = Equipment.objects.filter(name__iexact=name, category=category)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error('name', 'An equipment item with this name already exists in this category.')

        if total_qty is not None and maintenance_qty is not None and maintenance_qty > total_qty:
            self.add_error(
                'maintenance_quantity',
                'Maintenance quantity cannot exceed total quantity.',
            )

        return cleaned_data
