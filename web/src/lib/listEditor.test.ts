import { describe, expect, it } from 'vitest';
import { fakeApi, rejection } from '../test/fakeApi';
import { ListEditor } from './listEditor';

type Place = { id: number; name: string };

const KYOTO: Place = { id: 4, name: 'Kyoto' };

function editPlaces() {
  const accepted: Place[][] = [];
  const announced: string[] = [];
  const editor = new ListEditor<Place>(
    'places',
    (rows) => accepted.push(rows),
    (outcome) => announced.push(outcome),
  );
  return { editor, accepted, announced };
}

describe('ListEditor', () => {
  it('posts a draft and accepts the rows the server answers with', async () => {
    const api = fakeApi({ 'POST places': () => [KYOTO] });
    const { editor, accepted, announced } = editPlaces();
    await expect(editor.add({ name: 'Kyoto' })).resolves.toBe(true);
    expect(api.sent('POST places')[0].body).toEqual({ name: 'Kyoto' });
    expect(accepted).toEqual([[KYOTO]]);
    expect(announced).toEqual(['saved Kyoto']);
  });

  it('puts a changed row at its id', async () => {
    const api = fakeApi({ 'PUT places/4': () => [KYOTO] });
    const { editor, announced } = editPlaces();
    await editor.save(KYOTO);
    expect(api.sent('PUT places/4')[0].body).toEqual(KYOTO);
    expect(announced).toEqual(['saved Kyoto']);
  });

  it('deletes a row at its id without a body', async () => {
    const api = fakeApi({ 'DELETE places/4': () => [] });
    const { editor, accepted, announced } = editPlaces();
    await editor.remove(KYOTO);
    expect(api.sent('DELETE places/4')[0].body).toBeUndefined();
    expect(accepted).toEqual([[]]);
    expect(announced).toEqual(['removed Kyoto']);
  });

  it('keeps the rows and holds the reason when the server refuses', async () => {
    fakeApi({ 'POST places': rejection(409, 'a place named Kyoto already exists') });
    const { editor, accepted, announced } = editPlaces();
    await expect(editor.add({ name: 'Kyoto' })).resolves.toBe(false);
    expect(editor.failure).toBe('a place named Kyoto already exists');
    expect(accepted).toEqual([]);
    expect(announced).toEqual(['']);
  });

  it('drops the reason after the next change that succeeds', async () => {
    const api = fakeApi({ 'POST places': rejection(409, 'a place named Kyoto already exists') });
    const { editor } = editPlaces();
    await editor.add({ name: 'Kyoto' });
    api.serve('POST places', () => [KYOTO]);
    await editor.add({ name: 'Kyoto' });
    expect(editor.failure).toBe('');
  });
});
