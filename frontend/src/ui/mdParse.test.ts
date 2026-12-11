import { describe, expect, it } from 'vitest';
import { parseMarkdown, safeHref } from './mdParse';

const urls = ['https://www.skku.edu/a', 'https://kosaf.go.kr'];

describe('markdown', () => {
  it('maps [n] to sourceUrls[n-1]', () => {
    const [p] = parseMarkdown('신청해요 [1] 그리고 [2].', urls);
    expect(p).toEqual({
      t: 'p',
      inline: [
        { t: 'text', text: '신청해요 ' },
        { t: 'cite', n: 1, url: urls[0] },
        { t: 'text', text: ' 그리고 ' },
        { t: 'cite', n: 2, url: urls[1] },
        { t: 'text', text: '.' },
      ],
    });
  });

  it('keeps out-of-range citations as plain text', () => {
    const [p] = parseMarkdown('이상해요 [9]', urls);
    expect(p).toMatchObject({ inline: [{ t: 'text' }, { t: 'text', text: '[9]' }] });
  });

  it('never emits raw HTML: tags stay literal text', () => {
    const [p] = parseMarkdown('<img src=x onerror=alert(1)><script>x</script>', []);
    expect(p).toEqual({
      t: 'p',
      inline: [{ t: 'text', text: '<img src=x onerror=alert(1)><script>x</script>' }],
    });
  });

  it('routes /path links in-app and blocks dangerous schemes', () => {
    const [p] = parseMarkdown(
      '[가이드](/guide/1) [x](javascript:alert(1)) [y](//evil.com) [z](https://a.kr)',
      [],
    );
    const inline = (
      p as { inline: { t: string; href?: string; internal?: boolean; text?: string }[] }
    ).inline;
    expect(inline.filter((i) => i.t === 'link')).toEqual([
      { t: 'link', text: '가이드', href: '/guide/1', internal: true },
      { t: 'link', text: 'z', href: 'https://a.kr', internal: false },
    ]);
    expect(safeHref('javascript:alert(1)')).toBeNull();
    expect(safeHref('//evil.com')).toBeNull();
  });

  it('parses bold, bullet lists and paragraph breaks', () => {
    const blocks = parseMarkdown('**중요** 안내\n\n- 하나\n- 둘 [1]\n\n끝', urls);
    expect(blocks.map((b) => b.t)).toEqual(['p', 'ul', 'p']);
    expect(blocks[0]).toMatchObject({ inline: [{ t: 'bold', text: '중요' }, { t: 'text' }] });
    expect(blocks[1]).toMatchObject({
      items: [[{ t: 'text', text: '하나' }], [{ t: 'text' }, { t: 'cite', n: 1 }]],
    });
  });
});

describe('pipe tables', () => {
  it('parses a header, skips the rule row and keeps inline marks', () => {
    const md = '후보예요.\n| 이름 | 마감 |\n|---|---|\n| **A** | 12/14 [1] |\n| B | 미확인 |\n끝.';
    const blocks = parseMarkdown(md, ['https://www.skku.edu/x']);
    expect(blocks.map((b) => b.t)).toEqual(['p', 'table', 'p']);
    const table = blocks[1];
    if (table.t !== 'table') throw new Error('no table');
    expect(table.head.map((c) => c[0])).toEqual([
      { t: 'text', text: '이름' },
      { t: 'text', text: '마감' },
    ]);
    expect(table.rows).toHaveLength(2);
    expect(table.rows[0][0][0]).toEqual({ t: 'bold', text: 'A' });
    expect(table.rows[0][1]).toContainEqual({ t: 'cite', n: 1, url: 'https://www.skku.edu/x' });
  });
});
