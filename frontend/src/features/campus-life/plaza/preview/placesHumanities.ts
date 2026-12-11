// Places on the humanities-campus 3D picture (image pixels, same 1671x941 frame as the natural one).
// The picture is a stylised design reference, so these are temporary names for what is drawn, not
// official building numbers. Outlines were traced by eye and are not verified on site.
import { place, type Place } from './places';

const temp = (
  slug: string,
  name: string,
  kind: Place['kind'],
  polygon: string,
  stand: [number, number],
  aliases?: string[],
) => place({ id: `hss-${slug}`, numbers: [], name, match: 'temp', kind, polygon, stand, aliases });

export const HUMANITIES_PLACES: Place[] = [
  temp(
    'clock',
    '시계탑 건물',
    '건물',
    '780,205 880,178 905,215 900,300 840,318 780,275',
    [800, 395],
    ['본관', '시계탑'],
  ),
  temp(
    'main',
    '중앙 대형 건물',
    '건물',
    '862,292 1118,290 1140,375 1100,440 870,440',
    [990, 462],
    ['중앙', '도서관'],
  ),
  temp(
    'nw-orange',
    '북서 주황 건물',
    '건물',
    '460,150 652,112 660,172 520,232 466,200',
    [470, 365],
  ),
  temp(
    'nw-group',
    '북서 건물군',
    '건물',
    '395,190 540,240 622,300 600,372 500,392 400,262',
    [560, 402],
  ),
  temp('n-teal', '북중앙 청록 건물', '건물', '616,170 735,212 736,300 642,342 620,252', [690, 358]),
  temp('ne-group', '북동 건물군', '건물', '890,110 1076,190 1072,262 962,252 902,204', [1108, 262]),
  temp(
    'e-group',
    '동측 건물군',
    '건물',
    '1125,160 1316,190 1322,292 1152,312 1130,252',
    [1140, 338],
  ),
  temp(
    'e-mid',
    '동측 중간 건물',
    '건물',
    '1146,292 1340,312 1335,362 1222,392 1152,352',
    [1165, 395],
  ),
  temp(
    'e-teal',
    '동측 대형 청록 건물',
    '건물',
    '1186,352 1420,382 1432,490 1292,552 1190,482',
    [1250, 568],
  ),
  temp(
    'hanok',
    '한옥 구역',
    '건물',
    '1262,462 1562,470 1642,702 1352,782 1262,612',
    [1445, 705],
    ['전통', '한옥'],
  ),
  temp(
    's-group',
    '남측 건물군',
    '건물',
    '1030,632 1192,652 1282,762 1162,832 1090,772',
    [1050, 705],
  ),
  temp(
    'w-gym',
    '서측 체육관 건물',
    '건물',
    '115,332 366,352 302,482 192,492 115,462',
    [232, 508],
    ['체육관'],
  ),
  temp('w-small', '서측 소건물', '건물', '80,512 206,552 206,622 110,592', [150, 645]),
  temp('field', '운동장', '운동장', '215,522 500,520 500,636 242,692', [360, 612], ['축구장']),
  temp('court', '농구장', '운동장', '470,500 600,520 600,612 522,632', [545, 592]),
  temp(
    'amphi',
    '원형 광장',
    '광장',
    '720,440 852,440 852,542 742,552',
    [790, 572],
    ['원형극장', '분수'],
  ),
  temp(
    'lawn',
    '잔디 광장',
    '광장',
    '892,470 1140,470 1232,592 1002,662 842,602',
    [1030, 560],
    ['잔디'],
  ),
];
