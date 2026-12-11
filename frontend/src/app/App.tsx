import { BrowserRouter, Route, Routes } from 'react-router-dom';
import Activities from '../features/activities';
import Admin from '../features/admin';
import Login from '../features/auth';
import { RequireAuth } from '../features/auth/RequireAuth';
import Chat from '../features/chat';
import Guide from '../features/guide';
import Home from '../features/home';
import Notifications from '../features/notifications';
import Onboarding from '../features/onboarding';
import Profile from '../features/profile';
import Timetable from '../features/timetable';
import CampusLife from '../features/campus-life';
import CampusLifeDesign from '../features/campus-life/design';
import CampusPlaza from '../features/campus-life/plaza/CampusPlaza';
import Academic from '../features/academic';
import Schedule from '../features/academic/Schedule';
import { ToastProvider } from '../ui/Toast';
import { OnboardingGate } from './OnboardingGate';
import { Shell } from './Shell';

// Routing table: P3 owns this file. Add a route only for a feature folder that already exists.
export function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          {import.meta.env.VITE_CP_BETA === '1' && (
            <Route path="/design/*" element={<CampusLifeDesign />} />
          )}
          <Route element={<Shell />}>
            <Route path="/login" element={<Login />} />
            <Route element={<RequireAuth />}>
              <Route path="/onboarding" element={<Onboarding />} />
              <Route path="/admin/*" element={<Admin />} />
              <Route element={<OnboardingGate />}>
                <Route index element={<Home />} />
                {import.meta.env.VITE_CP_BETA === '1' && (
                  <Route path="academic" element={<Academic />} />
                )}
                {import.meta.env.VITE_CP_BETA === '1' && (
                  <Route path="academic/schedule" element={<Schedule />} />
                )}
                <Route path="guide/*" element={<Guide />} />
                <Route path="chat" element={<Chat />} />
                <Route path="activities/*" element={<Activities />} />
                <Route path="timetable" element={<Timetable />} />
                <Route path="profile/*" element={<Profile />} />
                <Route path="notifications" element={<Notifications />} />
                {import.meta.env.VITE_CP_BETA === '1' && (
                  <Route path="campus-life" element={<CampusLife />} />
                )}
                {import.meta.env.VITE_CP_BETA === '1' && (
                  <Route path="plaza" element={<CampusPlaza />} />
                )}
              </Route>
            </Route>
          </Route>
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}
