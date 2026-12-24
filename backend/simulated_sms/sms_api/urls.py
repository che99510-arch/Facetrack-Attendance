from django.urls import path
from . import views

urlpatterns = [
    path('health/', views.health, name='sms-health'),
    path('institution/', views.institution, name='sms-institution'),
    path('faculties/', views.faculties, name='sms-faculties'),
    path('departments/', views.departments, name='sms-departments'),
    path('levels/', views.levels, name='sms-levels'),
    path('students/', views.students, name='sms-students'),
    path('courses/', views.courses, name='sms-courses'),
    path('registrations/', views.registrations, name='sms-registrations'),
    path('classrooms/', views.classrooms, name='sms-classrooms'),
    path('timetables/', views.timetables, name='sms-timetables'),
    path('attendance/', views.receive_attendance, name='sms-attendance-push'),
    path('attendance/log/', views.attendance_log, name='sms-attendance-log'),
]
