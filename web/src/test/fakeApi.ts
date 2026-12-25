import { vi } from 'vitest';

export type Call = { method: string; path: string; query: Record<string, string>; body: unknown };
export type Reply = (call: Call) => unknown;
export type Routes = Record<string, Reply>;

const API_PREFIX = '/api/';
const PAGE_ORIGIN = 'http://flighty.test';

function toCall(target: string, init: RequestInit = {}): Call {
  const url = new URL(target, PAGE_ORIGIN);
  return {
    method: init.method ?? 'GET',
    path: url.pathname.slice(API_PREFIX.length),
    query: Object.fromEntries(url.searchParams),
    body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined,
  };
}

function toResponse(answer: unknown): Response {
  return answer instanceof Response ? answer : new Response(JSON.stringify(answer));
}

export function rejection(status: number, detail: string): Reply {
  return () => new Response(JSON.stringify({ detail }), { status });
}

export function unreachable(): Promise<never> {
  return Promise.reject(new TypeError('Failed to fetch'));
}

export function unanswered(): Promise<never> {
  return new Promise(() => undefined);
}

export function fakeApi(routes: Routes) {
  const replies = new Map(Object.entries(routes));
  const calls: Call[] = [];

  async function answer(...[target, init]: Parameters<typeof fetch>): Promise<Response> {
    if (typeof target !== 'string') throw new TypeError('the app fetches by path');
    const call = toCall(target, init);
    calls.push(call);
    const route = `${call.method} ${call.path}`;
    const reply = replies.get(route);
    if (!reply) throw new TypeError(`no fixture for ${route}`);
    return toResponse(await reply(call));
  }

  function serve(route: string, reply: Reply): void {
    replies.set(route, reply);
  }

  function sent(route: string): Call[] {
    return calls.filter((call) => `${call.method} ${call.path}` === route);
  }

  vi.stubGlobal('fetch', vi.fn<typeof fetch>(answer));
  return { calls, serve, sent };
}
