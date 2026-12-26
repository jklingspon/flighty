import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { fakeApi, rejection, unanswered, type Routes } from '../test/fakeApi';
import { booking, group, settings, storedWatchRule } from '../test/fixtures';
import { alerts, bodyRows, cellTexts, enter, pane, press, textOf } from '../test/page';
import Setup from './Setup.svelte';

const AIRPORTS_FOUND_COLUMN = 4;
const RULE_FOUND_COLUMN = 10;
const BUDGET_NOTE = 'Google requests per day';
const SCAN_NOTE = 'run exploratory scans (verification and queued searches always run)';
const JAPAN_AIRPORTS = 'NRT HND KIX ITM NGO FUK CTS OKA SDJ HIJ KOJ KMJ NGS OIT'.split(' ');

const HOME = group();
const JAPAN = group({
  id: 2,
  name: 'Japan',
  role: 'destination',
  spec: 'Tokyo, Osaka, Atlantis',
  weight: 4,
  airports: JAPAN_AIRPORTS,
  unresolved: ['Atlantis'],
  places: [],
});
const WEEKEND = group({ id: 3, name: 'Weekend', spec: 'BUR', airports: ['BUR'], places: [] });
const SPRING = storedWatchRule({ matches: 3, best: 612.4 });
const LISBON = storedWatchRule({ id: 2, name: 'Lisbon', destinations: 'Lisbon' });

const SETUP = {
  'GET groups': () => [HOME, JAPAN],
  'GET rules': () => [SPRING],
  'GET bookings': () => [],
  'GET settings': () => settings(),
};

function origins(): HTMLElement {
  return pane('flying from');
}

function rules(): HTMLElement {
  return pane('trips to watch');
}

function fields(container: HTMLElement, label: string): HTMLInputElement[] {
  return within(container).getAllByLabelText<HTMLInputElement>(label);
}

function draftField(container: HTMLElement, label: string): HTMLInputElement {
  const field = fields(container, label).at(-1);
  if (!field) throw new Error(`no field is labelled ${label}`);
  return field;
}

function values(container: HTMLElement, label: string): string[] {
  return fields(container, label).map((field) => field.value);
}

function statusText(): string {
  return textOf(screen.getByRole('status'));
}

async function type(field: HTMLElement, value: string): Promise<void> {
  await fireEvent.input(field, { target: { value } });
}

async function renderSetup(routes: Routes = {}) {
  const api = fakeApi({ ...SETUP, ...routes });
  render(Setup);
  await screen.findByDisplayValue('Home');
  await screen.findByDisplayValue('Japan in spring');
  await screen.findByLabelText(BUDGET_NOTE);
  return api;
}

describe('Setup', () => {
  it('offers a blank row in every list before any answer arrives', () => {
    fakeApi({
      'GET groups': unanswered,
      'GET rules': unanswered,
      'GET bookings': unanswered,
      'GET settings': unanswered,
    });
    render(Setup);
    expect(values(origins(), 'group name')).toEqual(['']);
    expect(values(pane('want to go'), 'group name')).toEqual(['']);
    expect(values(rules(), 'rule name')).toEqual(['']);
    expect(bodyRows(pane('settings'))).toEqual([]);
    expect(alerts()).toEqual([]);
  });

  it('says which list could not be loaded, where it would have been', async () => {
    fakeApi({
      'GET groups': rejection(500, 'database is locked'),
      'GET rules': rejection(500, 'rules table is missing'),
      'GET bookings': rejection(500, 'booking table is missing'),
      'GET settings': rejection(503, 'settings are being migrated'),
    });
    render(Setup);
    await screen.findAllByRole('alert');
    expect(alerts(rules())).toEqual(['could not load: rules table is missing']);
    expect(alerts(pane('booked trips'))).toEqual(['could not load: booking table is missing']);
    expect(alerts(pane('settings'))).toEqual(['could not load: settings are being migrated']);
    expect(alerts(origins())).toEqual([]);
    expect(alerts()).toContain('could not load: database is locked');
  });
});

describe('booked trips', () => {
  it('shows the price paid beside the fares now and the hours left to cancel', async () => {
    const checked = booking({ checked_at: 1 });
    await renderSetup({ 'GET bookings': () => [checked, booking({ id: 2, hours_to_cancel: 0 })] });
    const [first, second] = bodyRows(pane('booked trips'));
    const cells = cellTexts(first);
    expect(cells.slice(0, 2)).toEqual(['Tokyo in spring', 'LAX > NRT']);
    expect(cells.slice(4, 6)).toEqual(['Delta', '$900']);
    expect(cells[6]).toContain('$700 ZIPAIR');
    expect(cells.slice(7, 9)).toEqual(['$880', '5h left']);
    expect(cellTexts(second).slice(6, 9)).toEqual(['search queued', '$880', 'none']);
  });

  it('adds a booking, clears the draft and removes it again', async () => {
    const api = await renderSetup({
      'POST bookings': () => [booking()],
      'DELETE bookings/1': () => [],
    });
    const booked = pane('booked trips');
    await type(draftField(booked, 'booking name'), 'Tokyo in spring');
    await type(draftField(booked, 'booked from'), 'LAX');
    await type(draftField(booked, 'booked to'), 'NRT');
    await type(draftField(booked, 'booked departure'), '2026-04-10');
    await type(draftField(booked, 'price paid'), '900');
    await press(booked, 'add');
    await screen.findByText('saved Tokyo in spring');
    expect(api.sent('POST bookings')[0].body).toEqual({
      name: 'Tokyo in spring',
      origin: 'LAX',
      destination: 'NRT',
      depart_date: '2026-04-10',
      return_date: '',
      cabin: 'economy',
      carrier: '',
      paid: 900,
    });
    expect(values(booked, 'booking name')).toEqual(['']);
    await press(booked, 'remove');
    await screen.findByText('removed Tokyo in spring');
    expect(bodyRows(booked)).toHaveLength(1);
  });
});

describe('places', () => {
  it('puts each group in the pane of its role', async () => {
    await renderSetup();
    expect(values(origins(), 'group name')).toEqual(['Home', '']);
    expect(values(pane('want to go'), 'group name')).toEqual(['Japan', '']);
  });

  it('previews the airports found and flags the places it did not recognise', async () => {
    await renderSetup();
    const [japan] = bodyRows(pane('want to go'));
    const found = cellTexts(japan)[AIRPORTS_FOUND_COLUMN];
    expect(found).toContain('14: NRT HND KIX ITM NGO FUK CTS OKA SDJ HIJ KOJ KMJ +2');
    expect(found).toContain('not recognised: Atlantis');
    expect(cellTexts(bodyRows(origins())[0])[AIRPORTS_FOUND_COLUMN]).toBe('2: SAN LAX');
  });

  it('offers a priority that is off the usual scale as a custom one', async () => {
    await renderSetup();
    const [priority] = within(pane('want to go')).getAllByLabelText<HTMLSelectElement>('priority');
    expect(textOf(priority.selectedOptions[0])).toBe('custom 4');
    const [usual] = within(origins()).getAllByLabelText<HTMLSelectElement>('priority');
    expect(textOf(usual.selectedOptions[0])).toBe('normal');
    expect(usual.options).toHaveLength(5);
  });

  it('adds the drafted group, lists it and clears the draft', async () => {
    const api = await renderSetup({ 'POST groups': () => [HOME, WEEKEND, JAPAN] });
    await type(draftField(origins(), 'group name'), 'Weekend');
    await type(draftField(origins(), 'places'), 'BUR');
    await press(origins(), 'add');
    await screen.findByText('saved Weekend');
    expect(api.sent('POST groups')[0].body).toEqual({
      id: null,
      name: 'Weekend',
      role: 'origin',
      spec: 'BUR',
      weight: 2,
      enabled: true,
    });
    expect(values(origins(), 'group name')).toEqual(['Home', 'Weekend', '']);
    expect(values(origins(), 'places')).toEqual(['SAN, LAX', 'BUR', '']);
  });

  it('keeps the draft and says in its pane why a duplicate name was refused', async () => {
    await renderSetup({ 'POST groups': rejection(409, 'a group named Home already exists') });
    await type(draftField(origins(), 'group name'), 'Home');
    await press(origins(), 'add');
    await screen.findByRole('alert');
    expect(alerts(origins())).toEqual(['a group named Home already exists']);
    expect(alerts()).toHaveLength(1);
    expect(values(origins(), 'group name')).toEqual(['Home', 'Home']);
    expect(statusText()).toBe('');
  });

  it('saves a group when a changed field is left', async () => {
    const renamed = { ...HOME, name: 'Home base' };
    const api = await renderSetup({ 'PUT groups/1': () => [renamed, JAPAN] });
    await enter(fields(origins(), 'group name')[0], 'Home base');
    await screen.findByText('saved Home base');
    expect(api.sent('PUT groups/1')[0].body).toEqual(renamed);
  });

  it('saves a group when it is switched off or given another priority', async () => {
    const api = await renderSetup({ 'PUT groups/1': () => [HOME, JAPAN] });
    await fireEvent.click(fields(origins(), 'enabled')[0]);
    await fireEvent.change(fields(origins(), 'priority')[0], { target: { value: '5' } });
    await screen.findByText('saved Home');
    const sent = api.sent('PUT groups/1').map((call) => call.body);
    expect(sent).toEqual([
      { ...HOME, enabled: false },
      { ...HOME, enabled: false, weight: 5 },
    ]);
  });

  it('shows why a change was refused and drops the reason after the next save', async () => {
    const api = await renderSetup({ 'PUT groups/1': rejection(422, 'spec names no airport') });
    await enter(fields(origins(), 'places')[0], 'Narnia');
    await screen.findByRole('alert');
    expect(alerts(origins())).toEqual(['spec names no airport']);
    api.serve('PUT groups/1', () => [HOME, JAPAN]);
    await enter(fields(origins(), 'places')[0], 'SAN, LAX');
    await screen.findByText('saved Home');
    expect(alerts()).toEqual([]);
  });

  it('removes a group', async () => {
    const api = await renderSetup({ 'DELETE groups/1': () => [JAPAN] });
    await press(origins(), 'remove');
    await screen.findByText('removed Home');
    expect(api.sent('DELETE groups/1')).toHaveLength(1);
    expect(values(origins(), 'group name')).toEqual(['']);
  });

  it('keeps a group whose removal was refused and says why', async () => {
    await renderSetup({ 'DELETE groups/1': rejection(404, 'no group has id 1') });
    await press(origins(), 'remove');
    await screen.findByRole('alert');
    expect(alerts(origins())).toEqual(['no group has id 1']);
    expect(values(origins(), 'group name')).toEqual(['Home', '']);
  });
});

describe('watch rules', () => {
  it('lists a rule with what it has found', async () => {
    await renderSetup({ 'GET rules': () => [SPRING, LISBON] });
    const [spring, lisbon] = bodyRows(rules());
    expect(cellTexts(spring)[RULE_FOUND_COLUMN]).toBe('3 from $612');
    expect(cellTexts(lisbon)[RULE_FOUND_COLUMN]).toBe('none yet');
    expect(fields(rules(), 'enabled')[0].checked).toBe(true);
  });

  it('adds the drafted rule from the first origin group and clears the draft', async () => {
    const api = await renderSetup({ 'POST rules': () => [SPRING, LISBON] });
    await type(draftField(rules(), 'rule name'), 'Lisbon');
    await type(draftField(rules(), 'destinations'), 'Lisbon');
    await press(rules(), 'add');
    await screen.findByText('saved Lisbon');
    expect(api.sent('POST rules')[0].body).toEqual({
      id: null,
      name: 'Lisbon',
      origins: 'SAN, LAX',
      destinations: 'Lisbon',
      trip: 'rt',
      depart_from: '',
      depart_to: '',
      min_nights: 0,
      max_nights: 365,
      max_price: 600,
      max_stops: 1,
      enabled: true,
      return_by: '',
      weekdays: '',
      leave_after: '',
      leave_before: '',
      max_hours: 0,
      avoid_airlines: '',
      with_bag: false,
    });
    expect(values(rules(), 'rule name')).toEqual(['Japan in spring', 'Lisbon', '']);
    expect(draftField(rules(), 'origins').value).toBe('SAN, LAX');
  });

  it('keeps the draft and says in its pane why a rule was refused', async () => {
    await renderSetup({ 'POST rules': rejection(422, 'destinations names no airport') });
    await type(draftField(rules(), 'rule name'), 'Nowhere');
    await press(rules(), 'add');
    await screen.findByRole('alert');
    expect(alerts(rules())).toEqual(['destinations names no airport']);
    expect(draftField(rules(), 'rule name').value).toBe('Nowhere');
  });

  it('saves a rule when a changed field is left', async () => {
    const api = await renderSetup({ 'PUT rules/1': () => [SPRING] });
    await enter(fields(rules(), 'highest price')[0], '650');
    await screen.findByText('saved Japan in spring');
    expect(api.sent('PUT rules/1')[0].body).toEqual({
      ...SPRING,
      max_price: 650,
      enabled: true,
      with_bag: false,
    });
  });

  it('sends every edited field of a rule', async () => {
    const api = await renderSetup({ 'PUT rules/1': unanswered });
    const edits = [
      ['rule name', 'Japan in May'],
      ['origins', 'SAN'],
      ['destinations', 'Tokyo'],
      ['earliest departure', '2026-05-01'],
      ['latest departure', '2026-05-31'],
      ['fewest nights', '5'],
      ['most nights', '10'],
      ['most stops', '0'],
    ];
    for (const [label, value] of edits) {
      await enter(fields(rules(), label)[0], value);
    }
    await fireEvent.change(fields(rules(), 'trip kind')[0], { target: { value: 'any' } });
    await fireEvent.click(fields(rules(), 'enabled')[0]);
    expect(api.sent('PUT rules/1').at(-1)?.body).toEqual({
      ...SPRING,
      name: 'Japan in May',
      origins: 'SAN',
      destinations: 'Tokyo',
      trip: 'any',
      depart_from: '2026-05-01',
      depart_to: '2026-05-31',
      min_nights: 5,
      max_nights: 10,
      max_stops: 0,
      enabled: false,
      with_bag: false,
    });
  });

  it('opens the further limits of a rule and saves them', async () => {
    const api = await renderSetup({ 'PUT rules/1': unanswered });
    expect(within(rules()).queryByLabelText(/back by/)).toBeNull();
    await fireEvent.click(within(rules()).getAllByRole('button', { name: 'none' })[0]);
    await enter(within(rules()).getByLabelText(/leaving on/), 'Fri, Sat');
    await enter(within(rules()).getByLabelText(/longest flight/), '14');
    await fireEvent.click(within(rules()).getByLabelText(/carry-on/));
    expect(api.sent('PUT rules/1').at(-1)?.body).toEqual({
      ...SPRING,
      enabled: true,
      weekdays: 'Fri, Sat',
      max_hours: 14,
      with_bag: true,
    });
    await press(rules(), '3 set');
    expect(within(rules()).queryByLabelText(/back by/)).toBeNull();
  });

  it('offers the further limits for a new rule', async () => {
    const api = await renderSetup({ 'POST rules': () => [SPRING] });
    await type(draftField(rules(), 'rule name'), 'Lisbon');
    await fireEvent.click(within(rules()).getAllByRole('button', { name: 'none' })[1]);
    await enter(within(rules()).getByLabelText(/without airlines/), 'F9');
    await press(rules(), 'add');
    expect(api.sent('POST rules')[0].body).toMatchObject({ avoid_airlines: 'F9' });
  });

  it('removes a rule', async () => {
    await renderSetup({ 'DELETE rules/1': () => [] });
    await press(rules(), 'remove');
    await screen.findByText('removed Japan in spring');
    expect(values(rules(), 'rule name')).toEqual(['']);
  });

  it('moves the drafted origins with the first origin group until one is typed', async () => {
    const moved = { ...HOME, spec: 'SFO' };
    await renderSetup({ 'PUT groups/1': () => [moved, JAPAN] });
    expect(draftField(rules(), 'origins').value).toBe('SAN, LAX');
    await enter(fields(origins(), 'places')[0], 'SFO');
    await screen.findByText('saved Home');
    expect(draftField(rules(), 'origins').value).toBe('SFO');
  });

  it('keeps origins typed into the draft when the first origin group changes', async () => {
    const moved = { ...HOME, spec: 'SFO' };
    await renderSetup({ 'PUT groups/1': () => [moved, JAPAN] });
    await type(draftField(rules(), 'origins'), 'BUR');
    await enter(fields(origins(), 'places')[0], 'SFO');
    await screen.findByText('saved Home');
    expect(draftField(rules(), 'origins').value).toBe('BUR');
  });
});

describe('settings', () => {
  function setting(note: string): HTMLInputElement {
    return within(pane('settings')).getByLabelText<HTMLInputElement>(note);
  }

  function settingRow(note: string): HTMLElement {
    const row = setting(note).closest('tr');
    if (!row) throw new Error(`the setting ${note} is outside a row`);
    return row;
  }

  it('groups the settings under plain titles with a field for each kind of value', async () => {
    await renderSetup();
    const lines = bodyRows(pane('settings')).map((row) => cellTexts(row)[0]);
    expect(lines).toEqual([
      'scanning',
      SCAN_NOTE,
      BUDGET_NOTE,
      'alerts',
      'ntfy topic address for urgent phone alerts',
    ]);
    expect(setting(SCAN_NOTE).checked).toBe(true);
    expect(setting(BUDGET_NOTE).type).toBe('number');
    expect(setting(BUDGET_NOTE).value).toBe('400');
  });

  it('files a setting it has no words for under other, by its key', async () => {
    await renderSetup({ 'GET settings': () => settings({ 'beta.flag': 'on' }) });
    const lines = bodyRows(pane('settings')).map((row) => cellTexts(row)[0]);
    expect(lines.slice(-2)).toEqual(['other', 'beta.flag']);
  });

  it('saves one setting when its field is left', async () => {
    const saved = settings({ 'scan.daily_budget': 500 });
    const api = await renderSetup({ 'PUT settings': () => saved });
    await enter(setting(BUDGET_NOTE), '500');
    await screen.findByText('saved scan.daily_budget');
    expect(api.sent('PUT settings')[0].body).toEqual({ 'scan.daily_budget': 500 });
  });

  it('saves a setting that is text', async () => {
    const saved = settings({ 'alert.ntfy_url': 'https://example.test/alerts' });
    const api = await renderSetup({ 'PUT settings': () => saved });
    await enter(
      setting('ntfy topic address for urgent phone alerts'),
      'https://example.test/alerts',
    );
    await screen.findByText('saved alert.ntfy_url');
    expect(api.sent('PUT settings')[0].body).toEqual({
      'alert.ntfy_url': 'https://example.test/alerts',
    });
  });

  it('saves a switch when it is flipped', async () => {
    const saved = settings({ 'scan.enabled': false });
    const api = await renderSetup({ 'PUT settings': () => saved });
    await fireEvent.click(setting(SCAN_NOTE));
    await screen.findByText('saved scan.enabled');
    expect(api.sent('PUT settings')[0].body).toEqual({ 'scan.enabled': false });
  });

  it('says in the row of a setting why its value was refused, until a save succeeds', async () => {
    const api = await renderSetup({
      'PUT settings': rejection(422, 'scan.daily_budget must be positive'),
    });
    await enter(setting(BUDGET_NOTE), '-5');
    await screen.findByRole('alert');
    expect(alerts(settingRow(BUDGET_NOTE))).toEqual(['scan.daily_budget must be positive']);
    expect(alerts()).toHaveLength(1);
    expect(statusText()).toBe('');
    api.serve('PUT settings', () => settings());
    await enter(setting(BUDGET_NOTE), '400');
    await screen.findByText('saved scan.daily_budget');
    expect(alerts()).toEqual([]);
  });
});
