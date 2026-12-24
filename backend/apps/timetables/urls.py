from django.urls import path
from .views import TimetableListCreateView, TimetableDetailView, ActiveTimetablesView

urlpatterns = [
    path('', TimetableListCreateView.as_view(), name='timetable-list-create'),
    path('<uuid:pk>/', TimetableDetailView.as_view(), name='timetable-detail'),
    path('active/', ActiveTimetablesView.as_view(), name='timetable-active'),
]
