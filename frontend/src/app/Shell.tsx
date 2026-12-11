import {
  BookOpen,
  CalendarDays,
  House,
  MessageCircle,
  Orbit,
  User,
  Sparkles,
  Users,
  GraduationCap,
} from 'lucide-react';
import { NavLink, Outlet } from 'react-router-dom';
import { NotificationBell } from '../features/notifications';
import { DemoBadge } from '../ui/DemoBadge';
import { BetaShell } from './BetaShell';

// SDD 4.1.1: bottom tab bar with 5 tabs. Profile lives in the header.
export const tabs = [
  { to: '/', label: '홈', icon: House, end: true },
  { to: '/guide', label: '가이드', icon: BookOpen },
  { to: '/chat', label: '채팅', icon: MessageCircle },
  { to: '/activities', label: '활동', icon: Orbit },
  { to: '/timetable', label: '시간표', icon: CalendarDays },
];

const betaTabs: (typeof tabs)[number][] = [
  { to: '/', label: '홈', icon: House, end: true },
  { to: '/academic', label: '학업', icon: GraduationCap },
  { to: '/chat', label: 'AI', icon: Sparkles },
  { to: '/plaza', label: '광장', icon: Users },
  { to: '/profile', label: 'MY', icon: User },
];

export function Shell() {
  if (import.meta.env.VITE_CP_BETA === '1') return <BetaShell tabs={betaTabs} />;
  return (
    <div className="mx-auto flex min-h-screen max-w-3xl flex-col">
      <header className="flex items-center justify-between px-4 py-3">
        <span className="font-semibold text-brand">campus pilot</span>
        <div className="flex items-center gap-3">
          <DemoBadge />
          <NavLink
            to="/login"
            className="inline-flex min-h-11 min-w-11 items-center justify-center px-2 text-xs text-muted underline"
          >
            계정
          </NavLink>
          <NotificationBell />
          <NavLink
            to="/profile"
            aria-label="프로필"
            className="inline-flex min-h-11 min-w-11 items-center justify-center text-brand"
          >
            <User size={22} />
          </NavLink>
        </div>
      </header>
      <main className="flex-1 px-4 pb-24">
        <Outlet />
      </main>
      <nav
        aria-label="주요 메뉴"
        className="fixed inset-x-0 bottom-0 z-10 border-t border-line bg-surface"
      >
        <ul className="mx-auto flex max-w-3xl">
          {tabs.map(({ to, label, icon: Icon, end }) => (
            <li key={to} className="flex-1">
              <NavLink
                to={to}
                end={end}
                className={({ isActive }) =>
                  `flex min-h-11 flex-col items-center gap-1 py-2 text-xs ${isActive ? 'text-brand' : 'text-muted'}`
                }
              >
                <Icon size={22} />
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
