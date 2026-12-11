const tones = {
  neutral: 'bg-brand-soft text-accent',
  warn: 'bg-warn/15 text-warn',
  danger: 'bg-danger/10 text-danger',
} as const;

export function Badge({
  tone = 'neutral',
  children,
}: {
  tone?: keyof typeof tones;
  children: React.ReactNode;
}) {
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs ${tones[tone]}`}>
      {children}
    </span>
  );
}
