// Session helpers. In real (session) mode the credential is an HttpOnly cookie set by the server: JavaScript never
// sees or stores the token, so XSS cannot read it. Nothing secret is kept in web storage.
// Only in dev-header mode (CP_AUTH_MODE=dev-header, local dev) do we remember WHICH demo user to impersonate:
// that id is not a secret, and lib/api.ts sends it as X-Dev-User.
export interface Session {
  userId: string;
  email?: string;
  role: 'student' | 'admin';
}

export type AuthMode = 'session' | 'dev-header';

const DEV_USER = 'cp-dev-user';
const store = (): Storage | null => (typeof localStorage === 'undefined' ? null : localStorage);

export function setDevUser(userId: string, storage: Storage | null = store()): void {
  storage?.setItem(DEV_USER, userId);
}

export function clearDevUser(storage: Storage | null = store()): void {
  storage?.removeItem(DEV_USER);
}

export const isAdmin = (s: Session | null): boolean => s?.role === 'admin';

/** /health.authentication tells the truth about the server; anything unexpected counts as `session`. */
export const toAuthMode = (value: unknown): AuthMode =>
  value === 'dev-header' ? 'dev-header' : 'session';

/** 8~20 chars with letters, digits and a special character (FR-COM-03). */
export function passwordProblem(pw: string): string | null {
  if (pw.length < 8 || pw.length > 20) return '8~20자로 입력해 주세요.';
  if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw) || !/[^A-Za-z0-9]/.test(pw))
    return '영문·숫자·특수문자를 모두 포함해 주세요.';
  return null;
}
