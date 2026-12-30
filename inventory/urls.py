from django.urls import path

from . import views

urlpatterns = [
    path('', views.equipment_list_view, name='equipment_list'),
    path('new/', views.equipment_create_view, name='equipment_create'),
    path('categories/', views.category_list_view, name='category_list'),
    path('categories/new/', views.category_create_view, name='category_create'),
    path('categories/<int:category_id>/edit/', views.category_edit_view, name='category_edit'),
    path('categories/<int:category_id>/toggle-active/', views.category_toggle_active_view, name='category_toggle_active'),
    path('<int:equipment_id>/', views.equipment_detail_view, name='equipment_detail'),
    path('<int:equipment_id>/edit/', views.equipment_edit_view, name='equipment_edit'),
    path('<int:equipment_id>/toggle-active/', views.equipment_toggle_active_view, name='equipment_toggle_active'),
]
