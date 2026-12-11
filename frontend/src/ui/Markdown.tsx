import { Link } from 'react-router-dom';
import { parseMarkdown, type Inline } from './mdParse';

function Inlines({ items, onLink }: { items: Inline[]; onLink?: (href: string) => boolean }) {
  return (
    <>
      {items.map((x, i) => {
        switch (x.t) {
          case 'text':
            return <span key={i}>{x.text}</span>;
          case 'bold':
            return <strong key={i}>{x.text}</strong>;
          case 'cite':
            return (
              <a
                key={i}
                href={x.url}
                target="_blank"
                rel="noopener noreferrer"
                aria-label={`출처 ${x.n}`}
                className="align-super text-xs text-accent underline"
              >
                [{x.n}]
              </a>
            );
          case 'link':
            return x.internal ? (
              <Link
                key={i}
                to={x.href}
                className="text-accent underline"
                onClick={(e) => {
                  if (onLink?.(x.href)) e.preventDefault();
                }}
              >
                {x.text}
              </Link>
            ) : (
              <a
                key={i}
                href={x.href}
                target="_blank"
                rel="noopener noreferrer"
                className="text-accent underline"
              >
                {x.text}
              </a>
            );
        }
      })}
    </>
  );
}

/** Renders Markdown as React nodes only (no dangerouslySetInnerHTML). */
export function Markdown({
  text,
  sourceUrls = [],
  onLink,
}: {
  text: string;
  sourceUrls?: string[];
  /** Return true to handle an internal link in place (no navigation). */
  onLink?: (href: string) => boolean;
}) {
  return (
    <div className="space-y-2 leading-relaxed">
      {parseMarkdown(text, sourceUrls).map((b, i) =>
        b.t === 'p' ? (
          <p key={i}>
            <Inlines items={b.inline} onLink={onLink} />
          </p>
        ) : b.t === 'table' ? (
          <div key={i} className="overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr>
                  {b.head.map((c, j) => (
                    <th
                      key={j}
                      scope="col"
                      className="border-b border-line px-2 py-1 text-left font-semibold"
                    >
                      <Inlines items={c} onLink={onLink} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j} className="border-b border-line align-top">
                    {r.map((c, k) => (
                      <td key={k} className="px-2 py-1">
                        <Inlines items={c} onLink={onLink} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <ul key={i} className="list-disc space-y-1 pl-5">
            {b.items.map((it, j) => (
              <li key={j}>
                <Inlines items={it} onLink={onLink} />
              </li>
            ))}
          </ul>
        ),
      )}
    </div>
  );
}
