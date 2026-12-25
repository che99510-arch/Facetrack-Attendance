import React, { useEffect, useRef, useState } from 'react';
import {
  CpuChipIcon, ArrowUpTrayIcon, DocumentArrowUpIcon,
  PhotoIcon, CheckCircleIcon, XCircleIcon,
} from '@heroicons/react/24/outline';
import api, { extractApiErrorSync } from '../../services/api';
import { connectBulkEnrollWS, wsManager } from '../../services/websocket';
import LoadingSpinner from '../../components/common/LoadingSpinner';
import StatCard from '../../components/common/StatCard';
import toast from 'react-hot-toast';

const JOB_REFRESH_MS = 3000;

export default function AdminEmbeddings() {
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [jobs, setJobs] = useState([]);
  const [csvFile, setCsvFile] = useState(null);
  const [zipFile, setZipFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [detailJob, setDetailJob] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [trainingAll, setTrainingAll] = useState(false);
  const pollRef = useRef(null);

  const fetchStatus = () => {
    api.get('/embeddings/status/').then(r => setStatus(r.data.data));
  };
  const fetchJobs = () => {
    api.get('/embeddings/bulk-enroll/jobs/')
      .then(r => setJobs(r.data.data || r.data || []));
  };

  const openJobDetail = async (job) => {
    setDetailLoading(true);
    try {
      const r = await api.get(`/embeddings/bulk-enroll/jobs/${job.id}/`);
      setDetailJob(r.data.data || r.data);
    } catch {
      setDetailJob({ ...job, failure_detail: [] });
    } finally {
      setDetailLoading(false);
    }
  };

  // Live progress over WebSocket (falls back to polling if unavailable).
  useEffect(() => {
    connectBulkEnrollWS({
      onMessage: (msg) => {
        if (msg?.type !== 'bulk_progress') return;
        setJobs(prev => prev.map(j => (
          j.id === msg.job_id ? {
            ...j,
            status: msg.status ?? j.status,
            students_total: msg.students_total ?? j.students_total,
            embeddings_trained: msg.embeddings_trained ?? j.embeddings_trained,
            failures_count: msg.failures_count ?? j.failures_count,
            pending: msg.pending ?? j.pending,
          } : j
        )));
        if (msg.final) { fetchStatus(); fetchJobs(); }
      },
      autoReconnect: true,
    });
    return () => wsManager.disconnect('/ws/bulk-enroll/');
  }, []);

  useEffect(() => {
    fetchStatus();
    setLoading(false);
    fetchJobs();
    pollRef.current = setInterval(() => {
      fetchJobs();
      fetchStatus();
    }, JOB_REFRESH_MS);
    return () => clearInterval(pollRef.current);
  }, []);

  const handleTrainAll = async () => {
    if (trainingAll) return;
    setTrainingAll(true);
    try {
      const r = await api.post('/embeddings/train/');
      const payload = r.data?.data || r.data || {};
      toast.success(payload.message || 'Full training job queued');
      setTimeout(fetchStatus, 2000);
    } catch (err) {
      toast.error(extractApiErrorSync(err, 'Failed to queue training'));
    } finally {
      setTrainingAll(false);
    }
  };

  const handleBulkUpload = async (e) => {
    e.preventDefault();
    if (!csvFile || !zipFile) {
      toast.error('Select both a CSV roster and a photo ZIP');
      return;
    }
    setUploading(true);
    const fd = new FormData();
    fd.append('students_csv', csvFile);
    fd.append('photos_zip', zipFile);
    try {
      const r = await api.post('/embeddings/bulk-enroll/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      toast.success(`Batch queued (${r.data.data?.students_in_csv} students in CSV)`);
      setCsvFile(null); setZipFile(null);
      e.target.reset();
      fetchJobs();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Bulk enrollment failed to queue');
    } finally {
      setUploading(false);
    }
  };

  if (loading) return <LoadingSpinner className="h-48" />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Biometrics</h1>
          <p className="text-slate-400 text-sm mt-1">
            Face template coverage, bulk enrollment, and training status.
          </p>
        </div>
        <button
          type="button"
          onClick={handleTrainAll}
          disabled={trainingAll}
          aria-busy={trainingAll}
          className="btn-primary flex items-center gap-2 disabled:opacity-60"
        >
          <CpuChipIcon className="w-4 h-4" />
          {trainingAll ? 'Queueing…' : 'Train All'}
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard title="Total Students" value={status?.total_students} icon={CpuChipIcon} color="blue" />
        <StatCard title="Trained" value={status?.trained_students} icon={CpuChipIcon} color="green" />
        <StatCard title="Coverage" value={`${status?.training_coverage}%`} icon={CpuChipIcon} color="purple" />
      </div>

      {/* Bulk enrollment */}
      <div className="card space-y-4">
        <div className="flex items-center gap-2">
          <ArrowUpTrayIcon className="w-5 h-5 text-primary-400" />
          <h3 className="font-semibold text-white">Bulk Enrollment</h3>
        </div>
        <p className="text-sm text-slate-400">
          Upload a CSV roster (<code className="text-slate-300">student_id, first_name, last_name</code>,
          plus optional <code className="text-slate-300">email, department_name, level, external_id</code>)
          and a ZIP of photos named per student (e.g. <code className="text-slate-300">0001.jpg</code>,
          extra shots as <code className="text-slate-300">0001_2.jpg</code>). Photos are
          quality-checked, templates are stored encrypted, and raw photos are deleted after processing.
        </p>
        <form onSubmit={handleBulkUpload} className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
          <div>
            <label className="label flex items-center gap-1">
              <DocumentArrowUpIcon className="w-4 h-4" /> Students CSV
            </label>
            <input type="file" accept=".csv" onChange={e => setCsvFile(e.target.files?.[0] || null)}
                   className="input text-sm text-slate-400 file:mr-3 file:py-1 file:px-3
                              file:rounded-md file:border-0 file:bg-slate-700 file:text-slate-200" />
          </div>
          <div>
            <label className="label flex items-center gap-1">
              <PhotoIcon className="w-4 h-4" /> Photos ZIP
            </label>
            <input type="file" accept=".zip" onChange={e => setZipFile(e.target.files?.[0] || null)}
                   className="input text-sm text-slate-400 file:mr-3 file:py-1 file:px-3
                              file:rounded-md file:border-0 file:bg-slate-700 file:text-slate-200" />
          </div>
          <button type="submit" disabled={uploading} className="btn-primary">
            {uploading ? 'Queueing…' : 'Start Batch Enrollment'}
          </button>
        </form>
      </div>

      {/* Bulk job history */}
      <div className="card">
        <h3 className="font-semibold text-white mb-3">Bulk Enrollment Jobs</h3>
        {jobs.length === 0 ? (
          <p className="text-slate-500 text-sm py-6 text-center">
            No bulk enrollment jobs yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-slate-400 text-left border-b border-slate-800">
                  {['CSV', 'Status', 'Progress', 'New Students', 'Photos', 'Trained', 'Failures'].map(h => (
                    <th key={h} className="text-left px-3 py-2 font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {jobs.map(job => {
                  const done = ['completed', 'partial', 'failed'].includes(job.status);
                  return (
                    <tr key={job.id} className="border-b border-slate-800/50">
                      <td className="px-3 py-2 text-white truncate max-w-[160px]"
                          title={job.csv_filename}>{job.csv_filename}</td>
                      <td className="px-3 py-2">
                        <span className={`badge-${job.status === 'completed' ? 'success' :
                          job.status === 'failed' ? 'danger' : 'warning'}`}>
                          {done && job.status === 'completed'
                            ? <CheckCircleIcon className="w-4 h-4 inline mr-1" /> : null}
                          {done && job.status !== 'completed'
                            ? <XCircleIcon className="w-4 h-4 inline mr-1" /> : null}
                          {job.status.replace('_', ' ')}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-slate-300">
                        {job.embeddings_trained}/{job.students_total}
                        {job.pending > 0 && (
                          <span className="text-xs text-slate-500 ml-1">
                            ({job.pending} pending)
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-slate-400">{job.students_created}</td>
                      <td className="px-3 py-2 text-slate-400">
                        {job.photos_valid}/{job.photos_matched}
                      </td>
                      <td className="px-3 py-2 text-white">{job.embeddings_trained}</td>
                      <td className="px-3 py-2">
                        {job.failures_count > 0 ? (
                          <button type="button"
                            onClick={() => openJobDetail(job)}
                            className="text-red-400 hover:text-red-300 underline decoration-dotted">
                            {job.failures_count} — view
                          </button>
                        ) : (
                          <span className="text-slate-500">0</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Failure drill-down */}
      {(detailJob || detailLoading) && (
        <div className="card">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-white">
              Failure reasons — {detailJob?.csv_filename || 'job'}
            </h3>
            <button type="button" onClick={() => setDetailJob(null)}
              className="text-sm text-slate-400 hover:text-white">Close</button>
          </div>
          {detailLoading ? (
            <LoadingSpinner className="h-16" />
          ) : (detailJob?.failure_detail || []).length === 0 ? (
            <p className="text-slate-500 text-sm">No failures recorded for this job.</p>
          ) : (
            <div className="overflow-x-auto max-h-72 overflow-y-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-slate-400 text-left border-b border-slate-800">
                    <th className="px-3 py-2 font-medium">Student ID</th>
                    <th className="px-3 py-2 font-medium">Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {detailJob.failure_detail.map((f, i) => (
                    <tr key={i} className="border-b border-slate-800/50">
                      <td className="px-3 py-2 text-white font-mono text-xs">{f.student_id}</td>
                      <td className="px-3 py-2 text-red-400">{f.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Coverage bar */}
      <div className="card">
        <div className="flex items-center justify-between mb-2">
          <span className="text-sm text-slate-400">Training Coverage</span>
          <span className="text-sm font-medium text-white">{status?.training_coverage}%</span>
        </div>
        <div className="w-full bg-slate-800 rounded-full h-3">
          <div
            className="bg-primary-600 h-3 rounded-full transition-all duration-500"
            style={{ width: `${status?.training_coverage || 0}%` }}
          />
        </div>
        <p className="text-xs text-slate-500 mt-2">
          {status?.untrained_students} students still need embedding training
        </p>
      </div>

      {/* Latest full-training job */}
      {status?.latest_job && (
        <div className="card">
          <h3 className="font-semibold text-white mb-3">Latest Training Job</h3>
          <div className="flex items-center gap-4 text-sm">
            <span className="text-slate-400">ID: <span className="text-white font-mono text-xs">{status.latest_job.id}</span></span>
            <span className={`badge-${status.latest_job.status === 'completed' ? 'success' : status.latest_job.status === 'failed' ? 'danger' : 'warning'}`}>
              {status.latest_job.status}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
