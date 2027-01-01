from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.db.models import Q

from societies.models import Society

from .constants import ALL_ROLE_GROUPS, GROUP_ADMIN, GROUP_COORDINATOR
from .models import UserProfile
from .roles import assign_single_role, get_user_role

User = get_user_model()

ROLE_CHOICES = [(role, role) for role in ALL_ROLE_GROUPS]


class SocietyChoiceField(forms.ModelChoiceField):
    """Displays society name, short code, and inactive status clearly in dropdowns."""

    def label_from_instance(self, obj):
        suffix = ' — Inactive' if not obj.is_active else ''
        return f'{obj.name} ({obj.short_code}){suffix}'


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

    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': (
            'Please enter a correct username and password. Accounts awaiting '
            'approval or inactive cannot sign in; contact an Administrator '
            'if you need help.'
        ),
    }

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
    society = SocietyChoiceField(
        queryset=Society.objects.none(),
        required=False,
        empty_label='— Select an active society —',
        help_text='Required for Society Coordinators only. Create a society first if the list is empty.',
    )
    phone = forms.CharField(max_length=20, required=False)
    department = forms.CharField(max_length=120, required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'role', 'society', 'phone', 'department')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['society'].queryset = Society.objects.filter(is_active=True).order_by('name')
        _apply_control_class(self.fields)
        self.fields['username'].widget.attrs['placeholder'] = 'e.g. aarav.sharma'
        self.fields['email'].widget.attrs['placeholder'] = 'user@college.edu'
        self.fields['phone'].widget.attrs['placeholder'] = 'Optional contact number'
        self.fields['department'].widget.attrs['placeholder'] = 'Optional department'

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        society = cleaned_data.get('society')

        if role == GROUP_COORDINATOR:
            if not society:
                self.add_error('society', 'Please select an active society for a Society Coordinator.')
            elif not society.is_active:
                self.add_error('society', 'Inactive societies cannot be newly assigned to coordinators.')
        else:
            cleaned_data['society'] = None
        return cleaned_data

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
            profile.society = self.cleaned_data.get('society')
            profile.phone = self.cleaned_data['phone'].strip()
            profile.department = self.cleaned_data['department'].strip()
            profile.save()
            assign_single_role(user, self.cleaned_data['role'])
        return user


class AdminUserUpdateForm(forms.ModelForm):
    """Admin-only form to edit an existing user's details, role, and active state."""

    role = forms.ChoiceField(choices=ROLE_CHOICES, required=True)
    society = SocietyChoiceField(
        queryset=Society.objects.none(),
        required=False,
        empty_label='— Select an active society —',
        help_text='Required for Society Coordinators only. Inactive societies cannot be newly assigned.',
    )
    phone = forms.CharField(max_length=20, required=False)
    department = forms.CharField(max_length=120, required=False)

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email', 'is_active')

    def __init__(self, *args, acting_user=None, **kwargs):
        self.acting_user = acting_user
        self.current_society_id = None
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            current_role = get_user_role(self.instance)
            if current_role in ALL_ROLE_GROUPS:
                self.fields['role'].initial = current_role
            profile = getattr(self.instance, 'profile', None)
            if profile:
                self.current_society_id = profile.society_id
                self.fields['society'].initial = profile.society_id
                self.fields['phone'].initial = profile.phone
                self.fields['department'].initial = profile.department

        # Active societies always appear; keep an existing coordinator's inactive
        # society selectable so Admin can still edit their profile details.
        if self.current_society_id:
            queryset = Society.objects.filter(
                Q(is_active=True) | Q(pk=self.current_society_id)
            ).order_by('name')
        else:
            queryset = Society.objects.filter(is_active=True).order_by('name')
        self.fields['society'].queryset = queryset

        _apply_control_class(self.fields)

    def clean(self):
        cleaned_data = super().clean()
        if self.acting_user and self.instance and self.instance.pk == self.acting_user.pk:
            if not cleaned_data.get('is_active', True):
                raise ValidationError('You cannot deactivate your own account.')
            if not self.instance.is_superuser and cleaned_data.get('role') != GROUP_ADMIN:
                raise ValidationError('You cannot remove your own Admin role.')

        role = cleaned_data.get('role')
        society = cleaned_data.get('society')
        if role == GROUP_COORDINATOR:
            if not society:
                self.add_error('society', 'Please select an active society for a Society Coordinator.')
            elif not society.is_active and society.pk != self.current_society_id:
                self.add_error('society', 'Inactive societies cannot be newly assigned to coordinators.')
        else:
            cleaned_data['society'] = None
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.email = self.cleaned_data['email'].strip().lower()

        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.society = self.cleaned_data.get('society')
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


class PublicCoordinatorSignupForm(UserCreationForm):
    """Creates an inactive, unassigned coordinator account pending Admin approval."""

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    department = forms.CharField(max_length=120, required=False)
    phone = forms.CharField(max_length=20, required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            'username',
            'first_name',
            'last_name',
            'email',
            'department',
            'phone',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_control_class(self.fields)
        self.fields['username'].widget.attrs['autocomplete'] = 'username'
        self.fields['password1'].widget.attrs['autocomplete'] = 'new-password'
        self.fields['password2'].widget.attrs['autocomplete'] = 'new-password'

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.email = self.cleaned_data['email']
        user.is_active = False
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
            profile = user.profile
            profile.phone = self.cleaned_data['phone'].strip()
            profile.department = self.cleaned_data['department'].strip()
            profile.registration_status = 'PENDING'
            profile.requested_society = None
            profile.society = None
            profile.save()
        return user


class CoordinatorApprovalForm(forms.Form):
    society = SocietyChoiceField(
        queryset=Society.objects.filter(is_active=True).order_by('name'),
        required=True,
        empty_label='— Assign an active society —',
    )
