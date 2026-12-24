from django.contrib import admin
from .models import (Institution, InstitutionSettings, Faculty,
                     Department, AcademicLevel, InstitutionMembership)


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'status', 'created_at')
    search_fields = ('name', 'code')


@admin.register(InstitutionSettings)
class InstitutionSettingsAdmin(admin.ModelAdmin):
    list_display = ('institution', 'frame_sampling_interval_seconds',
                    'media_retention_days')


@admin.register(Faculty)
class FacultyAdmin(admin.ModelAdmin):
    list_display = ('name', 'institution')
    list_filter = ('institution',)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'faculty', 'institution')
    list_filter = ('institution', 'faculty')


@admin.register(AcademicLevel)
class AcademicLevelAdmin(admin.ModelAdmin):
    list_display = ('name', 'institution', 'order')


@admin.register(InstitutionMembership)
class InstitutionMembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'institution', 'role', 'is_default')
    list_filter = ('institution', 'role')
