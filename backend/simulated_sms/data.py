"""
Seeded demo data for the Simulated SMS (spec §17).

Represents one fictional university — "Demo University of Technology" (DUT).
Clearly separated from production data.
"""

INSTITUTION = {
    'id': 'DUT-001',
    'name': 'Demo University of Technology',
    'code': 'DUT',
}

FACULTIES = [
    {'id': 'FAC-ENG', 'name': 'Faculty of Engineering', 'code': 'ENG'},
    {'id': 'FAC-SCI', 'name': 'Faculty of Sciences', 'code': 'SCI'},
]

DEPARTMENTS = [
    {'id': 'DEPT-CS', 'name': 'Computer Science', 'faculty_id': 'FAC-ENG', 'code': 'CS'},
    {'id': 'DEPT-EE', 'name': 'Electrical Engineering', 'faculty_id': 'FAC-ENG', 'code': 'EE'},
    {'id': 'DEPT-MATH', 'name': 'Mathematics', 'faculty_id': 'FAC-SCI', 'code': 'MATH'},
]

LEVELS = [
    {'id': 'LVL-100', 'name': '100 Level', 'order': 1},
    {'id': 'LVL-200', 'name': '200 Level', 'order': 2},
    {'id': 'LVL-300', 'name': '300 Level', 'order': 3},
    {'id': 'LVL-400', 'name': '400 Level', 'order': 4},
]

STUDENTS = [
    {'id': f'STU-{i:04d}', 'student_id': f'DUT/CS/2024/{i:04d}',
     'first_name': fn, 'last_name': ln,
     'email': f'{fn.lower()}.{ln.lower()}@student.dut.edu',
     'department_name': 'Computer Science', 'level': '300 Level'}
    for i, (fn, ln) in enumerate([
        ('Alice', 'Johnson'), ('Bob', 'Smith'), ('Carol', 'Williams'),
        ('David', 'Brown'), ('Eve', 'Jones'), ('Frank', 'Garcia'),
        ('Grace', 'Martinez'), ('Hector', 'Davis'), ('Iris', 'Wilson'),
        ('Jack', 'Anderson'), ('Karen', 'Taylor'), ('Leo', 'Thomas'),
        ('Mia', 'Jackson'), ('Noah', 'White'), ('Olivia', 'Harris'),
        ('Paul', 'Martin'), ('Quinn', 'Thompson'), ('Rachel', 'Moore'),
        ('Sam', 'Allen'), ('Tina', 'Clark'), ('Uma', 'Lewis'),
        ('Victor', 'Robinson'), ('Wendy', 'Walker'), ('Xena', 'Hall'),
        ('Yusuf', 'Young'), ('Zoe', 'King'), ('Alex', 'Wright'),
        ('Blake', 'Lopez'), ('Casey', 'Hill'), ('Dana', 'Scott'),
    ], start=1)
]

COURSES = [
    {'id': 'CRS-CS301', 'course_code': 'CS301',
     'title': 'Software Engineering', 'credits': 3,
     'department_name': 'Computer Science'},
    {'id': 'CRS-CS302', 'course_code': 'CS302',
     'title': 'Database Systems', 'credits': 3,
     'department_name': 'Computer Science'},
    {'id': 'CRS-CS303', 'course_code': 'CS303',
     'title': 'Computer Networks', 'credits': 3,
     'department_name': 'Computer Science'},
    {'id': 'CRS-CS304', 'course_code': 'CS304',
     'title': 'Artificial Intelligence', 'credits': 3,
     'department_name': 'Computer Science'},
    {'id': 'CRS-EE301', 'course_code': 'EE301',
     'title': 'Digital Electronics', 'credits': 3,
     'department_name': 'Electrical Engineering'},
]

# All 300-level CS students are registered for all CS courses
REGISTRATIONS = [
    {'id': f'REG-{s["id"]}-{c["id"]}',
     'student_id': s['id'],
     'course_id': c['id'],
     'semester': 'First Semester',
     'academic_year': '2024/2025'}
    for s in STUDENTS
    for c in COURSES
    if c['department_name'] == 'Computer Science'
]

CLASSROOMS = [
    {'id': 'CLR-LT1', 'code': 'LT-101', 'name': 'Main Lecture Theatre', 'capacity': 200},
    {'id': 'CLR-LT2', 'code': 'LT-202', 'name': 'Engineering Block B', 'capacity': 120},
    {'id': 'CLR-LAB1', 'code': 'LAB-301', 'name': 'Computer Lab 1', 'capacity': 60},
]

TIMETABLES = [
    {'id': 'TT-CS301-MON', 'course_id': 'CRS-CS301', 'classroom_id': 'CLR-LT1',
     'day': 'monday', 'start_time': '09:00', 'end_time': '11:00',
     'semester': 'First Semester', 'academic_year': '2024/2025'},
    {'id': 'TT-CS302-TUE', 'course_id': 'CRS-CS302', 'classroom_id': 'CLR-LT2',
     'day': 'tuesday', 'start_time': '11:00', 'end_time': '13:00',
     'semester': 'First Semester', 'academic_year': '2024/2025'},
    {'id': 'TT-CS303-WED', 'course_id': 'CRS-CS303', 'classroom_id': 'CLR-LT1',
     'day': 'wednesday', 'start_time': '14:00', 'end_time': '16:00',
     'semester': 'First Semester', 'academic_year': '2024/2025'},
    {'id': 'TT-CS304-THU', 'course_id': 'CRS-CS304', 'classroom_id': 'CLR-LAB1',
     'day': 'thursday', 'start_time': '09:00', 'end_time': '11:00',
     'semester': 'First Semester', 'academic_year': '2024/2025'},
]

# In-memory attendance push log (idempotency store)
_attendance_log: dict = {}  # idempotency_key → payload


def receive_attendance(payload: dict) -> dict:
    """Accept an attendance push; idempotency is enforced by the key."""
    key = payload.get('idempotency_key', '')
    if key and key in _attendance_log:
        return {'reference_id': _attendance_log[key]['reference_id'],
                'duplicate': True}
    reference_id = f'DUT-ATT-{len(_attendance_log) + 1:06d}'
    if key:
        _attendance_log[key] = {**payload, 'reference_id': reference_id}
    return {'reference_id': reference_id, 'status': 'received', 'duplicate': False}
