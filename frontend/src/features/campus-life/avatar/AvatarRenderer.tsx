import { useId } from 'react';
import './avatar.css';

export type AvatarConfig = {
  hairStyle?: 'short' | 'bob' | 'long' | 'cap';
  hairColor?: 'black' | 'brown' | 'auburn' | 'blue';
  skinTone?: 'peach' | 'sand' | 'tan' | 'deep';
  outfit?: 'hoodie' | 'cardigan' | 'jacket' | 'tee';
  bag?: 'none' | 'tote' | 'backpack';
  glasses?: 'none' | 'round' | 'square';
};

export const DEFAULT_AVATAR: Required<AvatarConfig> = {
  hairStyle: 'short',
  hairColor: 'brown',
  skinTone: 'peach',
  outfit: 'hoodie',
  bag: 'none',
  glasses: 'none',
};

/** Layered chibi drawn in a 100 x 120 box (feet at y=116). Usable inside any SVG. */
export function AvatarFigure({ config }: { config?: AvatarConfig }) {
  const c = { ...DEFAULT_AVATAR, ...config };
  const hair = `av-hair-${c.hairColor}`;
  return (
    <g className="av">
      {c.hairStyle === 'long' && (
        <path className={hair} d="M18 46c-4 26 0 40 8 44h48c8-4 12-18 8-44Z" />
      )}
      {c.bag === 'backpack' && (
        <rect className="av-bag" x="20" y="68" width="60" height="30" rx="12" />
      )}
      <path className="av-leg" d="M39 96h9v18h-9zM52 96h9v18h-9z" />
      <path className="av-shoe" d="M35 112h14v6H35zM51 112h14v6H51z" />
      <path className={`av-outfit-${c.outfit}`} d="M30 100c0-24 6-36 20-36s20 12 20 36Z" />
      <path
        className={`av-outfit-${c.outfit}`}
        d="M34 74c-8 4-11 14-10 22l8 1 6-17ZM66 74c8 4 11 14 10 22l-8 1-6-17Z"
      />
      <circle className={`av-skin-${c.skinTone}`} cx="28" cy="97" r="4.5" />
      <circle className={`av-skin-${c.skinTone}`} cx="72" cy="97" r="4.5" />
      {c.outfit === 'hoodie' && (
        <path className="av-detail" d="M38 66c3 9 21 9 24 0M45 74v9M55 74v9" />
      )}
      {c.outfit === 'cardigan' && <path className="av-detail" d="M41 65l9 15 9-15M50 80v19" />}
      {c.outfit === 'jacket' && <path className="av-shirt" d="M43 65h14l-5 34h-4Z" />}
      {c.outfit === 'tee' && <path className="av-detail" d="M42 66c3 5 13 5 16 0" />}
      {c.bag === 'backpack' && <path className="av-strap" d="M37 68v24M63 68v24" />}
      {c.bag === 'tote' && (
        <>
          <path className="av-strap" d="M71 90c0-12 14-12 14 0" />
          <rect className="av-tote" x="68" y="90" width="20" height="18" rx="3" />
        </>
      )}
      <circle className={`av-skin-${c.skinTone}`} cx="21" cy="43" r="6" />
      <circle className={`av-skin-${c.skinTone}`} cx="79" cy="43" r="6" />
      <ellipse className={`av-skin-${c.skinTone}`} cx="50" cy="39" rx="29" ry="28" />
      {c.hairStyle === 'bob' && (
        <path className={hair} d="M20 34c-4 18 0 30 11 32l-2-26ZM80 34c4 18 0 30-11 32l2-26Z" />
      )}
      {c.hairStyle === 'cap' ? (
        <>
          <path className={hair} d="M23 34c-2 6-1 11 2 15l4-14ZM77 34c2 6 1 11-2 15l-4-14Z" />
          <path className="av-cap" d="M21 32C23 2 77 2 79 32c-18-5-40-5-58 0Z" />
          <path className="av-cap" d="M50 27c18-2 34 2 38 8-12 1-26-1-38-4Z" />
        </>
      ) : (
        <path
          className={hair}
          d="M20 43C13 15 33 7 51 8c19 0 35 11 29 36-3-9-7-15-12-19-10 9-26 12-42 9-3 2-5 5-6 9Z"
        />
      )}
      <ellipse className="av-eye" cx="39" cy="45" rx="3.2" ry="4.2" />
      <ellipse className="av-eye" cx="61" cy="45" rx="3.2" ry="4.2" />
      <circle className="av-glint" cx="40" cy="43.5" r="1.2" />
      <circle className="av-glint" cx="62" cy="43.5" r="1.2" />
      <ellipse className="av-blush" cx="31" cy="53" rx="5" ry="3" />
      <ellipse className="av-blush" cx="69" cy="53" rx="5" ry="3" />
      <path className="av-mouth" d="M45 55c3 3 7 3 10 0" />
      {c.glasses === 'round' && (
        <path
          className="av-glasses"
          d="M30 45a9 9 0 1 0 18 0a9 9 0 1 0-18 0M52 45a9 9 0 1 0 18 0a9 9 0 1 0-18 0M48 44h4"
        />
      )}
      {c.glasses === 'square' && (
        <path className="av-glasses" d="M29 38h19v14H29zM52 38h19v14H52zM48 43h4" />
      )}
    </g>
  );
}

export function AvatarRenderer({
  config,
  size = 64,
  label = '아바타',
}: {
  config?: AvatarConfig;
  size?: number;
  label?: string;
}) {
  const titleId = useId();
  return (
    <svg
      width={size}
      height={size}
      viewBox="-12 -2 124 124"
      role="img"
      aria-labelledby={titleId}
      className="shrink-0"
    >
      <title id={titleId}>{label}</title>
      <circle cx="50" cy="60" r="61" className="av-backdrop" />
      <AvatarFigure config={config} />
    </svg>
  );
}

const choices = {
  hairStyle: [
    ['short', '짧은 머리'],
    ['bob', '단발'],
    ['long', '긴 머리'],
    ['cap', '캡'],
  ],
  hairColor: [
    ['black', '검정'],
    ['brown', '갈색'],
    ['auburn', '적갈'],
    ['blue', '파랑'],
  ],
  skinTone: [
    ['peach', '복숭아'],
    ['sand', '모래'],
    ['tan', '햇살'],
    ['deep', '짙은 톤'],
  ],
  outfit: [
    ['hoodie', '후디'],
    ['cardigan', '가디건'],
    ['jacket', '재킷'],
    ['tee', '티셔츠'],
  ],
  bag: [
    ['none', '없음'],
    ['tote', '토트백'],
    ['backpack', '백팩'],
  ],
  glasses: [
    ['none', '없음'],
    ['round', '동그란 안경'],
    ['square', '네모 안경'],
  ],
} as const;

const names: Record<keyof typeof choices, string> = {
  hairStyle: '머리',
  hairColor: '머리색',
  skinTone: '피부',
  outfit: '의상',
  bag: '가방',
  glasses: '안경',
};

export function AvatarEditor({
  value,
  onChange,
}: {
  value?: AvatarConfig;
  onChange: (value: AvatarConfig) => void;
}) {
  const config = { ...DEFAULT_AVATAR, ...value };
  return (
    <div className="grid justify-items-center gap-3 sm:grid-cols-[auto_1fr] sm:justify-items-start">
      <AvatarRenderer config={config} size={104} label="내 아바타 미리보기" />
      <div className="grid gap-2">
        {(Object.keys(choices) as Array<keyof typeof choices>).map((key) => (
          <div key={key} role="group" aria-label={names[key]} className="flex w-full gap-2">
            <span className="flex min-h-11 w-12 shrink-0 items-center text-xs text-muted">
              {names[key]}
            </span>
            <div className="flex flex-wrap gap-1">
              {choices[key].map(([id, text]) => (
                <button
                  type="button"
                  key={id}
                  aria-pressed={config[key] === id}
                  onClick={() => onChange({ ...config, [key]: id })}
                  className={`min-h-11 min-w-11 rounded-full px-3 text-xs ${config[key] === id ? 'bg-brand text-surface' : 'bg-brand-soft text-brand'}`}
                >
                  {text}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
