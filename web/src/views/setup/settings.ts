const SECTION_TITLES: Record<string, string> = {
  scan: 'scanning',
  trip: 'trips searched',
  travel: 'trips searched',
  deal: 'what counts as a deal',
  fare: 'fare ageing',
  alert: 'alerts',
  tips: 'published deals',
  sentinel: 'world sweep',
  hunt: 'watched trips',
  split: 'watched trips',
  positioning: 'other gateways',
  skiplag: 'hidden-city',
  audit: 'source checks',
  currency: 'display',
};
export const SETTING_NOTES: Record<string, string> = {
  'scan.enabled': 'run exploratory scans (verification and queued searches always run)',
  'scan.min_interval_s': 'seconds between Google requests',
  'scan.daily_budget': 'Google requests per day',
  'scan.verify_budget_share': 'share of the budget reserved for re-checking deals',
  'scan.arm_max_age_h': 'hours before an unscanned slice gets its full priority boost',
  'trip.min_nights': 'shortest round trip searched, in nights',
  'trip.max_nights': 'longest round trip searched, in nights',
  'trip.min_lead_days': 'earliest departure, days from today',
  'trip.horizon_days': 'latest departure, days from today',
  'trip.max_stops': 'most stops per direction',
  'travel.windows': 'when you can travel, as 2027-03-10 to 2027-03-25 (blank is any time)',
  'deal.z_threshold': 'deal when the price is this many deviations below typical',
  'deal.mistake_z': 'mistake fare when at least this many deviations below',
  'deal.mistake_ratio': 'and at most this share of the typical price',
  'deal.min_price': 'ignore fares below this price',
  'deal.min_history': 'observations a route needs before ordinary deals are raised',
  'fare.stale_after_h': 'hours unseen before a fare is marked stale',
  'fare.expire_after_h': 'hours unseen before a fare is dropped',
  'skiplag.min_saving_ratio': 'smallest hidden-city saving kept',
  'alert.digest_interval_min': 'minutes between Discord digests of ordinary deals',
  'alert.route_cooldown_h': 'hours before the same route alerts again',
  'alert.phone_percent_below': 'percent below the typical price at which a deal reaches the phone',
  'alert.discord_webhook_url': 'Discord webhook address',
  'alert.ntfy_url': 'ntfy topic address for urgent phone alerts',
  'alert.silence_after_min': 'minutes without an answer from a source before a warning is sent',
  'audit.min_match_rate': 'share of live checks a source must pass to stay trusted',
  'sentinel.origins': 'airports the world sweep leaves from',
  'sentinel.gateways': 'airports of each destination group swept through Skiplagged',
  'hunt.searches_per_round': 'searches per round for each watched trip',
  'split.hubs': 'hubs tried for separate-ticket detours',
  'positioning.gateways': 'airports whose fares abroad are compared with yours',
  'tips.enabled': 'read published deals',
  'tips.feeds': 'deal feeds, separated by commas',
  'tips.pages': 'deal pages without a feed',
  'tips.bluesky': 'Bluesky accounts that post deals',
  'tips.news_feeds': 'general travel blogs, kept only for mistake fares',
  'tips.keywords': 'extra words that mark a published deal as yours',
  currency: 'price currency',
};

const OTHER_SECTION = 'other';

type SettingSection = { title: string; keys: string[] };

export function settingSections(keys: string[]): SettingSection[] {
  const sections = new Map<string, string[]>();
  for (const key of keys) {
    const [prefix] = key.split('.');
    const title = SECTION_TITLES[prefix] ?? OTHER_SECTION;
    sections.set(title, [...(sections.get(title) ?? []), key]);
  }
  return [...sections].map(([title, sectionKeys]) => ({ title, keys: sectionKeys }));
}
