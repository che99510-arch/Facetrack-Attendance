import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import {
  BuildingOfficeIcon, PlusIcon, PencilSquareIcon, TrashIcon,
  VideoCameraIcon, LinkIcon, XMarkIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import { WorkspaceSection, WorkspaceEmpty, WorkspaceError } from '../common/WorkspaceHeader';
import { healthMeta, errorDetail, flattenErrors } from './CameraFleetPanel';

const EMPTY_FORM = {
  code: '', name: '', building: '', floor: '', capacity: '', external_id: '', notes: '',
};

/**
 * Phase 5 — Full Classroom CRUD + Multi-Camera Classroom Mapping inside /devices.
 * Zero extra top-level routes.
 */
export default function ClassroomCrudPanel() {
  const [classrooms, setClassrooms] = useState([]);
  const [mappingData, setMappingData] = useState(null);
  const [allCameras, setAllCameras] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');

  // Classroom CRUD form state
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);
  const [deletingId, setDeletingId] = useState(null);

  // Multi-camera classroom mapping editor state
  const [mappingRoom, setMappingRoom] = useState(null);
  const [assignments, setAssignments] = useState([]);
  const [savingMapping, setSavingMapping] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      api.get('/sessions/classrooms/'),
      api.get('/cameras/classroom-mapping/').catch(() => null),
      api.get('/cameras/').catch(() => null),
    ])
      .then(([roomRes, mapRes, camRes]) => {
        setClassrooms(roomRes.data.data?.results || roomRes.data.data || []);
        setMappingData(mapRes ? (mapRes.data.data || mapRes.data) : null);
        setAllCameras(camRes ? (camRes.data.data?.results || camRes.data.data || []) : []);
        setError(null);
      })
      .catch((e) => setError(errorDetail(e, 'Failed to load classrooms')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  const resetForm = () => {
    setForm(EMPTY_FORM);
    setEditing(null);
    setFormError(null);
  };

  const openCreate = () => {
    resetForm();
    setShowForm(true);
  };

  const openEdit = (room) => {
    setEditing(room);
    setForm({
      code: room.code || '',
      name: room.name || '',
      building: room.building || '',
      floor: room.floor || '',
      capacity: room.capacity != null ? String(room.capacity) : '0',
      external_id: room.external_id || '',
      notes: room.notes || '',
    });
    setFormError(null);
    setShowForm(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setFormError(null);
    const code = form.code.trim();
    if (!code) { setFormError('Classroom code is required.'); return; }
    const capacity = form.capacity === '' ? 0 : Number(form.capacity);
    if (!Number.isInteger(capacity) || capacity < 0) {
      setFormError('Capacity must be a whole number of 0 or more.');
      return;
    }
    setSaving(true);
    try {
      const payload = {
        code,
        name: form.name.trim(),
        building: form.building.trim(),
        floor: form.floor.trim(),
        capacity,
        external_id: form.external_id.trim(),
        notes: form.notes.trim(),
      };
      if (editing) {
        await api.patch(`/sessions/classrooms/${editing.id}/`, payload);
        toast.success(`Classroom ${code} updated`);
      } else {
        await api.post('/sessions/classrooms/', payload);
        toast.success(`Classroom ${code} created`);
      }
      setShowForm(false);
      resetForm();
      load();
    } catch (err) {
      const details = flattenErrors(err?.response?.data?.error?.details || err?.response?.data);
      setFormError(details[0] || errorDetail(err, 'Could not save classroom'));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (room) => {
    setDeletingId(room.id);
    try {
      await api.delete(`/sessions/classrooms/${room.id}/`);
      toast.success(`Classroom ${room.code} deleted`);
      load();
    } catch (err) {
      toast.error(errorDetail(err, `Cannot delete classroom ${room.code}`));
    } finally {
      setDeletingId(null);
    }
  };

  const openMappingEditor = (room) => {
    const mappedRoom = (mappingData?.classrooms || []).find(
      (r) => r.classroom_id === room.id
    );
    const existingCams = mappedRoom?.cameras || room.cameras_summary || [];
    setMappingRoom({
      id: room.id,
      code: room.code,
      name: room.name,
      dedup_summary: mappedRoom?.dedup_summary || '',
    });
    setAssignments(
      existingCams.map((c, idx) => ({
        camera_id: c.id,
        name: c.name,
        dedup_priority: c.dedup_priority || (idx + 1),
        dedup_notes: c.dedup_notes || '',
      }))
    );
  };

  const addCameraToMapping = (cameraId) => {
    if (!cameraId || assignments.some((a) => a.camera_id === cameraId)) return;
    const cam = allCameras.find((c) => c.id === cameraId);
    if (!cam) return;
    setAssignments((prev) => [
      ...prev,
      {
        camera_id: cam.id,
        name: cam.name,
        dedup_priority: prev.length + 1,
        dedup_notes: cam.dedup_notes || '',
      },
    ]);
  };

  const updateAssignment = (cameraId, patch) => {
    setAssignments((prev) => prev.map((a) => (a.camera_id === cameraId ? { ...a, ...patch } : a)));
  };

  const removeAssignment = (cameraId) => {
    setAssignments((prev) => prev.filter((a) => a.camera_id !== cameraId));
  };

  const saveMapping = async () => {
    if (!mappingRoom) return;
    setSavingMapping(true);
    try {
      const r = await api.post('/cameras/classroom-mapping/', {
        classroom_id: mappingRoom.id,
        assignments: assignments.map((a) => ({
          camera_id: a.camera_id,
          dedup_priority: Number(a.dedup_priority) || 1,
          dedup_notes: a.dedup_notes || '',
        })),
      });
      setMappingData(r.data.data?.mapping || mappingData);
      toast.success(`Camera mapping saved for ${mappingRoom.code}`);
      setMappingRoom(null);
      load();
    } catch (err) {
      toast.error(errorDetail(err, 'Failed to update classroom camera mapping'));
    } finally {
      setSavingMapping(false);
    }
  };

  const filtered = classrooms.filter((r) => {
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    return `${r.code} ${r.name || ''} ${r.building || ''} ${r.floor || ''}`.toLowerCase().includes(q);
  });

  const mappingByRoomId = Object.fromEntries(
    (mappingData?.classrooms || []).map((m) => [m.classroom_id, m])
  );

  const availableCamerasForMapping = allCameras.filter(
    (c) => !assignments.some((a) => a.camera_id === c.id)
  );

  if (loading && !classrooms.length) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-4" data-testid="classroom-crud-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-400">
          Full classroom CRUD and multi-camera room mapping with deduplication notes.
        </p>
        <div className="flex items-center gap-2">
          <input value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder="Search code, name, building…" className="input text-xs w-52" />
          <button type="button" onClick={openCreate} data-testid="new-classroom-btn"
            className="btn-primary text-xs flex items-center gap-1.5">
            <PlusIcon className="w-3.5 h-3.5" /> New classroom
          </button>
        </div>
      </div>

      {mappingData && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="card py-3 px-4">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">Classrooms</p>
            <p className="text-2xl font-semibold text-white">{mappingData.total_classrooms}</p>
          </div>
          <div className="card py-3 px-4">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">Multi-Camera Rooms</p>
            <p className="text-2xl font-semibold text-amber-400">{mappingData.multi_camera_classrooms}</p>
            <p className="text-[11px] text-slate-500">Dedup window {mappingData.policy?.dedup_window_seconds}s</p>
          </div>
          <div className="card py-3 px-4">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">Unmapped Cameras</p>
            <p className="text-2xl font-semibold text-slate-300">{mappingData.unmapped_camera_count}</p>
          </div>
        </div>
      )}

      {error && <WorkspaceError message={error} onRetry={load} />}

      {showForm && (
        <WorkspaceSection title={editing ? `Edit classroom — ${editing.code}` : 'New classroom'}>
          <form onSubmit={handleSave} className="space-y-4" noValidate data-testid="classroom-form">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              <div>
                <label className="label" htmlFor="room-code">Code</label>
                <input id="room-code" className="input" placeholder="e.g. LT-101"
                  value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-name">Name</label>
                <input id="room-name" className="input" placeholder="e.g. Lecture Theatre 101"
                  value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-building">Building</label>
                <input id="room-building" className="input" placeholder="e.g. Science Block A"
                  value={form.building} onChange={(e) => setForm({ ...form, building: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-floor">Floor</label>
                <input id="room-floor" className="input" placeholder="e.g. Ground Floor"
                  value={form.floor} onChange={(e) => setForm({ ...form, floor: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-cap">Capacity</label>
                <input id="room-cap" type="number" min="0" className="input"
                  value={form.capacity} onChange={(e) => setForm({ ...form, capacity: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="room-ext">External ID (optional)</label>
                <input id="room-ext" className="input" placeholder="SMS room ID"
                  value={form.external_id} onChange={(e) => setForm({ ...form, external_id: e.target.value })} />
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <label className="label" htmlFor="room-notes">Notes (optional)</label>
                <input id="room-notes" className="input" placeholder="Camera mount notes, accessibility, layout"
                  value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
              </div>
            </div>
            {formError && <p className="text-sm text-red-400" role="alert">{formError}</p>}
            <div className="flex gap-3">
              <button type="submit" disabled={saving || !form.code.trim()}
                className="btn-primary text-sm disabled:opacity-60" data-testid="save-classroom-btn">
                {saving ? 'Saving…' : (editing ? 'Save changes' : 'Create classroom')}
              </button>
              <button type="button" onClick={() => { setShowForm(false); resetForm(); }}
                className="btn-secondary text-sm">
                Cancel
              </button>
            </div>
          </form>
        </WorkspaceSection>
      )}

      {mappingRoom && (
        <WorkspaceSection
          title={`Multi-Camera Mapping — ${mappingRoom.code}`}
          action={
            <button type="button" onClick={() => setMappingRoom(null)} className="text-slate-400 hover:text-white" aria-label="Close mapping editor">
              <XMarkIcon className="w-4 h-4" />
            </button>
          }
        >
          <div className="space-y-4" data-testid="classroom-mapping-editor">
            <p className="text-xs text-slate-400">
              Assign one or more cameras to <strong>{mappingRoom.code}</strong> and document how overlapping views are deduplicated.
              {mappingData?.policy && (
                <span> Policy: {mappingData.policy.dedup_window_seconds}s dedup window · {mappingData.policy.absence_gap_seconds}s absence gap.</span>
              )}
            </p>

            {assignments.length === 0 ? (
              <p className="text-xs text-slate-500 py-2">No cameras currently assigned to this classroom.</p>
            ) : (
              <div className="space-y-3">
                {assignments.map((a) => (
                  <div key={a.camera_id} className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-medium text-white flex items-center gap-2">
                        <VideoCameraIcon className="w-4 h-4 text-primary-400" /> {a.name}
                      </span>
                      <div className="flex items-center gap-2">
                        <label className="text-xs text-slate-400">Priority #</label>
                        <input type="number" min="1" max="100"
                          aria-label={`Dedup priority for ${a.name}`}
                          className="input text-xs w-20"
                          value={a.dedup_priority}
                          onChange={(e) => updateAssignment(a.camera_id, { dedup_priority: e.target.value })} />
                        <button type="button" onClick={() => removeAssignment(a.camera_id)}
                          className="text-xs text-red-400 hover:text-red-300 px-2 py-1">
                          Remove
                        </button>
                      </div>
                    </div>
                    <div>
                      <label className="label text-[11px]" htmlFor={`dedup-note-${a.camera_id}`}>
                        Deduplication notes for {a.name}
                      </label>
                      <input id={`dedup-note-${a.camera_id}`} className="input text-xs"
                        placeholder="Describe field-of-view overlap and cross-camera deduplication"
                        value={a.dedup_notes}
                        onChange={(e) => updateAssignment(a.camera_id, { dedup_notes: e.target.value })} />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {assignments.length >= 2 && (
              <div className="rounded-lg border border-amber-800/60 bg-amber-950/20 px-3 py-2 text-xs text-amber-300" data-testid="multi-camera-dedup-note">
                Multi-camera deduplication active: detections of the same student across these {assignments.length} cameras
                are collapsed within {mappingData?.policy?.dedup_window_seconds || 15}s and merged into one PresenceInterval.
              </div>
            )}

            {availableCamerasForMapping.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <select aria-label="Add camera to classroom" className="input text-xs w-64" defaultValue=""
                  onChange={(e) => { addCameraToMapping(e.target.value); e.target.value = ''; }}>
                  <option value="">+ Add camera to {mappingRoom.code}…</option>
                  {availableCamerasForMapping.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}{c.classroom_code ? ` (currently in ${c.classroom_code})` : ''}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex gap-3">
              <button type="button" onClick={saveMapping} disabled={savingMapping}
                className="btn-primary text-sm disabled:opacity-60" data-testid="save-mapping-btn">
                {savingMapping ? 'Saving mapping…' : 'Save classroom camera mapping'}
              </button>
              <button type="button" onClick={() => setMappingRoom(null)} className="btn-secondary text-sm">
                Cancel
              </button>
            </div>
          </div>
        </WorkspaceSection>
      )}

      {filtered.length === 0 ? (
        <WorkspaceEmpty icon={BuildingOfficeIcon}
          title="No classrooms yet."
          hint="Create a classroom to assign cameras and schedule sessions." />
      ) : (
        <div className="card overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-slate-400 text-left border-b border-slate-800">
                <th className="py-3 pl-4 pr-3">Code &amp; Room</th>
                <th className="py-3 pr-3">Location</th>
                <th className="py-3 pr-3">Capacity</th>
                <th className="py-3 pr-3">Mapped Cameras &amp; Dedup Notes</th>
                <th className="py-3 pr-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((room) => {
                const mInfo = mappingByRoomId[room.id];
                const cams = mInfo?.cameras || room.cameras_summary || [];
                return (
                  <tr key={room.id} className="border-b border-slate-800/50" data-testid={`classroom-row-${room.code}`}>
                    <td className="py-3 pl-4 pr-3">
                      <p className="font-mono font-medium text-white">{room.code}</p>
                      <p className="text-xs text-slate-400">{room.name || '—'}</p>
                    </td>
                    <td className="py-3 pr-3 text-xs text-slate-400">
                      {[room.building, room.floor].filter(Boolean).join(' · ') || '—'}
                    </td>
                    <td className="py-3 pr-3 text-slate-300">{room.capacity ?? 0}</td>
                    <td className="py-3 pr-3 text-xs">
                      {cams.length === 0 ? (
                        <span className="text-slate-500">No cameras mapped</span>
                      ) : (
                        <div className="space-y-1">
                          <div className="flex flex-wrap gap-1.5">
                            {cams.map((c) => {
                              const hm = healthMeta(c.derived_health_state || c.health_status);
                              return (
                                <span key={c.id} className={`${hm.badge} text-[11px]`}>
                                  #{c.dedup_priority || 1} {c.name} · {hm.label}
                                </span>
                              );
                            })}
                          </div>
                          {mInfo?.has_multi_camera && (
                            <p className="text-[11px] text-amber-400">{mInfo.dedup_summary}</p>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pr-4 text-right whitespace-nowrap space-x-1.5">
                      <button type="button" onClick={() => openMappingEditor(room)}
                        data-testid={`map-cams-${room.code}`}
                        className="btn-secondary text-xs inline-flex items-center gap-1">
                        <LinkIcon className="w-3.5 h-3.5" /> Map cameras ({cams.length})
                      </button>
                      <button type="button" onClick={() => openEdit(room)}
                        data-testid={`edit-classroom-${room.code}`}
                        className="btn-secondary text-xs inline-flex items-center gap-1">
                        <PencilSquareIcon className="w-3.5 h-3.5" /> Edit
                      </button>
                      <button type="button" onClick={() => handleDelete(room)} disabled={deletingId === room.id}
                        data-testid={`delete-classroom-${room.code}`}
                        className="btn-secondary text-xs text-red-400 border-red-900 hover:bg-red-900/20 inline-flex items-center gap-1 disabled:opacity-50">
                        <TrashIcon className="w-3.5 h-3.5" /> {deletingId === room.id ? 'Deleting…' : 'Delete'}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
