import React from 'react';
import AttendanceRecordsPanel from '../../components/attendance/AttendanceRecordsPanel';

/**
 * Admin view for attendance records and manual overrides (Stage 2-F).
 * Route: /admin/attendance
 */
export default function AdminAttendanceRecords() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Attendance Records</h1>
        <p className="text-slate-400 text-sm mt-1">
          Review finalized records and correct mistakes with a documented override.
          Every change keeps the original status and is written to the audit log.
        </p>
      </div>
      <AttendanceRecordsPanel title="All Records" />
    </div>
  );
}
