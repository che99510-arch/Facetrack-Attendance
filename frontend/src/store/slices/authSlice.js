import { createSlice, createAsyncThunk } from '@reduxjs/toolkit';
import api from '../../services/api';

export const login = createAsyncThunk('auth/login', async (credentials, { rejectWithValue }) => {
  try {
    const { data } = await api.post('/auth/login/', credentials);
    const payload = data.data;
    if (payload.mfa_required) {
      // Password accepted, but a second factor is required. Do not store tokens.
      return { mfaRequired: true, challengeToken: payload.challenge_token };
    }
    localStorage.setItem('access_token', payload.access);
    localStorage.setItem('refresh_token', payload.refresh);
    return { access: payload.access, refresh: payload.refresh, user: payload.user };
  } catch (err) {
    return rejectWithValue(err.response?.data?.error?.message || 'Login failed');
  }
});

export const completeMfa = createAsyncThunk('auth/completeMfa', async ({ challengeToken, code, recovery }, { rejectWithValue }) => {
  try {
    const { data } = await api.post('/auth/mfa/challenge/', {
      challenge_token: challengeToken,
      code,
      recovery_code: !!recovery,
    });
    const payload = data.data;
    localStorage.setItem('access_token', payload.access);
    localStorage.setItem('refresh_token', payload.refresh);
    return { access: payload.access, refresh: payload.refresh, user: payload.user };
  } catch (err) {
    return rejectWithValue(err.response?.data?.error?.message || 'Verification failed');
  }
});

export const logout = createAsyncThunk('auth/logout', async (_, { getState }) => {
  const refresh = localStorage.getItem('refresh_token');
  try {
    await api.post('/auth/logout/', { refresh });
  } catch (_) {}
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
});

export const restoreAuth = createAsyncThunk('auth/restore', async (_, { rejectWithValue }) => {
  const access = localStorage.getItem('access_token');
  if (!access) return rejectWithValue('No token');
  try {
    const { data } = await api.get('/users/me/');
    return { user: data.data };
  } catch (_) {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
    return rejectWithValue('Session expired');
  }
});

const authSlice = createSlice({
  name: 'auth',
  initialState: {
    user: null,
    isAuthenticated: false,
    isInitialized: false,
    loading: false,
    error: null,
    mfaRequired: false,
    challengeToken: null,
  },
  reducers: {
    clearError: (state) => { state.error = null; },
    clearMfaChallenge: (state) => { state.mfaRequired = false; state.challengeToken = null; },
  },
  extraReducers: (builder) => {
    builder
      // login
      .addCase(login.pending, (state) => { state.loading = true; state.error = null; })
      .addCase(login.fulfilled, (state, { payload }) => {
        state.loading = false;
        if (payload.mfaRequired) {
          state.mfaRequired = true;
          state.challengeToken = payload.challengeToken;
          state.isAuthenticated = false;
          return;
        }
        state.isAuthenticated = true;
        state.user = payload.user;
      })
      .addCase(login.rejected, (state, { payload }) => {
        state.loading = false;
        state.error = payload;
      })
      // MFA second step
      .addCase(completeMfa.pending, (state) => { state.loading = true; state.error = null; })
      .addCase(completeMfa.fulfilled, (state, { payload }) => {
        state.loading = false;
        state.isAuthenticated = true;
        state.user = payload.user;
        state.mfaRequired = false;
        state.challengeToken = null;
      })
      .addCase(completeMfa.rejected, (state, { payload }) => {
        state.loading = false;
        state.error = payload;
      })
      // logout
      .addCase(logout.fulfilled, (state) => {
        state.user = null;
        state.isAuthenticated = false;
        state.mfaRequired = false;
        state.challengeToken = null;
      })
      // restore
      .addCase(restoreAuth.fulfilled, (state, { payload }) => {
        state.isInitialized = true;
        state.isAuthenticated = true;
        state.user = payload.user;
      })
      .addCase(restoreAuth.rejected, (state) => {
        state.isInitialized = true;
        state.isAuthenticated = false;
      });
  },
});

export const { clearError, clearMfaChallenge } = authSlice.actions;
export default authSlice.reducer;
