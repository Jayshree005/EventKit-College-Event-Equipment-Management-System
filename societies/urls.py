from django.urls import path

from . import views

urlpatterns = [
    path('', views.society_list_view, name='society_list'),
    path('my/', views.my_society_view, name='my_society'),
    path('new/', views.society_create_view, name='society_create'),
    path('<int:society_id>/', views.society_detail_view, name='society_detail'),
    path('<int:society_id>/edit/', views.society_edit_view, name='society_edit'),
    path('<int:society_id>/toggle-active/', views.society_toggle_active_view, name='society_toggle_active'),
]
