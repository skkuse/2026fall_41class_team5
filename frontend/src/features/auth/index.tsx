// OWNER: P6 · /login: login, signup (email code), password reset, logout (SDD 6.8, FR-COM-01..04,11).
// Real mode: the server sets an HttpOnly session cookie; this page never stores a token.
// dev-header mode (local only): MOCK banner + demo accounts, exactly like before.
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ApiClientError, get, post } from '../../lib/api';
import type { components } from '../../lib/api-types.gen';
import { useApi } from '../../lib/useApi';
import { Button } from '../../ui/Button';
import { Card } from '../../ui/Card';
import { useToast } from '../../ui/Toast';
import { clearDevUser, passwordProblem, setDevUser, toAuthMode, type Session } from './session';

type S = components['schemas'];
type Mode = 'login' | 'signup' | 'reset';
const DEMO_CODE = '123456';
const TITLES: Record<Mode, string> = {
  login: '로그인',
  signup: '회원가입',
  reset: '비밀번호 재설정',
};
const field =
  'mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-accent';

export default function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const health = useApi<{ authentication: string }>('/health');
  const devMode = toAuthMode(health.data?.authentication) === 'dev-header';
  const [session, setSession] = useState<Session | null>(null);
  const [mode, setMode] = useState<Mode>('login');
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [sentCode, setSentCode] = useState<S['EmailCodeResponse'] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Who am I? (server-side session check; in dev-header mode this is just the demo user)
  const ready = health.data !== null;
  useEffect(() => {
    if (!ready) return;
    get<S['UserMe']>('/users/me')
      .then((me) => setSession({ userId: me.userId, role: me.role }))
      .catch(() => setSession(null));
  }, [ready]);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof ApiClientError ? e.message : '요청을 처리하지 못했어요.');
    } finally {
      setBusy(false);
    }
  };

  const finish = (res: S['AuthSession']) => {
    // The cookie is already set by the server. We keep only non-secret display info, in memory.
    if (devMode) setDevUser(res.user.userId);
    else clearDevUser();
    setSession({ userId: res.user.userId, email: res.user.email, role: res.user.role });
    const from = (location.state as { from?: string } | null)?.from;
    navigate(res.user.role === 'admin' ? '/admin' : (from ?? '/'), { replace: true });
  };

  const login = (who: string, secret: string) =>
    run(async () =>
      finish(await post<S['AuthSession']>('/auth/login', { email: who, password: secret })),
    );

  const sendCode = () =>
    run(async () =>
      setSentCode(
        await post<S['EmailCodeResponse']>('/auth/email-codes', {
          email,
          purpose: mode === 'reset' ? 'reset' : 'signup',
        }),
      ),
    );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === 'login') return login(email, password);
    const problem = passwordProblem(password);
    if (problem) return setError(problem);
    if (mode === 'signup')
      return run(async () =>
        finish(await post<S['AuthSession']>('/auth/signup', { email, code, password })),
      );
    return run(async () => {
      const r = await post<S['MessageResponse']>('/auth/password-reset', {
        email,
        code,
        newPassword: password,
      });
      toast(r.message);
      setMode('login');
      setSentCode(null);
      setCode('');
      setPassword('');
    });
  };

  const logout = () =>
    run(async () => {
      await post('/auth/logout');
      clearDevUser();
      setSession(null);
      navigate('/login', { replace: true });
    });

  const switchMode = (m: Mode) => {
    setMode(m);
    setSentCode(null);
    setError(null);
    setCode('');
    setPassword('');
  };

  return (
    <div className="mx-auto max-w-md space-y-4 py-4">
      {devMode && (
        <div
          role="note"
          className="rounded-xl border border-warn/40 bg-brand-soft p-3 text-sm text-ink"
        >
          <strong className="text-warn">MOCK · 데모 로그인 (개발용 모드)</strong>
          <p className="mt-1">
            실제 인증이 아니에요. 메일은 발송되지 않고 비밀번호도 저장되지 않아요. 인증 코드는 항상{' '}
            <code className="font-semibold">{DEMO_CODE}</code> 이에요. 실제 이메일은 입력하지
            마세요.
          </p>
        </div>
      )}

      {session && (
        <Card className="space-y-2" aria-label="현재 로그인 상태">
          <p className="text-sm" data-testid="session-status">
            {session.email ?? session.userId}으로 로그인되어 있어요
            {session.role === 'admin' ? ' (관리자)' : ''}.
          </p>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={logout} disabled={busy}>
              로그아웃
            </Button>
            {session.role === 'admin' && (
              <Link
                to="/admin"
                className="rounded-xl px-4 py-2 text-sm text-brand hover:bg-brand-soft"
              >
                관리자 화면
              </Link>
            )}
          </div>
        </Card>
      )}

      <Card>
        <h1 className="text-lg font-semibold">{TITLES[mode]}</h1>
        <form onSubmit={submit} className="mt-3 space-y-3">
          <label className="block text-sm">
            학교 이메일
            <input
              type="email"
              required
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@skku.edu"
              className={field}
            />
          </label>

          {mode !== 'login' && (
            <div>
              <Button variant="secondary" onClick={sendCode} disabled={busy || !email}>
                인증 코드 받기
              </Button>
              {sentCode && (
                <p role="status" className="mt-2 rounded-lg bg-brand-soft p-2 text-sm">
                  {sentCode.mock ? '[MOCK] ' : ''}
                  {sentCode.notice}
                  {sentCode.mockCode && (
                    <>
                      {' '}
                      (코드: <strong>{sentCode.mockCode}</strong>)
                    </>
                  )}
                </p>
              )}
            </div>
          )}

          {mode !== 'login' && (
            <label className="block text-sm">
              인증 코드 6자리
              <input
                required
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="123456"
                className={field}
              />
            </label>
          )}

          <label className="block text-sm">
            {mode === 'reset' ? '새 비밀번호' : '비밀번호'}
            {mode !== 'login' && ' (8~20자, 영문·숫자·특수문자)'}
            <input
              type="password"
              required
              maxLength={mode === 'login' ? 128 : 20}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={field}
            />
            {devMode && (
              <span className="text-xs text-muted">
                데모 모드: 로그인 비밀번호 칸에는 {DEMO_CODE} 을 입력해요.
              </span>
            )}
          </label>

          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy} className="w-full">
            {busy ? '처리 중…' : TITLES[mode]}
          </Button>
        </form>

        <div className="mt-3 flex flex-wrap gap-2 text-sm">
          {(['login', 'signup', 'reset'] as Mode[])
            .filter((m) => m !== mode)
            .map((m) => (
              <Button key={m} variant="ghost" onClick={() => switchMode(m)}>
                {TITLES[m]}
              </Button>
            ))}
        </div>
      </Card>

      {devMode && mode === 'login' && (
        <Card className="space-y-2">
          <p className="text-sm text-muted">바로 체험하기 (데모 계정, 개발용 모드에서만)</p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => login('student@skku.edu', DEMO_CODE)}
            >
              데모 학생으로 시작
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => login('admin@skku.edu', DEMO_CODE)}
            >
              데모 관리자로 시작
            </Button>
          </div>
        </Card>
      )}
    </div>
  );
}
