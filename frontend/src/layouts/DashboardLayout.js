import React, { useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import { useSelector, useDispatch } from 'react-redux';
import Sidebar from '../components/layout/Sidebar';
import BottomTabBar from '../components/layout/BottomTabBar';
import TopBar from '../components/layout/TopBar';
import InstitutionStatusBanner from '../components/common/InstitutionStatusBanner';
import MfaSetupGate from '../components/common/MfaSetupGate';
import { connectNotificationsWS, wsManager } from '../services/websocket';
import { addNotification } from '../store/slices/notificationSlice';

export default function DashboardLayout() {
  const { sidebarOpen } = useSelector(s => s.ui);
  const { user } = useSelector(s => s.auth);
  const dispatch = useDispatch();

  // Connect to notifications WebSocket on mount
  useEffect(() => {
    if (!user) return;

    connectNotificationsWS({
      onMessage: (data) => {
        if (data.type === 'notification') {
          dispatch(addNotification(data));
        }
      },
      autoReconnect: true,
    });

    return () => wsManager.disconnect('/ws/notifications/');
  }, [user, dispatch]);

  return (
    <MfaSetupGate>
      <div className="flex h-screen bg-slate-950 overflow-hidden">
        <Sidebar />
        <div className={`flex-1 flex flex-col overflow-hidden transition-all duration-300 ${
          sidebarOpen ? 'ml-0 md:ml-64' : 'ml-0 md:ml-16'
        }`}>
          <TopBar />
          <main className="flex-1 overflow-y-auto p-4 pb-24 md:p-6">
            <InstitutionStatusBanner />
            <Outlet />
          </main>
        </div>
        <BottomTabBar />
      </div>
    </MfaSetupGate>
  );
}
