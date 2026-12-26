import React, { useCallback, useEffect, useState } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import { PlusIcon, BuildingOfficeIcon, Squares2X2Icon, CalendarDaysIcon } from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceEmpty, WorkspaceError } from '../common/WorkspaceHeader';
import { hasPermission } from '../../utils/roleRoutes';

const DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];

/**
 * Phase 3 — Consolidated Timetables, Flat SectionSlots (Cross-Listed/Shared Classes)
 * & Classrooms / Rooms management inside /academics.
 */
export default function TimetablesRoomsPanel({ onDataChanged }) {
  const { user } = useSelector((s) => s.auth);
  const canManage = hasPermission(user, 'can_manage_staff');

  const [view, setView] = useState('sections'); // 'sections' | 'timetables' | 'rooms'
  const [sections, setSections] = useState([]);
  const [timetables, setTimetables] = useState([]);
  const [classrooms, setClassrooms] = useState([]);
  const [courses, setCourses] = useState([]);
  const [lecturers, setLecturers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Forms
  const [showSectionForm, setShowSectionForm] = useState(false);
  const [savingSection, setSavingSection] = useState(false);
  const [sectionForm, setSectionForm] = useState({
    slot_code: '',
    title: '',
    course_codes_text: '',
    section_name: 'A',
    room_code: '',
    day_of_week: 'monday',
    start_time: '09:00',
    end_time: '11:00',
    semester: '2026-S1',
    academic_year: '2026/2027',
    capacity: 120,
  });

  const [showTimetableForm, setShowTimetableForm] = useState(false);
  const [savingTimetable, setSavingTimetable] = useState(false);
  const [ttForm, setTtForm] = useState({
    course: '', lecturer: '', classroom: '', day_of_week: 'monday',
    start_time: '09:00', end_time: '10:00', semester: '2026-S1', academic_year: '2026/2027',
  });

  const [showRoomForm, setShowRoomForm] = useState(false);
  const [savingRoom, setSavingRoom] = useState(false);
  const [roomForm, setRoomForm] = useState({ code: '', name: '', capacity: 60 });

  const loadAll = useCallback(() => {
    setLoading(true);
    setError(null);
    Promise.all([
      api.get('/timetables/sections/').catch(() => ({ data: { data: { results: [] } } })),
      api.get('/timetables/').catch(() => ({ data: { data: { results: [] } } })),
      api.get('/sessions/classrooms/').catch(() => ({ data: { data: { results: [] } } })),
      api.get('/courses/').catch(() => ({ data: { data: { results: [] } } })),
      api.get('/users/?role=lecturer').catch(() => ({ data: { data: { results: [] } } })),
    ])
      .then(([secRes, ttRes, roomRes, crsRes, lecRes]) => {
        setSections(secRes.data?.data?.results || secRes.data?.results || []);
        setTimetables(ttRes.data?.data?.results || ttRes.data?.results || []);
        setClassrooms(roomRes.data?.data?.results || roomRes.data?.results || []);
        setCourses(crsRes.data?.data?.results || crsRes.data?.results || []);
        setLecturers(lecRes.data?.data?.results || lecRes.data?.results || []);
      })
      .catch((err) => setError(extractApiErrorSync(err, 'Failed to load timetables and rooms')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { loadAll(); }, [loadAll]);

  const handleCreateSection = async (e) => {
    e.preventDefault();
    setSavingSection(true);
    try {
      const codes = sectionForm.course_codes_text
        .split(/[,;/]/)
        .map((c) => c.trim().toUpperCase())
        .filter(Boolean);
      const payload = {
        slot_code: sectionForm.slot_code.trim().toUpperCase(),
        title: sectionForm.title.trim(),
        course_codes: codes,
        section_name: sectionForm.section_name.trim() || 'A',
        room_code: sectionForm.room_code.trim().toUpperCase(),
        day_of_week: sectionForm.day_of_week,
        start_time: sectionForm.start_time.slice(0, 5),
        end_time: sectionForm.end_time.slice(0, 5),
        semester: sectionForm.semester.trim(),
        academic_year: sectionForm.academic_year.trim(),
        capacity: Number(sectionForm.capacity) || null,
      };
      await api.post('/timetables/sections/', payload);
      toast.success(
        codes.length > 1
          ? `Cross-listed SectionSlot ${payload.slot_code} (${codes.join(' + ')}) created`
          : `SectionSlot ${payload.slot_code} created`
      );
      setSectionForm({
        slot_code: '', title: '', course_codes_text: '', section_name: 'A',
        room_code: '', day_of_week: 'monday', start_time: '09:00', end_time: '11:00',
        semester: '2026-S1', academic_year: '2026/2027', capacity: 120,
      });
      setShowSectionForm(false);
      loadAll();
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create flat section slot'));
    } finally {
      setSavingSection(false);
    }
  };

  const handleCreateTimetable = async (e) => {
    e.preventDefault();
    setSavingTimetable(true);
    try {
      const payload = {
        ...ttForm,
        start_time: ttForm.start_time.slice(0, 5),
        end_time: ttForm.end_time.slice(0, 5),
      };
      if (!payload.classroom) delete payload.classroom;
      if (!payload.lecturer) delete payload.lecturer;
      await api.post('/timetables/', payload);
      toast.success('Timetable entry created');
      setTtForm({
        course: '', lecturer: '', classroom: '', day_of_week: 'monday',
        start_time: '09:00', end_time: '10:00', semester: '2026-S1', academic_year: '2026/2027',
      });
      setShowTimetableForm(false);
      loadAll();
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create timetable entry'));
    } finally {
      setSavingTimetable(false);
    }
  };

  const handleCreateRoom = async (e) => {
    e.preventDefault();
    setSavingRoom(true);
    try {
      await api.post('/sessions/classrooms/', {
        code: roomForm.code.trim().toUpperCase(),
        name: roomForm.name.trim() || roomForm.code.trim().toUpperCase(),
        capacity: Number(roomForm.capacity) || 0,
      });
      toast.success(`Classroom ${roomForm.code.toUpperCase()} added`);
      setRoomForm({ code: '', name: '', capacity: 60 });
      setShowRoomForm(false);
      loadAll();
      onDataChanged?.();
    } catch (err) {
      toast.error(await extractApiErrorSync(err, 'Could not create classroom'));
    } finally {
      setSavingRoom(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;
  if (error) return <WorkspaceError message={error} onRetry={loadAll} />;

  return (
    <div className="space-y-4" data-testid="timetables-rooms-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={() => setView('sections')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-1.5 ${
              view === 'sections' ? 'bg-primary-600 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
            }`}
          >
            <Squares2X2Icon className="w-4 h-4" /> Flat Section Slots ({sections.length})
          </button>
          <button
            type="button"
            onClick={() => setView('timetables')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-1.5 ${
              view === 'timetables' ? 'bg-primary-600 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
            }`}
          >
            <CalendarDaysIcon className="w-4 h-4" /> Timetables ({timetables.length})
          </button>
          <button
            type="button"
            onClick={() => setView('rooms')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-1.5 ${
              view === 'rooms' ? 'bg-primary-600 text-white' : 'bg-slate-800 text-slate-300 hover:text-white'
            }`}
          >
            <BuildingOfficeIcon className="w-4 h-4" /> Rooms / Classrooms ({classrooms.length})
          </button>
        </div>

        {canManage && (
          <button
            type="button"
            onClick={() => {
              if (view === 'sections') setShowSectionForm((v) => !v);
              else if (view === 'timetables') setShowTimetableForm((v) => !v);
              else setShowRoomForm((v) => !v);
            }}
            className="btn-primary text-sm flex items-center gap-1.5"
            data-testid="timetables-action-btn"
          >
            <PlusIcon className="w-4 h-4" />
            {view === 'sections' && (showSectionForm ? 'Cancel' : '+ New Section Slot')}
            {view === 'timetables' && (showTimetableForm ? 'Cancel' : '+ New Timetable Entry')}
            {view === 'rooms' && (showRoomForm ? 'Cancel' : '+ Add Classroom')}
          </button>
        )}
      </div>

      {/* Flat Section Slots View (Cross-Listed / Shared Classes) */}
      {view === 'sections' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-slate-800 bg-slate-900/50 px-4 py-2.5 text-xs text-slate-300">
            <strong>Flat SectionSlot model:</strong> Cross-listed and shared classes can span multiple course codes (e.g. <code>CS301, MAT301</code>) without requiring a single rigid course or lecturer link.
          </div>

          {showSectionForm && canManage && (
            <form onSubmit={handleCreateSection} className="card space-y-4" data-testid="create-section-slot-form">
              <h3 className="font-semibold text-white">Add Flat Section Slot (Cross-Listed / Shared Supported)</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-code">Slot code</label>
                  <input id="sec-code" required className="input text-sm" placeholder="SHARED-301"
                    value={sectionForm.slot_code}
                    onChange={(e) => setSectionForm((p) => ({ ...p, slot_code: e.target.value }))} />
                </div>
                <div className="lg:col-span-2">
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-courses">
                    Course codes (comma-separated for cross-listed / shared)
                  </label>
                  <input id="sec-courses" required className="input text-sm" placeholder="CS301, MAT301"
                    value={sectionForm.course_codes_text}
                    onChange={(e) => setSectionForm((p) => ({ ...p, course_codes_text: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-name">Section</label>
                  <input id="sec-name" className="input text-sm" placeholder="A or Shared"
                    value={sectionForm.section_name}
                    onChange={(e) => setSectionForm((p) => ({ ...p, section_name: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-day">Day</label>
                  <select id="sec-day" className="input text-sm" value={sectionForm.day_of_week}
                    onChange={(e) => setSectionForm((p) => ({ ...p, day_of_week: e.target.value }))}>
                    {DAYS.map((d) => <option key={d} value={d}>{d[0].toUpperCase() + d.slice(1)}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-start">Start</label>
                  <input id="sec-start" type="time" className="input text-sm" value={sectionForm.start_time}
                    onChange={(e) => setSectionForm((p) => ({ ...p, start_time: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-end">End</label>
                  <input id="sec-end" type="time" className="input text-sm" value={sectionForm.end_time}
                    onChange={(e) => setSectionForm((p) => ({ ...p, end_time: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-room">Room code</label>
                  <input id="sec-room" className="input text-sm" placeholder="LT-1" list="classroom-codes-list"
                    value={sectionForm.room_code}
                    onChange={(e) => setSectionForm((p) => ({ ...p, room_code: e.target.value }))} />
                  <datalist id="classroom-codes-list">
                    {classrooms.map((c) => <option key={c.id} value={c.code} />)}
                  </datalist>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-sem">Semester</label>
                  <input id="sec-sem" className="input text-sm" value={sectionForm.semester}
                    onChange={(e) => setSectionForm((p) => ({ ...p, semester: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="sec-year">Academic year</label>
                  <input id="sec-year" className="input text-sm" value={sectionForm.academic_year}
                    onChange={(e) => setSectionForm((p) => ({ ...p, academic_year: e.target.value }))} />
                </div>
              </div>
              <button type="submit" disabled={savingSection} className="btn-primary text-sm">
                {savingSection ? 'Creating...' : 'Create Section Slot'}
              </button>
            </form>
          )}

          {sections.length === 0 ? (
            <WorkspaceEmpty title="No flat section slots yet" description="Create a standard or cross-listed/shared section slot above." />
          ) : (
            <div className="card p-0 overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-slate-800">
                      {['Slot Code', 'Courses', 'Section', 'Day & Time', 'Room', 'Term', 'Type'].map((h) => (
                        <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sections.map((s) => (
                      <tr key={s.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                        <td className="px-4 py-3 font-mono text-white">{s.slot_code}</td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-1">
                            {(s.course_codes || []).map((c) => (
                              <span key={c} className="px-2 py-0.5 rounded bg-slate-800 text-xs font-mono text-slate-200">{c}</span>
                            ))}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-300">{s.section_name || 'A'}</td>
                        <td className="px-4 py-3 text-slate-300 capitalize">{s.day_of_week} {String(s.start_time || '').slice(0, 5)}–{String(s.end_time || '').slice(0, 5)}</td>
                        <td className="px-4 py-3 text-slate-400">{s.classroom_code || s.room_code || '—'}</td>
                        <td className="px-4 py-3 text-slate-400">{s.semester} {s.academic_year}</td>
                        <td className="px-4 py-3">
                          {s.is_cross_listed
                            ? <span className="badge-info">Cross-listed / Shared</span>
                            : <span className="badge-success">Standard</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Timetables View */}
      {view === 'timetables' && (
        <div className="space-y-4">
          {showTimetableForm && canManage && (
            <form onSubmit={handleCreateTimetable} className="card space-y-4">
              <h3 className="font-semibold text-white">Add a timetable entry</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div className="lg:col-span-2">
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-course">Course</label>
                  <select id="tt-course" required className="input text-sm" value={ttForm.course}
                    onChange={(e) => setTtForm((p) => ({ ...p, course: e.target.value }))}>
                    <option value="" disabled>Select course...</option>
                    {courses.map((c) => <option key={c.id} value={c.id}>{c.course_code} — {c.course_title}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-lecturer">Lecturer</label>
                  <select id="tt-lecturer" required className="input text-sm" value={ttForm.lecturer}
                    onChange={(e) => setTtForm((p) => ({ ...p, lecturer: e.target.value }))}>
                    <option value="" disabled>Select lecturer...</option>
                    {lecturers.map((l) => (
                      <option key={l.id} value={l.id}>{l.full_name || l.email} — {l.email}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-day">Day</label>
                  <select id="tt-day" className="input text-sm" value={ttForm.day_of_week}
                    onChange={(e) => setTtForm((p) => ({ ...p, day_of_week: e.target.value }))}>
                    {DAYS.map((d) => <option key={d} value={d}>{d[0].toUpperCase() + d.slice(1)}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-room">Classroom</label>
                  <select id="tt-room" className="input text-sm" value={ttForm.classroom}
                    onChange={(e) => setTtForm((p) => ({ ...p, classroom: e.target.value }))}>
                    <option value="">— None —</option>
                    {classrooms.map((c) => <option key={c.id} value={c.id}>{c.code} — {c.name}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-start">Start</label>
                  <input id="tt-start" type="time" className="input text-sm" value={ttForm.start_time}
                    onChange={(e) => setTtForm((p) => ({ ...p, start_time: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-end">End</label>
                  <input id="tt-end" type="time" className="input text-sm" value={ttForm.end_time}
                    onChange={(e) => setTtForm((p) => ({ ...p, end_time: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-sem">Semester</label>
                  <input id="tt-sem" className="input text-sm" value={ttForm.semester}
                    onChange={(e) => setTtForm((p) => ({ ...p, semester: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="tt-year">Academic year</label>
                  <input id="tt-year" className="input text-sm" value={ttForm.academic_year}
                    onChange={(e) => setTtForm((p) => ({ ...p, academic_year: e.target.value }))} />
                </div>
              </div>
              <button type="submit" disabled={savingTimetable} className="btn-primary text-sm">
                {savingTimetable ? 'Creating...' : 'Create timetable entry'}
              </button>
            </form>
          )}

          {timetables.length === 0 ? (
            <WorkspaceEmpty title="No timetable entries" />
          ) : (
            <div className="card p-0 overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-slate-800">
                      {['Course', 'Lecturer', 'Classroom', 'Day', 'Start', 'End', 'Status'].map((h) => (
                        <th key={h} className="text-left px-4 py-3 text-slate-400 font-medium">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {timetables.map((t) => (
                      <tr key={t.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                        <td className="px-4 py-3 font-medium text-white">{t.course_detail?.course_code}</td>
                        <td className="px-4 py-3 text-slate-400">{t.lecturer_detail?.full_name || '—'}</td>
                        <td className="px-4 py-3 text-slate-400">{t.classroom_detail?.code || t.classroom || '—'}</td>
                        <td className="px-4 py-3 text-slate-300 capitalize">{t.day_of_week}</td>
                        <td className="px-4 py-3 text-slate-300">{String(t.start_time || '').slice(0, 5)}</td>
                        <td className="px-4 py-3 text-slate-300">{String(t.end_time || '').slice(0, 5)}</td>
                        <td className="px-4 py-3">
                          {t.is_currently_active
                            ? <span className="badge-success">Active Now</span>
                            : t.is_active ? <span className="badge-info">Scheduled</span> : <span className="badge-danger">Inactive</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Rooms / Classrooms View */}
      {view === 'rooms' && (
        <div className="space-y-4">
          {showRoomForm && canManage && (
            <form onSubmit={handleCreateRoom} className="card space-y-4" data-testid="create-classroom-form">
              <h3 className="font-semibold text-white">Add a classroom / room</h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="rm-code">Room code</label>
                  <input id="rm-code" required className="input text-sm" placeholder="LT-1"
                    value={roomForm.code}
                    onChange={(e) => setRoomForm((p) => ({ ...p, code: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="rm-name">Room name</label>
                  <input id="rm-name" className="input text-sm" placeholder="Main Lecture Theatre"
                    value={roomForm.name}
                    onChange={(e) => setRoomForm((p) => ({ ...p, name: e.target.value }))} />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1" htmlFor="rm-cap">Capacity</label>
                  <input id="rm-cap" type="number" min="1" max="2000" className="input text-sm"
                    value={roomForm.capacity}
                    onChange={(e) => setRoomForm((p) => ({ ...p, capacity: Number(e.target.value) || 0 }))} />
                </div>
              </div>
              <button type="submit" disabled={savingRoom} className="btn-primary text-sm">
                {savingRoom ? 'Saving...' : 'Add Classroom'}
              </button>
            </form>
          )}

          {classrooms.length === 0 ? (
            <WorkspaceEmpty title="No classrooms configured yet" description="Add classrooms so timetables, flat section slots, and sessions can map to rooms." />
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {classrooms.map((room) => (
                <div key={room.id} className="card space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-white">{room.code}</span>
                    <span className="badge-info">{room.capacity || 0} seats</span>
                  </div>
                  <p className="text-sm text-slate-300">{room.name || room.code}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
