import { send } from './api';
import { createAttempt } from './attempt.svelte';

type Named = { name: string };
type Stored = Named & { id: number };

export class ListEditor<Row> {
  private readonly attempt = createAttempt();

  constructor(
    private readonly path: string,
    private readonly accept: (rows: Row[]) => void,
    private readonly announce: (outcome: string) => void,
  ) {}

  get failure(): string {
    return this.attempt.failure;
  }

  add(draft: Named): Promise<boolean> {
    return this.change(() => send('POST', this.path, draft), `saved ${draft.name}`);
  }

  save(row: Stored): Promise<boolean> {
    return this.change(() => send('PUT', this.rowPath(row), row), `saved ${row.name}`);
  }

  remove(row: Stored): Promise<boolean> {
    return this.change(() => send('DELETE', this.rowPath(row)), `removed ${row.name}`);
  }

  private rowPath(row: Stored): string {
    return `${this.path}/${row.id}`;
  }

  private async change(request: () => Promise<Row[]>, success: string): Promise<boolean> {
    const isDone = await this.attempt.run(async () => {
      this.accept(await request());
    });
    this.announce(isDone ? success : '');
    return isDone;
  }
}
