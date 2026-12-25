import { render, screen } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeApi, rejection, unanswered } from '../test/fakeApi';
import { recall, recallRow, systemData } from '../test/fixtures';
import { alerts, bodyRows, cellTexts, column, pane, textOf } from '../test/page';
import System from './System.svelte';

const T_NOW = 1_800_000_000;
const HOUR = 3600;
const DAY = 86400;
const REFRESH_MS = 10000;
const VERDICT_COLUMN = 4;
const DELAY_COLUMN = 3;
const DEAL_COLUMN = 1;
const MINUTE = 60;

const BUSY_SYSTEM = systemData({
  providers: [
    {
      provider: 'google',
      probes: 200,
      ok: 190,
      avg_ms: 812.4,
      last_answer_at: T_NOW - 3 * MINUTE,
      blocked_for_s: 0,
    },
    {
      provider: 'skiplagged',
      probes: 20,
      ok: 0,
      avg_ms: 400,
      last_answer_at: null,
      blocked_for_s: 90,
    },
  ],
  recent: [
    {
      id: 1,
      at: T_NOW - 30,
      provider: 'google',
      purpose: 'verify',
      label: 'LAX-NRT 2026-03-07',
      ok: 1,
      quotes: 12,
      elapsed_ms: 640,
      error: '',
    },
    {
      id: 2,
      at: T_NOW - 90,
      provider: 'skiplagged',
      purpose: 'scan',
      label: 'LAX anywhere',
      ok: 0,
      quotes: 0,
      elapsed_ms: 2100,
      error: 'HTTP 429',
    },
  ],
  arms: [{ id: 'LAX:AS:rt', runs: 12, hits: 3, alpha: 4, beta: 12, last_run: T_NOW - HOUR }],
  jobs: [{ tag: 'verify', queued: 4 }],
  models: [{ trained_at: T_NOW - 2 * HOUR, rows: 4200, mae_model: 0.1234, mae_baseline: 0.2 }],
  priors: [{ kind: 'rt', slope: 0.52, sigma: 0.31, n: 44 }],
  travelpayouts_configured: true,
  deal_outcomes: [
    {
      tier: 'deal',
      source: 'google',
      opened: 12,
      confirmed: 6,
      expired_unconfirmed: 2,
      unchecked: 4,
      median_life_s: 20 * MINUTE,
    },
    {
      tier: 'mistake',
      source: 'google-explore',
      opened: 1,
      confirmed: 0,
      expired_unconfirmed: 0,
      unchecked: 1,
      median_life_s: null,
    },
  ],
  audit: [
    { source: 'google-explore', kind: 'rt', checks: 40, rate: 0.9, trusted: true, last_at: 0 },
    { source: 'travelpayouts', kind: 'ow', checks: 12, rate: 0.4, trusted: false, last_at: 0 },
  ],
});
const BUSY_RECALL = recall({
  rows: [
    recallRow({ posted_at: T_NOW - DAY }),
    recallRow({
      title: 'Lisbon from $610',
      link: 'https://example.test/lisbon',
      posted_at: T_NOW - DAY,
      outcome: 'found first',
      delay_s: -2 * HOUR,
    }),
  ],
  summary: { missed: 1, 'found first': 1 },
});

const SEEN_AND_PASSED_OVER = recallRow({
  posted_at: T_NOW - DAY,
  cause: {
    tip_id: 1,
    trip: 'rt',
    cover: 'google SAN+LAX>NRT 2099-03 rt',
    cover_age_s: 2 * HOUR,
    seen_price: 430,
    seen_z: -1.24,
    cause: 'seen, scored as not a deal',
    judged_at: T_NOW,
  },
});
const NEVER_SWEPT = recallRow({
  title: 'Lima from $290',
  link: 'https://example.test/lima',
  posted_at: T_NOW - DAY,
  cause: {
    tip_id: 2,
    trip: '',
    cover: 'sentinel LAX>SA economy',
    cover_age_s: null,
    seen_price: null,
    seen_z: null,
    cause: 'no covering slot had run',
    judged_at: T_NOW,
  },
});
const BEFORE_THE_LOG = recallRow({
  title: 'Oslo from $350',
  link: 'https://example.test/oslo',
  posted_at: T_NOW - DAY,
  cause: {
    tip_id: 3,
    trip: '',
    cover: '',
    cover_age_s: null,
    seen_price: null,
    seen_z: null,
    cause: 'posted before the probe log begins',
    judged_at: T_NOW,
  },
});
const EXPLAINED_RECALL = recall({
  rows: [SEEN_AND_PASSED_OVER, NEVER_SWEPT, BEFORE_THE_LOG],
  summary: { missed: 3 },
  causes: { 'seen, scored as not a deal': 1, 'no covering slot had run': 2 },
});

const BUSY = { 'GET system': () => BUSY_SYSTEM, 'GET recall': () => BUSY_RECALL };

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] });
  vi.setSystemTime(T_NOW * 1000);
});

describe('System', () => {
  it('asks for both reports at once and shows no pane until they arrive', () => {
    const api = fakeApi({ 'GET system': unanswered, 'GET recall': unanswered });
    render(System);
    expect(api.calls.map((call) => call.path)).toEqual(['system', 'recall']);
    expect(screen.queryAllByRole('heading')).toEqual([]);
    expect(alerts()).toEqual([]);
  });

  it('says why nothing is shown when the reports cannot be loaded', async () => {
    fakeApi({ 'GET system': rejection(500, 'database is locked'), 'GET recall': () => recall() });
    render(System);
    await screen.findByRole('alert');
    expect(alerts()).toEqual(['could not load: database is locked']);
    expect(screen.queryAllByRole('heading')).toEqual([]);
  });

  it('keeps the last reports when a later refresh fails, then recovers', async () => {
    const api = fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    api.serve('GET recall', rejection(502, 'upstream timed out'));
    vi.advanceTimersByTime(REFRESH_MS);
    await screen.findByRole('alert');
    expect(textOf(pane('queued searches'))).toContain('verify 4');
    api.serve('GET recall', () => BUSY_RECALL);
    vi.advanceTimersByTime(REFRESH_MS);
    await vi.waitFor(() => {
      expect(alerts()).toEqual([]);
    });
  });

  it('summarises each provider and the scan coverage', async () => {
    fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    const summary = textOf(screen.getByText('scan slices').closest('.stats') ?? document.body);
    expect(summary).toContain('google requests 200');
    expect(summary).toContain('google avg ms 812 google state ok');
    expect(summary).toContain('skiplagged state backoff 90s');
    expect(summary).toContain('google last answer 3m');
    expect(summary).toContain('skiplagged last answer none today');
    expect(summary).toContain('scan slices 1,200 slices visited 300');
    expect(summary).toContain('travelpayouts on');
  });

  it('lists recent requests with the error of a failed one', async () => {
    fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    const [succeeded, failed] = bodyRows(pane('recent requests'));
    expect(cellTexts(succeeded)).toEqual([
      '30s',
      'goog',
      'verify',
      'LAX-NRT 2026-03-07',
      '12',
      '640',
      '',
    ]);
    expect(cellTexts(failed).at(-1)).toBe('HTTP 429');
    expect(failed.classList.contains('bad')).toBe(true);
  });

  it('rates slices, sources and its own recall of published deals', async () => {
    fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    expect(cellTexts(bodyRows(pane('most productive slices'))[0])).toEqual([
      'LAX:AS:rt',
      '12',
      '3',
      '25%',
      '1h',
    ]);
    expect(column(pane('source accuracy'), VERDICT_COLUMN)).toEqual(['trusted', 'excluded']);
    const recalled = pane('published deals against own detection');
    expect(textOf(recalled)).toContain('1 missed, 1 found first');
    expect(column(recalled, DELAY_COLUMN)).toEqual(['', '2h']);
  });

  it('counts how deals of each tier and source ended', async () => {
    fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    const [checked, unchecked] = bodyRows(pane('deal outcomes'));
    expect(cellTexts(checked)).toEqual(['deal', 'google', '12', '6', '2', '25%', '20m']);
    expect(cellTexts(unchecked)).toEqual(['mistake', 'google-explore', '1', '0', '0', '-', '-']);
  });

  it('counts the causes of late and missed deals', async () => {
    fakeApi({ ...BUSY, 'GET recall': () => EXPLAINED_RECALL });
    render(System);
    await screen.findByText('recent requests');
    const recalled = textOf(pane('published deals against own detection'));
    expect(recalled).toContain('late or missed 1 seen, scored as not a deal');
    expect(recalled).toContain('2 no covering slot had run');
  });

  it('gives no line of causes when none is recorded', async () => {
    fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    expect(textOf(pane('published deals against own detection'))).not.toContain('late or missed');
  });

  it('explains a late or missed deal by its slot and by the fare that was seen', async () => {
    fakeApi({ ...BUSY, 'GET recall': () => EXPLAINED_RECALL });
    render(System);
    await screen.findByText('recent requests');
    expect(column(pane('published deals against own detection'), DEAL_COLUMN)).toEqual([
      'Tokyo from $480 seen, scored as not a deal ' +
        'slot google SAN+LAX>NRT 2099-03 rt ran 2h before the post, saw $430 at z -1.2',
      'Lima from $290 no covering slot had run slot sentinel LAX>SA economy',
      'Oslo from $350 posted before the probe log begins',
    ]);
  });

  it('reports the queue and the trained models', async () => {
    fakeApi(BUSY);
    render(System);
    await screen.findByText('recent requests');
    expect(textOf(pane('queued searches'))).toContain('verify 4');
    const models = textOf(pane('models'));
    expect(models).toContain('timing model 2h ago, 4,200 rows, error 0.123');
    expect(models).toContain('against 0.200 for the route median alone');
    expect(models).toContain('distance prior rt: slope 0.52, sigma 0.31, 44 routes');
  });

  it('says in each pane of a fresh install that it has nothing yet', async () => {
    fakeApi({ 'GET system': () => systemData(), 'GET recall': () => recall() });
    render(System);
    await screen.findByText('Queue empty.');
    expect(screen.getByText('Timing model not trained yet.')).toBeTruthy();
    expect(screen.getByText(/Distance prior uses built-in defaults/)).toBeTruthy();
    expect(screen.getByText(/No checks yet/)).toBeTruthy();
    expect(screen.getByText(/No published deal from your origins/)).toBeTruthy();
    expect(screen.getByText('No deal opened in the last 30 days.')).toBeTruthy();
    expect(screen.getByText('no token')).toBeTruthy();
  });
});
