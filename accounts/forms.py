from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError

from .constants import ALL_ROLE_GROUPS, GROUP_ADMIN
from .models import UserProfile
from .roles import assign_single_role, get_user_role

User = get_user_model()

ROLE_CHOICES = [(role, role) for role in ALL_ROLE_GROUPS]


def _apply_control_class(fields):
    for field in fields.values():
        if isinstance(field.widget, forms.CheckboxInput):
            field.widget.attrs.setdefault('class', 'form-checkbox')
        elif isinstance(field.widget, forms.Select):
            field.widget.attrs.setdefault('class', 'form-select')
        else:
            field.widget.attrs.setdefault('class', 'form-input')


class EventKitLoginForm(AuthenticationForm):
    """Styled login form using Django's built-in authentication validation."""

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'class': 'form-input',
            'placeholder': 'Enter your username',
            'autocomplete': 'username',
        })
        self.fields['password'].widget.attrs.update({
            'class': 'form-input',
            'placeholder': 'Enter your password',
            'autocomplete': 'current-password',
        })


class AdminUserCreationForm(UserCreationForm):
    """Admin-only form to create a new user account and assign one role Group."""

    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=ROLE_CHOICES, required=True)
    phone = forms.CharField(max_length=20, required=False)
    department = forms.CharField(max_length=120, required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'role', 'phone', 'department')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_control_class(self.fields)
        self.fields['username'].widget.attrs['placeholder'] = 'e.g. aarav.sharma'
        self.fields['email'].widget.attrs['placeholder'] = 'user@college.edu'
        self.fields['phone'].widget.attrs['placeholder'] = 'Optional contact number'
        self.fields['department'].widget.attrs['placeholder'] = 'Optional department'

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.email = self.cleaned_data['email'].strip().lower()
        # Keep Django's raw /admin/ panel restricted to superusers only.
        user.is_staff = False
        user.is_superuser = False

        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.phone = self.cleaned_data['phone'].strip()
            profile.department = self.cleaned_data['department'].strip()
            profile.save()
            assign_single_role(user, self.cleaned_data['role'])
        return user


class AdminUserUpdateForm(forms.ModelForm):
    """Admin-only form to edit an existing user's details, role, and active state."""

    role = forms.ChoiceField(choices=ROLE_CHOICES, required=True)
    phone = forms.CharField(max_length=20, required=False)
    department = forms.CharField(max_length=120, required=False)

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'is_active')

    def __init__(self, *args, acting_user=None, **kwargs):
        self.acting_user = acting_user
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            current_role = get_user_role(self.instance)
            if current_role in ALL_ROLE_GROUPS:
                self.fields['role'].initial = current_role
            profile = getattr(self.instance, 'profile', None)
            if profile:
                self.fields['phone'].initial = profile.phone
                self.fields['department'].initial = profile.department

        _apply_control_class(self.fields)

    def clean(self):
        cleaned_data = super().clean()
        if self.acting_user and self.instance and self.instance.pk == self.acting_user.pk:
            if not cleaned_data.get('is_active', True):
                raise ValidationError('You cannot deactivate your own account.')
            if not self.instance.is_superuser and cleaned_data.get('role') != GROUP_ADMIN:
                raise ValidationError('You cannot remove your own Admin role.')
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.email = self.cleaned_data['email'].strip().lower()

        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.phone = self.cleaned_data['phone'].strip()
            profile.department = self.cleaned_data['department'].strip()
            profile.save()
            assign_single_role(user, self.cleaned_data['role'])
        return user


class AdminPasswordResetForm(SetPasswordForm):
    """Admin-only form to set a new validated password for a user account."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        _apply_control_class(self.fields)
