"""
Simulated SMS REST endpoints (spec §17).

Mount these under /sms/ in a lightweight Django app that runs alongside the
main FaceTrack backend (or as a separate process on a different port).
In development the simulated SMS is simply another URL prefix in the same process.
"""
import json
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import csrf_exempt
from simulated_sms import data as sms_data


def _page(items, request):
    """Minimal pagination wrapper matching the FaceTrack adapter expectations."""
    return JsonResponse({'count': len(items), 'results': items})


@require_GET
def health(request):
    return JsonResponse({'status': 'ok', 'service': 'simulated_sms'})


@require_GET
def institution(request):
    return JsonResponse(sms_data.INSTITUTION)


@require_GET
def faculties(request):
    return _page(sms_data.FACULTIES, request)


@require_GET
def departments(request):
    return _page(sms_data.DEPARTMENTS, request)


@require_GET
def levels(request):
    return _page(sms_data.LEVELS, request)


@require_GET
def students(request):
    return _page(sms_data.STUDENTS, request)


@require_GET
def courses(request):
    return _page(sms_data.COURSES, request)


@require_GET
def registrations(request):
    course_id = request.GET.get('course_id')
    items = sms_data.REGISTRATIONS
    if course_id:
        items = [r for r in items if r['course_id'] == course_id]
    return _page(items, request)


@require_GET
def classrooms(request):
    return _page(sms_data.CLASSROOMS, request)


@require_GET
def timetables(request):
    return _page(sms_data.TIMETABLES, request)


@csrf_exempt
@require_POST
def receive_attendance(request):
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    result = sms_data.receive_attendance(payload)
    status_code = 200 if result.get('duplicate') else 201
    return JsonResponse(result, status=status_code)


@require_GET
def attendance_log(request):
    """List all received attendance payloads (demo inspection only)."""
    return JsonResponse({'count': len(sms_data._attendance_log),
                         'records': list(sms_data._attendance_log.values())})
