from django.urls import path
from django.contrib.auth import views as auth_views

from . import views

urlpatterns = [
    path('login/', views.EventKitLoginView.as_view(), name='login'),
    path('logout/', views.EventKitLogoutView.as_view(), name='logout'),
    path('signup/', views.public_signup_view, name='signup'),
    path('pending-registrations/', views.pending_registration_list_view, name='pending_registrations'),
    path('pending-registrations/<int:user_id>/approve/', views.coordinator_registration_approve_view, name='approve_registration'),
    path('pending-registrations/<int:user_id>/reject/', views.coordinator_registration_reject_view, name='reject_registration'),
    path('password-reset/', auth_views.PasswordResetView.as_view(
        template_name='accounts/password_reset.html',
        email_template_name='accounts/password_reset_email.txt',
        subject_template_name='accounts/password_reset_subject.txt',
    ), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='accounts/password_reset_done.html',
    ), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='accounts/password_reset_confirm.html',
    ), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(
        template_name='accounts/password_reset_complete.html',
    ), name='password_reset_complete'),
    path('no-role/', views.no_role_view, name='no_role'),
    path('users/', views.user_list_view, name='user_list'),
    path('users/new/', views.user_create_view, name='user_create'),
    path('users/<int:user_id>/edit/', views.user_edit_view, name='user_edit'),
    path('users/<int:user_id>/password/', views.user_password_reset_view, name='user_password_reset'),
    path('users/<int:user_id>/toggle-active/', views.user_toggle_active_view, name='user_toggle_active'),
]
