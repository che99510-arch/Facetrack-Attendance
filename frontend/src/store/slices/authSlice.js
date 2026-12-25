import { createSlice, createAsyncThunk } from '@reduxjs/toolkit';
import api, {
  getStoredToken, storeAuthTokens, clearAuthTokens,
} from '../../services/api';

export const MFA_REQUIRED_ROLES = ['super_admin', 'school_admin'];

export function isMfaSetupRequired(user) {
  if (!user) return false;
  const required = typeof user.mfa_setup_required === 'boolean'
    ? user.mfa_setup_required
    : (MFA_REQUIRED_ROLES.includes(user.role) && !user.mfa_enabled);
  return Boolean(required && !user.mfa_enabled);
}

export const login = createAsyncThunk('auth/login', async (credentials, { rejectWithValue }) => {
  const remember = Boolean(credentials?.remember);
  const email = credentials?.email || '';
  try {
    const { data } = await api.post('/auth/login/', {
      email,
      password: credentials?.password,
      remember,
    });
    const payload = data.data;
    if (payload.mfa_required) {
      // Password accepted, but a second factor is required. Do not store tokens yet.
      return {
        mfaRequired: true,
        challengeToken: payload.challenge_token,
        remember,
        email,
      };
    }
    storeAuthTokens(payload.access, payload.refresh, remember, email);
    const user = {
      ...payload.user,
      mfa_setup_required: Boolean(
        payload.mfa_setup_required ?? payload.user?.mfa_setup_required
      ),
    };
    return { access: payload.access, refresh: payload.refresh, user, remember };
  } catch (err) {
    return rejectWithValue(err.response?.data?.error?.message || err.response?.data?.detail || 'Login failed');
  }
});

export const completeMfa = createAsyncThunk(
  'auth/completeMfa',
  async ({ challengeToken, code, recovery, remember = false, email = '' }, { rejectWithValue }) => {
    try {
      const { data } = await api.post('/auth/mfa/challenge/', {
        challenge_token: challengeToken,
        code,
        recovery_code: !!recovery,
        remember: Boolean(remember),
      });
      const payload = data.data;
      storeAuthTokens(payload.access, payload.refresh, Boolean(remember), email);
      const user = {
        ...payload.user,
        mfa_setup_required: Boolean(
          payload.mfa_setup_required ?? payload.user?.mfa_setup_required
        ),
      };
      return { access: payload.access, refresh: payload.refresh, user, remember: Boolean(remember) };
    } catch (err) {
      return rejectWithValue(err.response?.data?.error?.message || err.response?.data?.detail || 'Verification failed');
    }
  }
);

export const logout = createAsyncThunk('auth/logout', async () => {
  const refresh = getStoredToken('refresh_token');
  try {
    if (refresh) await api.post('/auth/logout/', { refresh });
  } catch (_) {}
  clearAuthTokens();
});

export const restoreAuth = createAsyncThunk('auth/restore', async (_, { rejectWithValue }) => {
  const access = getStoredToken('access_token');
  if (!access) return rejectWithValue('No token');
  try {
    const { data } = await api.get('/users/me/');
    return { user: data.data };
  } catch (_) {
    clearAuthTokens();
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
    pendingRemember: false,
    pendingEmail: '',
    institutionApplication: null,
  },
  reducers: {
    clearError: (state) => { state.error = null; },
    clearMfaChallenge: (state) => {
      state.mfaRequired = false;
      state.challengeToken = null;
      state.pendingRemember = false;
      state.pendingEmail = '';
    },
    setInstitutionApplication: (state, { payload }) => {
      state.institutionApplication = payload || null;
      if (state.user && payload && payload.status) {
        state.user.institution_status = payload.status;
        if (payload.institution_name) {
          state.user.institution_name = payload.institution_name;
        }
      }
    },
    setMfaEnabled: (state, { payload }) => {
      if (!state.user) return;
      const enabled = Boolean(payload);
      state.user.mfa_enabled = enabled;
      if (MFA_REQUIRED_ROLES.includes(state.user.role)) {
        state.user.mfa_required = true;
        state.user.mfa_setup_required = !enabled;
      } else {
        state.user.mfa_setup_required = false;
      }
    },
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
          state.pendingRemember = Boolean(payload.remember);
          state.pendingEmail = payload.email || '';
          state.isAuthenticated = false;
          return;
        }
        state.isAuthenticated = true;
        state.user = payload.user;
        state.institutionApplication = null;
        state.pendingRemember = false;
        state.pendingEmail = '';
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
        state.pendingRemember = false;
        state.pendingEmail = '';
        state.institutionApplication = null;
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
        state.pendingRemember = false;
        state.pendingEmail = '';
        state.institutionApplication = null;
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
        state.institutionApplication = null;
      });
  },
});

export const {
  clearError,
  clearMfaChallenge,
  setInstitutionApplication,
  setMfaEnabled,
} = authSlice.actions;
export default authSlice.reducer;
