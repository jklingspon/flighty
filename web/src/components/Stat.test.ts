import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import Stat from './Stat.svelte';

const METER_CELLS = 10;

function meter(container: HTMLElement): { filled: number; total: number; title: string | null } {
  const element = container.querySelector('.meter');
  if (!element) throw new Error('the stat has no meter');
  const filled = element.querySelector('.filled')?.textContent.length ?? 0;
  const total = element.textContent.replace(/\s/g, '').length;
  return { filled, total, title: element.getAttribute('title') };
}

describe('Stat', () => {
  it('shows a label and a toned value without a meter', () => {
    const { container } = render(Stat, { label: 'deals', value: '3 live', tone: 'accent' });
    expect(screen.getByText('3 live').classList.contains('accent')).toBe(true);
    expect(container.querySelector('.meter')).toBeNull();
  });

  it('fills the meter in proportion to the share', () => {
    const { container } = render(Stat, { label: 'requests', value: 34, share: 0.34 });
    expect(meter(container)).toEqual({ filled: 3, total: METER_CELLS, title: '34%' });
  });

  it('draws an empty meter for a share of zero', () => {
    const { container } = render(Stat, { label: 'requests', value: 0, share: 0 });
    expect(meter(container)).toEqual({ filled: 0, total: METER_CELLS, title: '0%' });
  });

  it('stops at a full meter when the share passes one', () => {
    const { container } = render(Stat, { label: 'requests', value: 150, share: 1.5 });
    expect(meter(container)).toEqual({ filled: METER_CELLS, total: METER_CELLS, title: '150%' });
  });

  it('draws an empty meter for a negative share', () => {
    const { container } = render(Stat, { label: 'requests', value: -1, share: -0.2 });
    expect(meter(container).filled).toBe(0);
    expect(meter(container).total).toBe(METER_CELLS);
  });
});
