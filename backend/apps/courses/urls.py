from django.urls import path
from .views import CourseListCreateView, CourseDetailView, CourseRegistrationsView, RegisterStudentView

urlpatterns = [
    path('', CourseListCreateView.as_view(), name='course-list-create'),
    path('<uuid:pk>/', CourseDetailView.as_view(), name='course-detail'),
    path('<uuid:pk>/registrations/', CourseRegistrationsView.as_view(), name='course-registrations'),
    path('<uuid:pk>/register/', RegisterStudentView.as_view(), name='course-register-student'),
]
