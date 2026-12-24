from django.urls import path
from .views import (
    SessionListCreateView, SessionDetailView, SessionStartView, SessionStopView,
    SessionExtendView, ActiveSessionsView, SessionRecordsView, SessionUnknownFacesView,
    SessionRecognitionLogsView, ClassroomListCreateView
)

urlpatterns = [
    path('classrooms/', ClassroomListCreateView.as_view(), name='classroom-list-create'),
    path('', SessionListCreateView.as_view(), name='session-list-create'),
    path('active/', ActiveSessionsView.as_view(), name='session-active'),
    path('<uuid:pk>/', SessionDetailView.as_view(), name='session-detail'),
    path('<uuid:pk>/start/', SessionStartView.as_view(), name='session-start'),
    path('<uuid:pk>/stop/', SessionStopView.as_view(), name='session-stop'),
    path('<uuid:pk>/extend/', SessionExtendView.as_view(), name='session-extend'),
    path('<uuid:pk>/records/', SessionRecordsView.as_view(), name='session-records'),
    path('<uuid:pk>/unknown-faces/', SessionUnknownFacesView.as_view(), name='session-unknown-faces'),
    path('<uuid:pk>/recognition-logs/', SessionRecognitionLogsView.as_view(), name='session-recognition-logs'),
]
