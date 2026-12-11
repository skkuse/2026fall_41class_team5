import { useState } from 'react';
import {
  Bell,
  BookOpen,
  CalendarDays,
  Check,
  ChevronRight,
  Clock3,
  Compass,
  House,
  MapPin,
  Menu,
  Palette,
  Plus,
  Search,
  Settings2,
  Sparkles,
  UserRound,
  Users,
  X,
} from 'lucide-react';
import './design.css';
import './quality.css';

type Screen = 'home' | 'study' | 'friends' | 'profile' | 'avatar' | 'status' | 'sync';

const deadlines = [
  { title: '컴퓨터네트워크', detail: '프로그램 과제 제출', time: '오늘 23:59', tone: 'rose' },
  {
    title: '소프트웨어공학개론',
    detail: '팀 프로젝트 중간 보고서',
    time: '내일 18:00',
    tone: 'amber',
  },
  { title: '운영체제', detail: '기말고사', time: 'D-5 · 12/08', tone: 'sage' },
];
const classes = [
  { time: '13:30', end: '14:45', title: '운영체제', place: '제1공학관 313호', color: 'green' },
  {
    time: '15:00',
    end: '16:15',
    title: '소프트웨어공학개론',
    place: '제2공학관 410호',
    color: 'yellow',
  },
  { time: '16:30', end: '17:45', title: '컴퓨터네트워크', place: '제1공학관 201호', color: 'blue' },
];

type AvatarProfile = {
  skin: string;
  hair: string;
  outfit: string;
  style: string;
  glasses?: boolean;
  accessory?: string;
};
const avatarProfiles: Record<string, AvatarProfile> = {
  mint: { skin: '#e7b890', hair: '#263b35', outfit: '#285845', style: 'crop', accessory: 'leaf' },
  rose: { skin: '#f0c9ae', hair: '#7b3d39', outfit: '#b76765', style: 'bob', glasses: true },
  amber: {
    skin: '#c9825e',
    hair: '#e7b54e',
    outfit: '#b87925',
    style: 'curl',
    accessory: 'flower',
  },
  blue: {
    skin: '#9b604d',
    hair: '#1e2c42',
    outfit: '#3f7591',
    style: 'cap',
    glasses: true,
    accessory: 'star',
  },
};

function Avatar({
  variant = 'mint',
  size = 'md',
}: {
  variant?: string;
  size?: 'sm' | 'md' | 'lg';
}) {
  const profile = avatarProfiles[variant] ?? avatarProfiles.mint;
  return (
    <div className={`cl-avatar cl-avatar-${size} avatar-${variant}`} aria-label="합성 아바타">
      <span className={`avatar-hair hair-${profile.style}`} style={{ background: profile.hair }} />
      <span className="avatar-ear left" />
      <span className="avatar-ear right" />
      <span className="avatar-face" style={{ background: profile.skin }}>
        <span className="avatar-eye left" />
        <span className="avatar-eye right" />
        <span className="avatar-mouth" />
      </span>
      <span className="avatar-body" style={{ background: profile.outfit }} />
      {profile.glasses && <span className="avatar-glasses" />}
      {profile.accessory && <span className={`avatar-accessory accessory-${profile.accessory}`} />}
    </div>
  );
}

function CampusIllustration({ compact = false }: { compact?: boolean }) {
  return (
    <svg
      className={compact ? 'campus-illustration compact' : 'campus-illustration'}
      viewBox="0 0 420 180"
      role="img"
      aria-label="은행나무와 전통 기와지붕이 있는 캠퍼스 일러스트"
    >
      <defs>
        <linearGradient id="campus-sky" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#dfe9c5" />
          <stop offset="1" stopColor="#a9c99e" />
        </linearGradient>
        <linearGradient id="campus-roof" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#31594b" />
          <stop offset="1" stopColor="#1d3e35" />
        </linearGradient>
      </defs>
      <rect width="420" height="180" rx="18" fill="url(#campus-sky)" />
      <path d="M0 144 C100 116 190 132 260 116S360 106 420 126V180H0Z" fill="#8cb47e" />
      <path
        d="M0 162 C120 135 270 151 420 132"
        stroke="#edf0d8"
        strokeWidth="13"
        fill="none"
        opacity=".85"
      />
      <g transform="translate(105 40)">
        <path d="M0 54h206v55H0z" fill="#ead7b4" />
        <path d="M-14 54 103 4 220 54Z" fill="url(#campus-roof)" />
        <path d="m-3 48 106-37 106 37" fill="none" stroke="#d4bf93" strokeWidth="4" />
        <path d="M13 32 103 1l90 31" fill="none" stroke="#183a32" strokeWidth="5" />
        <path
          d="M24 63v46M59 63v46M95 63v46M131 63v46M167 63v46"
          stroke="#b08f67"
          strokeWidth="5"
        />
        <path d="M84 109V81h39v28" fill="#8d604c" />
        <path d="M78 82h51" stroke="#59463b" strokeWidth="5" />
      </g>
      <g fill="#557d4d">
        <circle cx="65" cy="98" r="28" />
        <circle cx="50" cy="113" r="22" />
        <circle cx="355" cy="92" r="30" />
        <circle cx="382" cy="111" r="22" />
      </g>
      <g fill="#d8c36e">
        <circle cx="43" cy="80" r="5" />
        <circle cx="80" cy="84" r="4" />
        <circle cx="342" cy="70" r="5" />
        <circle cx="373" cy="81" r="4" />
        <circle cx="397" cy="95" r="4" />
      </g>
    </svg>
  );
}

function Mascot() {
  return (
    <div className="cl-mascot" aria-label="Campus Life AI 로봇 마스코트">
      <span className="mascot-antenna" />
      <span className="mascot-head">
        <i />
        <i />
        <b />
      </span>
      <span className="mascot-ear left" />
      <span className="mascot-ear right" />
      <span className="mascot-body">
        <i />
        <i />
      </span>
    </div>
  );
}

function DemoPill() {
  return <span className="cl-demo">디자인 시안 · 합성 데이터</span>;
}

export default function CampusLifeDesign() {
  const [screen, setScreen] = useState<Screen>(() => {
    const requested = new URLSearchParams(window.location.search).get('screen') as Screen | null;
    return requested &&
      ['home', 'study', 'friends', 'profile', 'avatar', 'status', 'sync'].includes(requested)
      ? requested
      : 'home';
  });
  const [campus, setCampus] = useState<'자연과학' | '인문사회'>('자연과학');
  const [status, setStatus] = useState('과제 하는 중');
  const [toast, setToast] = useState('');

  if (window.location.pathname.includes('/design/world/')) {
    const campus = window.location.pathname.includes('humanities') ? '인문사회' : '자연과학';
    return <WorldSlot campus={campus} />;
  }

  const go = (next: Screen) => setScreen(next);
  const notify = (message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(''), 2200);
  };

  return (
    <div className="campus-design">
      <aside className="cl-sidebar">
        <div className="cl-brand">
          <span className="cl-brand-mark">✦</span>
          <span>
            <strong>Campus Life</strong>
            <small>campus pilot</small>
          </span>
        </div>
        <DemoPill />
        <nav aria-label="디자인 시안 메뉴">
          <NavItem
            icon={<House size={18} />}
            label="Campus Life"
            active={screen === 'home'}
            onClick={() => go('home')}
          />
          <NavItem
            icon={<CalendarDays size={18} />}
            label="학업 관리"
            active={screen === 'study'}
            onClick={() => go('study')}
          />
          <NavItem
            icon={<Compass size={18} />}
            label="Campus World"
            onClick={() => notify('캠퍼스 월드 시안 슬롯입니다')}
          />
          <NavItem
            icon={<Users size={18} />}
            label="친구 활동"
            active={screen === 'friends'}
            onClick={() => go('friends')}
          />
          <NavItem
            icon={<Palette size={18} />}
            label="아바타 꾸미기"
            active={screen === 'avatar'}
            onClick={() => go('avatar')}
          />
          <NavItem
            icon={<Settings2 size={18} />}
            label="연동 설정"
            active={screen === 'sync'}
            onClick={() => go('sync')}
          />
        </nav>
        <div className="cl-sidebar-user">
          <Avatar size="sm" />
          <div>
            <strong>민준</strong>
            <small>소프트웨어학과 · 3학년</small>
          </div>
          <ChevronRight size={16} />
        </div>
      </aside>

      <main className="cl-main">
        <header className="cl-topbar">
          <button className="cl-mobile-menu" aria-label="메뉴">
            <Menu size={21} />
          </button>
          <div className="cl-search">
            <Search size={17} />
            <span>AI에게 물어보세요. 예) 이번 주에 뭐 해야 해?</span>
            <kbd>⌘ K</kbd>
          </div>
          <button className="cl-icon-button" aria-label="알림">
            <Bell size={19} />
            <i />
          </button>
          <button className="cl-avatar-button" onClick={() => go('profile')} aria-label="프로필">
            <Avatar size="sm" />
          </button>
        </header>
        <div className="cl-content">
          <div className="cl-page-head">
            <div>
              <p className="cl-eyebrow">2026년 12월 3일 · 목요일 · 12주차</p>
              <h1>{screen === 'home' ? '오늘도 좋은 하루예요' : screenTitle(screen)}</h1>
              <p className="cl-subtitle">민준님의 캠퍼스 생활을 한눈에 살펴보세요.</p>
            </div>
            <DemoPill />
          </div>
          {screen === 'home' && <HomeScreen onNavigate={go} onNotify={notify} />}
          {screen === 'study' && <StudyScreen onNotify={notify} />}
          {screen === 'friends' && (
            <FriendsScreen onNavigate={go} campus={campus} setCampus={setCampus} />
          )}
          {screen === 'profile' && (
            <ProfileScreen status={status} onNavigate={go} onNotify={notify} />
          )}
          {screen === 'avatar' && <AvatarScreen onNotify={notify} />}
          {screen === 'status' && (
            <StatusScreen status={status} setStatus={setStatus} onNotify={notify} />
          )}
          {screen === 'sync' && <SyncScreen onNotify={notify} />}
        </div>
        <nav className="cl-bottom-nav" aria-label="캠퍼스 라이프">
          <BottomItem
            icon={<House size={19} />}
            label="홈"
            active={screen === 'home'}
            onClick={() => go('home')}
          />
          <BottomItem
            icon={<CalendarDays size={19} />}
            label="학업"
            active={screen === 'study'}
            onClick={() => go('study')}
          />
          <BottomItem
            icon={<Sparkles size={19} />}
            label="AI 비서"
            onClick={() => notify('AI 비서 시안입니다')}
          />
          <BottomItem
            icon={<Compass size={19} />}
            label="캠퍼스 월드"
            onClick={() => notify('캠퍼스 월드 시안 슬롯입니다')}
          />
          <BottomItem
            icon={<UserRound size={19} />}
            label="MY"
            active={['profile', 'avatar', 'status', 'sync'].includes(screen)}
            onClick={() => go('profile')}
          />
        </nav>
        {toast && (
          <div className="cl-toast" role="status">
            <Check size={16} />
            {toast}
          </div>
        )}
      </main>
    </div>
  );
}

function WorldSlot({ campus }: { campus: string }) {
  return (
    <div className="campus-design cl-world-slot">
      <div className="cl-world-slot-card">
        <Compass size={34} />
        <DemoPill />
        <h1>{campus}캠퍼스 Campus World</h1>
        <p>캠퍼스 월드 지도 시안 슬롯입니다.</p>
        <p className="cl-help">
          Campus World 담당 워커의 원본 SVG 지도가 연결되면 이 영역에 표시됩니다.
        </p>
        <div>
          <a href="/design">Campus Life로 돌아가기</a>
          <a href={`/design/world/${campus === '자연과학' ? 'humanities' : 'natural'}`}>
            {campus === '자연과학' ? '인문사회' : '자연과학'} 시안 보기
          </a>
        </div>
      </div>
    </div>
  );
}

function screenTitle(screen: Screen) {
  return (
    (
      {
        study: '학업 관리',
        friends: '친구와 캠퍼스 생활',
        profile: '내 프로필',
        avatar: '나만의 아바타',
        status: '상태 공유',
        sync: 'iCampus 연결',
      } as Record<string, string>
    )[screen] ?? 'Campus Life'
  );
}
function NavItem({
  icon,
  label,
  active,
  onClick,
}: {
  icon: React.ReactNode;
  label: string;
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button className={`cl-nav-item ${active ? 'active' : ''}`} onClick={onClick}>
      {icon}
      <span>{label}</span>
      {active && <i />}
    </button>
  );
}
function BottomItem({
  icon,
  label,
  active,
  onClick,
}: {
  icon: React.ReactNode;
  label: string;
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button className={active ? 'active' : ''} onClick={onClick}>
      {icon}
      <span>{label}</span>
    </button>
  );
}

function HomeScreen({
  onNavigate,
  onNotify,
}: {
  onNavigate: (screen: Screen) => void;
  onNotify: (message: string) => void;
}) {
  return (
    <div className="cl-dashboard">
      <section className="cl-hero">
        <div>
          <span className="cl-hero-kicker">
            <Sparkles size={15} /> 오늘의 AI 브리핑 <b>Beta</b>
          </span>
          <h2>
            오늘은 제출해야 할 과제가
            <br />
            <em>2개</em> 있어요.
          </h2>
          <p>운영체제 기말고사까지 D-5, 이번 주는 네트워크 PA도 마무리해요.</p>
          <div className="cl-hero-actions">
            <button onClick={() => onNavigate('study')}>
              과제 2개 <ChevronRight size={15} />
            </button>
            <button onClick={() => onNotify('브리핑 전체 요약을 준비하고 있어요')}>
              전체 요약 보기 <ChevronRight size={15} />
            </button>
          </div>
        </div>
        <div className="cl-hero-art">
          <CampusIllustration compact />
          <Mascot />
        </div>
      </section>
      <section className="cl-stat-grid">
        <Stat label="오늘 마감" value="2건" tone="rose" icon={<Check size={19} />} />
        <Stat label="이번 주 과제" value="4건" icon={<BookOpen size={19} />} />
        <Stat label="다가오는 시험" value="D-5" icon={<Clock3 size={19} />} />
        <Stat label="이번 주 일정" value="7건" icon={<CalendarDays size={19} />} />
      </section>
      <div className="cl-two-col">
        <section className="cl-panel">
          <PanelHead title="다가오는 마감" action="전체 보기" onClick={() => onNavigate('study')} />
          {deadlines.map((item) => (
            <div className="cl-deadline" key={item.title}>
              <span className={`cl-deadline-icon ${item.tone}`}>
                <BookOpen size={17} />
              </span>
              <div>
                <strong>{item.title}</strong>
                <p>{item.detail}</p>
              </div>
              <b className={item.tone}>{item.time}</b>
              <ChevronRight size={16} />
            </div>
          ))}
        </section>
        <section className="cl-panel">
          <PanelHead
            title="오늘의 시간표"
            action="전체 시간표"
            onClick={() => onNavigate('study')}
          />
          {classes.map((item) => (
            <div className="cl-class" key={item.title}>
              <span className={`cl-class-line ${item.color}`} />
              <time>
                {item.time}
                <small>{item.end}</small>
              </time>
              <div>
                <strong>{item.title}</strong>
                <p>
                  <MapPin size={13} />
                  {item.place}
                </p>
              </div>
            </div>
          ))}
        </section>
      </div>
      <div className="cl-two-col">
        <section className="cl-panel cl-calendar">
          <PanelHead title="나의 학업 캘린더" action="12월" onClick={() => onNavigate('study')} />
          <div className="cl-month">
            <button aria-label="이전 달">‹</button>
            <strong>2026년 12월</strong>
            <button aria-label="다음 달">›</button>
          </div>
          <div className="cl-week">
            {['일', '월', '화', '수', '목', '금', '토'].map((day) => (
              <span key={day}>{day}</span>
            ))}
          </div>
          <div className="cl-dates">
            {['29', '30', '1', '2', '3', '4', '5'].map((date, i) => (
              <span className={date === '3' ? 'today' : ''} key={date}>
                {date}
                <i className={i > 1 ? 'dot' : ''} />
              </span>
            ))}
          </div>
        </section>
        <section
          className="cl-panel cl-world-card"
          onClick={() => onNotify('Campus World 자연과학 시안 슬롯입니다')}
        >
          <PanelHead title="Campus World" action="열어보기" />
          <div className="cl-mini-map">
            <CampusIllustration compact />
            <span className="map-pin">48</span>
            <div className="map-speech">
              <strong>지우</strong>
              <br />
              삼성학술정보관에서
              <br />
              과제 하는 중 📚
            </div>
          </div>
        </section>
      </div>
      <section className="cl-panel cl-friends-strip">
        <PanelHead
          title="친구들의 캠퍼스 생활"
          action="전체 보기"
          onClick={() => onNavigate('friends')}
        />
        <div className="cl-friend-row">
          {['민준', '지우', '서연', '현우'].map((name, i) => (
            <button key={name} onClick={() => onNavigate('friends')}>
              <Avatar variant={['mint', 'rose', 'amber', 'blue'][i]} size="md" />
              <strong>{name}</strong>
              <small>{['수업 중', '과제 중', '카페 ☕', '축구 ⚽'][i]}</small>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
function Stat({
  label,
  value,
  icon,
  tone,
}: {
  label: string;
  value: string;
  icon: React.ReactNode;
  tone?: string;
}) {
  return (
    <div className={`cl-stat ${tone ?? ''}`}>
      <span>{icon}</span>
      <small>{label}</small>
      <strong>{value}</strong>
    </div>
  );
}
function PanelHead({
  title,
  action,
  onClick,
}: {
  title: string;
  action?: string;
  onClick?: () => void;
}) {
  return (
    <div className="cl-panel-head">
      <h3>{title}</h3>
      {action && (
        <button onClick={onClick}>
          {action}
          <ChevronRight size={15} />
        </button>
      )}
    </div>
  );
}

function StudyScreen({ onNotify }: { onNotify: (message: string) => void }) {
  const [view, setView] = useState('주간');
  return (
    <div className="cl-study">
      <section className="cl-sync-banner">
        <div>
          <span className="cl-local-source">
            <CalendarDays size={16} /> 합성 데모 데이터
          </span>
          <h2>학업 현황을 한곳에서 관리해요</h2>
          <p>
            iCampus 자동 동기화는 제공하지 않아요. 일정은 연동 설정에서 사용자 제공 .ics 파일만
            가져올 수 있어요.
          </p>
        </div>
        <button onClick={() => onNotify('연동 설정에서 사용자 제공 .ics 파일을 가져올 수 있어요')}>
          <CalendarDays size={17} /> .ics 가져오기 안내
        </button>
      </section>
      <div className="cl-study-toolbar">
        <div className="cl-segmented">
          {['주간', '월간'].map((item) => (
            <button
              className={view === item ? 'active' : ''}
              onClick={() => setView(item)}
              key={item}
            >
              {item} 캘린더
            </button>
          ))}
        </div>
        <button
          className="cl-outline-button"
          onClick={() => onNotify('새 할 일을 추가할 수 있어요')}
        >
          <Plus size={16} /> 할 일 추가
        </button>
      </div>
      <div className="cl-study-grid">
        <section className="cl-panel">
          <PanelHead title={`${view} 일정`} action="2026년 12월" />
          <div className="cl-schedule-list">
            {classes.map((item) => (
              <div className="cl-schedule-item" key={item.title}>
                <time>
                  {item.time}
                  <small>{item.end}</small>
                </time>
                <span className={`cl-class-line ${item.color}`} />
                <div>
                  <strong>{item.title}</strong>
                  <p>{item.place}</p>
                  <span className="cl-tag">수업</span>
                </div>
              </div>
            ))}
            <div className="cl-schedule-item todo">
              <time>18:00</time>
              <span className="cl-class-line purple" />
              <div>
                <strong>팀 프로젝트 중간 보고서</strong>
                <p>소프트웨어공학개론 · 제출</p>
                <span className="cl-tag rose">마감 임박</span>
              </div>
            </div>
          </div>
        </section>
        <section className="cl-panel">
          <PanelHead title="과목별 현황" action="전체 과목" />
          {['운영체제', '컴퓨터네트워크', '소프트웨어공학개론'].map((course, i) => (
            <div className="cl-course" key={course}>
              <div>
                <strong>{course}</strong>
                <span>{['3 / 4 완료', '2 / 4 완료', '1 / 3 완료'][i]}</span>
              </div>
              <div className="cl-progress">
                <i style={{ width: `${[75, 50, 33][i]}%` }} />
              </div>
              <small>{['기말고사 D-5', 'PA2 오늘 23:59', '중간보고서 내일'][i]}</small>
            </div>
          ))}
          <div className="cl-notice">
            <Bell size={16} />
            <div>
              <strong>새 공지 2건</strong>
              <p>컴퓨터네트워크 · 보강 일정 안내</p>
            </div>
            <ChevronRight size={16} />
          </div>
        </section>
      </div>
      <section className="cl-panel cl-todos">
        <PanelHead title="나의 할 일" action="완료한 항목 포함" />
        {[
          'PA2 신뢰적 전송 구현 및 보고서',
          '팀 프로젝트 회의록 정리',
          '운영체제 기말 범위 확인',
        ].map((todo, i) => (
          <label key={todo}>
            <input type="checkbox" defaultChecked={i === 2} />
            <span>{todo}</span>
            <small>{i === 0 ? '오늘' : i === 1 ? '내일' : '12/08'}</small>
          </label>
        ))}
      </section>
    </div>
  );
}

function FriendsScreen({
  onNavigate,
  campus,
  setCampus,
}: {
  onNavigate: (screen: Screen) => void;
  campus: string;
  setCampus: (value: '자연과학' | '인문사회') => void;
}) {
  return (
    <div className="cl-friends">
      <section className="cl-campus-select">
        <div>
          <span className="cl-eyebrow">내 주변 친구 보기</span>
          <h2>어디에서 만날까요?</h2>
          <p>친구가 공유한 상태와 장소를 확인해요.</p>
        </div>
        <div className="cl-segmented">
          {(['자연과학', '인문사회'] as const).map((item) => (
            <button
              className={campus === item ? 'active' : ''}
              onClick={() => setCampus(item)}
              key={item}
            >
              {item} 캠퍼스
            </button>
          ))}
        </div>
      </section>
      <div className="cl-building-grid">
        <button className="cl-building-card selected">
          <span className="building-glyph">⌂</span>
          <strong>제2공학관</strong>
          <small>친구 2명 · 과제 중</small>
          <ChevronRight size={17} />
        </button>
        <button className="cl-building-card">
          <span className="building-glyph">▣</span>
          <strong>삼성학술정보관</strong>
          <small>친구 1명 · 조용한 시간</small>
          <ChevronRight size={17} />
        </button>
        <button className="cl-building-card">
          <span className="building-glyph">☕</span>
          <strong>학생회관</strong>
          <small>친구 3명 · 밥약 가능</small>
          <ChevronRight size={17} />
        </button>
      </div>
      <section className="cl-panel">
        <PanelHead
          title={`${campus}캠퍼스 친구 활동`}
          action="상태 공유"
          onClick={() => onNavigate('status')}
        />
        {[
          ['민준', '제2공학관', '과제 하는 중', 'mint'],
          ['지우', '삼성학술정보관', '실험 보고서 쓰는 중', 'rose'],
          ['서연', '학생회관 카페', '커피 마시는 중', 'amber'],
          ['현우', '대운동장', '축구 하러 갈 사람?', 'blue'],
        ].map(([name, place, state, variant]) => (
          <button className="cl-friend-list" key={name} onClick={() => onNavigate('profile')}>
            <Avatar variant={variant} size="md" />
            <span>
              <strong>{name}</strong>
              <small>
                <MapPin size={13} />
                {place}
              </small>
            </span>
            <b>{state}</b>
            <ChevronRight size={16} />
          </button>
        ))}
      </section>
    </div>
  );
}

function ProfileScreen({
  status,
  onNavigate,
  onNotify,
}: {
  status: string;
  onNavigate: (screen: Screen) => void;
  onNotify: (message: string) => void;
}) {
  return (
    <div className="cl-profile">
      <section className="cl-profile-card">
        <div className="profile-banner" />
        <div className="profile-inner">
          <Avatar size="lg" />
          <div>
            <span className="cl-online">직접 입력한 상태 · 18분 전 갱신</span>
            <h2>민준</h2>
            <p>소프트웨어학과 · 3학년</p>
          </div>
          <button className="cl-outline-button" onClick={() => onNavigate('avatar')}>
            <Palette size={16} /> 아바타 꾸미기
          </button>
        </div>
      </section>
      <section className="cl-profile-grid">
        <div className="cl-panel">
          <PanelHead title="현재 상태" action="편집" onClick={() => onNavigate('status')} />
          <div className="current-status">
            <span>💻</span>
            <div>
              <strong>{status}</strong>
              <p>제2공학관 · 18분 전</p>
            </div>
            <ChevronRight size={17} />
          </div>
        </div>
        <div className="cl-panel">
          <PanelHead title="친구 관계" />
          <div className="profile-stat">
            <strong>12</strong>
            <span>친구</span>
            <strong>3</strong>
            <span>같은 건물</span>
          </div>
          <button className="cl-text-button" onClick={() => onNotify('친구 목록을 열었어요')}>
            친구 목록 보기 <ChevronRight size={15} />
          </button>
        </div>
      </section>
      <section className="cl-panel">
        <PanelHead title="공개 범위" />
        <div className="privacy-row">
          <span>
            <Users size={18} /> 친구에게만 상태 공개
          </span>
          <button className="cl-switch active" aria-label="공개 범위 켜짐">
            <i />
          </button>
        </div>
        <p className="cl-help">개인정보 보호를 위해 실명·연락처는 공유하지 않아요.</p>
      </section>
    </div>
  );
}

function AvatarScreen({ onNotify }: { onNotify: (message: string) => void }) {
  const [tab, setTab] = useState('헤어');
  const [variant, setVariant] = useState('mint');
  return (
    <div className="cl-avatar-editor">
      <section className="cl-avatar-stage">
        <div className="stage-stars">✦ ✧</div>
        <Avatar size="lg" variant={variant} />
        <span className="stage-label">민준의 아바타</span>
        <p>친구 카드와 같은 아바타 렌더러를 사용해요.</p>
      </section>
      <section className="cl-panel cl-customize">
        <div className="cl-editor-tabs">
          {['헤어', '피부', '의상', '안경'].map((item) => (
            <button
              className={tab === item ? 'active' : ''}
              onClick={() => setTab(item)}
              key={item}
            >
              {item}
            </button>
          ))}
        </div>
        <h3>{tab} 스타일</h3>
        <div className="style-options">
          {(['mint', 'rose', 'amber', 'blue'] as const).map((item, i) => (
            <button
              className={variant === item ? 'selected' : ''}
              onClick={() => setVariant(item)}
              key={item}
            >
              <Avatar variant={item} size="sm" />
              {['단정한 민트', '단발 로즈', '곱슬 앰버', '캡 블루'][i]}
              {variant === item && <Check size={14} />}
            </button>
          ))}
        </div>
        <button
          className="cl-primary-button"
          onClick={() => onNotify('아바타 디자인을 저장했어요')}
        >
          저장하기 <Check size={16} />
        </button>
      </section>
    </div>
  );
}

function StatusScreen({
  status,
  setStatus,
  onNotify,
}: {
  status: string;
  setStatus: (value: string) => void;
  onNotify: (message: string) => void;
}) {
  const presets = ['과제 하는 중', '수업 듣는 중', '카페에서 쉬는 중', '밥 먹으러 갈 사람?'];
  return (
    <div className="cl-status-editor">
      <section className="cl-panel">
        <div className="status-preview">
          <Avatar size="md" />
          <div className="status-bubble">
            <strong>{status}</strong>
            <small>제2공학관 · 지금</small>
          </div>
        </div>
        <h3>지금 내 상태는?</h3>
        <div className="status-presets">
          {presets.map((preset) => (
            <button
              className={status === preset ? 'selected' : ''}
              onClick={() => setStatus(preset)}
              key={preset}
            >
              {preset}
              {status === preset && <Check size={15} />}
            </button>
          ))}
        </div>
        <label className="cl-field">
          직접 입력
          <input value={status} onChange={(e) => setStatus(e.target.value)} maxLength={30} />
        </label>
        <div className="cl-field">
          <span>장소</span>
          <button className="select-field">
            <MapPin size={16} /> 제2공학관 <ChevronRight size={15} />
          </button>
        </div>
        <div className="cl-field">
          <span>공개 범위</span>
          <button className="select-field">
            <Users size={16} /> 친구에게만 <ChevronRight size={15} />
          </button>
        </div>
        <button
          className="cl-primary-button"
          onClick={() => onNotify('상태를 친구에게 공유했어요')}
        >
          상태 공유하기 <Sparkles size={16} />
        </button>
        <button
          className="cl-delete-button"
          onClick={() => {
            setStatus('');
            onNotify('공유 상태를 삭제했어요');
          }}
        >
          <X size={15} /> 공유 상태 삭제
        </button>
      </section>
    </div>
  );
}

function SyncScreen({ onNotify }: { onNotify: (message: string) => void }) {
  return (
    <div className="cl-sync-page">
      <section className="cl-panel sync-hero">
        <div className="sync-orbit">
          <CalendarDays size={30} />
        </div>
        <span className="cl-local-source">
          <CalendarDays size={16} /> 사용자 파일만 지원
        </span>
        <h2>iCampus 일정 가져오기</h2>
        <p>
          iCampus에서 직접 내려받은 .ics 파일만 가져올 수 있어요. 자동 로그인·자동 동기화는 차단되어
          있습니다.
        </p>
        <label className="cl-file-button">
          .ics 파일 선택
          <input
            type="file"
            accept=".ics,text/calendar"
            onChange={() => onNotify('선택한 .ics 파일은 로컬 베타에서만 사용돼요')}
          />
        </label>
      </section>
      <section className="cl-panel sync-list">
        <PanelHead
          title="가져온 일정"
          action="전체 삭제"
          onClick={() => onNotify('가져온 일정 삭제 확인이 필요해요')}
        />
        <div className="sync-row">
          <span>
            <CalendarDays size={16} />
          </span>
          <div>
            <strong>사용자 제공 .ics</strong>
            <small>이 화면은 데모 데이터로 표시 중</small>
          </div>
          <b>로컬</b>
        </div>
      </section>
      <p className="cl-help sync-note">
        실제 iCampus 계정 연결은 제공하지 않아요. 파일을 업로드하지 않으면 어떤 학사 데이터도
        자동으로 가져오지 않습니다.
      </p>
    </div>
  );
}
