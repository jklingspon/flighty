type Accessor<Row> = (row: Row) => string | number | null | undefined;
export type Column<Row> = { label: string; value: Accessor<Row>; numeric?: boolean };
/** One column, or several that share the header above a cell of two lines. */
export type HeaderCell<Row> = Column<Row> | Column<Row>[];
type SortDirection = 'ascending' | 'descending' | 'none';

const MARKERS: Record<SortDirection, string> = {
  ascending: ' \u{25B2}',
  descending: ' \u{25BC}',
  none: '',
};

function compare(left: string | number, right: string | number): number {
  if (typeof left === 'number' && typeof right === 'number') return left - right;
  return String(left).localeCompare(String(right));
}

function isPresent(value: string | number | null | undefined): value is string | number {
  return value !== null && value !== undefined && value !== '';
}

export function createSort<Row>(initial: Column<Row>) {
  let column = $state.raw(initial);
  let descending = $state(false);

  function toggle(next: Column<Row>): void {
    descending = column.label === next.label ? !descending : false;
    column = next;
  }

  function apply(rows: Row[]): Row[] {
    const sign = descending ? -1 : 1;
    const keyed = rows.map((row) => ({ row, key: column.value(row) }));
    const present = keyed.flatMap(({ row, key }) => (isPresent(key) ? [{ row, key }] : []));
    const missing = keyed.filter(({ key }) => !isPresent(key));
    present.sort((first, second) => sign * compare(first.key, second.key));
    return [...present, ...missing].map(({ row }) => row);
  }

  function direction(candidate: Column<Row>): SortDirection {
    if (candidate.label !== column.label) return 'none';
    return descending ? 'descending' : 'ascending';
  }

  function marker(candidate: Column<Row>): string {
    return MARKERS[direction(candidate)];
  }

  return { toggle, apply, direction, marker };
}

export type Sort<Row> = ReturnType<typeof createSort<Row>>;
