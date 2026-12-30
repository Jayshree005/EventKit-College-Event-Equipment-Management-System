from django.urls import path

from . import views

urlpatterns = [
    path('login/', views.EventKitLoginView.as_view(), name='login'),
    path('logout/', views.EventKitLogoutView.as_view(), name='logout'),
    path('no-role/', views.no_role_view, name='no_role'),
    path('users/', views.user_list_view, name='user_list'),
    path('users/new/', views.user_create_view, name='user_create'),
    path('users/<int:user_id>/edit/', views.user_edit_view, name='user_edit'),
    path('users/<int:user_id>/password/', views.user_password_reset_view, name='user_password_reset'),
    path('users/<int:user_id>/toggle-active/', views.user_toggle_active_view, name='user_toggle_active'),
]
