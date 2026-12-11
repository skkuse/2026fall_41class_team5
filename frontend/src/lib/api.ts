// Typed fetch client. Error shape = SDD Table 6.2. Auth = dev header until P4 ships real tokens.
export interface FieldError {
  field: string;
  message: string;
}

export class ApiClientError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public fields: FieldError[] = [],
    public retryable = false,
  ) {
    super(message);
  }
}

export const devUser = () =>
  (typeof localStorage === 'undefined' ? null : localStorage.getItem('cp-dev-user')) ?? 'demo-user';

export function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', 'X-Dev-User': devUser() };
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers: authHeaders(),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const e = data?.error;
    throw new ApiClientError(
      res.status,
      e?.code ?? 'ERROR',
      e?.message ?? '요청을 처리하지 못했어요.',
      e?.fields,
      e?.retryable,
    );
  }
  return data as T;
}

export async function upload<T>(path: string, file: File): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method: 'POST',
    headers: { 'X-Dev-User': devUser() },
    body: (() => {
      const form = new FormData();
      form.append('file', file);
      return form;
    })(),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok)
    throw new ApiClientError(
      res.status,
      data?.error?.code ?? 'ERROR',
      data?.error?.message ?? '요청을 처리하지 못했어요.',
    );
  return data as T;
}

export const get = <T>(path: string) => api<T>('GET', path);
export const post = <T>(path: string, body?: unknown) => api<T>('POST', path, body ?? {});
export const put = <T>(path: string, body?: unknown) => api<T>('PUT', path, body ?? {});
