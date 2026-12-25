const CONTROLS = 'a, button';

export function isOnControl(event: MouseEvent): boolean {
  return event.target instanceof Element && event.target.closest(CONTROLS) !== null;
}
