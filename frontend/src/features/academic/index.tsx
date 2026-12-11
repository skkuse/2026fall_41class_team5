import { Link } from 'react-router-dom';
import { Bell, BookOpen, CalendarDays, CalendarRange, GraduationCap, Search } from 'lucide-react';
import { Card } from '../../ui/Card';

const links = [
  {
    to: '/academic/schedule',
    label: '일정',
    text: '과제·시험 마감을 월간 달력으로 보고 iCampus 파일을 가져와요.',
    icon: CalendarRange,
  },
  {
    to: '/timetable',
    label: '시간표',
    text: '이번 주 수업과 저장한 계획을 확인해요.',
    icon: CalendarDays,
  },
  {
    to: '/timetable',
    label: '강의 탐색',
    text: '강의 검색과 강의평을 시간표에서 이어서 볼 수 있어요.',
    icon: Search,
  },
  {
    to: '/profile',
    label: '학업 정보',
    text: '프로필의 관심사와 목표를 관리해요.',
    icon: GraduationCap,
  },
  {
    to: '/guide',
    label: '가이드',
    text: '학사 가이드 카드와 내 체크리스트를 확인해요.',
    icon: BookOpen,
  },
  {
    to: '/notifications',
    label: '알림',
    text: '마감 알림과 알림 설정을 확인해요.',
    icon: Bell,
  },
];

export default function Academic() {
  return (
    <section className="mx-auto max-w-4xl space-y-6 py-4 lg:py-8">
      <header>
        <p className="text-sm text-muted">학업 허브</p>
        <h1 className="mt-1 text-3xl font-semibold text-brand">학업을 한곳에서</h1>
        <p className="mt-2 max-w-xl text-sm text-muted">
          시간표와 강의 탐색을 먼저 확인하고, 공식 정보가 있는 영역만 안내해요.
        </p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {links.map(({ to, label, text, icon: Icon }) => (
          <Link key={label} to={to} className="group min-w-0">
            <Card className="h-full transition group-hover:border-brand/50">
              <Icon size={22} className="text-accent" />
              <h2 className="mt-5 font-semibold text-brand">{label}</h2>
              <p className="mt-2 text-sm leading-6 text-muted">{text}</p>
              <span className="mt-4 inline-block text-sm font-medium text-brand">열어보기 →</span>
            </Card>
          </Link>
        ))}
      </div>
      <p className="rounded-xl border border-line bg-brand-soft p-4 text-sm text-muted">
        졸업요건은 공식 근거가 확인된 뒤 연결할 예정이에요. 추정한 규칙은 안내하지 않습니다.
      </p>
    </section>
  );
}
