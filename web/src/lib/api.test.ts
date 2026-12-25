import { afterEach, describe, expect, it, vi } from 'vitest';
import { errorMessage, get, outcomeMessage, send } from './api';

function answer(body: string, init: ResponseInit = {}) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(new Response(body, init)));
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function answerJson(body: unknown, init: ResponseInit = {}) {
  return answer(JSON.stringify(body), init);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('get', () => {
  it('requests the path under /api and returns the parsed body', async () => {
    const fetchMock = answerJson([{ id: 1 }]);
    await expect(get('deals')).resolves.toEqual([{ id: 1 }]);
    expect(fetchMock).toHaveBeenCalledWith('/api/deals');
  });

  it('encodes parameters into the query', async () => {
    const fetchMock = answerJson([]);
    await get('radar', { kind: 'rt', origins: 'LAX,SAN', limit: 20 });
    expect(fetchMock).toHaveBeenCalledWith('/api/radar?kind=rt&origins=LAX%2CSAN&limit=20');
  });

  it('leaves out undefined parameters and keeps empty ones', async () => {
    const fetchMock = answerJson([]);
    await get('radar', { kind: undefined, origins: '' });
    expect(fetchMock).toHaveBeenCalledWith('/api/radar?origins=');
  });

  it('adds no question mark when every parameter is undefined', async () => {
    const fetchMock = answerJson([]);
    await get('deals', { state: undefined });
    expect(fetchMock).toHaveBeenCalledWith('/api/deals');
  });
});

describe('failed requests', () => {
  it('reject with the detail the server gives', async () => {
    answerJson({ detail: 'unknown airport ZZZ' }, { status: 404, statusText: 'Not Found' });
    await expect(get('route')).rejects.toThrow('unknown airport ZZZ');
  });

  it('reject with the status text when the body is not JSON', async () => {
    answer('<html>bad gateway</html>', { status: 502, statusText: 'Bad Gateway' });
    await expect(get('route')).rejects.toThrow('Bad Gateway');
  });

  it('reject with the status text when the detail is not a sentence', async () => {
    const validationErrors = { detail: [{ loc: ['body', 'name'], msg: 'field required' }] };
    answerJson(validationErrors, { status: 422, statusText: 'Unprocessable Entity' });
    await expect(send('POST', 'groups', {})).rejects.toThrow('Unprocessable Entity');
  });

  it('reject with the status code when there is no status text', async () => {
    answerJson(null, { status: 500 });
    await expect(get('overview')).rejects.toThrow('HTTP 500');
  });
});

describe('send', () => {
  it('posts the body as JSON', async () => {
    const fetchMock = answerJson({ queued: 3 });
    await expect(send('POST', 'route/sweep', { origin: 'LAX' })).resolves.toEqual({ queued: 3 });
    expect(fetchMock).toHaveBeenCalledWith('/api/route/sweep', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: '{"origin":"LAX"}',
    });
  });

  it('sends no body when none is given', async () => {
    const fetchMock = answerJson([]);
    await send('DELETE', 'groups/4');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/groups/4',
      expect.objectContaining({ method: 'DELETE', body: undefined }),
    );
  });

  it('sends falsy bodies that are not undefined', async () => {
    const fetchMock = answerJson({});
    await send('PUT', 'settings', false);
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/settings',
      expect.objectContaining({ body: 'false' }),
    );
  });
});

describe('errorMessage', () => {
  it('reads the message of an error', () => {
    expect(errorMessage(new Error('no route'))).toBe('no route');
  });

  it('prints anything else that was thrown', () => {
    expect(errorMessage('timed out')).toBe('timed out');
    expect(errorMessage(404)).toBe('404');
  });
});

describe('outcomeMessage', () => {
  it('reports success once the action finishes', async () => {
    const action = vi.fn(() => Promise.resolve());
    await expect(outcomeMessage(action, 'saved home')).resolves.toBe('saved home');
    expect(action).toHaveBeenCalledOnce();
  });

  it('reports the failure in place of the success', async () => {
    const action = () => Promise.reject(new Error('name is taken'));
    await expect(outcomeMessage(action, 'saved home')).resolves.toBe('name is taken');
  });
});
