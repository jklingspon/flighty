import { describe, expect, it } from 'vitest';
import { SETTING_NOTES, settingSections } from './settings';

describe('settingSections', () => {
  it('groups keys by prefix under the section title', () => {
    const sections = settingSections(['scan.enabled', 'trip.min_nights', 'scan.daily_budget']);
    expect(sections).toEqual([
      { title: 'scanning', keys: ['scan.enabled', 'scan.daily_budget'] },
      { title: 'trips searched', keys: ['trip.min_nights'] },
    ]);
  });

  it('orders sections by the first key of each', () => {
    const sections = settingSections(['tips.feeds', 'alert.ntfy_url', 'tips.pages']);
    expect(sections.map((section) => section.title)).toEqual(['published deals', 'alerts']);
  });

  it('merges prefixes that share a title', () => {
    const sections = settingSections(['hunt.searches_per_round', 'split.hubs']);
    expect(sections).toEqual([
      { title: 'watched trips', keys: ['hunt.searches_per_round', 'split.hubs'] },
    ]);
  });

  it('files a key without a dot by its whole name', () => {
    expect(settingSections(['currency'])).toEqual([{ title: 'display', keys: ['currency'] }]);
  });

  it('collects unknown prefixes under other', () => {
    const sections = settingSections(['beta.flag', 'scan.enabled', 'gamma']);
    expect(sections).toEqual([
      { title: 'other', keys: ['beta.flag', 'gamma'] },
      { title: 'scanning', keys: ['scan.enabled'] },
    ]);
  });

  it('has no sections without keys', () => {
    expect(settingSections([])).toEqual([]);
  });

  it('files every documented setting under a named section', () => {
    const titles = settingSections(Object.keys(SETTING_NOTES)).map((section) => section.title);
    expect(titles).not.toContain('other');
  });
});
