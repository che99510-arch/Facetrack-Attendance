from django.urls import path
from .views import (
    UnknownFaceListView,
    MarkUnknownFaceReviewedView,
    RecognitionLogListView,
)


urlpatterns = [
    path('unknown-faces/', UnknownFaceListView.as_view(), name='unknown-faces-list'),
    path('unknown-faces/<uuid:pk>/review/', MarkUnknownFaceReviewedView.as_view(), name='unknown-face-review'),
    path('logs/', RecognitionLogListView.as_view(), name='recognition-logs'),
]
