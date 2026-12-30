CREATE TABLE IF NOT EXISTS airport (
    iata TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    country_code TEXT NOT NULL,
    country TEXT NOT NULL,
    continent TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    size TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT ''
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS watch_group (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('origin', 'destination')),
    spec TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 1.0,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS observation (
    id INTEGER PRIMARY KEY,
    seen_at INTEGER NOT NULL,
    source TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL,
    stops INTEGER,
    carrier TEXT,
    duration_min INTEGER,
    via TEXT NOT NULL DEFAULT '',
    cabin TEXT NOT NULL DEFAULT 'economy'
);
CREATE INDEX IF NOT EXISTS observation_route ON observation (origin, destination, seen_at);
CREATE INDEX IF NOT EXISTS observation_seen ON observation (seen_at);
CREATE INDEX IF NOT EXISTS observation_source ON observation (source, destination);

CREATE TABLE IF NOT EXISTS fare (
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL,
    stops INTEGER,
    carrier TEXT,
    duration_min INTEGER,
    via TEXT NOT NULL DEFAULT '',
    cabin TEXT NOT NULL DEFAULT 'economy',
    t_depart TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    expected REAL,
    z REAL,
    state TEXT NOT NULL DEFAULT 'live' CHECK (state IN ('live', 'stale', 'expired')),
    PRIMARY KEY (origin, destination, depart_date, return_date)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS fare_state_z ON fare (state, z);
CREATE INDEX IF NOT EXISTS fare_destination ON fare (destination, depart_date);
CREATE INDEX IF NOT EXISTS fare_live_price ON fare (origin, destination, price) WHERE state = 'live';

CREATE TABLE IF NOT EXISTS route_stat (
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    kind TEXT NOT NULL,
    n INTEGER NOT NULL,
    median_log REAL NOT NULL,
    bag_median_log REAL,
    mad_log REAL NOT NULL,
    min_price REAL NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (origin, destination, kind)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS month_offset (
    place TEXT NOT NULL,
    kind TEXT NOT NULL,
    month TEXT NOT NULL,
    shift REAL NOT NULL,
    measured REAL NOT NULL DEFAULT 0,
    trips INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (place, kind, month)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS distance_prior (
    kind TEXT PRIMARY KEY,
    intercept REAL NOT NULL,
    slope REAL NOT NULL,
    sigma REAL NOT NULL,
    n INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS deal (
    id INTEGER PRIMARY KEY,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('ow', 'rt')),
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL,
    expected REAL NOT NULL,
    z REAL NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('deal', 'mistake')),
    state TEXT NOT NULL CHECK (state IN ('candidate', 'live', 'expired')),
    carrier TEXT,
    stops INTEGER,
    via TEXT NOT NULL DEFAULT '',
    cabin TEXT NOT NULL DEFAULT 'economy',
    source TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    verified_at INTEGER,
    next_verify_at INTEGER NOT NULL,
    verify_interval_s INTEGER NOT NULL,
    misses INTEGER NOT NULL DEFAULT 0,
    expired_at INTEGER,
    expiry_reason TEXT NOT NULL DEFAULT '',
    expired_price REAL,
    alerted_at INTEGER,
    alerted_price REAL,
    discord_message_id TEXT,
    pushed_price REAL,
    duration_min INTEGER,
    t_depart TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    opened_tier TEXT NOT NULL DEFAULT '',
    opened_source TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS deal_active ON deal (origin, destination, kind)
    WHERE state != 'expired';
CREATE INDEX IF NOT EXISTS deal_state ON deal (state, next_verify_at);
CREATE INDEX IF NOT EXISTS deal_route_alerted ON deal (origin, destination, kind, alerted_at);
CREATE INDEX IF NOT EXISTS deal_created ON deal (created_at);

CREATE TABLE IF NOT EXISTS skiplag (
    id INTEGER PRIMARY KEY,
    origin TEXT NOT NULL,
    hidden_destination TEXT NOT NULL,
    ticketed_destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    price REAL NOT NULL,
    direct_price REAL NOT NULL,
    carrier TEXT,
    via TEXT NOT NULL,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    UNIQUE (origin, hidden_destination, ticketed_destination, depart_date)
);

CREATE TABLE IF NOT EXISTS scan_arm (
    id TEXT PRIMARY KEY,
    alpha REAL NOT NULL DEFAULT 1.0,
    beta REAL NOT NULL DEFAULT 1.0,
    runs INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0,
    last_run INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS job (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    priority REAL NOT NULL,
    tag TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at INTEGER NOT NULL DEFAULT 0
);
DROP INDEX IF EXISTS job_queue;
CREATE INDEX IF NOT EXISTS job_next ON job (state, kind, priority DESC, id);
CREATE INDEX IF NOT EXISTS job_tag ON job (tag, state);
CREATE INDEX IF NOT EXISTS job_queued_tag ON job (tag) WHERE state = 'queued';

CREATE TABLE IF NOT EXISTS probe_log (
    id INTEGER PRIMARY KEY,
    at INTEGER NOT NULL,
    provider TEXT NOT NULL,
    kind TEXT NOT NULL,
    purpose TEXT NOT NULL,
    label TEXT NOT NULL,
    ok INTEGER NOT NULL,
    quotes INTEGER NOT NULL,
    elapsed_ms INTEGER NOT NULL,
    error TEXT NOT NULL DEFAULT ''
);
DROP INDEX IF EXISTS probe_log_at;
CREATE INDEX IF NOT EXISTS probe_log_day ON probe_log (at, provider, purpose);

CREATE TABLE IF NOT EXISTS watch_rule (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    origins TEXT NOT NULL,
    destinations TEXT NOT NULL,
    trip TEXT NOT NULL DEFAULT 'any' CHECK (trip IN ('any', 'rt', 'ow')),
    depart_from TEXT NOT NULL DEFAULT '',
    depart_to TEXT NOT NULL DEFAULT '',
    min_nights INTEGER NOT NULL DEFAULT 0,
    max_nights INTEGER NOT NULL DEFAULT 365,
    max_price REAL NOT NULL,
    max_stops INTEGER NOT NULL DEFAULT 2,
    enabled INTEGER NOT NULL DEFAULT 1,
    return_by TEXT NOT NULL DEFAULT '',
    weekdays TEXT NOT NULL DEFAULT '',
    leave_after TEXT NOT NULL DEFAULT '',
    leave_before TEXT NOT NULL DEFAULT '',
    max_hours INTEGER NOT NULL DEFAULT 0,
    avoid_airlines TEXT NOT NULL DEFAULT '',
    with_bag INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rule_match (
    id INTEGER PRIMARY KEY,
    rule_id INTEGER NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    price REAL NOT NULL,
    stops INTEGER,
    carrier TEXT,
    duration_min INTEGER,
    via TEXT NOT NULL DEFAULT '',
    cabin TEXT NOT NULL DEFAULT 'economy',
    t_depart TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    found_at INTEGER NOT NULL,
    alerted_price REAL,
    UNIQUE (rule_id, origin, destination, depart_date, return_date)
);

CREATE TABLE IF NOT EXISTS route_insight (
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    kind TEXT NOT NULL,
    typical_low REAL NOT NULL,
    typical_high REAL NOT NULL,
    samples INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (origin, destination, kind)
);

CREATE TABLE IF NOT EXISTS fare_history (
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    fetched_at INTEGER NOT NULL,
    points TEXT NOT NULL,
    PRIMARY KEY (origin, destination, depart_date, return_date)
);

CREATE TABLE IF NOT EXISTS source_audit (
    id INTEGER PRIMARY KEY,
    at INTEGER NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    stored_price REAL NOT NULL,
    live_price REAL NOT NULL,
    matched INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS source_audit_at ON source_audit (at);

CREATE TABLE IF NOT EXISTS tip (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    link TEXT NOT NULL UNIQUE,
    published_at INTEGER NOT NULL,
    price REAL,
    matched TEXT NOT NULL DEFAULT '',
    destinations TEXT NOT NULL DEFAULT '',
    mistake INTEGER NOT NULL DEFAULT 0,
    first_seen INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS recall_cause (
    tip_id INTEGER PRIMARY KEY,
    trip TEXT NOT NULL,
    cover TEXT NOT NULL,
    cover_age_s INTEGER,
    seen_price REAL,
    seen_z REAL,
    cause TEXT NOT NULL,
    judged_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sentinel_price (
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    cabin TEXT NOT NULL,
    seen_at INTEGER NOT NULL,
    depart_date TEXT NOT NULL,
    price REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'google-explore',
    return_date TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS sentinel_price_route
    ON sentinel_price (origin, destination, cabin, seen_at);

CREATE TABLE IF NOT EXISTS sentinel_run (
    slot TEXT PRIMARY KEY,
    last_run INTEGER NOT NULL,
    last_success INTEGER NOT NULL DEFAULT 0,
    refusals INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sentinel_hit (
    id INTEGER PRIMARY KEY,
    at INTEGER NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    cabin TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    price REAL NOT NULL,
    usual REAL NOT NULL,
    reason TEXT NOT NULL,
    confirmed_one_way REAL,
    confirmed_round_trip REAL,
    return_date TEXT NOT NULL DEFAULT '',
    checked_at INTEGER
);

CREATE TABLE IF NOT EXISTS unsent_alert (
    id INTEGER PRIMARY KEY,
    created_at INTEGER NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('discord', 'phone')),
    message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hunt_cell (
    rule_id INTEGER NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    price REAL,
    origin TEXT NOT NULL DEFAULT '',
    destination TEXT NOT NULL DEFAULT '',
    t_depart TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL DEFAULT '',
    searched_at INTEGER NOT NULL,
    PRIMARY KEY (rule_id, depart_date, return_date)
);

CREATE TABLE IF NOT EXISTS split_part (
    rule_id INTEGER NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    plan TEXT NOT NULL,
    part TEXT NOT NULL,
    price REAL,
    origin TEXT NOT NULL DEFAULT '',
    destination TEXT NOT NULL DEFAULT '',
    part_depart TEXT NOT NULL DEFAULT '',
    part_return TEXT NOT NULL DEFAULT '',
    t_depart TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL DEFAULT '',
    searched_at INTEGER NOT NULL,
    PRIMARY KEY (rule_id, depart_date, return_date, plan, part)
);

CREATE TABLE IF NOT EXISTS hidden_trip (
    skiplag_id INTEGER NOT NULL,
    nights INTEGER NOT NULL,
    back_price REAL,
    back_origin TEXT NOT NULL DEFAULT '',
    back_destination TEXT NOT NULL DEFAULT '',
    back_carrier TEXT,
    back_t_depart TEXT NOT NULL DEFAULT '',
    back_flight_numbers TEXT NOT NULL DEFAULT '',
    round_trip_price REAL,
    searched_at INTEGER NOT NULL,
    PRIMARY KEY (skiplag_id, nights)
);

CREATE TABLE IF NOT EXISTS booking (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL DEFAULT '',
    cabin TEXT NOT NULL,
    carrier TEXT NOT NULL DEFAULT '',
    paid REAL NOT NULL,
    booked_at INTEGER NOT NULL,
    price REAL,
    price_carrier TEXT,
    link TEXT NOT NULL DEFAULT '',
    own_price REAL,
    checked_at INTEGER NOT NULL DEFAULT 0,
    alerted_price REAL
);

CREATE TABLE IF NOT EXISTS gateway_fare (
    id INTEGER PRIMARY KEY,
    gateway TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    swept_price REAL NOT NULL,
    seen_at INTEGER NOT NULL,
    price REAL,
    carrier TEXT,
    link TEXT NOT NULL DEFAULT '',
    leg_price REAL,
    leg_origin TEXT NOT NULL DEFAULT '',
    leg_carrier TEXT,
    leg_link TEXT NOT NULL DEFAULT '',
    searched_at INTEGER NOT NULL DEFAULT 0,
    UNIQUE (gateway, destination, depart_date, return_date)
);

CREATE TABLE IF NOT EXISTS flight (
    id INTEGER PRIMARY KEY,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL,
    cabin TEXT NOT NULL DEFAULT 'economy',
    t_depart TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    carrier TEXT,
    stops INTEGER,
    duration_min INTEGER,
    via TEXT NOT NULL DEFAULT '',
    first_price REAL NOT NULL,
    first_seen INTEGER NOT NULL,
    last_price REAL NOT NULL,
    last_seen INTEGER NOT NULL,
    low_price REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'google',
    UNIQUE (origin, destination, depart_date, return_date, flight_numbers, cabin)
);

CREATE TABLE IF NOT EXISTS flight_price (
    flight_id INTEGER NOT NULL,
    seen_at INTEGER NOT NULL,
    price REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS flight_price_flight ON flight_price (flight_id, seen_at);

CREATE TABLE IF NOT EXISTS way_back (
    away TEXT NOT NULL,
    back_date TEXT NOT NULL,
    price REAL,
    home TEXT NOT NULL DEFAULT '',
    carrier TEXT,
    t_depart TEXT NOT NULL DEFAULT '',
    flight_numbers TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    searched_at INTEGER NOT NULL,
    PRIMARY KEY (away, back_date)
);

CREATE TABLE IF NOT EXISTS feed_state (
    url TEXT PRIMARY KEY,
    etag TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '',
    checked_at INTEGER NOT NULL,
    next_visit_at INTEGER NOT NULL DEFAULT 0,
    pause_s INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS drop_calibration (
    run_id INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    signals INTEGER NOT NULL,
    drops INTEGER NOT NULL,
    PRIMARY KEY (run_id, verdict)
);

CREATE TABLE IF NOT EXISTS model_run (
    id INTEGER PRIMARY KEY,
    trained_at INTEGER NOT NULL,
    rows INTEGER NOT NULL,
    mae_model REAL NOT NULL,
    mae_baseline REAL NOT NULL,
    path TEXT NOT NULL
);
