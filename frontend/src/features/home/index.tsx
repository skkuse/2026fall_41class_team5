// OWNER: P2  ·  Official home (CP_BETA off) as on develop; the beta dashboard lives in BetaHome.
import BetaHome from './BetaHome';
import BriefingList from './BriefingList';

export { sourceLabel } from './source';

export default function Home() {
  if (import.meta.env.VITE_CP_BETA === '1') return <BetaHome />;
  return <LegacyHome />;
}

function LegacyHome() {
  return (
    <section className="py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold text-brand">오늘, 놓치지 마세요</h1>
      </div>
      <BriefingList />
    </section>
  );
}
