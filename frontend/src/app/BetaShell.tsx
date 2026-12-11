import { Search, Send, User } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { components } from '../lib/api-types.gen';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { AvatarRenderer, type AvatarConfig } from '../features/campus-life/avatar/AvatarRenderer';
import { NotificationBell } from '../features/notifications';
import { useApi } from '../lib/useApi';
import { DemoBadge } from '../ui/DemoBadge';

type Tab = { to: string; label: string; icon: LucideIcon; end?: boolean };
const icon = 'inline-flex min-h-11 min-w-11 items-center justify-center text-brand hover:underline';

function AskBar() {
  const [question, setQuestion] = useState('');
  const navigate = useNavigate();
  return (
    <form
      role="search"
      className="flex min-h-12 w-full items-center gap-2 rounded-full border border-line bg-surface pl-4 pr-1 shadow-sm focus-within:border-brand"
      onSubmit={(e) => {
        e.preventDefault();
        const ask = question.trim();
        if (!ask) return;
        setQuestion('');
        navigate('/chat', { state: { ask } });
      }}
    >
      <Search size={18} className="shrink-0 text-muted" aria-hidden="true" />
      <input
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        maxLength={500}
        aria-label="Ask Campus에 질문"
        placeholder="Ask Campus에 물어보세요. 예) 이번 주에 뭐 해야 해?"
        className="min-w-0 flex-1 bg-transparent py-2 text-sm outline-none"
      />
      <button
        type="submit"
        aria-label="질문 보내기"
        disabled={!question.trim()}
        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand text-surface disabled:opacity-40"
      >
        <Send size={16} />
      </button>
    </form>
  );
}

function Me() {
  const { pathname } = useLocation();

  const social = useApi<{ avatarAppearance?: AvatarConfig }>('/social/profile');

  const profile = useApi<components['schemas']['Profile']>('/profile');

  const reloadSocial = social.reload;
  const reloadProfile = profile.reload;

  useEffect(() => {
    reloadSocial();
    reloadProfile();
  }, [pathname, reloadSocial, reloadProfile]);

  return (
    <NavLink
      to="/profile"
      className="flex min-h-14 items-center gap-3 rounded-2xl bg-surface/10 p-3 text-sm"
    >
      <span className="flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-full bg-surface">
        <AvatarRenderer config={social.data?.avatarAppearance ?? {}} label="내 아바타" size={30} />
      </span>
      <span className="min-w-0">
        <span className="block truncate font-semibold">
          {profile.data?.department || 'MY 프로필'}
        </span>
        {profile.data && (
          <span className="block text-xs text-surface/70">
            {profile.data.studentType === 'freshman' ? '신입생' : '재학생'}
          </span>
        )}
      </span>
    </NavLink>
  );
}

export function BetaShell({ tabs }: { tabs: Tab[] }) {
  const { pathname } = useLocation();
  const ask = pathname !== '/chat';
  return (
    <div className="min-h-screen bg-canvas text-ink lg:pl-60">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-60 flex-col overflow-y-auto bg-brand p-4 text-surface lg:flex">
        <div className="px-2 pb-6 pt-2">
          <p className="text-xl font-bold">Campus Pilot</p>
          <p className="text-xs text-sage">My campus life</p>
        </div>
        <nav aria-label="주요 메뉴" className="flex-1">
          {tabs.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `mb-1 flex min-h-12 items-center gap-3 rounded-xl px-4 text-sm font-medium ${isActive ? 'bg-sage text-brand' : 'text-surface/80 hover:bg-surface/10'}`
              }
            >
              <Icon size={19} />
              {label}
            </NavLink>
          ))}
        </nav>
        <Me />
      </aside>
      <header className="mx-auto flex max-w-[1448px] flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 lg:flex-nowrap lg:px-6">
        <span className="font-semibold text-brand lg:hidden">campus pilot</span>
        {ask && (
          <div className="order-last w-full lg:order-none lg:max-w-xl lg:flex-1">
            <AskBar />
          </div>
        )}
        <div className="ml-auto flex items-center gap-1 sm:gap-3">
          <DemoBadge />
          <NavLink to="/login" className={`${icon} text-xs text-muted underline`}>
            계정
          </NavLink>
          <NotificationBell />
          <NavLink to="/profile" aria-label="프로필" className={`${icon} lg:hidden`}>
            <User size={22} />
          </NavLink>
        </div>
      </header>
      <main className="mx-auto min-w-0 max-w-[1448px] px-4 pb-28 lg:px-6 lg:pb-8">
        <Outlet />
      </main>
      <nav
        aria-label="주요 메뉴"
        className="fixed inset-x-0 bottom-0 z-10 border-t border-line bg-surface lg:hidden"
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
