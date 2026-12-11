// OWNER: P6 · DG-2 MOCK admin screens (SDD 6.15, FR-ADM-01..07). Seeded data only; role=admin required by the API.
import { NavLink, Navigate, Route, Routes } from 'react-router-dom';
import Activities from './Activities';
import CrawlTargets from './CrawlTargets';
import GraduationRules from './GraduationRules';
import ReviewCases from './ReviewCases';

const tabs = [
  { to: 'crawl-targets', label: '수집 대상' },
  { to: 'review-cases', label: '답변 검토' },
  { to: 'activities', label: '활동 정보' },
  { to: 'graduation-rules', label: '졸업요건' },
];

export default function Admin() {
  return (
    <div className="space-y-3 py-2">
      <div role="note" className="rounded-xl border border-warn/40 bg-brand-soft p-3 text-sm">
        <strong className="text-warn">MOCK · 관리자</strong> · 시연용 가상 데이터예요. 실제
        수집·색인·보안 기능은 없어요.
      </div>
      <h1 className="text-lg font-semibold">관리자</h1>
      <nav aria-label="관리자 메뉴" className="flex flex-wrap gap-2">
        {tabs.map((t) => (
          <NavLink
            key={t.to}
            to={t.to}
            className={({ isActive }) =>
              `rounded-full border px-3 py-1 text-sm ${isActive ? 'border-brand bg-brand text-surface' : 'border-line text-muted'}`
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <Routes>
        <Route index element={<Navigate to="crawl-targets" replace />} />
        <Route path="crawl-targets" element={<CrawlTargets />} />
        <Route path="review-cases" element={<ReviewCases />} />
        <Route path="activities" element={<Activities />} />
        <Route path="graduation-rules" element={<GraduationRules />} />
      </Routes>
    </div>
  );
}
