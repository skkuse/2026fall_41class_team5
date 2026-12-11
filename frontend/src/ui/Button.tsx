import type { ButtonHTMLAttributes } from 'react';

const styles = {
  primary: 'bg-brand text-surface hover:bg-accent',
  secondary: 'border border-line bg-surface text-ink hover:bg-brand-soft',
  ghost: 'text-brand hover:bg-brand-soft',
} as const;

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof styles;
}

export function Button({ variant = 'primary', className = '', type = 'button', ...rest }: Props) {
  return (
    <button
      type={type}
      className={`inline-flex min-h-11 items-center justify-center gap-1 rounded-xl px-4 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${styles[variant]} ${className}`}
      {...rest}
    />
  );
}
