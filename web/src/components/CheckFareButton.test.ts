import { render } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { createAttempt } from '../lib/attempt.svelte';
import { fakeApi, rejection } from '../test/fakeApi';
import { fare } from '../test/fixtures';
import { press } from '../test/page';
import CheckFareButton from './CheckFareButton.svelte';

const FARE = fare();

function renderButton() {
  const checking = createAttempt();
  const onqueued = vi.fn();
  render(CheckFareButton, { fare: FARE, checking, onqueued });
  return { checking, onqueued };
}

describe('CheckFareButton', () => {
  it('queues a live check of its fare and tells its owner', async () => {
    const api = fakeApi({ 'POST fare/check': () => ({ queued: 1 }) });
    const { checking, onqueued } = renderButton();
    await press(document.body, 'check');
    await vi.waitFor(() => {
      expect(onqueued).toHaveBeenCalledOnce();
    });
    expect(api.sent('POST fare/check')[0].body).toEqual(FARE);
    expect(checking.failure).toBe('');
  });

  it('hands its owner the reason of a refused check and queues nothing', async () => {
    fakeApi({ 'POST fare/check': rejection(422, 'depart_date is in the past') });
    const { checking, onqueued } = renderButton();
    await press(document.body, 'check');
    await vi.waitFor(() => {
      expect(checking.failure).toBe('depart_date is in the past');
    });
    expect(onqueued).not.toHaveBeenCalled();
  });

  it('drops the reason once a later check is queued', async () => {
    const api = fakeApi({ 'POST fare/check': rejection(404, 'no such fare') });
    const { checking, onqueued } = renderButton();
    await press(document.body, 'check');
    await vi.waitFor(() => {
      expect(checking.failure).toBe('no such fare');
    });
    api.serve('POST fare/check', () => ({ queued: 1 }));
    await press(document.body, 'check');
    await vi.waitFor(() => {
      expect(onqueued).toHaveBeenCalledOnce();
    });
    expect(checking.failure).toBe('');
  });
});
