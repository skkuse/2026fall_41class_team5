import { afterEach, describe, expect, it, vi } from 'vitest';
import { parseFrames, streamChat } from './sse';

describe('parseFrames', () => {
  it('parses complete frames and keeps the partial rest', () => {
    const { events, rest } = parseFrames(
      'event: status\ndata: {"stage":"searching"}\n\n: ping\n\nevent: delta\ndata: {"te',
    );
    expect(events).toEqual([{ event: 'status', data: { stage: 'searching' } }]);
    expect(rest).toBe('event: delta\ndata: {"te');
  });

  it('handles CRLF and reset with empty object', () => {
    const { events } = parseFrames('event: reset\r\ndata: {}\r\n\r\n');
    expect(events).toEqual([{ event: 'reset', data: {} }]);
  });
});

describe('parseFrames robustness', () => {
  it('joins multi-line data and ignores unknown/empty frames', () => {
    const { events } = parseFrames('event: delta\ndata: {"text":\ndata: "hi"}\n\n\n\nid: 1\n\n');
    expect(events).toEqual([{ event: 'delta', data: { text: 'hi' } }]);
  });

  it('reassembles a frame split across chunks', () => {
    const a = parseFrames('event: done\ndata: {"chatId"');
    expect(a.events).toEqual([]);
    const b = parseFrames(a.rest + ':1,"status":"held"}\n\n');
    expect(b.events[0]).toMatchObject({ event: 'done', data: { chatId: 1, status: 'held' } });
  });
});

describe('streamChat', () => {
  const sse = (chunks: string[]) =>
    new Response(
      new ReadableStream({
        start(c) {
          chunks.forEach((x) => c.enqueue(new TextEncoder().encode(x)));
          c.close();
        },
      }),
      { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
    );

  afterEach(() => vi.unstubAllGlobals());

  it('delivers events across chunk boundaries', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        sse(['event: status\ndata: {"stage":"sear', 'ching"}\n\nevent: reset\ndata: {}\n\n']),
      ),
    );
    const got: string[] = [];
    await streamChat('s', 'q', (e) => got.push(e.event), new AbortController().signal);
    expect(got).toEqual(['status', 'reset']);
  });

  it('throws ApiClientError with status/retryable for pre-stream 503', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              error: { code: 'LLM_UNAVAILABLE', message: '잠시 후', retryable: true },
            }),
            {
              status: 503,
            },
          ),
      ),
    );
    await expect(
      streamChat('s', 'q', () => {}, new AbortController().signal),
    ).rejects.toMatchObject({
      status: 503,
      code: 'LLM_UNAVAILABLE',
      retryable: true,
    });
  });

  it('rejects with AbortError when the signal aborts', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_u: string, init: RequestInit) =>
          new Promise((_, rej) =>
            init.signal!.addEventListener('abort', () => rej(new DOMException('x', 'AbortError'))),
          ),
      ),
    );
    const ac = new AbortController();
    const p = streamChat('s', 'q', () => {}, ac.signal);
    ac.abort();
    await expect(p).rejects.toMatchObject({ name: 'AbortError' });
  });
});
