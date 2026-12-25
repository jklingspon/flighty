type Params = Record<string, string | number | undefined>;

function withQuery(path: string, params: Params): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) query.set(key, String(value));
  }
  const suffix = query.toString();
  return suffix ? `${path}?${suffix}` : path;
}

function detailOf(problem: unknown): string | undefined {
  if (typeof problem !== 'object' || problem === null || !('detail' in problem)) return undefined;
  return typeof problem.detail === 'string' ? problem.detail : undefined;
}

async function problemDetail(response: Response): Promise<string> {
  const fallback = response.statusText || `HTTP ${response.status}`;
  try {
    return detailOf(await response.json()) ?? fallback;
  } catch {
    return fallback;
  }
}

async function parse<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(await problemDetail(response));
  return (await response.json()) as T;
}

export async function get<T>(path: string, params: Params = {}): Promise<T> {
  return parse<T>(await fetch(withQuery(`/api/${path}`, params)));
}

export async function send<T>(
  method: 'POST' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown,
): Promise<T> {
  const response = await fetch(`/api/${path}`, {
    method,
    headers: { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return parse<T>(response);
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export async function outcomeMessage(
  action: () => Promise<void>,
  success: string,
): Promise<string> {
  try {
    await action();
    return success;
  } catch (error) {
    return errorMessage(error);
  }
}
