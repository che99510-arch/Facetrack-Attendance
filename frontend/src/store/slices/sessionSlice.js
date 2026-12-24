import { createSlice, createAsyncThunk } from '@reduxjs/toolkit';
import api from '../../services/api';

export const fetchActiveSessions = createAsyncThunk('session/fetchActive', async () => {
  const { data } = await api.get('/sessions/active/');
  return data.data;
});

export const startSession = createAsyncThunk('session/start', async ({ sessionId, cameraId }) => {
  const { data } = await api.post(`/sessions/${sessionId}/start/`, { camera_source_id: cameraId });
  return data.data;
});

export const stopSession = createAsyncThunk('session/stop', async (sessionId) => {
  const { data } = await api.post(`/sessions/${sessionId}/stop/`);
  return data.data;
});

const sessionSlice = createSlice({
  name: 'session',
  initialState: {
    activeSessions: [],
    currentSession: null,
    recognizedStudents: [],
    unknownFaceAlerts: [],
    pendingApprovals: [],
    stats: { recognized: 0, pending: 0, approved: 0, unknown: 0 },
    loading: false,
    error: null,
  },
  reducers: {
    setCurrentSession: (state, { payload }) => { state.currentSession = payload; },
    addRecognizedStudent: (state, { payload }) => {
      const exists = state.recognizedStudents.find(s => s.student_id === payload.student_id);
      if (!exists) {
        state.recognizedStudents.unshift(payload);
        state.stats.recognized += 1;
        if (payload.requires_review) state.stats.pending += 1;
      }
    },
    addUnknownFaceAlert: (state, { payload }) => {
      state.unknownFaceAlerts.unshift({ ...payload, id: Date.now() });
      state.stats.unknown += 1;
    },
    updateSessionStatus: (state, { payload }) => {
      if (state.currentSession?.id === payload.session_id) {
        state.currentSession.status = payload.status;
      }
    },
    clearSessionData: (state) => {
      state.currentSession = null;
      state.recognizedStudents = [];
      state.unknownFaceAlerts = [];
      state.pendingApprovals = [];
      state.stats = { recognized: 0, pending: 0, approved: 0, unknown: 0 };
    },
    incrementApproved: (state) => { state.stats.approved += 1; },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchActiveSessions.fulfilled, (state, { payload }) => {
        state.activeSessions = payload;
      })
      .addCase(startSession.fulfilled, (state, { payload }) => {
        state.currentSession = payload;
      })
      .addCase(stopSession.fulfilled, (state, { payload }) => {
        if (state.currentSession?.id === payload.id) {
          state.currentSession = payload;
        }
      });
  },
});

export const {
  setCurrentSession, addRecognizedStudent, addUnknownFaceAlert,
  updateSessionStatus, clearSessionData, incrementApproved
} = sessionSlice.actions;
export default sessionSlice.reducer;
