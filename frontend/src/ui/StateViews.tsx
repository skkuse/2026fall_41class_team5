export { ErrorView } from './ErrorView';

export const Loading = ({ label = '불러오는 중이에요' }: { label?: string }) => (
  <p role="status" className="py-8 text-center text-muted">
    {label}…
  </p>
);

export const Empty = ({ children }: { children: React.ReactNode }) => (
  <p className="rounded-xl border border-dashed border-line p-6 text-center text-muted">
    {children}
  </p>
);
