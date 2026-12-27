export const VIEWS = [
  'feed',
  'search',
  'radar',
  'route',
  'chains',
  'skiplag',
  'setup',
  'system',
] as const;
type ViewName = (typeof VIEWS)[number];

const DEFAULT_VIEW: ViewName = 'feed';

function isView(name: string | undefined): name is ViewName {
  return VIEWS.some((view) => view === name);
}

function parseHash(): { view: ViewName; args: string[] } {
  const [name, ...args] = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  return { view: isView(name) ? name : DEFAULT_VIEW, args };
}

export const route = $state(parseHash());

function followHash(): void {
  Object.assign(route, parseHash());
}

export function startRouter(): () => void {
  followHash();
  window.addEventListener('hashchange', followHash);
  return () => {
    window.removeEventListener('hashchange', followHash);
  };
}

export function hrefTo(view: ViewName, ...args: string[]): string {
  return '#/' + [view, ...args].join('/');
}

export function go(view: ViewName, ...args: string[]): void {
  location.hash = hrefTo(view, ...args);
}

export function viewForDigit(key: string): ViewName | undefined {
  return VIEWS.find((_, position) => String(position + 1) === key);
}
