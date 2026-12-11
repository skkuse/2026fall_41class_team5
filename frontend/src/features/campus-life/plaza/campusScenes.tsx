// Own drawing of the two SKKU campuses. Relative layout and building massing follow the official
// campus maps (estimated by eye); no official artwork is copied and nothing here is to scale.
export type CampusId = 'natural' | 'humanities';
type P = [number, number];
type Axes = { a: P; b: P }; // a: up-right on screen, b: down-right

const pts = (list: P[]) => list.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
const Poly = ({ c, p }: { c: string; p: P[] }) => <polygon className={c} points={pts(p)} />;
const up = (p: P, h: number): P => [p[0], p[1] - h];

function corners(axes: Axes, x: number, y: number, w: number, d: number): P[] {
  const at = (i: number, j: number): P => [
    x + (axes.a[0] * i * w) / 2 + (axes.b[0] * j * d) / 2,
    y + (axes.a[1] * i * w) / 2 + (axes.b[1] * j * d) / 2,
  ];
  return [at(-1, -1), at(1, -1), at(1, 1), at(-1, 1)];
}

/** A flat patch on the ground aligned to the campus axes. */
function Pad({ axes, at, w, d, c }: { axes: Axes; at: P; w: number; d: number; c: string }) {
  return <Poly c={c} p={corners(axes, at[0], at[1], w, d)} />;
}

type BoxProps = {
  axes: Axes;
  at: P;
  w: number; // along a
  d: number; // along b
  h: number;
  tone: string;
  floors?: number;
  roof?: 'flat' | 'hip' | 'tile';
  z?: number;
};

function Box({ axes, at, w, d, h, tone, floors = 3, roof = 'flat', z = 0 }: BoxProps) {
  const base = corners(axes, at[0], at[1] - z, w, d);
  const walls = base
    .map((p, i) => [p, base[(i + 1) % 4], i] as const)
    .filter(([p, q]) => (p[1] + q[1]) / 2 > at[1] - z);
  const top = base.map((p) => up(p, h));
  const ridge = (t: number): P => [
    at[0] + axes.a[0] * t,
    at[1] - z - h - Math.min(d, 40) * 0.45 + axes.a[1] * t,
  ];
  const half = Math.max(w - d, 12) / 2;
  return (
    <g>
      {walls.map(([p, q, i]) => (
        <g key={i}>
          <Poly c={`${tone}-${i % 2 ? 'r' : 'l'}`} p={[p, q, up(q, h), up(p, h)]} />
          {Array.from({ length: floors }, (_, f) => {
            const lift = ((f + 0.62) / floors) * h;
            return (
              <line
                key={f}
                className="pz-band"
                x1={p[0] + (q[0] - p[0]) * 0.07}
                y1={p[1] + (q[1] - p[1]) * 0.07 - lift}
                x2={p[0] + (q[0] - p[0]) * 0.93}
                y2={p[1] + (q[1] - p[1]) * 0.93 - lift}
              />
            );
          })}
        </g>
      ))}
      <Poly c={`${tone}-t`} p={top} />
      {roof !== 'flat' && (
        <g className={roof === 'tile' ? 'pz-roof-tile' : 'pz-roof-brick'}>
          <Poly c="pz-roof-back" p={[top[0], top[1], ridge(half), ridge(-half)]} />
          <Poly c="pz-roof-side" p={[top[1], top[2], ridge(half)]} />
          <Poly c="pz-roof-front" p={[top[3], top[2], ridge(half), ridge(-half)]} />
          <Poly c="pz-roof-side" p={[top[0], top[3], ridge(-half)]} />
          <polyline className="pz-ridge" points={pts([ridge(-half), ridge(half)])} />
        </g>
      )}
    </g>
  );
}

function Tree({ at, s = 1, tone = 'pz-leaf' }: { at: P; s?: number; tone?: string }) {
  return (
    <g transform={`translate(${at[0]} ${at[1]}) scale(${s})`}>
      <ellipse className="pz-shadow" cx="4" cy="1" rx="11" ry="4" />
      <rect className="pz-trunk" x="-2" y="-10" width="4" height="11" />
      <circle className={tone} cy="-17" r="10" />
      <circle className={`${tone}-light`} cx="-3" cy="-20" r="5" />
    </g>
  );
}

const grove = (from: P, step: P, count: number, key: string, s = 0.9) =>
  Array.from({ length: count }, (_, i) => (
    <Tree key={`${key}${i}`} at={[from[0] + step[0] * i, from[1] + step[1] * i]} s={s} />
  ));

function Label({ at, text }: { at: P; text: string }) {
  const width = text.length * 15 + 16;
  return (
    <g transform={`translate(${at[0]} ${at[1]})`}>
      <rect className="pz-label" x={-width / 2} y="-13" width={width} height="25" rx="8" />
      <text className="pz-label-text" y="5" textAnchor="middle">
        {text}
      </text>
    </g>
  );
}

const Road = ({ d, wide = 18 }: { d: string; wide?: number }) => (
  <path className="pz-road" d={d} strokeWidth={wide} />
);

// ---------------------------------------------------------------- 자연과학캠퍼스 (수원)
const N: Axes = { a: [0.93, -0.37], b: [0.83, 0.56] };

function Natural() {
  const box = (
    at: P,
    w: number,
    d: number,
    h: number,
    tone: string,
    extra: Partial<BoxProps> = {},
  ) => <Box axes={N} at={at} w={w} d={d} h={h} tone={tone} {...extra} />;
  return (
    <>
      <path
        className="pz-ground"
        d="M85 345Q75 325 110 312L400 215 665 100Q700 90 730 100L1190 270Q1215 285 1195 312L1130 410 540 668Q500 682 470 662L100 368Z"
      />
      <Road d="M130 338 360 290 520 320 690 408 745 395" wide={22} />
      <Road d="M250 315 560 190 700 150 1010 270 1100 330" />
      <Road d="M360 290 300 400 470 560" />
      <Road d="M520 320 400 480M690 408 560 640M640 250 880 380 985 455" />

      {/* groves and winding paths of the central park */}
      <Pad axes={N} at={[352, 345]} w={190} d={100} c="pz-lawn" />
      <Pad axes={N} at={[425, 420]} w={105} d={75} c="pz-lawn" />
      <path className="pz-trail" d="M290 330q40-30 75 0t75 5M320 370q40 25 90-20" />
      {grove([270, 325], [26, -7], 6, 'p1')}
      {grove([300, 360], [27, -2], 6, 'p2')}
      {grove([385, 420], [24, -9], 4, 'p3')}
      {grove([400, 448], [24, -9], 4, 'p4')}

      {/* playing fields */}
      <Pad axes={N} at={[230, 392]} w={110} d={105} c="pz-sand" />
      <ellipse className="pz-pitch-line" cx="230" cy="392" rx="48" ry="26" />
      <Pad axes={N} at={[315, 465]} w={90} d={80} c="pz-pitch" />
      <ellipse className="pz-pitch-line" cx="315" cy="465" rx="16" ry="10" />
      <Pad axes={N} at={[186, 366]} w={48} d={24} c="pz-court" />
      <path className="pz-sand" d="M478 585Q540 548 606 553Q625 610 590 625Q530 648 478 585Z" />
      <path className="pz-pitch-line" d="M505 580q50 5 62 45M505 580q30-22 82-22" />

      {/* squares and parking */}
      <Pad axes={N} at={[812, 352]} w={135} d={75} c="pz-lawn" />
      <Pad axes={N} at={[705, 345]} w={50} d={45} c="pz-plaza" />
      <Pad axes={N} at={[885, 300]} w={90} d={65} c="pz-parking" />
      <Pad axes={N} at={[590, 522]} w={75} d={45} c="pz-parking" />
      <Pad axes={N} at={[975, 435]} w={60} d={45} c="pz-parking" />
      {grove([760, 345], [30, 10], 4, 'g', 0.6)}

      {/* north edge: dormitories, research and engineering */}
      {box([690, 135], 56, 34, 46, 'pz-white', { floors: 4 })}
      {box([758, 150], 40, 30, 22, 'pz-brick')}
      {box([465, 205], 78, 30, 24, 'pz-stone-tone', { floors: 2 })}
      {box([552, 182], 80, 30, 24, 'pz-stone-tone', { floors: 2 })}
      {box([240, 285], 105, 30, 34, 'pz-white', { floors: 4 })}
      {box([300, 268], 95, 34, 44, 'pz-brick', { floors: 5 })}
      {box([345, 248], 40, 30, 60, 'pz-brick', { floors: 6 })}
      {box([840, 172], 115, 28, 24, 'pz-glassy', { floors: 3 })}
      {box([1015, 200], 60, 42, 36, 'pz-stone-tone', { floors: 4 })}
      {box([1060, 225], 55, 40, 36, 'pz-stone-tone', { floors: 4 })}
      {box([960, 250], 55, 120, 16, 'pz-white', { floors: 2 })}
      {box([695, 195], 105, 26, 28, 'pz-cream')}
      {box([745, 225], 105, 26, 28, 'pz-cream')}
      {box([815, 238], 55, 60, 22, 'pz-cream', { floors: 2 })}
      {box([860, 270], 60, 30, 28, 'pz-white')}
      {box([1095, 260], 105, 34, 42, 'pz-white', { floors: 4 })}

      {/* zig-zag science and bio blocks */}
      {box([450, 285], 62, 26, 26, 'pz-cream', { floors: 2 })}
      {box([488, 268], 26, 62, 26, 'pz-cream', { floors: 2 })}
      {box([532, 290], 62, 26, 26, 'pz-cream', { floors: 2 })}
      {box([570, 272], 26, 62, 26, 'pz-cream', { floors: 2 })}
      {box([615, 292], 62, 26, 26, 'pz-cream', { floors: 2 })}
      {box([590, 222], 42, 38, 48, 'pz-slate', { floors: 5 })}

      {/* 48 삼성학술정보관: tiered curved front with a roof disc */}
      <g transform="translate(722 318)">
        {[0, 1, 2].map((i) => (
          <g key={i} transform={`translate(0 ${-i * 17})`}>
            <path
              className="pz-lib-wall"
              d={`M${-62 + i * 7}-12Q${-50 + i * 7} 30 ${10} 34T${66 - i * 5} 0v-18H${-62 + i * 7}Z`}
            />
            <path
              className="pz-lib-fin"
              d={`M${-62 + i * 7}-30Q${-50 + i * 7} 12 ${10} 16T${66 - i * 5}-18Q40-52-5-52T${-62 + i * 7}-30Z`}
            />
          </g>
        ))}
        <ellipse className="pz-water" cx="6" cy="-58" rx="19" ry="9" />
      </g>

      {/* 03 학생회관, 04 복지회관, 05 수성관 */}
      {box([640, 358], 30, 118, 28, 'pz-brick', { roof: 'flat' })}
      {box([517, 382], 30, 60, 26, 'pz-cream', { floors: 2 })}
      {box([540, 445], 105, 70, 20, 'pz-slate', { floors: 1 })}
      {[0, 1, 2, 3].map((i) => (
        <Pad key={i} axes={N} at={[518 + i * 16, 428 - i * 4]} w={12} d={58} c="pz-skylight" />
      ))}
      {/* 72 체육관, 70 대강당, 71 의학관 */}
      {box([430, 530], 70, 80, 28, 'pz-white', { floors: 2 })}
      {box([482, 525], 55, 50, 18, 'pz-teal', { floors: 1 })}
      {box([652, 500], 55, 50, 24, 'pz-brick', { floors: 2 })}
      {box([722, 510], 35, 55, 18, 'pz-brick', { floors: 2 })}
      {box([748, 445], 120, 48, 68, 'pz-glassy', { floors: 7 })}
      {box([690, 470], 30, 40, 82, 'pz-white', { floors: 8 })}

      {/* east: 99, N센터, 약학관, 화학관, 40 반도체관 */}
      {box([905, 400], 55, 55, 16, 'pz-slate', { floors: 1 })}
      {box([968, 362], 45, 50, 42, 'pz-glassy', { floors: 4 })}
      {box([1018, 385], 42, 36, 42, 'pz-glassy', { floors: 4 })}
      {box([1048, 340], 55, 34, 40, 'pz-white', { floors: 4 })}
      {box([1085, 375], 48, 30, 28, 'pz-cream')}
      <path className="pz-lib-wall" d="M1098 345q40-22 88-34v-42q-52 8-88 36Z" />
      {[0, 1, 2].map((i) => (
        <path key={i} className="pz-wave" d={`M1100 ${320 + i * 11}q38-24 86-34`} />
      ))}
      <path className="pz-cream-t" d="M1098 305q36-28 88-36l-8-9q-52 6-88 33Z" />
      {box([960, 462], 12, 12, 26, 'pz-brick', { floors: 1 })}
      {box([998, 447], 12, 12, 26, 'pz-brick', { floors: 1 })}

      {grove([420, 245], [30, -12], 5, 'n1', 0.7)}
      {grove([120, 352], [22, 17], 4, 'w', 0.7)}
      {grove([620, 590], [34, -14], 8, 's', 0.7)}
      {grove([1000, 430], [26, -11], 5, 'e', 0.7)}

      <Label at={[722, 232]} text="삼성학술정보관" />
      <Label at={[736, 163]} text="제2공학관" />
      <Label at={[865, 215]} text="제1공학관" />
      <Label at={[520, 238]} text="과학관" />
      <Label at={[668, 392]} text="학생회관" />
      <Label at={[765, 478]} text="의학관" />
      <Label at={[668, 530]} text="대강당" />
      <Label at={[438, 556]} text="체육관" />
      <Label at={[222, 420]} text="대운동장" />
      <Label at={[290, 225]} text="기숙사" />
      <Label at={[1135, 262]} text="반도체관" />
      <Label at={[836, 372]} text="글로벌광장" />
      <Label at={[995, 482]} text="정문" />
    </>
  );
}

// ---------------------------------------------------------------- 인문사회과학캠퍼스 (서울)
const H: Axes = { a: [0.9, -0.43], b: [0.9, 0.43] };

function Hanok({ at, w, d = 20, h = 11 }: { at: P; w: number; d?: number; h?: number }) {
  return <Box axes={H} at={at} w={w} d={d} h={h} tone="pz-wood" floors={1} roof="tile" />;
}

function Humanities() {
  const box = (
    at: P,
    w: number,
    d: number,
    h: number,
    tone: string,
    extra: Partial<BoxProps> = {},
  ) => <Box axes={H} at={at} w={w} d={d} h={h} tone={tone} {...extra} />;
  return (
    <>
      <path
        className="pz-ground"
        d="M96 655Q92 615 140 600L470 458Q490 450 510 460L585 498Q595 508 575 515L525 540 610 578 690 548Q705 545 720 552L1210 790Q1225 800 1208 810L1010 888Q990 894 972 886L720 780 640 815Q560 790 505 755L280 802Q268 805 262 788L205 778Q180 780 160 760L105 690Z"
      />
      <ellipse className="pz-hill" cx="680" cy="825" rx="125" ry="52" />
      <Road
        d="M115 640Q190 600 175 625L240 690M290 783 520 735 700 760 985 878 1190 800"
        wide={22}
      />
      <Road d="M240 690 430 625 560 640 640 585 720 560M430 625 475 520M560 640 700 760" />
      <Road d="M640 585 845 720 960 760" wide={14} />

      {/* 금잔디광장, 노천극장, 대운동장, 농구코트 */}
      <Pad axes={H} at={[540, 665]} w={95} d={70} c="pz-lawn" />
      <path className="pz-stair" d="M478 700q35 30 70 2M486 695q28 22 55 2M495 692q19 13 37 1" />
      <Pad axes={H} at={[362, 722]} w={110} d={90} c="pz-pitch" />
      <ellipse className="pz-pitch-line" cx="362" cy="722" rx="15" ry="9" />
      <Pad axes={H} at={[432, 712]} w={34} d={30} c="pz-court" />

      {/* north-west cluster */}
      {box([472, 508], 66, 22, 14, 'pz-wood', { roof: 'tile', floors: 1 })}
      {box([448, 500], 20, 46, 14, 'pz-wood', { roof: 'tile', floors: 1 })}
      {box([502, 492], 20, 46, 14, 'pz-wood', { roof: 'tile', floors: 1 })}
      {box([322, 575], 70, 46, 46, 'pz-cream', { floors: 5 })}
      {box([408, 572], 46, 56, 44, 'pz-stone-tone', { floors: 4 })}
      {box([295, 625], 40, 34, 66, 'pz-slate', { floors: 6 })}
      {box([400, 628], 36, 60, 40, 'pz-white', { floors: 4 })}
      {box([465, 612], 45, 70, 34, 'pz-glassy', { floors: 4 })}
      {box([520, 590], 40, 45, 30, 'pz-glassy', { floors: 3 })}
      {box([285, 668], 54, 52, 66, 'pz-white', { floors: 7 })}
      {box([325, 690], 24, 34, 38, 'pz-brick', { floors: 3 })}
      {/* 2 법학관 */}
      {box([245, 735], 50, 62, 40, 'pz-stone-tone', { floors: 4 })}
      {box([232, 722], 30, 34, 30, 'pz-white', { floors: 2, z: 40 })}

      {/* 7 중앙학술정보관, 100 K-하우스 */}
      {box([672, 618], 72, 62, 30, 'pz-brick')}
      {box([660, 595], 60, 36, 18, 'pz-brick', { floors: 2, z: 30 })}
      {box([815, 635], 34, 38, 52, 'pz-cream', { floors: 5 })}

      {/* 8 학생회관 */}
      <ellipse className="pz-plaza" cx="615" cy="738" rx="52" ry="22" />
      {box([612, 732], 46, 32, 30, 'pz-white')}

      {/* 1 600주년기념관: tall glass slab with a curved blue roof */}
      {box([748, 692], 66, 74, 96, 'pz-glassy', { floors: 9 })}
      <path className="pz-vault" d="M695 600Q725 548 800 570L812 586Q745 566 722 622Z" />
      <path className="pz-vault-line" d="M708 610Q736 560 806 578" />

      {/* 9 국제관 with its round top */}
      {box([880, 735], 40, 100, 38, 'pz-slate', { floors: 4 })}
      <ellipse className="pz-teal-r" cx="868" cy="684" rx="34" ry="15" />
      <ellipse className="pz-white-t" cx="868" cy="678" rx="34" ry="15" />

      {/* 성균관 precinct: 비천당, 명륜당, 대성전 and the ginkgo trees */}
      <Pad axes={H} at={[1020, 795]} w={115} d={205} c="pz-court-yard" />
      <Hanok at={[852, 768]} w={40} d={26} />
      <Hanok at={[975, 752]} w={70} />
      <Hanok at={[1010, 785]} w={22} d={56} h={9} />
      <Hanok at={[955, 795]} w={22} d={56} h={9} />
      <Hanok at={[1052, 825]} w={62} d={26} h={14} />
      <Hanok at={[1000, 832]} w={20} d={44} h={9} />
      <Hanok at={[1092, 808]} w={20} d={44} h={9} />
      <Tree at={[960, 768]} s={1.7} tone="pz-ginkgo" />
      <Tree at={[998, 770]} s={1.4} tone="pz-ginkgo" />

      {/* 05 유림회관, 06 정문 */}
      {box([1105, 778], 40, 75, 24, 'pz-brick', { floors: 2 })}
      {box([1172, 806], 10, 10, 18, 'pz-stone-tone', { floors: 1 })}
      {box([1186, 800], 10, 10, 18, 'pz-stone-tone', { floors: 1 })}

      {/* 101 I-하우스 on the south hill */}
      {box([690, 828], 48, 108, 40, 'pz-slate', { floors: 4 })}

      {grove([292, 790], [30, -7], 8, 'a', 0.75)}
      {grove([755, 778], [32, 13], 8, 'b', 0.75)}
      {grove([540, 645], [20, 8], 4, 'c', 0.65)}
      {grove([590, 800], [-26, -8], 3, 'd', 0.65)}
      {grove([150, 700], [14, 20], 3, 'e', 0.65)}

      <Label at={[815, 545]} text="600주년기념관" />
      <Label at={[650, 545]} text="중앙학술정보관" />
      <Label at={[310, 507]} text="퇴계인문관" />
      <Label at={[425, 530]} text="다산경제관" />
      <Label at={[500, 573]} text="경영관" />
      <Label at={[272, 585]} text="수선관" />
      <Label at={[190, 755]} text="법학관" />
      <Label at={[392, 752]} text="대운동장" />
      <Label at={[592, 668]} text="금잔디광장" />
      <Label at={[620, 765]} text="학생회관" />
      <Label at={[888, 655]} text="국제관" />
      <Label at={[990, 718]} text="명륜당" />
      <Label at={[1062, 860]} text="대성전" />
      <Label at={[690, 865]} text="I-하우스" />
      <Label at={[1180, 840]} text="정문" />
    </>
  );
}

// Standing spots are demo placement coordinates only: they say nothing about where anyone is.
export const CAMPUSES: Record<
  CampusId,
  { label: string; viewBox: string; spots: P[]; Scene: () => JSX.Element }
> = {
  natural: {
    label: '자연과학캠퍼스',
    viewBox: '70 40 1150 650',
    spots: [
      [915, 372],
      [365, 335],
      [565, 440],
      [1010, 330],
      [215, 345],
      [830, 520],
      [440, 480],
      [630, 595],
    ],
    Scene: Natural,
  },
  humanities: {
    label: '인문사회과학캠퍼스',
    viewBox: '85 420 1140 480',
    spots: [
      [500, 748],
      [290, 715],
      [780, 785],
      [655, 690],
      [935, 862],
      [175, 665],
      [575, 585],
      [1100, 855],
    ],
    Scene: Humanities,
  },
};
