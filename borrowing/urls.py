from django.urls import path

from . import views

urlpatterns = [
    path('', views.request_list_view, name='borrowing_request_list'),
    path('new/', views.request_create_view, name='borrowing_request_create'),
    path('review/', views.review_queue_view, name='borrowing_request_review_queue'),
    path('<int:request_id>/', views.request_detail_view, name='borrowing_request_detail'),
    path('<int:request_id>/approve/', views.request_approve_view, name='borrowing_request_approve'),
    path('<int:request_id>/reject/', views.request_reject_view, name='borrowing_request_reject'),
    path('<int:request_id>/cancel-confirm/', views.request_cancel_confirm_view, name='borrowing_request_cancel_confirm'),
    path('<int:request_id>/cancel/', views.request_cancel_view, name='borrowing_request_cancel'),
    path('<int:request_id>/issue/', views.issue_request_view, name='borrowing_request_issue'),
    path('<int:request_id>/return/', views.return_request_view, name='borrowing_request_return'),
    path('history/', views.borrowing_history_view, name='borrowing_history'),
    path('overdue/', views.overdue_view, name='borrowing_overdue'),
]
