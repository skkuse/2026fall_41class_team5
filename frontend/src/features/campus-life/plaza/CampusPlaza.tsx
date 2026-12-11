import { useState } from 'react';
import { api, ApiClientError, put } from '../../../lib/api';
import { useApi } from '../../../lib/useApi';
import { Button } from '../../../ui/Button';
import { Card } from '../../../ui/Card';
import { Empty, ErrorView, Loading } from '../../../ui/StateViews';
import { AvatarEditor, AvatarRenderer, type AvatarConfig } from '../avatar/AvatarRenderer';
import { CAMPUSES, type CampusId } from './campusScenes';
import { IsometricCampus, type Resident } from './IsometricCampus';
import { CheckInPanel, type CheckIn } from './preview/CheckInPanel';
import { MapPreview } from './preview/MapPreview';
import { HUMANITIES_PLACES } from './preview/placesHumanities';
import { placeById, title } from './preview/places';
import { MyMeetups } from './MyMeetups';
import {
  applicationErrorMessage,
  meetupAction,
  meetupBadges,
  timeRange,
  type PlazaMeetup,
  type PlazaProfile,
} from './model';

type Status = {
  statusId: string;
  preset: string | null;
  customText: string | null;
  expiresAt: string;
  updatedAt: string;
  campusId?: string | null;
  buildingId?: string | null;
};
type Profile = PlazaProfile & {
  avatarAppearance?: AvatarConfig;
  status?: Status | null;
  avatar?: string;
  exchangeOptIn?: boolean;
  campusId?: string | null;
  buildingId?: string | null;
};
type LoungeResponse = { profiles: Profile[]; meetups: PlazaMeetup[] };
type Requests = {
  incoming: { requestId: string; requesterId: string }[];
  outgoing: { requestId: string; targetId: string }[];
};
type Visibility = 'public' | 'friends' | 'selected' | 'private';

const PRESETS = [
  '밥 먹는 중',
  '같이 공부해요',
  '커피 한잔해요',
  '운동할 사람?',
  '이야기 나눠요',
  '집중하는 중',
];
const DURATIONS = [
  [1, '1시간'],
  [3, '3시간'],
  [8, '8시간'],
  [24, '하루'],
] as const;
const MAPS = [
  ['v3', '3D 지도', '/campus-preview/nsc-campus-background-v3.webp'],
  ['v1', '이전 배경(V1)', '/campus-preview/nsc-campus-background-v1.webp'],
  ['drawing', '기존 그림', ''],
] as const;
const HUMANITIES_MAP = '/campus-preview/hss-campus-background-v3.webp';
type MapKind = (typeof MAPS)[number][0];
const age = (iso: string) => {
  const minutes = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  if (minutes < 1) return '방금 직접 설정';
  return minutes < 60
    ? `${minutes}분 전 직접 설정`
    : `${Math.floor(minutes / 60)}시간 전 직접 설정`;
};
const until = (iso: string) =>
  new Date(iso).toLocaleString('ko-KR', { weekday: 'short', hour: 'numeric', minute: '2-digit' });
const statusText = (status?: Status | null) => status?.customText || status?.preset || '';
const field = 'min-h-11 rounded-lg border border-line bg-surface px-2';
const chip = (on: boolean) =>
  `min-h-11 min-w-11 rounded-full px-3 text-sm ${on ? 'bg-brand text-surface' : 'bg-brand-soft text-brand'}`;

export function CampusPlaza() {
  const lounge = useApi<LoungeResponse>('/social/lounge');
  const profile = useApi<Profile>('/social/profile');
  const friends = useApi<{ friends: string[] }>('/social/friends');
  const requests = useApi<Requests>('/social/friends/requests');
  const [listMode, setListMode] = useState(false);
  const [campus, setCampus] = useState<CampusId>(() =>
    localStorage.getItem('cp-plaza-campus') === 'humanities' ? 'humanities' : 'natural',
  );
  const [mapKind, setMapKind] = useState<MapKind>(() => {
    const saved = localStorage.getItem('cp-plaza-map');
    return saved === 'v1' || saved === 'drawing' ? saved : 'v3';
  });
  const [candidateMissing, setCandidateMissing] = useState(false);
  const [draft, setDraft] = useState<AvatarConfig | null>(null);
  const [preset, setPreset] = useState(PRESETS[0]);
  const [custom, setCustom] = useState('');
  const [visibility, setVisibility] = useState<Visibility>('friends');
  const [selected, setSelected] = useState<string[]>([]);
  const [hours, setHours] = useState(3);
  const [feedback, setFeedback] = useState('');
  const [busy, setBusy] = useState(false);
  const [reporting, setReporting] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  // Failures the server keeps no state for (full, closed, blocked); shown under the meetup.
  const [meetupNotes, setMeetupNotes] = useState<Record<string, string>>({});
  // A new account needs a nickname before applying; this is the meetup waiting for it.
  const [nicknameFor, setNicknameFor] = useState<string | null>(null);
  const [nickname, setNickname] = useState('');
  const [meetupBusy, setMeetupBusy] = useState<string | null>(null);

  // The map opens on my own place, so it waits for my profile too.
  if ((lounge.loading && !lounge.data) || (profile.loading && !profile.data)) return <Loading />;
  if (lounge.error) return <ErrorView error={lounge.error} onRetry={lounge.reload} />;

  const me = profile.data;
  const others = (lounge.data?.profiles ?? []).filter((p) => p.userId !== me?.userId);
  const friendIds = new Set(friends.data?.friends ?? []);
  const nameOf = (id: string) => lounge.data?.profiles.find((p) => p.userId === id)?.nickname || id;
  const avatar = draft ?? me?.avatarAppearance ?? {};
  const residents: Resident[] = [
    ...(me
      ? [
          {
            id: me.userId ?? 'me',
            name: '나',
            appearance: avatar,
            status: statusText(me.status),
            placeId: me.status?.buildingId,
            me: true,
          },
        ]
      : []),
    ...others.map((p) => ({
      id: p.userId,
      name: p.nickname,
      appearance: p.avatarAppearance,
      status: statusText(p.status),
      placeId: p.status?.buildingId,
    })),
  ];

  const reload = () => {
    lounge.reload();
    profile.reload();
    friends.reload();
    requests.reload();
  };
  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await action();
      setFeedback(done);
      reload();
    } catch (error) {
      setFeedback(error instanceof ApiClientError ? error.message : '요청에 실패했어요.');
    } finally {
      setBusy(false);
    }
  };
  const noteFor = (meetupId: string, note: string) =>
    setMeetupNotes((current) => ({ ...current, [meetupId]: note }));
  const applyTo = async (meetup: PlazaMeetup) => {
    setMeetupBusy(meetup.meetupId);
    try {
      await api('POST', `/social/meetups/${meetup.meetupId}/applications`);
      noteFor(meetup.meetupId, '');
    } catch (error) {
      const code = error instanceof ApiClientError ? error.code : 'ERROR';
      if (code === 'PROFILE_REQUIRED') {
        setNickname(me?.nickname ?? '');
        setNicknameFor(meetup.meetupId);
      } else {
        // Duplicate or expired: the reloaded list already shows why.
        const kept = code !== 'DUPLICATE_APPLICATION' && code !== 'EXPIRED';
        noteFor(meetup.meetupId, kept ? applicationErrorMessage(code) : '');
      }
    } finally {
      setMeetupBusy(null);
      lounge.reload();
    }
  };
  const cancelApplication = async (meetup: PlazaMeetup) => {
    if (!meetup.myApplication) return;
    setMeetupBusy(meetup.meetupId);
    try {
      await api(
        'DELETE',
        `/social/meetups/${meetup.meetupId}/applications/${meetup.myApplication.applicationId}`,
      );
      noteFor(meetup.meetupId, '신청을 취소했어요.');
    } catch {
      noteFor(meetup.meetupId, '신청을 취소하지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      setMeetupBusy(null);
      lounge.reload();
    }
  };
  // Saves only the nickname; the rest of the stored profile is sent back unchanged.
  const saveNicknameAndApply = async (meetup: PlazaMeetup) => {
    const name = nickname.trim();
    if (!name || name.length > 30) {
      noteFor(meetup.meetupId, '닉네임은 1~30자로 입력해 주세요.');
      return;
    }
    try {
      await put('/social/profile', {
        nickname: name,
        avatar: me?.avatar ?? 'sun',
        interests: me?.interests ?? [],
        visibility: me?.visibility ?? 'private',
        exchangeOptIn: me?.exchangeOptIn ?? false,
        campusId: me?.campusId,
        buildingId: me?.buildingId,
        avatarAppearance: me?.avatarAppearance ?? {},
      });
    } catch (error) {
      noteFor(
        meetup.meetupId,
        error instanceof ApiClientError ? error.message : '닉네임을 저장하지 못했어요.',
      );
      return;
    }
    setNicknameFor(null);
    profile.reload();
    await applyTo(meetup);
  };
  // The profile endpoint replaces the whole record, so send every stored field back.
  const saveAvatar = () =>
    run(
      () =>
        put('/social/profile', {
          nickname: me?.nickname || '새 친구',
          avatar: me?.avatar ?? 'sun',
          interests: me?.interests ?? [],
          visibility: me?.visibility ?? 'private',
          exchangeOptIn: me?.exchangeOptIn ?? false,
          campusId: me?.campusId,
          buildingId: me?.buildingId,
          avatarAppearance: avatar,
        }),
      '아바타를 저장했어요.',
    );
  const shareStatus = () =>
    run(
      () =>
        api('POST', '/social/status', {
          preset: custom.trim() ? undefined : preset,
          customText: custom.trim() || undefined,
          visibility,
          selectedFriendIds: visibility === 'selected' ? selected : [],
          // Changing the words keeps the place I checked in to.
          campusId: me?.status?.campusId ?? undefined,
          buildingId: me?.status?.buildingId ?? undefined,
          expiresAt: new Date(Date.now() + hours * 3600000).toISOString(),
        }),
      '상태를 공유했어요. 정한 시간이 지나면 자동으로 사라져요.',
    );

  const checkIn = (placeId: string, input: CheckIn) => {
    const place = placeById(placeId)!;
    return run(
      () =>
        api('POST', '/social/status', {
          preset: input.preset ?? undefined,
          customText: input.customText || undefined,
          visibility: input.visibility,
          campusId: 'natural',
          buildingId: placeId,
          expiresAt: new Date(Date.now() + input.hours * 3600000).toISOString(),
        }),
      `${title(place)}에 체크인했어요.`,
    );
  };
  const checkOut = () =>
    run(
      () => api('DELETE', `/social/status/${me?.status?.statusId}`),
      '체크아웃했어요. 상태도 함께 지웠어요.',
    );
  const myCheckIn = me?.status
    ? {
        placeId: me.status.buildingId ?? null,
        text: statusText(me.status),
        until: until(me.status.expiresAt),
      }
    : null;
  const mapSrc = campus === 'humanities' ? HUMANITIES_MAP : MAPS.find(([id]) => id === mapKind)![2];

  return (
    <section aria-labelledby="plaza-title" className="space-y-4 py-2">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 id="plaza-title" className="text-2xl font-semibold text-brand">
            캠퍼스 광장
          </h1>
          <p className="mt-1 text-sm text-muted">
            친구가 직접 남긴 상태를 둘러보고 밥약과 스터디로 이어 보세요. 시연용 합성 데이터예요.
          </p>
        </div>
        <div className="flex gap-2" role="group" aria-label="광장 보기 방식">
          <button
            type="button"
            aria-pressed={!listMode}
            className={chip(!listMode)}
            onClick={() => setListMode(false)}
          >
            광장 보기
          </button>
          <button
            type="button"
            aria-pressed={listMode}
            className={chip(listMode)}
            onClick={() => setListMode(true)}
          >
            목록 보기
          </button>
        </div>
      </header>

      {!listMode && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <div className="flex flex-wrap gap-2" role="group" aria-label="캠퍼스 선택">
              {(Object.keys(CAMPUSES) as CampusId[]).map((id) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={campus === id}
                  className={chip(campus === id)}
                  onClick={() => {
                    localStorage.setItem('cp-plaza-campus', id);
                    setCandidateMissing(false);
                    setCampus(id);
                  }}
                >
                  {CAMPUSES[id].label}
                </button>
              ))}
            </div>
          </div>
          {candidateMissing && (
            <p role="status" className="text-sm text-muted">
              배경 파일이 없어 기존 그림을 보여줘요.
            </p>
          )}
          {mapSrc && !candidateMissing ? (
            <MapPreview
              key={`${campus}-${mapKind}`}
              places={campus === 'humanities' ? HUMANITIES_PLACES : undefined}
              campusName={CAMPUSES[campus].label}
              src={mapSrc}
              residents={residents}
              myPlaceId={me?.status?.buildingId ?? null}
              onUnavailable={() => setCandidateMissing(true)}
              panel={(place, here, show) => (
                <CheckInPanel
                  place={place}
                  people={here}
                  mine={myCheckIn}
                  presets={PRESETS}
                  busy={busy}
                  feedback={feedback}
                  onCheckIn={checkIn}
                  onCheckOut={checkOut}
                  onShow={show}
                />
              )}
            />
          ) : (
            <IsometricCampus campus={campus} residents={residents} />
          )}
          {campus === 'natural' && (
            <div className="flex flex-wrap gap-2" role="group" aria-label="지도 그림 선택">
              {MAPS.map(([id, text]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={mapKind === id}
                  className={chip(mapKind === id)}
                  onClick={() => {
                    localStorage.setItem('cp-plaza-map', id);
                    setCandidateMissing(false);
                    setMapKind(id);
                  }}
                >
                  {text}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* The map panel shows its own copy next to the check-in button. */}
      {feedback && (listMode || !mapSrc || candidateMissing) && (
        <p role="status" className="rounded-xl bg-brand-soft p-3 text-sm">
          {feedback}
        </p>
      )}

      <Card>
        <h2 className="font-semibold">친구와 이웃</h2>
        <p className="mt-1 text-xs text-muted">합성 프로필 · 실시간 접속 아님</p>
        {(requests.data?.incoming ?? []).map((r) => (
          <div
            key={r.requestId}
            className="mt-2 flex flex-wrap items-center gap-2 rounded-xl bg-brand-soft p-3 text-sm"
          >
            <span className="mr-auto">{nameOf(r.requesterId)} 님의 친구 요청</span>
            <Button
              disabled={busy}
              onClick={() =>
                run(
                  () => api('POST', `/social/friends/requests/${r.requestId}/accept`),
                  '친구가 됐어요.',
                )
              }
            >
              수락
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() =>
                run(
                  () => api('POST', `/social/friends/requests/${r.requestId}/decline`),
                  '요청을 거절했어요.',
                )
              }
            >
              거절
            </Button>
          </div>
        ))}
        <ul className="mt-2 divide-y divide-line">
          {others.map((p) => {
            const sent = requests.data?.outgoing.find((r) => r.targetId === p.userId);
            return (
              <li key={p.userId} className="flex flex-wrap items-center gap-3 py-3">
                <AvatarRenderer
                  config={p.avatarAppearance}
                  size={48}
                  label={`${p.nickname} 아바타`}
                />
                <div className="mr-auto min-w-0">
                  <strong className="block truncate">
                    {p.nickname}
                    {friendIds.has(p.userId) && (
                      <span className="ml-2 text-xs text-brand">친구</span>
                    )}
                  </strong>
                  <span className="text-xs text-muted">
                    {p.status
                      ? `${statusText(p.status)} · ${age(p.status.updatedAt)}`
                      : '공유한 상태 없음'}
                  </span>
                </div>
                {friendIds.has(p.userId) ? (
                  <Button
                    variant="ghost"
                    disabled={busy}
                    onClick={() =>
                      run(() => api('DELETE', `/social/friends/${p.userId}`), '친구를 삭제했어요.')
                    }
                  >
                    친구 삭제
                  </Button>
                ) : sent ? (
                  <Button
                    variant="ghost"
                    disabled={busy}
                    onClick={() =>
                      run(
                        () => api('POST', `/social/friends/requests/${sent.requestId}/cancel`),
                        '요청을 취소했어요.',
                      )
                    }
                  >
                    요청 취소
                  </Button>
                ) : (
                  <Button
                    variant="secondary"
                    disabled={busy}
                    onClick={() =>
                      run(
                        () => api('POST', '/social/friends/requests', { targetId: p.userId }),
                        '친구 요청을 보냈어요.',
                      )
                    }
                  >
                    친구 요청
                  </Button>
                )}
                <Button
                  variant="ghost"
                  disabled={busy}
                  onClick={() =>
                    run(
                      () => api('POST', `/social/block/${p.userId}`),
                      '차단했어요. 서로의 상태가 보이지 않아요.',
                    )
                  }
                >
                  차단
                </Button>
                <Button
                  variant="ghost"
                  onClick={() => {
                    setReporting(p.userId);
                    setReason('');
                  }}
                >
                  신고
                </Button>
                {reporting === p.userId && (
                  <form
                    className="flex w-full flex-wrap gap-2"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void run(
                        () => api('POST', `/social/report/${p.userId}`, { reason }),
                        '신고를 기록했어요.',
                      );
                      setReporting(null);
                    }}
                  >
                    <input
                      aria-label="신고 사유"
                      required
                      maxLength={500}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      placeholder="신고 사유"
                      className={`${field} min-w-0 flex-1`}
                    />
                    <Button type="submit" disabled={busy}>
                      보내기
                    </Button>
                    <Button variant="ghost" onClick={() => setReporting(null)}>
                      닫기
                    </Button>
                  </form>
                )}
              </li>
            );
          })}
        </ul>
        {!others.length && <Empty>공개 프로필이 아직 없어요.</Empty>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="font-semibold">내 상태</h2>
          <p className="mt-1 text-sm text-muted">
            {me?.status
              ? `지금: ${statusText(me.status)} · ${until(me.status.expiresAt)}까지`
              : '공유 중인 상태가 없어요.'}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {PRESETS.map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={preset === item && !custom}
                className={chip(preset === item && !custom)}
                onClick={() => {
                  setPreset(item);
                  setCustom('');
                }}
              >
                {item}
              </button>
            ))}
          </div>
          <input
            aria-label="직접 입력 상태"
            maxLength={140}
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
            placeholder="직접 상태를 적어 보세요"
            className={`${field} mt-3 w-full`}
          />
          <div className="mt-3 flex flex-wrap gap-3 text-sm">
            <label>
              공개 범위{' '}
              <select
                value={visibility}
                onChange={(e) => setVisibility(e.target.value as Visibility)}
                className={field}
              >
                <option value="friends">친구에게</option>
                <option value="selected">선택한 친구에게</option>
                <option value="public">모두에게</option>
                <option value="private">나만</option>
              </select>
            </label>
            <label>
              유지 시간{' '}
              <select
                value={hours}
                onChange={(e) => setHours(Number(e.target.value))}
                className={field}
              >
                {DURATIONS.map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {visibility === 'selected' && (
            <fieldset className="mt-2 flex flex-wrap gap-3 text-sm">
              <legend className="text-muted">보여 줄 친구</legend>
              {[...friendIds].map((id) => (
                <label key={id} className="flex min-h-11 items-center gap-1">
                  <input
                    type="checkbox"
                    checked={selected.includes(id)}
                    onChange={(e) =>
                      setSelected(
                        e.target.checked ? [...selected, id] : selected.filter((x) => x !== id),
                      )
                    }
                  />
                  {nameOf(id)}
                </label>
              ))}
              {!friendIds.size && <span>아직 친구가 없어요.</span>}
            </fieldset>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              disabled={busy || (visibility === 'selected' && !selected.length)}
              onClick={shareStatus}
            >
              상태 공유
            </Button>
            {me?.status && (
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() =>
                  run(
                    () => api('DELETE', `/social/status/${me.status?.statusId}`),
                    '상태를 지웠어요.',
                  )
                }
              >
                지금 지우기
              </Button>
            )}
          </div>
        </Card>
        <Card>
          <h2 className="font-semibold">내 아바타</h2>
          <p className="mt-1 text-sm text-muted">저장하면 다시 접속해도 유지돼요.</p>
          <div className="mt-3">
            <AvatarEditor value={avatar} onChange={setDraft} />
          </div>
          <Button className="mt-4" disabled={busy || !me} onClick={saveAvatar}>
            아바타 저장
          </Button>
        </Card>
      </div>

      <MyMeetups
        onChanged={reload}
        today={new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10)}
      />
      <Card>
        <h2 className="font-semibold">열린 밥약·스터디</h2>
        <p className="text-xs text-muted">
          &apos;내 공강&apos;은 내 시간표로만 계산해요. 다른 사람의 시간표는 보이지 않아요.
        </p>
        <ul className="mt-2 divide-y divide-line">
          {(lounge.data?.meetups ?? []).map((meetup) => {
            const action = meetupAction(meetup);
            const note = meetupNotes[meetup.meetupId] || ('note' in action ? action.note : '');
            const busyHere = meetupBusy === meetup.meetupId;
            return (
              <li key={meetup.meetupId} className="py-3">
                <div className="flex items-center justify-between gap-2">
                  <span className={meetup.isPast ? 'text-muted' : undefined}>
                    <strong>{meetup.title}</strong>
                    <span className="block text-xs text-muted">
                      {meetup.date} {timeRange(meetup.time, meetup.durationMinutes)} ·{' '}
                      {meetup.campus}
                      {meetup.place ? ` · ${meetup.place}` : ''}
                      {meetup.acceptedCount !== undefined &&
                        ` · 남은 자리 ${meetup.capacity - meetup.acceptedCount}`}
                    </span>
                    {meetupBadges(meetup).length > 0 && (
                      <span className="mt-1 flex flex-wrap gap-1">
                        {meetupBadges(meetup).map((b) => (
                          <span
                            key={b}
                            className="rounded-full bg-brand-soft px-2 py-0.5 text-xs text-brand"
                          >
                            {b}
                          </span>
                        ))}
                      </span>
                    )}
                    {note && (
                      <span role="status" className="block text-xs text-muted">
                        {note}
                      </span>
                    )}
                  </span>
                  {meetup.myApplication?.status === 'accepted' && (
                    <Button
                      variant="secondary"
                      disabled={meetup.inCalendar || busyHere}
                      onClick={() =>
                        void api('POST', `/social/meetups/${meetup.meetupId}/calendar`).then(
                          () => {
                            noteFor(meetup.meetupId, '내 일정에 넣었어요.');
                            reload();
                          },
                          () => noteFor(meetup.meetupId, '일정에 넣지 못했어요.'),
                        )
                      }
                    >
                      {meetup.inCalendar ? '일정에 있음' : '일정에 추가'}
                    </Button>
                  )}
                  <Button
                    variant="secondary"
                    disabled={action.kind === 'none' || busyHere}
                    onClick={() =>
                      void (action.kind === 'cancel' ? cancelApplication(meetup) : applyTo(meetup))
                    }
                  >
                    {busyHere ? '처리 중…' : action.label}
                  </Button>
                </div>
                {nicknameFor === meetup.meetupId && (
                  <form
                    className="mt-2 flex flex-wrap items-end gap-2 rounded-lg bg-brand-soft p-3"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void saveNicknameAndApply(meetup);
                    }}
                  >
                    <label className="grid min-w-0 flex-1 gap-1 text-sm">
                      광장에서 쓸 닉네임이 있어야 신청할 수 있어요.
                      <input
                        className={field}
                        value={nickname}
                        maxLength={30}
                        autoFocus
                        onChange={(event) => setNickname(event.target.value)}
                      />
                    </label>
                    <Button type="submit">저장하고 신청</Button>
                    <Button type="button" variant="ghost" onClick={() => setNicknameFor(null)}>
                      닫기
                    </Button>
                  </form>
                )}
              </li>
            );
          })}
        </ul>
        {!lounge.data?.meetups.length && <Empty>열린 모임이 아직 없어요.</Empty>}
      </Card>
    </section>
  );
}
export default CampusPlaza;
