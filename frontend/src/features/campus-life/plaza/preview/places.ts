// Places traced by eye on the V3 background (image pixels). Numbers and names follow the official
// campus map's legend; the match was made by comparing the two pictures and is not verified on site.
export type P = [number, number];
export const MAP_W = 1671;
export const MAP_H = 941;

export type Place = {
  /** Stored as the check-in location, so it must stay stable. */
  id: string;
  /** Official numbers (strings); empty while the match is unknown. */
  numbers: string[];
  name: string;
  match: 'matched' | 'group' | 'temp';
  kind: '건물' | '운동장' | '광장' | '보행 공간';
  polygon: P[];
  /** Where the name sits (usually the top of the outline). */
  label: P;
  /** Ground point where feet touch; never on a roof or wall. */
  stand: P;
  aliases?: string[];
};

export const MATCH_NOTE: Record<Place['match'], string> = {
  matched: '공식 캠퍼스맵과 그림을 대조했어요 (현장 확인 전)',
  group: '붙어 있는 건물 묶음이에요 (개별 경계 미확정)',
  temp: '임시 식별자예요 (실제 명칭 미확정)',
};

const pts = (s: string): P[] => s.split(' ').map((v) => v.split(',').map(Number) as P);
type Input = Omit<Place, 'polygon' | 'label' | 'stand'> & {
  polygon: string;
  stand: P;
  label?: P;
};
export const place = ({ polygon, label, ...rest }: Input): Place => {
  const points = pts(polygon);
  const xs = points.map((p) => p[0]);
  const top = Math.min(...points.map((p) => p[1]));
  return {
    ...rest,
    polygon: points,
    label: label ?? [(Math.min(...xs) + Math.max(...xs)) / 2, top],
  };
};
const one = (
  no: string,
  name: string,
  kind: Place['kind'],
  polygon: string,
  stand: P,
  aliases?: string[],
) =>
  place({ id: `nsc-${no}`, numbers: [no], name, match: 'matched', kind, polygon, stand, aliases });

export const PLACES: Place[] = [
  one(
    '48',
    '삼성학술정보관',
    '건물',
    '851,293 909,271 949,268 973,287 973,296 994,299 994,311 1022,321 1015,344 1015,376 999,377 999,389 949,404 919,403 902,394 886,397 836,376 832,344 841,321 852,307',
    [1040, 375],
    ['도서관', '학술정보관'],
  ),
  one(
    '03',
    '학생회관',
    '건물',
    '720,353 748,343 856,384 884,400 884,440 840,441 720,385',
    [786, 432],
  ),
  one(
    '04',
    '복지회관',
    '건물',
    '593,398 620,385 687,420 686,448 660,463 593,433',
    [640, 470],
    ['복지', '우리은행'],
  ),
  one(
    '05',
    '수성관',
    '건물',
    '550,535 597,510 597,488 673,457 697,467 698,442 737,423 800,455 799,493 790,502 789,525 653,597 642,592 613,600 550,563',
    [712, 592],
  ),
  one('70', '대강당', '건물', '706,622 743,603 817,647 817,677 788,697 707,647', [748, 692]),
  one(
    '71',
    '의학관',
    '건물',
    '797,537 850,520 877,529 937,504 920,499 962,467 978,464 1017,487 1037,502 1037,567 1002,590 972,599 890,642 868,645 850,639 838,642 797,614',
    [962, 652],
    ['의과대학'],
  ),
  one(
    '72',
    '체육관',
    '건물',
    '435,670 495,646 503,647 503,632 545,613 545,618 593,595 633,615 633,630 662,645 659,673 603,703 570,683 568,690 540,697 568,707 565,733 503,768 433,727',
    [606, 716],
  ),
  one(
    '85',
    '산학협력센터',
    '건물',
    '673,170 713,157 713,152 730,147 773,168 772,210 743,223 720,213 675,220',
    [790, 206],
  ),
  one(
    '99',
    '모듈러',
    '건물',
    '1089,453 1118,442 1178,418 1212,432 1238,452 1237,480 1158,512 1090,483',
    [1150, 524],
    ['모듈러동'],
  ),
  one(
    '24',
    '공학실습동',
    '건물',
    '1183,192 1203,183 1223,188 1223,170 1245,162 1275,173 1275,193 1287,188 1363,220 1363,247 1347,253 1340,245 1340,277 1317,287 1183,220',
    [1252, 268],
  ),
  one(
    '81',
    '제1종합연구동',
    '건물',
    '1373,239 1430,210 1430,182 1450,173 1518,197 1518,247 1500,257 1410,297 1393,292 1373,280',
    [1420, 306],
  ),
  one(
    '83',
    '제2종합연구동',
    '건물',
    '1223,108 1278,86 1307,98 1307,122 1325,117 1353,129 1352,152 1387,143 1415,155 1414,200 1360,217 1330,207 1328,195 1300,190 1275,177 1273,163 1253,160 1223,152',
    [1368, 228],
  ),
  place({
    id: 'nsc-eng1',
    numbers: ['21', '22', '23'],
    name: '제1공학관',
    match: 'group',
    kind: '건물',
    polygon:
      '970,227 1050,192 1050,183 1065,182 1087,197 1087,228 1097,223 1137,225 1153,235 1153,265 1057,310 1030,300 1030,277 973,253',
    stand: [1100, 301],
    aliases: ['공대', '공과대학', '정보통신대학'],
  }),
  place({
    id: 'nsc-sci',
    numbers: ['31', '32', '51', '61', '62'],
    name: '과학관·기초학문관·생명공학관',
    match: 'group',
    kind: '건물',
    polygon:
      '502,288 549,267 588,209 639,188 659,199 659,227 683,232 683,247 662,279 672,284 706,270 734,219 756,219 777,209 789,215 789,230 802,230 824,240 823,265 802,289 802,305 749,329 709,307 699,309 656,330 622,310 577,332 541,309 519,320 502,312',
    stand: [610, 340],
    aliases: ['제1과학관', '제2과학관', '자연과학대학'],
  }),
  place({
    id: 'nsc-dorm-w',
    numbers: ['91', '98'],
    name: '기숙사 인관·신관',
    match: 'group',
    kind: '건물',
    polygon:
      '166,296 181,280 206,265 207,240 280,239 281,248 330,231 345,223 345,201 378,180 401,190 398,173 415,165 415,136 431,128 453,135 453,173 441,210 420,240 420,261 381,270 351,291 275,318 256,315 210,315 198,320 185,338 166,335',
    stand: [362, 306],
    aliases: ['기숙사', '봉룡학사'],
  }),
  one(
    '06',
    '대운동장',
    '운동장',
    '116,427 123,412 153,395 193,387 233,388 266,398 340,458 348,472 346,488 326,505 300,517 260,525 220,522 193,512 123,448',
    [245, 470],
    ['트랙'],
  ),
  one('07', '축구장', '운동장', '245,552 373,497 485,567 483,587 347,648 260,590', [370, 580]),
  one(
    '02',
    '글로벌광장',
    '광장',
    '890,449 1100,401 1134,425 1012,471 975,465 915,495',
    [1010, 450],
    ['잔디'],
  ),
  place({
    id: 'nsc-t-s02',
    numbers: [],
    name: 'S-02 남측 포장 광장',
    match: 'temp',
    kind: '광장',
    polygon: '903,647 973,602 1040,569 1067,557 1107,592 1057,629 1010,655 960,684 915,680',
    stand: [1030, 632],
  }),
  place({
    id: 'nsc-t-w01',
    numbers: [],
    name: 'W-01 계단 앞 보행로',
    match: 'temp',
    kind: '보행 공간',
    polygon: '877,454 900,428 953,418 1003,402 1043,385 1090,397 1000,427 903,450',
    stand: [975, 424],
  }),
];

export const placeById = (id?: string | null, list: Place[] = PLACES) =>
  list.find((p) => p.id === id) ?? null;
export const title = (p: Place) => (p.numbers.length ? `${p.numbers.join('·')} ${p.name}` : p.name);

const squash = (s: string) => s.replace(/[\s·-]/g, '').toLowerCase();
/** Matches name, alias or temporary id by substring, and an official number exactly. */
export function searchPlaces(query: string, list: Place[] = PLACES): Place[] {
  const q = squash(query);
  if (!q) return [];
  if (/^\d+$/.test(q)) return list.filter((p) => p.numbers.some((n) => Number(n) === Number(q)));
  return list.filter((p) => [p.name, ...(p.aliases ?? [])].some((s) => squash(s).includes(q)));
}
