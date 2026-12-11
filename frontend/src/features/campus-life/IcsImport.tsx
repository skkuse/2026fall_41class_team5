// iCampus calendar file (.ics) import: guide, upload, delete, and the type of each imported event.
import { useState } from 'react';
import { api, put, upload } from '../../lib/api';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { eventTypeLabel, type HomeEvent } from './logic';

const TYPES = ['assignment_due', 'exam', 'personal'] as const;

export function importMessage(r: { imported: number; removed: number; recurring?: number }) {
  return [
    `${r.imported}개 일정을 가져왔어요.`,
    r.removed ? `취소된 ${r.removed}개는 지웠어요.` : '',
    r.recurring ? `반복 일정 ${r.recurring}개는 첫 번째 날짜만 가져왔어요.` : '',
  ]
    .filter(Boolean)
    .join(' ');
}

export default function IcsImport({
  events,
  onChanged,
}: {
  events: HomeEvent[];
  onChanged: () => void;
}) {
  const [message, setMessage] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const imported = events.filter((e) => e.provenance === 'user_imported');

  const run = async (work: () => Promise<string>, failure: string) => {
    try {
      setMessage(await work());
      onChanged();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : failure);
    }
  };

  return (
    <Card>
      <h2 className="text-lg font-semibold text-brand">iCampus 일정 가져오기</h2>
      <p className="mt-1 text-sm text-muted">
        내려받은 캘린더 파일을 직접 올려요. 자동 연동은 아니에요.
      </p>
      <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm">
        <li>iCampus에 평소처럼 로그인해 캘린더를 열어요.</li>
        <li>
          캘린더 파일(<code>.ics</code>)을 내려받아요. ‘캘린더 피드’처럼 메뉴 이름은 다를 수 있어요.
        </li>
        <li>아래에서 파일을 선택해요. 새로 받은 파일을 다시 올리면 갱신돼요.</li>
      </ol>
      <p className="mt-2 text-xs text-muted">
        비밀번호나 피드 주소는 입력하지 않아요. 일정은 이 앱의 저장소에만 남아요.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label className="inline-flex min-h-11 cursor-pointer items-center rounded-lg bg-brand px-4 text-sm text-surface">
          .ics 파일 선택
          <input
            type="file"
            accept=".ics,text/calendar"
            className="sr-only"
            onChange={(event) => {
              const input = event.target;
              const file = input.files?.[0];
              if (!file) return;
              input.value = ''; // so the same file can be imported again
              void run(
                async () => importMessage(await upload('/events/import/ics', file)),
                '가져오기에 실패했어요. 파일 형식과 크기를 확인해 주세요.',
              );
            }}
          />
        </label>
        <Button
          variant="secondary"
          onClick={() => {
            if (!confirmDelete) {
              setConfirmDelete(true);
              setMessage(
                '파일에서 가져온 일정만 모두 지워요. 직접 만든 일정은 남아요. 한 번 더 누르면 삭제해요.',
              );
              return;
            }
            setConfirmDelete(false);
            void run(async () => {
              const r = await api<{ deleted: number }>('DELETE', '/events/import/ics');
              return `${r.deleted}개 가져온 일정을 삭제했어요.`;
            }, '가져온 일정 삭제에 실패했어요.');
          }}
        >
          {confirmDelete ? '삭제 확인' : '가져온 일정 삭제'}
        </Button>
        {confirmDelete && (
          <Button
            variant="ghost"
            onClick={() => {
              setConfirmDelete(false);
              setMessage('');
            }}
          >
            취소
          </Button>
        )}
      </div>
      {message && (
        <p role="status" className="mt-2 text-sm text-muted">
          {message}
        </p>
      )}
      {imported.length > 0 && (
        <details className="mt-3">
          <summary className="min-h-11 cursor-pointer py-2 text-sm font-medium">
            가져온 일정 {imported.length}개 · 분류 바꾸기
          </summary>
          <p className="text-xs text-muted">분류는 제목으로 추정했어요. 틀리면 바꿔 주세요.</p>
          <ul className="mt-1 divide-y divide-line">
            {imported.map((e) => (
              <li key={e.eventId} className="flex items-center justify-between gap-3 py-2">
                <span className="min-w-0 truncate text-sm">{e.title}</span>
                <select
                  aria-label={`${e.title} 분류`}
                  className="min-h-11 shrink-0 rounded-lg border border-line bg-surface px-2 text-sm"
                  value={e.eventType}
                  onChange={(change) =>
                    void run(async () => {
                      await put(`/events/import/ics/${e.eventId}/type`, {
                        eventType: change.target.value,
                      });
                      return '분류를 바꿨어요.';
                    }, '분류를 바꾸지 못했어요.')
                  }
                >
                  {TYPES.map((type) => (
                    <option key={type} value={type}>
                      {eventTypeLabel[type]}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}
