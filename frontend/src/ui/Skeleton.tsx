export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div role="status" aria-label="불러오는 중" className="animate-pulse space-y-2">
      {Array.from({ length: lines }, (_, i) => (
        <div
          key={i}
          className={`h-4 rounded bg-brand-soft ${i === lines - 1 ? 'w-2/3' : 'w-full'}`}
        />
      ))}
    </div>
  );
}
