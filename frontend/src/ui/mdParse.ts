// Tiny safe Markdown -> token tree. NO raw HTML: every character ends up as a text node.
// Supported: paragraphs, "- " lists, | pipe | tables |, **bold**, [text](url), [n] citations -> sourceUrls[n-1].
export type Inline =
  | { t: 'text'; text: string }
  | { t: 'bold'; text: string }
  | { t: 'cite'; n: number; url: string }
  | { t: 'link'; text: string; href: string; internal: boolean };
export type Block =
  | { t: 'p'; inline: Inline[] }
  | { t: 'ul'; items: Inline[][] }
  | { t: 'table'; head: Inline[][]; rows: Inline[][][] };

const ROW = /^\s*\|(.*)\|\s*$/;
const RULE = /^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{0,}:?\s*\|?\s*$/;
const cells = (line: string) => (ROW.exec(line)?.[1] ?? '').split('|').map((c) => c.trim());

/** Only http(s) and in-app `/path` links are allowed (blocks javascript:, data:, //host). */
export function safeHref(href: string): { href: string; internal: boolean } | null {
  if (/^\/(?!\/)/.test(href)) return { href, internal: true };
  if (/^https?:\/\//i.test(href)) return { href, internal: false };
  return null;
}

const INLINE = /\*\*(.+?)\*\*|\[(\d+)\]|\[([^\]]+)\]\(([^)\s]+)\)/g;

export function parseInline(src: string, sourceUrls: string[] = []): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  const pushText = (text: string) => text && out.push({ t: 'text', text });
  for (const m of src.matchAll(INLINE)) {
    pushText(src.slice(last, m.index));
    last = m.index + m[0].length;
    if (m[1] !== undefined) out.push({ t: 'bold', text: m[1] });
    else if (m[2] !== undefined) {
      const n = Number(m[2]);
      const url = safeHref(sourceUrls[n - 1] ?? '');
      if (url) out.push({ t: 'cite', n, url: url.href });
      else pushText(m[0]); // unknown citation: show as plain text, never a dead link
    } else {
      const safe = safeHref(m[4]);
      if (safe) out.push({ t: 'link', text: m[3], ...safe });
      else pushText(m[3]);
    }
  }
  pushText(src.slice(last));
  return out;
}

export function parseMarkdown(src: string, sourceUrls: string[] = []): Block[] {
  const blocks: Block[] = [];
  let list: Inline[][] | null = null;
  let para: string[] = [];
  const flushPara = () => {
    if (para.length) blocks.push({ t: 'p', inline: parseInline(para.join(' '), sourceUrls) });
    para = [];
  };
  let table: Extract<Block, { t: 'table' }> | null = null;
  for (const line of src.replace(/\r\n/g, '\n').split('\n')) {
    if (ROW.test(line)) {
      flushPara();
      list = null;
      if (RULE.test(line)) continue; // header separator
      const row = cells(line).map((c) => parseInline(c, sourceUrls));
      if (!table) {
        table = { t: 'table', head: row, rows: [] };
        blocks.push(table);
      } else table.rows.push(row);
      continue;
    }
    table = null;
    const item = /^\s*[-*]\s+(.*)$/.exec(line);
    if (item) {
      flushPara();
      if (!list) {
        list = [];
        blocks.push({ t: 'ul', items: list });
      }
      list.push(parseInline(item[1], sourceUrls));
    } else if (!line.trim()) {
      flushPara();
      list = null;
    } else {
      list = null;
      para.push(line.trim());
    }
  }
  flushPara();
  return blocks;
}
