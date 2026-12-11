export function recruitmentLabel(start: string | null, end: string | null, check = false) {
  const dates =
    start && end ? `${start} ~ ${end}` : start ? `시작일 ${start}` : end ? `종료일 ${end}` : '';
  if (!dates) return '모집 정보 확인 필요';
  return check ? `모집 정보 확인 필요 · ${dates}` : dates;
}

const MEETING_LABELS = ['동아리방', '활동 일정', '공식 채널', '홈페이지', '출처', '모집 상태'];

const COUNCIL_LABELS = [
  '학생회',
  '캠퍼스',
  '주요 담당 업무',
  '공식 채널',
  '인스타그램',
  '홈페이지',
  '공식 홈페이지',
  '출처',
  '공식 정보 출처',
];

export function meetingFields(text: string | null, council = false) {
  const items: [string, string][] = [];
  let recruitmentNeedsCheck = false;
  for (const line of text?.split('\n') ?? []) {
    if (!line.trim()) continue;
    if (council) {
      const field = councilField(line);
      if (field?.[1]) items.push(field);
      continue;
    }
    const separator = line.indexOf(' · ');
    const label = line.slice(0, separator);
    const value = line.slice(separator + 3).trim();
    if (separator < 0 || !MEETING_LABELS.includes(label) || !value) {
      items.push(['활동 안내', line.trim()]);
    } else if (label === '모집 상태' && value === '확인 필요') {
      recruitmentNeedsCheck = true;
    } else {
      items.push([label, value]);
    }
  }
  return { items, recruitmentNeedsCheck };
}

function councilField(line: string): [string, string] | null {
  const match = /^\s*([^·:]+?)\s*[·:]\s*(.*)$/u.exec(line.trim());
  return match && COUNCIL_LABELS.includes(match[1].trim())
    ? [match[1].trim(), match[2].trim()]
    : null;
}

export function activityApplyLink(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

/** "instagram @club, youtube @ch" -> parts; only an Instagram handle becomes a link (the booklet's account). */
export function channelParts(value: string): { text: string; href: string | null }[] {
  return value.split(', ').map((part) => {
    const m = /^instagram @([A-Za-z0-9._]{1,30})$/.exec(part.trim());
    return { text: part.trim(), href: m ? `https://www.instagram.com/${m[1]}/` : null };
  });
}

/** Only a club whose recruitment dates are confirmed and not over counts as "지금 지원 가능". */
export function openNow(
  a: { recruitStart: string | null; recruitEnd: string | null; needsCheck?: boolean },
  today: string,
): boolean {
  return (
    !a.needsCheck &&
    !!a.recruitEnd &&
    (!a.recruitStart || a.recruitStart <= today) &&
    today <= a.recruitEnd
  );
}

export function councilMeetingLink(label: string, value: string) {
  if (
    label === '홈페이지' ||
    label === '공식 홈페이지' ||
    label === '출처' ||
    label === '공식 정보 출처'
  ) {
    const href = activityApplyLink(value);
    const source = label.endsWith('출처');
    return href ? { href, text: source ? '공식 정보 출처' : '공식 홈페이지', note: null } : null;
  }
  if (label === '공식 채널' || label === '인스타그램') {
    const url = /https?:\/\/[^\s()]+/i.exec(value);
    if (!url) return null;
    const href = activityApplyLink(url[0]);
    if (href && ['instagram.com', 'www.instagram.com'].includes(new URL(href).hostname)) {
      const note = value
        .slice(url.index + url[0].length)
        .trim()
        .replace(/^\((.*)\)$/, '$1');
      return { href, text: '인스타그램', note: note || null };
    }
  }
  return null;
}

export function councilDetails(description: string, meetingInfo: string | null) {
  const introLines = description
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const fields = meetingFields([meetingInfo, description].filter(Boolean).join('\n'), true).items;
  const council = fields.find(([label]) => label === '학생회')?.[1];
  const duties = [
    ...new Set(
      fields
        .filter(([label]) => label === '주요 담당 업무')
        .flatMap(([, value]) =>
          value
            .split(' / ')
            .map((duty) => duty.trim())
            .filter(Boolean),
        ),
    ),
  ];
  const links = new Map<string, NonNullable<ReturnType<typeof councilMeetingLink>>>();
  for (const [label, value] of fields) {
    const link = councilMeetingLink(label, value);
    if (!link) continue;
    const existing = links.get(link.text);
    if (!existing || (link.href === existing.href && link.note && !existing.note))
      links.set(link.text, link);
  }
  const source = links.get('공식 정보 출처');
  const related = [...links.values()].filter((link) => link !== source);
  const repeated = new Set([
    ...fields.map(([, value]) => value),
    ...duties,
    ...[...links.values()].map((link) => link.href),
  ]);
  const intro = introLines.filter((line) => !repeated.has(line) && !councilField(line)).join('\n');
  return { intro, council, duties, related, source };
}
