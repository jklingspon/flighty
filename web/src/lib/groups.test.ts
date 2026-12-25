import { describe, expect, it } from 'vitest';
import { isEnabledOrigin } from './groups';
import type { Group } from './types';

const HOME: Group = {
  id: 1,
  name: 'home',
  role: 'origin',
  spec: 'LAX, SAN',
  weight: 2,
  enabled: true,
  airports: ['LAX', 'SAN'],
  unresolved: [],
  places: [],
};

describe('isEnabledOrigin', () => {
  it('accepts an origin group that is switched on', () => {
    expect(isEnabledOrigin(HOME)).toBe(true);
  });

  it('rejects an origin group that is switched off', () => {
    expect(isEnabledOrigin({ ...HOME, enabled: false })).toBe(false);
  });

  it('rejects a destination group', () => {
    expect(isEnabledOrigin({ ...HOME, role: 'destination' })).toBe(false);
  });

  it('finds the first usable origin in a mixed list', () => {
    const groups: Group[] = [
      { ...HOME, id: 2, role: 'destination' },
      { ...HOME, id: 3, enabled: false },
      { ...HOME, id: 4, spec: 'SFO' },
    ];
    expect(groups.find(isEnabledOrigin)?.spec).toBe('SFO');
  });
});
