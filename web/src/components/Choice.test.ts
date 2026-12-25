import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import Choice from './Choice.svelte';

const TYPICAL_OPTIONS = [
  { value: true, label: 'below typical' },
  { value: false, label: 'every fare' },
];
const CONTINENT_OPTIONS: { value: string | null; label: string }[] = [
  { value: null, label: 'all' },
  { value: 'EU', label: 'EU' },
  { value: 'AS', label: 'AS' },
];

function pressedLabels(): (string | null)[] {
  const pressed = screen.getAllByRole('button', { pressed: true });
  return pressed.map((button) => button.textContent.trim());
}

describe('Choice', () => {
  it('offers one button per option', () => {
    render(Choice<string | null>, {
      label: 'continent',
      options: CONTINENT_OPTIONS,
      selected: 'EU',
    });
    const labels = screen.getAllByRole('button').map((button) => button.textContent.trim());
    expect(labels).toEqual(['all', 'EU', 'AS']);
  });

  it('names its buttons as one group', () => {
    render(Choice<boolean>, { label: 'price', options: TYPICAL_OPTIONS, selected: true });
    const group = screen.getByRole('group', { name: 'price' });
    expect(within(group).getAllByRole('button')).toHaveLength(TYPICAL_OPTIONS.length);
  });

  it('presses the selected option alone', () => {
    render(Choice<string | null>, {
      label: 'continent',
      options: CONTINENT_OPTIONS,
      selected: 'EU',
    });
    expect(pressedLabels()).toEqual(['EU']);
    expect(screen.getByRole('button', { name: 'EU' }).classList.contains('active')).toBe(true);
    expect(screen.getByRole('button', { name: 'AS' }).classList.contains('active')).toBe(false);
  });

  it('can select an option whose value is null', () => {
    render(Choice<string | null>, {
      label: 'continent',
      options: CONTINENT_OPTIONS,
      selected: null,
    });
    expect(pressedLabels()).toEqual(['all']);
  });

  it('can select an option whose value is false', () => {
    render(Choice<boolean>, { label: 'price', options: TYPICAL_OPTIONS, selected: false });
    expect(pressedLabels()).toEqual(['every fare']);
    expect(screen.getByRole('button', { name: 'every fare' }).classList.contains('active')).toBe(
      true,
    );
  });

  it('moves the selection to the option that is clicked', async () => {
    render(Choice<boolean>, { label: 'price', options: TYPICAL_OPTIONS, selected: true });
    await fireEvent.click(screen.getByRole('button', { name: 'every fare' }));
    expect(pressedLabels()).toEqual(['every fare']);
  });
});
