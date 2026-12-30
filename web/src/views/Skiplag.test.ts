import { render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { fakeApi, rejection, unanswered } from '../test/fakeApi';
import { gatewayTrip, hiddenCityFare, throwaway } from '../test/fixtures';
import {
  alerts,
  bodyRows,
  cellTexts,
  column,
  headersThatSort,
  pane,
  press,
  textOf,
} from '../test/page';
import Skiplag from './Skiplag.svelte';

const CITY_COLUMN = 1;
const TICKETED_COLUMN = 2;
const PRICE_COLUMN = 4;
const SAVING_COLUMN = 6;
const AIRLINE_COLUMN = 7;

const DENVER = hiddenCityFare({ id: 1, price: 89, saving: 0.44 });
const SALT_LAKE = hiddenCityFare({
  id: 2,
  hidden_destination: 'SLC',
  ticketed_destination: '',
  city: 'Salt Lake City',
  price: 70,
  saving: 0.6,
  via: 'DEN:95',
});

async function renderFares(): Promise<HTMLElement> {
  fakeApi({
    'GET skiplag': () => [DENVER, SALT_LAKE],
    'GET gateway-trips': () => [gatewayTrip()],
    'GET throwaways': () => [throwaway()],
  });
  render(Skiplag);
  await screen.findByText('Salt Lake City');
  return pane('hidden-city fares');
}

describe('Skiplag', () => {
  it('frames its panes and the risks before any answer arrives', () => {
    fakeApi({
      'GET skiplag': unanswered,
      'GET gateway-trips': unanswered,
      'GET throwaways': unanswered,
    });
    render(Skiplag);
    const titles = screen.getAllByRole('heading').map(textOf);
    expect(titles).toEqual([
      'hidden-city fares',
      'throwaway round trips',
      'other gateways',
      'risks',
    ]);
    expect(textOf(pane('risks'))).toContain('Carry-on only.');
    expect(alerts()).toEqual([]);
  });

  it('says so when no kind of fare has been found', async () => {
    fakeApi({
      'GET skiplag': () => [],
      'GET gateway-trips': () => [],
      'GET throwaways': () => [],
    });
    render(Skiplag);
    await screen.findByText('No hidden-city fares found yet.');
    expect(textOf(pane('other gateways'))).toContain('No other gateway beats your home airports');
    expect(textOf(pane('throwaway round trips'))).toContain('None found yet.');
  });

  it('lists hidden-city fares from the largest saving down', async () => {
    const fares = await renderFares();
    expect(column(fares, CITY_COLUMN)).toEqual([
      'Salt Lake City United States',
      'Denver United States',
    ]);
    expect(column(fares, SAVING_COLUMN)).toEqual(['-60%', '-44%']);
  });

  it('names the layover and falls back to the listing for an unknown ticketed airport', async () => {
    const fares = await renderFares();
    expect(column(fares, TICKETED_COLUMN)).toEqual(['see listing', 'ORD']);
    expect(column(fares, AIRLINE_COLUMN)).toEqual(['United via DEN 1h 35m', 'United']);
  });

  it('sorts hidden-city fares by the header that is pressed', async () => {
    const fares = await renderFares();
    await press(fares, /^city/);
    expect(column(fares, PRICE_COLUMN)).toEqual(['$89', '$70']);
    await press(fares, /^price/);
    expect(column(fares, PRICE_COLUMN)).toEqual(['$70', '$89']);
  });

  it('sorts hidden-city fares by any of their columns', async () => {
    const fares = await renderFares();
    expect(await headersThatSort(fares)).toEqual([
      'you fly',
      'city',
      'ticketed to',
      'depart',
      'price',
      'normal',
      'saving',
      'airline',
      'seen',
    ]);
  });

  it('sets a throwaway round trip against the one-way price', async () => {
    await renderFares();
    const [row] = bodyRows(pane('throwaway round trips'));
    expect(cellTexts(row)).toEqual([
      'LAX > SEA',
      'Seattle United States',
      '03/07/26',
      '03/14/26',
      '$180',
      '$260',
      'Alaska',
      'AS 331, leaves 8:30am PST, nonstop, 2h 30m',
      '-',
      'book',
    ]);
  });

  it('lists round trips of the same day with different returns side by side', async () => {
    fakeApi({
      'GET skiplag': () => [],
      'GET gateway-trips': () => [],
      'GET throwaways': () => [throwaway(), throwaway({ return_date: '2026-03-21', price: 190 })],
    });
    render(Skiplag);
    await screen.findByText('$190');
    expect(bodyRows(pane('throwaway round trips'))).toHaveLength(2);
  });

  it('prices a trip from another gateway with both tickets and the best fare from home', async () => {
    await renderFares();
    const gateways = pane('other gateways');
    const [row] = bodyRows(gateways);
    const cells = cellTexts(row);
    expect(cells[0]).toBe('SEA > DUB $543');
    expect(cells[5]).toContain('LAX > SEA $90');
    expect(cells[6]).toContain('LAX $774');
    expect(cells.slice(7, 9)).toEqual(['$141', '$633']);
    const links = within(row).getAllByRole('link');
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      'https://example.com/long',
      'https://example.com/leg',
    ]);
  });

  it('reports each failed request in its own pane', async () => {
    fakeApi({
      'GET skiplag': rejection(502, 'skiplagged is unreachable'),
      'GET gateway-trips': () => [],
      'GET throwaways': () => [],
    });
    render(Skiplag);
    await screen.findByRole('alert');
    expect(alerts(pane('hidden-city fares'))).toEqual([
      'could not load: skiplagged is unreachable',
    ]);
    expect(alerts(pane('throwaway round trips'))).toEqual([]);
  });
});
