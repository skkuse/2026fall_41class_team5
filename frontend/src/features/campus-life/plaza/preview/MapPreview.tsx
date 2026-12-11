import {
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react';
import { AvatarFigure } from '../../avatar/AvatarRenderer';
import type { Resident } from '../IsometricCampus';
import {
  baseScale,
  bounds,
  MAX_ZOOM,
  MIN_ZOOM,
  place,
  view,
  type Camera,
  type Rect,
} from './camera';
import { characterFor, footTransform, type Manifest } from './characters';
import {
  MAP_H,
  MAP_W,
  PLACES as NATURAL_PLACES,
  placeById as findPlace,
  searchPlaces as findPlaces,
  title,
  type P,
  type Place,
} from './places';
import './preview.css';

type Mode = 'overview' | 'immersive' | 'focus';
const MODES: [Mode, string][] = [
  ['overview', '전체 보기'],
  ['immersive', '몰입형'],
  ['focus', '확대 보기'],
];
const ZOOMS = [1, 1.5, 2];
const HOME: Camera = { cx: MAP_W / 2, cy: MAP_H / 2, zoom: 1 };

const centre = (p: Place): P => {
  const r = bounds(p.polygon);
  return [r.x + r.w / 2, r.y + r.h / 2];
};
const clampZoom = (zoom: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom));
const clip = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;
const textWidth = (text: string) =>
  [...text].reduce((sum, ch) => sum + (ch.charCodeAt(0) > 255 ? 12 : 7), 18);
const rectProps = (r: Rect) => ({ x: r.x, y: r.y, width: r.w, height: r.h });
const chip = (on: boolean) =>
  `min-h-11 min-w-11 rounded-full px-3 text-sm ${on ? 'bg-brand text-surface' : 'bg-brand-soft text-brand'}`;

export function MapPreview({
  src,
  residents,
  myPlaceId,
  panel,
  onUnavailable,
  places = NATURAL_PLACES,
  campusName = '자연과학캠퍼스',
}: {
  src: string;
  places?: Place[];
  campusName?: string;
  residents: Resident[];
  myPlaceId: string | null;
  /** Rendered under the map for the selected place and the people checked in there. */
  panel: (selected: Place | null, here: Resident[], show: (id: string) => void) => ReactNode;
  onUnavailable: () => void;
}) {
  const PLACES = places;
  const placeById = (id?: string | null) => findPlace(id, PLACES);
  const searchPlaces = (query: string) => findPlaces(query, PLACES);
  const stage = useRef<HTMLDivElement>(null);
  const [frame, setFrame] = useState({ w: 0, h: 0 });
  // A phone cannot read the whole map, so it opens on my place (or the library).
  const [narrow] = useState(() => window.matchMedia('(max-width: 40rem)').matches);
  const [mode, setMode] = useState<Mode>(narrow ? 'focus' : 'overview');
  const [camera, setCamera] = useState<Camera>(() => {
    if (!narrow) return HOME;
    const [cx, cy] = centre(placeById(myPlaceId) ?? PLACES[0]);
    return { cx, cy, zoom: 1 };
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  // Inspection tools stay out of the normal screen: open with ?debug=1.
  const [debug] = useState(() => new URLSearchParams(window.location.search).has('debug'));
  const [areas, setAreas] = useState(false);
  const [people, setPeople] = useState(true);
  const [manifest, setManifest] = useState<Manifest>({});
  const [broken, setBroken] = useState<string[]>([]);
  const pointers = useRef(new Map<number, P>());
  const moved = useRef(0);

  const target = placeById(selected);
  const focusTarget = target ?? placeById(myPlaceId) ?? PLACES[0];
  const fit =
    mode === 'focus'
      ? bounds([...focusTarget.polygon, focusTarget.stand])
      : mode === 'immersive'
        ? 'cover'
        : 'contain';
  const ready = frame.w > 0 && frame.h > 0;
  const base = ready ? baseScale(frame, fit) : 1;
  const v = view(camera, ready ? frame : { w: MAP_W, h: MAP_H }, base);

  useEffect(() => {
    // Optional character art; without the file the server answers with the app page.
    fetch('/characters/manifest.json')
      .then((r) => r.json() as Promise<Manifest>)
      .then((m) => setManifest(m ?? {}))
      .catch(() => setManifest({}));
  }, []);

  useEffect(() => {
    const node = stage.current;
    if (!node) return;
    const observer = new ResizeObserver(() =>
      setFrame({ w: node.clientWidth, h: node.clientHeight }),
    );
    observer.observe(node);
    // A trackpad pinch arrives as ctrl+wheel; a plain wheel keeps scrolling the page.
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      setCamera((c) => ({ ...c, zoom: clampZoom(c.zoom * Math.exp(-event.deltaY / 200)) }));
    };
    node.addEventListener('wheel', wheel, { passive: false });
    return () => {
      observer.disconnect();
      node.removeEventListener('wheel', wheel);
    };
  }, []);

  useEffect(() => {
    if (mode !== 'immersive') return;
    const close = (event: KeyboardEvent) => event.key === 'Escape' && changeMode('overview');
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  });

  function changeMode(next: Mode) {
    setMode(next);
    const [cx, cy] =
      next === 'focus' ? centre(focusTarget) : target ? centre(target) : [HOME.cx, HOME.cy];
    setCamera({ cx, cy, zoom: 1 });
  }
  function zoomTo(zoom: number) {
    const [cx, cy] = target ? centre(target) : [v.x + v.w / 2, v.y + v.h / 2];
    setCamera({ cx, cy, zoom: clampZoom(zoom) });
  }
  function select(id: string | null) {
    setSelected(id);
    const next = placeById(id);
    if (next && mode === 'focus') {
      const [cx, cy] = centre(next);
      setCamera((c) => ({ ...c, cx, cy }));
    }
  }
  /** Search results and "show me" jump to the place, close enough to read. */
  function show(id: string) {
    const next = placeById(id);
    if (!next) return;
    const [cx, cy] = centre(next);
    setSelected(id);
    setQuery('');
    setMode((m) => (m === 'immersive' ? m : 'focus'));
    setCamera({ cx, cy, zoom: 1 });
  }

  const down = (event: ReactPointerEvent) => {
    if (!pointers.current.size) moved.current = 0;
    pointers.current.set(event.pointerId, [event.clientX, event.clientY]);
  };
  const move = (event: ReactPointerEvent) => {
    const last = pointers.current.get(event.pointerId);
    if (!last) return;
    const next: P = [event.clientX, event.clientY];
    const other = [...pointers.current].find(([id]) => id !== event.pointerId)?.[1];
    pointers.current.set(event.pointerId, next);
    moved.current += Math.hypot(next[0] - last[0], next[1] - last[1]);
    if (moved.current < 6) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    if (other) {
      const ratio =
        Math.hypot(next[0] - other[0], next[1] - other[1]) /
        Math.max(1, Math.hypot(last[0] - other[0], last[1] - other[1]));
      setCamera((c) => ({ ...c, zoom: clampZoom(c.zoom * ratio) }));
    } else {
      setCamera((c) => ({
        ...c,
        cx: v.x + v.w / 2 - (next[0] - last[0]) / v.k,
        cy: v.y + v.h / 2 - (next[1] - last[1]) / v.k,
      }));
    }
  };
  const up = (event: ReactPointerEvent) => {
    if (!pointers.current.delete(event.pointerId) || moved.current >= 6) return;
    const hit = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-target]');
    select(hit?.getAttribute('data-target') ?? null);
  };

  const screen = ([x, y]: P): P => [(x - v.x) * v.k, (y - v.y) * v.k];
  /** Places screen-pixel artwork at an image point through the shared transform. */
  const at = ([x, y]: P) => `translate(${x} ${y}) scale(${1 / v.k})`;
  const tall = Math.min(64, Math.max(24, 20 + 28 * v.k));
  // One figure per place: me if I am there, with a head count for the others.
  const groups = (people ? PLACES : [])
    .flatMap((spot) => {
      const here = residents.filter((r) => r.placeId === spot.id);
      if (!here.length) return [];
      const lead = here.find((r) => r.me) ?? here[0];
      const spec = characterFor(manifest, lead.appearance);
      const usable = spec.src && broken.includes(spec.src) ? characterFor({}) : spec;
      return [{ spot, here, lead, spec: usable }];
    })
    .sort((a, b) => a.spot.stand[1] - b.spot.stand[1]);

  // Someone outside the window gets no label.
  const onScreen = groups.filter(({ spot }) => {
    const [x, y] = screen(spot.stand);
    return x >= 0 && x <= frame.w && y >= tall * 0.5 && y <= frame.h;
  });
  const compact = v.k < 0.35;
  // Label layout in screen px: bodies and head counts, the place name, then names and bubbles.
  const taken: Rect[] = onScreen.map(({ spot, spec }) => {
    const [x, y] = screen(spot.stand);
    const h = tall * spec.scale;
    return { x: x - h * 0.32, y: y - h, w: h * 0.64, h };
  });
  const badges = onScreen
    .filter((g) => g.here.length > 1)
    .map((g) => {
      const [x, y] = screen(g.spot.stand);
      const rect = { x: x + tall * 0.2, y: y - tall * g.spec.scale - 4, w: 34, h: 18 };
      taken.push(rect);
      return { id: g.spot.id, rect, count: g.here.length };
    });
  const named = placeById(selected ?? hovered);
  let heading: { rect: Rect; text: string } | null = null;
  if (named) {
    const text = title(named);
    const [x, top] = screen(named.label);
    const r = bounds(named.polygon);
    const [, bottom] = screen([r.x, r.y + r.h]);
    const w = textWidth(text);
    const left = Math.min(Math.max(x - w / 2, 4), Math.max(4, frame.w - w - 4));
    const rect = place(
      [top - 30, top - 58, bottom + 6, bottom + 34, 6, 62].map((y) => ({
        x: left,
        y,
        w,
        h: 24,
      })),
      taken,
      frame,
    );
    if (rect) heading = { rect, text };
  }
  const tags = onScreen.map((g) => {
    const [x, y] = screen(g.spot.stand);
    const name = clip(g.lead.name, 7);
    const nw = textWidth(name);
    const nameRect =
      compact && !g.lead.me
        ? null
        : place(
            [
              { x: x - nw / 2, y: y + 4, w: nw, h: 18 },
              { x: x + tall * 0.34, y: y - 18, w: nw, h: 18 },
              { x: x - tall * 0.34 - nw, y: y - 18, w: nw, h: 18 },
            ],
            taken,
            frame,
          );
    return { ...g, x, y, name, nameRect };
  });
  const bubbles = tags.map((tag) => {
    // A shared place shows the head count instead of one person's words, except my own.
    if (!tag.lead.status || compact || (tag.here.length > 1 && !tag.lead.me)) return null;
    const text = clip(tag.lead.status, frame.w < 500 ? 8 : 14);
    const w = textWidth(text);
    const [dx, dy] = [tag.spec.bubble[0] * tall, tag.spec.bubble[1] * tall];
    const head = tag.y - tall * tag.spec.scale - 30;
    const rect = place(
      [
        [tag.x - w / 2, head],
        [tag.x - w + 8, head],
        [tag.x - 8, head],
        [tag.x - w / 2, head - 28],
        [tag.x + tall * 0.4, tag.y - tall],
        [tag.x - tall * 0.4 - w, tag.y - tall],
      ].map(([x, y]) => ({ x: x + dx, y: y + dy, w, h: 24 })),
      taken,
      frame,
    );
    return rect
      ? { rect, text, full: true }
      : { rect: { x: tag.x - 22, y: tag.y - tall - 8, w: 18, h: 14 }, text: '…', full: false };
  });

  const here = residents.filter((r) => r.placeId === selected);
  const away = residents.filter((r) => !placeById(r.placeId)).length;
  const found = searchPlaces(query).slice(0, 6);
  const immersive = mode === 'immersive';

  return (
    <figure className="pz-frame" data-testid="map-preview">
      <div
        className={immersive ? 'mp-immersive' : 'mp-panel'}
        role={immersive ? 'dialog' : undefined}
        aria-label={immersive ? '몰입형 지도' : undefined}
      >
        <div className={`relative ${immersive ? 'mp-body-fill' : ''}`}>
          <div className="mp-toolbar">
            <form
              role="search"
              className="mp-search"
              onSubmit={(event) => {
                event.preventDefault();
                if (found[0]) show(found[0].id);
              }}
            >
              <input
                type="search"
                aria-label="건물 검색"
                placeholder="건물 이름이나 번호 검색 (예: 도서관, 71)"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="min-h-11 w-full rounded-full border border-line bg-surface px-4 text-sm shadow-sm"
              />
              {query.trim() && (
                <ul className="mp-results" aria-label="검색 결과">
                  {found.map((p) => (
                    <li key={p.id}>
                      <button type="button" className={chip(false)} onClick={() => show(p.id)}>
                        {title(p)}
                      </button>
                    </li>
                  ))}
                  {!found.length && (
                    <li className="px-2 py-2 text-sm text-muted">지도에 아직 없는 이름이에요.</li>
                  )}
                </ul>
              )}
            </form>
            <div className="mp-tools" role="group" aria-label="지도 표시 방식">
              {MODES.map(([id, text]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={mode === id}
                  className={chip(mode === id)}
                  onClick={() => changeMode(id)}
                >
                  {text}
                </button>
              ))}
            </div>
            <div className="mp-tools mp-zooms ml-auto" role="group" aria-label="확대 배율">
              {ZOOMS.map((zoom) => (
                <button
                  key={zoom}
                  type="button"
                  aria-pressed={Math.abs(camera.zoom - zoom) < 0.01}
                  className={chip(Math.abs(camera.zoom - zoom) < 0.01)}
                  onClick={() => zoomTo(zoom)}
                >
                  {zoom}배
                </button>
              ))}
            </div>
          </div>
          <div
            ref={stage}
            className={`mp-stage ${immersive ? 'mp-stage-fill' : mode === 'focus' ? 'mp-stage-focus' : 'mp-stage-map'}`}
          >
            {ready && (
              <svg
                width={frame.w}
                height={frame.h}
                viewBox={`${v.x} ${v.y} ${v.w} ${v.h}`}
                className="mp-svg"
                style={{ touchAction: mode === 'overview' && camera.zoom === 1 ? 'pan-y' : 'none' }}
                data-scale={v.k.toFixed(4)}
                aria-label={`${campusName} 지도. 선택 가능한 장소 ${PLACES.length}곳.`}
                onPointerDown={down}
                onPointerMove={move}
                onPointerUp={up}
                onPointerCancel={(e) => pointers.current.delete(e.pointerId)}
              >
                <defs>
                  <radialGradient id="mp-ground">
                    <stop offset="0" className="mp-stop-core" />
                    <stop offset="0.65" className="mp-stop-soft" />
                    <stop offset="1" className="mp-stop-out" />
                  </radialGradient>
                </defs>
                <image
                  href={src}
                  width={MAP_W}
                  height={MAP_H}
                  onError={onUnavailable}
                  preserveAspectRatio="xMinYMin slice"
                />
                {PLACES.map((p) => (
                  <polygon
                    key={p.id}
                    data-target={p.id}
                    points={p.polygon.map((point) => point.join(',')).join(' ')}
                    className={`mp-area ${areas ? 'mp-area-debug' : ''} ${selected === p.id ? 'mp-area-on' : ''}`}
                    role="button"
                    tabIndex={0}
                    aria-pressed={selected === p.id}
                    aria-label={title(p)}
                    onPointerEnter={(e) => e.pointerType === 'mouse' && setHovered(p.id)}
                    onPointerLeave={() => setHovered(null)}
                    onKeyDown={(e) => {
                      if (e.key !== 'Enter' && e.key !== ' ') return;
                      e.preventDefault();
                      select(p.id);
                    }}
                  />
                ))}
                {areas &&
                  PLACES.map((p) => (
                    <g key={p.id} className="mp-debug">
                      <circle cx={p.stand[0]} cy={p.stand[1]} r={4 / v.k} />
                      <g transform={at(centre(p))}>
                        <text textAnchor="middle">{p.numbers.join('·') || p.name.slice(0, 4)}</text>
                      </g>
                    </g>
                  ))}
                {groups.map(({ spot, lead, spec }) => (
                  <g
                    key={spot.id}
                    transform={at(spot.stand)}
                    data-target={spot.id}
                    data-person={lead.id}
                  >
                    <ellipse
                      className="mp-shadow"
                      cx={spec.shadow.dx * tall}
                      cy={spec.shadow.dy * tall}
                      rx={spec.shadow.rx * tall}
                      ry={spec.shadow.ry * tall}
                    />
                    {lead.me && <ellipse className="mp-me" rx={tall * 0.46} ry={tall * 0.17} />}
                    <g transform={footTransform(spec, tall)}>
                      {spec.src ? (
                        <image
                          href={spec.src}
                          width={spec.box[0]}
                          height={spec.box[1]}
                          onError={() => setBroken((list) => [...list, spec.src!])}
                        />
                      ) : (
                        <AvatarFigure config={lead.appearance} />
                      )}
                    </g>
                  </g>
                ))}
                <g transform={`translate(${v.x} ${v.y}) scale(${1 / v.k})`} className="mp-labels">
                  {tags.map(
                    ({ spot, name, nameRect }) =>
                      nameRect && (
                        <g key={spot.id}>
                          <rect className="mp-name" {...rectProps(nameRect)} rx="9" />
                          <text
                            className="mp-name-text"
                            x={nameRect.x + nameRect.w / 2}
                            y={nameRect.y + 13}
                          >
                            {name}
                          </text>
                        </g>
                      ),
                  )}
                  {badges.map((b) => (
                    <g key={b.id} data-count={b.count}>
                      <rect className="mp-count" {...rectProps(b.rect)} rx="9" />
                      <text className="mp-count-text" x={b.rect.x + b.rect.w / 2} y={b.rect.y + 13}>
                        {b.count}명
                      </text>
                    </g>
                  ))}
                  {bubbles.map(
                    (b, i) =>
                      b && (
                        <g key={tags[i].spot.id} data-bubble={b.full ? 'full' : 'folded'}>
                          <rect className="mp-bubble" {...rectProps(b.rect)} rx={b.rect.h / 2} />
                          <text
                            className="mp-bubble-text"
                            x={b.rect.x + b.rect.w / 2}
                            y={b.rect.y + (b.full ? 16 : 10)}
                          >
                            {b.text}
                          </text>
                        </g>
                      ),
                  )}
                  {heading && (
                    <g data-testid="map-title">
                      <rect className="mp-title" {...rectProps(heading.rect)} rx="12" />
                      <text
                        className="mp-title-text"
                        x={heading.rect.x + heading.rect.w / 2}
                        y={heading.rect.y + 16}
                      >
                        {heading.text}
                      </text>
                    </g>
                  )}
                </g>
              </svg>
            )}
          </div>
        </div>
        <div className={`space-y-2 p-2 text-sm ${immersive ? 'mp-dock' : ''}`}>
          {panel(target, here, show)}
          {debug && (
            <fieldset className="flex flex-wrap gap-x-4">
              <legend className="sr-only">검수용 표시 설정</legend>
              {(
                [
                  ['아바타·말풍선', people, setPeople],
                  ['클릭 영역 보기(검수)', areas, setAreas],
                ] as const
              ).map(([text, on, set]) => (
                <label key={text} className="flex min-h-11 items-center gap-1">
                  <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} />
                  {text}
                </label>
              ))}
            </fieldset>
          )}
        </div>
      </div>
      <figcaption className="px-3 pb-2 text-xs text-muted">
        AI로 생성한 그림이라 실제와 다를 수 있어요. 건물 대응은 공식 캠퍼스맵 그림과 대조한 것이고
        현장 확인 전이에요. 아바타는 직접 체크인한 장소에 보이며 GPS 위치나 접속 상태가 아니에요.
        {away > 0 && ` 장소를 공유하지 않은 ${away}명은 지도에 없어요.`}
        {compact && people && ' 작은 지도에서는 다른 사람의 이름과 말풍선을 접어요.'}
      </figcaption>
    </figure>
  );
}
