import { describe, expect, it } from 'vitest';
import { clearDevUser, isAdmin, passwordProblem, setDevUser, toAuthMode } from './session';

function memoryStorage(): Storage {
  const m = new Map<string, string>();
  return {
    get length() {
      return m.size;
    },
    clear: () => m.clear(),
    getItem: (k) => m.get(k) ?? null,
    key: (i) => [...m.keys()][i] ?? null,
    removeItem: (k) => void m.delete(k),
    setItem: (k, v) => void m.set(k, v),
  };
}

describe('session', () => {
  it('remembers only the dev-header user id, never a token', () => {
    const s = memoryStorage();
    setDevUser('demo-admin', s);
    expect(s.getItem('cp-dev-user')).toBe('demo-admin');
    expect(s.length).toBe(1);
    clearDevUser(s);
    expect(s.getItem('cp-dev-user')).toBeNull();
  });

  it('isAdmin only for role admin', () => {
    expect(isAdmin({ userId: 'a', role: 'admin' })).toBe(true);
    expect(isAdmin({ userId: 'a', role: 'student' })).toBe(false);
    expect(isAdmin(null)).toBe(false);
  });

  it('auth mode defaults to session for anything unexpected', () => {
    expect(toAuthMode('dev-header')).toBe('dev-header');
    expect(toAuthMode('session')).toBe('session');
    expect(toAuthMode(undefined)).toBe('session');
    expect(toAuthMode('anything')).toBe('session');
  });

  it('password rule mirrors FR-COM-03', () => {
    expect(passwordProblem('Abcdef1!')).toBeNull();
    expect(passwordProblem('short1!')).not.toBeNull();
    expect(passwordProblem('abcdefgh1')).not.toBeNull();
    expect(passwordProblem('Abcdefgh!!')).not.toBeNull();
    expect(passwordProblem('A1!' + 'x'.repeat(20))).not.toBeNull();
  });
});
