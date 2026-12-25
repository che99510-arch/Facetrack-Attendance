from django.urls import path
from .views import (
    TimetableListCreateView, TimetableDetailView, ActiveTimetablesView,
    SectionSlotListCreateView, SectionSlotDetailView,
)

urlpatterns = [
    path('', TimetableListCreateView.as_view(), name='timetable-list-create'),
    path('active/', ActiveTimetablesView.as_view(), name='timetable-active'),
    path('sections/', SectionSlotListCreateView.as_view(), name='section-slot-list-create'),
    path('sections/<uuid:pk>/', SectionSlotDetailView.as_view(), name='section-slot-detail'),
    path('<uuid:pk>/', TimetableDetailView.as_view(), name='timetable-detail'),
]
