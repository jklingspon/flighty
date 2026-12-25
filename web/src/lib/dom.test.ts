import { afterEach, describe, expect, it } from 'vitest';
import { isOnControl } from './dom';

function clickOn(selector: string): MouseEvent {
  const clicks: MouseEvent[] = [];
  document.body.addEventListener('click', (event) => clicks.push(event), { once: true });
  document.querySelector<HTMLElement>(selector)?.click();
  return clicks[0];
}

describe('isOnControl', () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  it('is true for a click inside a link or a button, and false elsewhere in the row', () => {
    document.body.innerHTML = `
      <table><tbody><tr>
        <td id="plain">Tokyo</td>
        <td><a href="#/route/LAX/NRT"><span id="in-link">LAX</span></a></td>
        <td><button type="button" id="button">check</button></td>
      </tr></tbody></table>`;
    expect(isOnControl(clickOn('#plain'))).toBe(false);
    expect(isOnControl(clickOn('#in-link'))).toBe(true);
    expect(isOnControl(clickOn('#button'))).toBe(true);
  });
});
