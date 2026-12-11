import { useState } from 'react';
import { Button } from '../../../../ui/Button';
import { MATCH_NOTE, placeById, title, type Place } from './places';

export type CheckIn = {
  preset: string | null;
  customText: string;
  visibility: 'friends' | 'public' | 'private';
  hours: number;
};
export type MyCheckIn = { placeId: string | null; text: string; until: string } | null;

const field = 'min-h-11 min-w-0 rounded-lg border border-line bg-surface px-2';

/** Everything about "where I am": the current check-in and checking in to the selected place. */
export function CheckInPanel({
  place,
  people,
  mine,
  presets,
  busy,
  feedback,
  onCheckIn,
  onCheckOut,
  onShow,
}: {
  place: Place | null;
  people: { id: string; name: string; status?: string }[];
  mine: MyCheckIn;
  presets: readonly string[];
  busy: boolean;
  feedback: string;
  onCheckIn: (placeId: string, input: CheckIn) => void;
  onCheckOut: () => void;
  onShow: (placeId: string) => void;
}) {
  const [preset, setPreset] = useState(presets[0]);
  const [custom, setCustom] = useState('');
  const [visibility, setVisibility] = useState<CheckIn['visibility']>('friends');
  const [hours, setHours] = useState(3);
  const myPlace = placeById(mine?.placeId);

  return (
    <div className="space-y-2">
      <div
        className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface p-3"
        data-testid="my-location"
      >
        <span className="mr-auto min-w-0">
          <strong>내 위치</strong>{' '}
          {myPlace && mine ? `${title(myPlace)} · ${mine.text} · ${mine.until}까지` : '체크인 전'}
        </span>
        {myPlace && (
          <>
            <Button variant="ghost" onClick={() => onShow(myPlace.id)}>
              지도에서 보기
            </Button>
            <Button variant="secondary" disabled={busy} onClick={onCheckOut}>
              체크아웃
            </Button>
          </>
        )}
      </div>
      {feedback && (
        <p role="status" className="rounded-xl bg-brand-soft p-3">
          {feedback}
        </p>
      )}
      {place ? (
        <div className="rounded-xl bg-brand-soft p-3" data-testid="place-panel">
          <p role="status">
            <strong>{title(place)}</strong>
            <span className="block text-xs text-muted">{MATCH_NOTE[place.match]}</span>
          </p>
          <ul className="mt-2" aria-label="이 장소에 체크인한 사람">
            {people.map((p) => (
              <li key={p.id}>
                {p.name}
                {p.status ? `: ${p.status}` : ''}
              </li>
            ))}
            {!people.length && <li className="text-muted">체크인한 사람이 아직 없어요.</li>}
          </ul>
          <form
            className="mt-2 flex flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              onCheckIn(place.id, {
                preset: custom.trim() ? null : preset,
                customText: custom.trim(),
                visibility,
                hours,
              });
            }}
          >
            <select
              aria-label="체크인 상태"
              className={field}
              value={preset}
              onChange={(e) => setPreset(e.target.value)}
            >
              {presets.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
            <input
              aria-label="체크인 상태 직접 입력"
              placeholder="직접 입력(선택)"
              maxLength={140}
              className={`${field} flex-1`}
              value={custom}
              onChange={(e) => setCustom(e.target.value)}
            />
            <select
              aria-label="위치 공개 범위"
              className={field}
              value={visibility}
              onChange={(e) => setVisibility(e.target.value as CheckIn['visibility'])}
            >
              <option value="friends">친구에게</option>
              <option value="public">모두에게</option>
              <option value="private">나만</option>
            </select>
            <select
              aria-label="체크인 유지 시간"
              className={field}
              value={hours}
              onChange={(e) => setHours(Number(e.target.value))}
            >
              <option value={1}>1시간</option>
              <option value={3}>3시간</option>
              <option value={8}>8시간</option>
            </select>
            <Button type="submit" disabled={busy}>
              {mine?.placeId === place.id ? '다시 체크인' : '여기에 체크인'}
            </Button>
          </form>
        </div>
      ) : (
        <p className="rounded-xl bg-brand-soft p-3">
          지도에서 장소를 누르거나 검색하면 체크인할 수 있어요.
        </p>
      )}
    </div>
  );
}
