import { Link } from 'react-router-dom';
import { ApiClientError } from '../../lib/api';
import { ErrorView } from '../../ui/StateViews';
import { useToast } from '../../ui/Toast';

export const fieldClass =
  'mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-accent';

/** Error panel; a 401/403 explains how to get the demo admin account. */
export function AdminError({ error, onRetry }: { error: ApiClientError; onRetry: () => void }) {
  const denied = error.status === 401 || error.status === 403;
  return (
    <div className="space-y-2">
      <ErrorView error={error} onRetry={denied ? undefined : onRetry} />
      {denied && (
        <p className="text-sm text-muted">
          데모 관리자 계정(admin@skku.edu)으로{' '}
          <Link to="/login" className="underline">
            로그인
          </Link>
          하면 사용할 수 있어요.
        </p>
      )}
    </div>
  );
}

/** Run a mutation, toast the outcome (errors in Korean from the API), then reload the list. */
export function useAct(reload: () => void) {
  const toast = useToast();
  return async (fn: () => Promise<unknown>, done?: string): Promise<boolean> => {
    try {
      await fn();
      if (done) toast(done);
      reload();
      return true;
    } catch (e) {
      const fields = e instanceof ApiClientError ? e.fields : [];
      const detail = fields.length ? ` (${fields.map((f) => f.field).join(', ')})` : '';
      toast(
        e instanceof ApiClientError ? `${e.message}${detail}` : '요청을 처리하지 못했어요.',
        'error',
      );
      return false;
    }
  };
}
