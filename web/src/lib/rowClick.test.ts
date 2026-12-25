import { beforeEach, describe, expect, it } from 'vitest';
import { openRouteFromRow } from './rowClick';

const TRIP = { origin: 'LAX', destination: 'NRT' };

function clickOn(selector: string): void {
  const open = (click: MouseEvent) => openRouteFromRow(click, TRIP);
  document.body.addEventListener('click', open, { once: true });
  document.querySelector<HTMLElement>(selector)?.click();
  document.body.removeEventListener('click', open);
}

describe('openRouteFromRow', () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <table><tbody><tr>
        <td id="plain">Tokyo</td>
        <td><a href="#/feed"><span id="in-link">book</span></a></td>
        <td><button type="button" id="button">check</button></td>
      </tr></tbody></table>`;
  });

  it('opens the route of the trip for a click on a plain cell', () => {
    clickOn('#plain');
    expect(location.hash).toBe('#/route/LAX/NRT');
  });

  it('leaves a click inside a link to the link', () => {
    clickOn('#in-link');
    expect(location.hash).toBe('');
  });

  it('leaves a click on a button to the button', () => {
    clickOn('#button');
    expect(location.hash).toBe('');
  });
});
