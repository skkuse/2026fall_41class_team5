import { createContext, useCallback, useContext, useState } from 'react';

type Tone = 'info' | 'error';
interface ToastItem {
  id: number;
  message: string;
  tone: Tone;
}
const Ctx = createContext<(message: string, tone?: Tone) => void>(() => {});
export const useToast = () => useContext(Ctx);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((message: string, tone: Tone = 'info') => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { id, message, tone }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), 4000);
  }, []);
  return (
    <Ctx.Provider value={push}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-20 z-20 mx-auto flex max-w-3xl flex-col items-center gap-2 px-4"
      >
        {items.map((t) => (
          <p
            key={t.id}
            className={`rounded-xl px-4 py-2 text-sm shadow ${t.tone === 'error' ? 'bg-danger text-surface' : 'bg-brand text-surface'}`}
          >
            {t.message}
          </p>
        ))}
      </div>
    </Ctx.Provider>
  );
}
