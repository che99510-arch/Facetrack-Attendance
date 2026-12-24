import { createSlice } from '@reduxjs/toolkit';

const notificationSlice = createSlice({
  name: 'notifications',
  initialState: {
    items: [],
    unreadCount: 0,
  },
  reducers: {
    addNotification: (state, { payload }) => {
      state.items.unshift(payload);
      if (!payload.is_read) state.unreadCount += 1;
    },
    setNotifications: (state, { payload }) => {
      state.items = payload;
      state.unreadCount = payload.filter(n => !n.is_read).length;
    },
    markRead: (state, { payload: id }) => {
      const n = state.items.find(n => n.id === id);
      if (n && !n.is_read) {
        n.is_read = true;
        state.unreadCount = Math.max(0, state.unreadCount - 1);
      }
    },
    markAllRead: (state) => {
      state.items.forEach(n => { n.is_read = true; });
      state.unreadCount = 0;
    },
  },
});

export const { addNotification, setNotifications, markRead, markAllRead } = notificationSlice.actions;
export default notificationSlice.reducer;
