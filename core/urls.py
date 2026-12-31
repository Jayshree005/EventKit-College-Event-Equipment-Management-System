from django.urls import path

from . import views

urlpatterns = [
    path('', views.landing_view, name='landing'),
    path('csv-validation/', views.csv_validation_view, name='csv_validation'),
    path('csv-import/', views.csv_import_view, name='csv_import'),
    path('dashboard/', views.dashboard_redirect_view, name='dashboard'),
    path('dashboard/admin/', views.admin_dashboard_view, name='admin_dashboard'),
    path('dashboard/in-charge/', views.incharge_dashboard_view, name='incharge_dashboard'),
    path('dashboard/society/', views.society_dashboard_view, name='society_dashboard'),
]
