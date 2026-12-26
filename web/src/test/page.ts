import { fireEvent, screen, within } from '@testing-library/svelte';

export function textOf(element: Element): string {
  return element.textContent.replace(/\s+/g, ' ').trim();
}

export function pane(title: string): HTMLElement {
  const section = screen.getByRole('heading', { name: title }).closest('section');
  if (!section) throw new Error(`the heading ${title} is outside a pane`);
  return section;
}

export function bodyRows(container: HTMLElement): HTMLElement[] {
  const rows = within(container).queryAllByRole('row');
  return rows.filter((row) => within(row).queryAllByRole('columnheader').length === 0);
}

export function cellTexts(row: HTMLElement): string[] {
  return within(row).getAllByRole('cell').map(textOf);
}

export function column(container: HTMLElement, position: number): string[] {
  return bodyRows(container).map((row) => cellTexts(row)[position]);
}

/** The routes named in the first cell of each row. */
export function routes(container: HTMLElement): string[] {
  return bodyRows(container).map((row) => textOf(within(row).getAllByRole('link')[0]));
}

export async function headersThatSort(container: HTMLElement): Promise<string[]> {
  const sorting: string[] = [];
  for (const header of within(container).getAllByRole('columnheader')) {
    for (const button of within(header).queryAllByRole('button')) {
      await fireEvent.click(button);
      const isSorting = header.getAttribute('aria-sort') !== 'none';
      if (isSorting) sorting.push(textOf(button).replace(/ \W$/, ''));
    }
  }
  return sorting;
}

export function alerts(container: HTMLElement = document.body): string[] {
  return within(container).queryAllByRole('alert').map(textOf);
}

export async function enter(field: HTMLElement, value: string): Promise<void> {
  await fireEvent.input(field, { target: { value } });
  await fireEvent.change(field);
}

export async function press(container: HTMLElement, name: string | RegExp): Promise<void> {
  await fireEvent.click(within(container).getByRole('button', { name }));
}
