import { describe, expect, it, vi } from 'vitest';
import { createAttempt } from './attempt.svelte';

function failing(reason: string): () => Promise<void> {
  return () => Promise.reject(new Error(reason));
}

describe('createAttempt', () => {
  it('starts without a failure', () => {
    expect(createAttempt().failure).toBe('');
  });

  it('runs the action and says that it finished', async () => {
    const attempt = createAttempt();
    const action = vi.fn(() => Promise.resolve());
    await expect(attempt.run(action)).resolves.toBe(true);
    expect(action).toHaveBeenCalledOnce();
    expect(attempt.failure).toBe('');
  });

  it('keeps the reason of a failed action', async () => {
    const attempt = createAttempt();
    await expect(attempt.run(failing('name is taken'))).resolves.toBe(false);
    expect(attempt.failure).toBe('name is taken');
  });

  it('forgets the failure once an action succeeds', async () => {
    const attempt = createAttempt();
    await attempt.run(failing('name is taken'));
    await attempt.run(() => Promise.resolve());
    expect(attempt.failure).toBe('');
  });

  it('words the failure as its owner asks', async () => {
    const attempt = createAttempt(() => 'the server is away');
    await attempt.run(failing('Failed to fetch'));
    expect(attempt.failure).toBe('the server is away');
  });
});
