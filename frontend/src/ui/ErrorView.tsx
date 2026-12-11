import type { ApiClientError } from '../lib/api';

export function ErrorView({ error, onRetry }: { error: ApiClientError; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-xl border border-danger/30 bg-surface p-4 text-danger">
      <p>{error.message}</p>
      {onRetry && (
        <button className="mt-2 underline" onClick={onRetry}>
          다시 시도
        </button>
      )}
    </div>
  );
}
