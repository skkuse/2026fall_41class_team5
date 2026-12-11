import { useEffect, useRef, useState } from 'react';
import { AvatarFigure, type AvatarConfig } from '../avatar/AvatarRenderer';
import { CAMPUSES, type CampusId } from './campusScenes';
import './plaza.css';

export type Resident = {
  id: string;
  name: string;
  appearance?: AvatarConfig;
  status?: string;
  age?: string;
  me?: boolean;
  /** Place the person checked in to; absent when they did not share one. */
  placeId?: string | null;
};

const clip = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

function Person({ resident, spot }: { resident: Resident; spot: [number, number] }) {
  const [x, y] = spot;
  const text = resident.status ? clip(resident.status, 12) : '';
  const bubble = Math.max(60, text.length * 14 + 22);
  const name = clip(resident.name, 7);
  const chip = name.length * 12 + 20;
  return (
    <g transform={`translate(${x} ${y}) scale(1.2)`}>
      <ellipse className={resident.me ? 'pz-halo' : 'pz-shadow'} cx="0" cy="0" rx="28" ry="12" />
      <g transform="translate(-32 -74) scale(0.64)">
        <AvatarFigure config={resident.appearance} />
      </g>
      {text && (
        <g transform="translate(0 -84)">
          <rect className="pz-bubble" x={-bubble / 2} y="-25" width={bubble} height="26" rx="13" />
          <path className="pz-bubble-tail" d="M-6 0 0 8 6 0Z" />
          <text className="pz-bubble-text" y="-7" textAnchor="middle">
            {text}
          </text>
        </g>
      )}
      <rect className="pz-chip" x={-chip / 2} y="6" width={chip} height="20" rx="10" />
      <text className="pz-chip-text" y="20" textAnchor="middle">
        {name}
      </text>
    </g>
  );
}

export function IsometricCampus({
  campus,
  residents,
}: {
  campus: CampusId;
  residents: Resident[];
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState(false);
  const { label, viewBox, spots, Scene } = CAMPUSES[campus];
  useEffect(() => {
    // On narrow screens start where "me" stands; the map scrolls sideways.
    const node = scroller.current;
    if (!node) return;
    const [left, , width] = viewBox.split(' ').map(Number);
    node.scrollLeft = ((spots[0][0] - left) / width) * node.scrollWidth - node.clientWidth / 2;
  }, [campus, viewBox, spots, fit]);
  const placed = residents.slice(0, spots.length).map((r, i) => ({ r, spot: spots[i] }));
  // Draw back to front.
  placed.sort((a, b) => a.spot[1] - b.spot[1]);
  return (
    <figure className="pz-frame">
      <div className="flex justify-end p-2 md:hidden">
        <button
          type="button"
          aria-pressed={fit}
          onClick={() => setFit(!fit)}
          className="min-h-11 rounded-full bg-surface px-4 text-sm text-brand"
        >
          {fit ? '크게 보기' : '캠퍼스 전체 보기'}
        </button>
      </div>
      <div ref={scroller} className="overflow-x-auto" tabIndex={0} aria-label="광장 지도 좌우 이동">
        <svg
          viewBox={viewBox}
          className={`block h-auto w-full ${fit ? '' : 'min-w-[760px]'}`}
          role="img"
          aria-label={`${label}를 단순화해 직접 그린 지도. 아바타 ${placed.length}명. 같은 내용은 목록 보기에서 확인할 수 있어요.`}
        >
          <Scene />
          {placed.map(({ r, spot }) => (
            <Person key={r.id} resident={r} spot={spot} />
          ))}
        </svg>
      </div>
      <figcaption className="px-3 pb-2 text-xs text-muted">
        {label} 배치를 단순화해 직접 그린 그림이에요(축척 아님). 아바타 자리는 시연용 배치 좌표이며
        실제 위치나 접속 상태가 아니에요.
        {residents.length > spots.length &&
          ` 그림에는 ${spots.length}명까지, 나머지는 목록에서 볼 수 있어요.`}
      </figcaption>
    </figure>
  );
}
