from django import forms
from django.core.exceptions import ValidationError

from .models import Society


class SocietyForm(forms.ModelForm):
    """Admin-only form to create or edit a college society."""

    class Meta:
        model = Society
        fields = ('name', 'short_code', 'description', 'contact_email', 'contact_phone')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional short description'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name == 'description':
                field.widget.attrs.setdefault('class', 'form-textarea')
            else:
                field.widget.attrs.setdefault('class', 'form-input')

        self.fields['name'].widget.attrs.setdefault('placeholder', 'Enter official society name')
        self.fields['short_code'].widget.attrs.setdefault('placeholder', 'Short code (unique)')
        self.fields['contact_email'].widget.attrs.setdefault('placeholder', 'Optional society email')
        self.fields['contact_phone'].widget.attrs.setdefault('placeholder', 'Optional contact phone')

    def clean_name(self):
        value = ' '.join(self.cleaned_data['name'].split())
        qs = Society.objects.filter(name__iexact=value)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A society with this name already exists.')
        return value

    def clean_short_code(self):
        value = ' '.join(self.cleaned_data['short_code'].split()).upper()
        qs = Society.objects.filter(short_code__iexact=value)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A society with this short code already exists.')
        return value

    def clean_contact_email(self):
        return self.cleaned_data['contact_email'].strip().lower()

    def clean_contact_phone(self):
        return self.cleaned_data['contact_phone'].strip()
