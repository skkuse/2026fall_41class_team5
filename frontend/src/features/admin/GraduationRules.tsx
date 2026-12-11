import { useState, type FormEvent } from 'react';
import { ApiClientError, get, put } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { useToast } from '../../ui/Toast';
import {
  formatCourses,
  formatCredits,
  formatRecommended,
  parseCourses,
  parseCredits,
  parseRecommended,
} from './logic';
import { fieldClass } from './shared';

type S = components['schemas'];

export default function GraduationRules() {
  const toast = useToast();
  const [department, setDepartment] = useState('소프트웨어학과');
  const [year, setYear] = useState('2027');
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [total, setTotal] = useState('');
  const [credits, setCredits] = useState('');
  const [required, setRequired] = useState('');
  const [recommended, setRecommended] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');

  const fill = (r: S['GraduationRule']) => {
    setTotal(String(r.totalCredits));
    setCredits(formatCredits(r.categoryCredits));
    setRequired(formatCourses(r.requiredCourses));
    setRecommended(formatRecommended(r.recommendedCourses));
    setSourceUrl(r.sourceUrl);
    setLoaded(true);
  };

  const lookup = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setMessage(null);
    try {
      fill(
        await get<S['GraduationRule']>(
          `/admin/graduation-rules?department=${encodeURIComponent(department)}&admissionYear=${year}`,
        ),
      );
    } catch (err) {
      setLoaded(false);
      if (err instanceof ApiClientError && err.status === 404) {
        setMessage('저장된 규칙이 없어요. 아래에서 새로 입력해 저장할 수 있어요.');
        setLoaded(true);
        setTotal('');
        setCredits('');
        setRequired('');
        setRecommended('');
        setSourceUrl('');
      } else {
        setMessage(err instanceof ApiClientError ? err.message : '불러오지 못했어요.');
      }
    } finally {
      setLoading(false);
    }
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const c = parseCredits(credits);
    const r = parseRecommended(recommended);
    if (!c.ok || !r.ok) {
      setMessage(!c.ok ? c.error : !r.ok ? r.error : null);
      return;
    }
    try {
      await put('/admin/graduation-rules', {
        department,
        admissionYear: Number(year),
        totalCredits: Number(total),
        categoryCredits: c.value,
        requiredCourses: parseCourses(required),
        recommendedCourses: r.value,
        sourceUrl,
      });
      setMessage(null);
      toast('졸업요건 규칙을 저장했어요. (MOCK: 과목 DB 대조는 하지 않아요)');
    } catch (err) {
      if (err instanceof ApiClientError) {
        const where = err.fields.map((f) => `${f.field}: ${f.message}`).join(' / ');
        setMessage(`${err.message} ${where}`);
      } else setMessage('저장하지 못했어요.');
    }
  };

  return (
    <div className="space-y-3">
      <Card>
        <form onSubmit={lookup} className="flex flex-wrap items-end gap-2">
          <label className="text-sm">
            학과
            <input
              required
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              className={fieldClass}
            />
          </label>
          <label className="text-sm">
            입학년도
            <input
              required
              type="number"
              min={2000}
              max={2100}
              value={year}
              onChange={(e) => setYear(e.target.value)}
              className={fieldClass}
            />
          </label>
          <Button type="submit" variant="secondary" disabled={loading}>
            {loading ? '불러오는 중…' : '조회'}
          </Button>
        </form>
      </Card>

      {message && (
        <p role="alert" className="text-sm text-danger">
          {message}
        </p>
      )}

      {loaded && (
        <Card>
          <form onSubmit={save} className="space-y-2">
            <label className="block text-sm">
              총 졸업 학점
              <input
                required
                type="number"
                value={total}
                onChange={(e) => setTotal(e.target.value)}
                className={fieldClass}
              />
            </label>
            <label className="block text-sm">
              이수구분별 학점 (한 줄에 "이름: 학점")
              <textarea
                rows={4}
                value={credits}
                onChange={(e) => setCredits(e.target.value)}
                className={fieldClass}
              />
            </label>
            <label className="block text-sm">
              필수 과목 코드 (쉼표로 구분)
              <input
                value={required}
                onChange={(e) => setRequired(e.target.value)}
                className={fieldClass}
              />
            </label>
            <label className="block text-sm">
              권장 과목 (한 줄에 "1-1: 코드, 코드")
              <textarea
                rows={3}
                value={recommended}
                onChange={(e) => setRecommended(e.target.value)}
                className={fieldClass}
              />
            </label>
            <label className="block text-sm">
              근거 URL
              <input
                required
                type="url"
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                className={fieldClass}
              />
            </label>
            <Button type="submit">저장</Button>
          </form>
        </Card>
      )}
    </div>
  );
}
