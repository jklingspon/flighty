import type { Group } from './types';

export function isEnabledOrigin(group: Group): boolean {
  return group.role === 'origin' && group.enabled;
}
