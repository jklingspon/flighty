# flighty

## NAME

flighty - self-hosted flight price tracker with deal detection and alerts

## SYNOPSIS

    flighty serve
    flighty doctor
    flighty scan-once [--probes N]
    flighty train

## DESCRIPTION

flighty scans air fares from a set of origin airports to the whole world and keeps them in a local
SQLite database. It scores every fare against the usual price of its route, confirms the cheap ones
with a live search, alerts on them, and retires them when they can no longer be booked. A web
interface shows the result.

It runs as one process on one machine and is meant for one household on a private network. It has
no login. Every fare source is an unofficial one and can stop answering at any time. LIMITS and
DISCLAIMER state the consequences.

![Feed view](docs/screenshots/feed.png)

The scanner does the following.

- Sweeps one-way fares to every region through Google Flights Explore.
- Sweeps the main airports of each destination group through Skiplagged about once an hour.
- Searches exact dates on Google Flights for round trips, watched trips and confirmations.
- Reads hidden-city fares from Skiplagged.
- Reads published deals from fare blogs and newsletters every 2 minutes and searches the same
  destination from your airports.
- Flags a price collapse when a route drops to half its usual sweep price.
- Prices each watched trip over a grid of dates and stay lengths, as one ticket and as separate
  tickets.
- Logs the price of individual flights by flight number and date.
- Solves the cheapest order of a multi-stop trip made of one-way flights.
- Trains a model of how price moves with the days left before departure.

## REQUIREMENTS

- Python 3.12 or later and [uv](https://docs.astral.sh/uv/)
- Node 20 or later, to build the web interface
- Docker, optional

## INSTALLATION

    git clone <repository-url> flighty
    cd flighty
    uv sync
    cp .env.example .env
    (cd web && npm ci && npm run build)
    uv run --env-file .env flighty serve

The interface is then at http://127.0.0.1:8787. The first start downloads the airport list from
OurAirports, creates `data/flighty.sqlite` and seeds example groups with Southern California
origins. Replace them with your own airports in the Setup view.

To reach the interface from other machines, set `FLIGHTY_HOST` to an address of the host on your
network. There is no login, so keep it off public addresses.

### Docker Compose

    cp .env.example .env
    docker compose up -d --build

`FLIGHTY_BIND` in `.env` is the host address and port the container is published on. It defaults
to 127.0.0.1:8787.

### Remote host without the compose plugin

    deploy/deploy.sh <ssh-host> <bind-address>

The script copies the project to `~/flighty` on the host, builds the image there and starts a
container named `flighty` with host networking and the restart policy `unless-stopped`. The local
`data` directory seeds the remote one on the first run and is never copied again. Tokens and mail
credentials go into `~/flighty/container.env` on the host, which the script passes to the container
when it exists.

### systemd

`deploy/flighty.service` is a user unit that runs `uv run flighty serve` from `~/flighty` with the
variables in `~/flighty/.env`.

Run one copy per public network address. Two scanners behind one address double the request rate
that the fare sources see.

## COMMANDS

| Command | Action |
|---|---|
| `flighty serve` | Runs the scanner and the web interface. |
| `flighty doctor` | Sends one live request to each fare source and prints the cheapest quote from each. |
| `flighty scan-once --probes N` | Runs N scan requests (6 by default) and prints the best-scored fares. |
| `flighty train` | Trains the timing model now and backtests its drop estimate. |
| `flighty alert-test` | Sends one marked test message through each alert channel and prints the result per channel. Exits 1 when a configured channel fails. |
| `flighty report --days N` | Prints deal outcomes, recall causes and Explore refusals over N days. |

Each command is run as `uv run --env-file .env flighty <command>`.

## ENVIRONMENT

| Variable | Default | Meaning |
|---|---|---|
| `FLIGHTY_HOST` | 127.0.0.1 | Listen address without Docker. |
| `FLIGHTY_PORT` | 8787 | Listen port. |
| `FLIGHTY_DATA_DIR` | `./data` | Data directory without Docker. |
| `FLIGHTY_WEB_DIR` | `./web/dist` | Built web interface. |
| `FLIGHTY_BIND` | 127.0.0.1:8787 | Published address and port with Docker Compose. |
| `FLIGHTY_DATA` | `./data` | Host directory mounted as the data directory with Docker Compose. |
| `TZ` | America/Los_Angeles | Time zone. The daily request budget resets at local midnight. |
| `DISCORD_WEBHOOK_URL` | empty | Webhook for alerts. The setting `alert.discord_webhook_url` overrides it. |
| `TRAVELPAYOUTS_TOKEN` | empty | Enables the Travelpayouts cached-fare feed. |
| `FLIGHTY_MAIL_HOST` | empty | IMAP server of the newsletter mailbox. Empty turns the mailbox off. |
| `FLIGHTY_MAIL_USER`, `FLIGHTY_MAIL_PASSWORD` | empty | Login of the mailbox. |
| `FLIGHTY_MAIL_FOLDER` | INBOX | Folder the newsletters arrive in. |

## FILES

| Path | Content |
|---|---|
| `data/flighty.sqlite` | All state. SQLite in WAL mode. |
| `data/ref/` | Cached airport list. |
| `data/models/` | Trained timing models. |
| `data/backup-YYYY-MM-DD-flighty.sqlite` | Daily copy of the database. The three newest are kept. |
| `.env` | Environment variables. Never commit it. |

Moving flighty to another host means copying the data directory and `.env`.

## VIEWS

The number keys 1 to 8 switch views. Every table sorts by a click on a column header. A row takes two
lines, and a header with two names sorts by either.

### 1 Feed

The screenshot under DESCRIPTION shows the Feed. It holds six panes.

**deals** lists fares that scored as deals. A row reads as follows.

    LAX > FNC         $792   $1,518   -48%   Sat 04/03/27 to Sat 04/10/27   TAP Portugal econ                                                     live             book
    Funchal Portugal                  -4.3   7 nights                       TP248 TP3831, leaves 4:30pm, 1 stop, 14h 50m, via LIS 1h 50m   checked 3m ago

The round trip from Los Angeles to Funchal costs $792. The usual price is $1,518, so the fare is
48% below it and 4.3 deviations below typical (see SCORING). `live` means a search confirmed the
fare 3 minutes ago, and `book` opens those flights on Google Flights. A carry-on fee is printed
under the price. When another of your airports has a lower live fare to the same place, it is named
under the usual price. The `missed` filter lists expired deals with the reason each one ended.

**best now by group** lists complete trips per destination group, whether or not they are deals.

    Pacific Northwest  round trip     LAX > SEA Wed 04/14/27            Frontier Airlines  1h  -18%  $66  both flights
                       8 nights       SEA > LAX Thu 04/22/27            +$120 bag
                       two one-ways   LAX > SEA Wed 06/02/27            Frontier Airlines  2h        $82  out $49
                       7 nights       SEA > LAX Wed 06/09/27 10:18am    +$120 bag                         back $33

The first row is the most underpriced round-trip ticket of the group. The second row joins the
most underpriced one-way out with the cheapest one-way home found 4 or 7 nights later. The total
covers both directions, and each ticket has its own booking link. `checked` is the age of the older
of the two prices. When the best fare of a group came from a cached source, flighty searches it live
and drops it if the trip is not on offer.

**price collapses** lists sentinel hits (see SENTINEL SWEEP). **watched trips** lists the cheapest
dates of each watch rule (see WATCH RULES). **published deals** lists posts from fare blogs (see
PUBLISHED DEALS). **hidden-city** lists hidden-city trips and one-ways (see HIDDEN-CITY FARES).

The status line at the bottom shows live deals, stored fares and routes, queued searches, and the
Google requests used today against the daily budget.

### 2 Search

![Search view](docs/screenshots/search.png)

Every stored fare that has not expired, by place, departure date, nights, price, stops, length of the
outbound flight and weekday. A place is an airport code, a city, a state or province, a country, a
continent or the name of one of your groups. Everyday names such as Britain, Holland or Heathrow
work, and accents can be left out. A blank field sets no limit. The filters are kept in the address,
so a search can be bookmarked.

The cheapest round trips from Southern California to Japan in the next 3 months, for a week or more,
take four fields.

    from SoCal    to Japan    within the next 3 months    nights from 7

The list has five forms.

- `every flight` shows all flights seen in the last two days, dear ones included.
- `cheapest per date` shows one fare for each route and date, and hides the other flights.
- `best per destination` lists each airport once.
- `two one-ways` and `back from another city` combine separate tickets.

The list holds the 2,000 cheapest fares, and its heading counts all that fit. A stop or time limit
leaves out fares whose flight details are unknown.

To see the flights of certain days, enter the first and the last in `leaving between`. The view
starts a live search by itself for periods of up to a week. For one day, enter the same date twice.

A departure is printed in the local time of its airport with the time zone, such as 9:05am GMT for
Manchester and 9:40am PST for Los Angeles. Some small airports have no zone on record. The clock in
the status bar shows the time zone of your browser.

`two one-ways` lists the 100 cheapest round trips made of two one-way tickets, with a booking link
for each. The way back leaves from the same city and lands at any of the origins. The button shows
the lowest total, to compare with the round trips on one ticket.

`back from another city` lists trips that land in one city and fly home from another, both inside
the area you search. For Europe that can be a flight to Madrid and a flight home from Barcelona. It
shows the cheapest dates for each two cities, up to 100 rows, with the distance between them. The
total leaves out the way from the first city to the second. A click on that route searches one-way
flights for the days of the trip. To mix two places, name both, for example `Italy, Spain`.

A live search asks for current prices. It starts by itself when no stored fare fits, and
`search live` starts it for any filter that names a destination. It has four steps, and the steps of
different sources run side by side.

1. Kiwi prices the whole period and then each month of it, up to 30 requests. Countries and
   continents are asked for as a whole. A round trip is priced on one ticket, one way out and one
   way back. The first fares appear within seconds.
2. Google Flights and Skiplagged list the one-way flights out on the first seven days of the period,
   overnight layovers and dear flights included. Skiplagged gives about 100 flights of a route and
   day. It covers four routes for one or two days, and the busiest route alone for a week.
3. Google Flights prices up to 15 of the cheapest trips again, which takes about 2 minutes. A price
   from Google replaces the one from Kiwi.
4. Google Flights prices 20 more dates, for airlines that Kiwi lacks. Pressing `search live` again
   takes other dates. One Google search takes 7 airports per side, large airports first.

The `seen` column names the source of each price. A Kiwi price that Google has not confirmed can be
too low, so press `check` before you book. A new live search replaces the one still waiting. While
Google refuses requests, the view says until when it is paused and Kiwi goes on.

### 3 Radar

![Radar view](docs/screenshots/radar.png)

A world map of the best fare per destination from the selected origins, and the same fares as a
ranked table. **cheap months** shows, for each destination group, how far the prices of a departure
month lie above or below the group's price over the whole year.

    group    Dec  Jan  Feb  Mar  Apr  May  Jun  Jul  Aug  Sep  Oct  Nov
    Japan    +13  -14   -9   +2    0  +10  +15  +11   -5  -11   -2   -5

A trip to Japan in January costs 14% less than the average month. A month with fewer than 8 priced
trips stays blank.

### 4 Route

![Route view](docs/screenshots/route.png)

One origin and destination pair. The panes show the cheapest current fares, the usual prices, price
history, round trips by departure date and length, the cheapest price per trip length, one-way fares
by departure date, the booking window from the timing model, and the tracked flights of the route
with the first, lowest and current price of each flight number. `sweep dates` queues searches over the
travel horizon for this route.

### 5 Chains

![Chains view](docs/screenshots/chains.png)

The cheapest order of a trip with several stops (see CHAINS).

### 6 Skiplag

![Skiplag view](docs/screenshots/skiplag.png)

Hidden-city fares, round trips from other gateways that beat your home airports (see OTHER
GATEWAYS), and round trips that cost less than the one-way on the same day.

### 7 Setup

![Setup view](docs/screenshots/setup.png)

Origin groups, destination groups with a priority, watch rules, booked trips (see BOOKED TRIPS) and
every setting. A field saves when the cursor leaves it, and a change takes effect without a restart.
A group is a comma-separated list of airport codes, cities, states, countries or continents, for example
`YVR, SEA, BLI`, `Japan` or `Europe`.

### 8 System

![System view](docs/screenshots/system.png)

Health of each fare source, accuracy of each source against live searches, recent requests, the
scheduler's most productive slices, the state of the timing model, and the recall table (see
PUBLISHED DEALS). The deal outcomes pane counts, per tier and source, the deals opened in the last
30 days, those a later live search confirmed and those that expired unconfirmed. The share that
expired unconfirmed is the false alarm rate.

## DATA SOURCES

| Source | Use |
|---|---|
| Google Flights search | Live prices for one route and date pair, through the `fli` library. |
| Google Flights Explore | Cheapest one-way fare from one origin to every destination in a region. |
| Google price insight | Typical range of a route and 60 days of prices for a searched trip. |
| Skiplagged | One-way fares for one route and date, and hidden-city itineraries. Its search to anywhere covers North America only. |
| Kiwi.com MCP server | Cheapest dates to an airport, a country or a continent over the whole travel horizon, one way or round trip. |
| Travelpayouts Data API | Cached fares from Aviasales searches. Optional and thin for US origins. |
| Fare blogs and Bluesky | Published deals. |

Google search requests are paced at one every 6 seconds (`scan.min_interval_s`) up to 12,000 a
day (`scan.daily_budget`). The price insight arrives inside every search reply and costs no extra
request. Explore refuses about 40% of requests at random. It answers round-trip requests with
one-way prices, so flighty uses it for one-way prices only and follows the cheapest destinations
with a real round-trip search.

Kiwi publishes its search as an MCP server, a public interface for programs that needs no account.
One request takes one origin and one area and returns the cheapest trip to each of up to 15 cities
there. flighty sends one request every 20 seconds and asks for joined tickets only, because a
missed connection between separate tickets is the traveller's own loss. Kiwi states no request
limit.

A source that answers with a block is paused for a minute, and the pause doubles up to an hour while
the blocks continue. The first requests after a pause are spaced three times as far apart as usual,
and the spacing shrinks by a fifth with each answer. The length of the next pause falls by a tenth
with each answer, so a source that blocks every other request still ends up with long pauses. A
source that fails 20 requests in a row is tried once an hour until it answers.

Explore also refuses with error 9 (FAILED_PRECONDITION), which comes in long runs. On 2026-12-25
one run lasted 12 hours and ended when the process was restarted. flighty treats error 9 as a
block, so during such a run it asks about once an hour.

Prices are base fares for one adult in US dollars. A round-trip price is stored only
when a round-trip search for that exact date pair returned it. Departure times and flight numbers
are stored for fares that came from a Google search, from Kiwi or from a Skiplagged route search. A round-trip fare carries them for the
outbound flight only.

A fare from Kiwi links to its booking page at Kiwi. Look for the same flights at the airline before
you pay an agency.

A booking link opens Google Flights on the exact flights of a fare that came from a Google search.
For a one-way that is the booking page of the itinerary. For a round trip it is the choice of
return flights with the outbound already selected. Any other fare links to the search results for
its route, dates and cabin.

Every hour flighty re-prices two stored fares per trip type from each source other than Google
search. The System view lists the share that matched over the last 7 days. A source that quotes
below the live price in more than 20% of at least 8 checks is excluded until its rate recovers
(`audit.min_match_rate`). Its fares then open no deal and move no typical price. They are kept only
when a live search or a sweep of fares home finds them.

## SCORING

Each route has a typical price. It starts from Google's typical range for the route when a search
has returned one, and from an estimate by flight distance otherwise. It moves toward the median of
the route's own observed prices as they accumulate. A trip counts once a day at its lowest price,
and the cheapest dates from Kiwi are left out because they would lower every median.

Prices are compared with a carry-on bag included. When an airline sells it apart, flighty adds an
estimated fee for each direction to the fare and to every observed price of that airline. Frontier
at $66 for a round trip with $120 of fees counts as $186. Against a typical price of $228 that is
18% below, and it is no deal. The price on screen stays the fare itself, with the fee beside it.

A fare is scored against the lowest typical price for the same destination among your origin
airports that have prices of their own. A fare from a small airport is therefore judged against the
cheapest airport nearby.

The typical price then moves with the month of departure. Once an hour flighty compares the prices
of each destination in each month with the median of its route and stores the difference as an
offset. A destination with few prices leans on the offset of its country. An offset raises the
typical price by up to 65% and lowers it by at most 14%, because a sale that covers a whole month
would otherwise pass for the normal price of that month. On 2026-12-25 the offsets lowered the mean
error of the log price from 0.176 to 0.152 on 16,838 trips that were left out of the fit.

The z-score of a fare is the distance of its log price from the log typical price, in deviations.
The deviation is the median absolute deviation of the route's log prices, scaled to a standard
deviation. A few outliers barely move it.

| Tier | Condition |
|---|---|
| deal | z at or below -2 (`deal.z_threshold`) on a route with at least 8 observations (`deal.min_history`) or a known Google range |
| mistake | z at or below -3.5 (`deal.mistake_z`) and a price at most 35% of typical (`deal.mistake_ratio`) |

A live deal is re-checked on a schedule that starts at 30 minutes (15 for a mistake fare) and
doubles up to 12 hours while the fare holds. It is checked at once when another search finds a
higher price for its dates. The check uses the typical price of the day the deal
was opened, because the deal's own sightings lower the current one. A deal expires when two checks
in a row find no such fare or the price has returned to normal. The Discord message is then edited
to say so. A cheaper price from a cached source changes a live deal only after a live search has
found it. For 6 hours after a Google search, a price from another source does not replace the stored
one.

A new deal queues searches on the dates around it, on the same destination from the other origins,
and on other airports in the same country, because airline sales span many routes.

## SENTINEL SWEEP

A mistake fare covers many dates and lives for minutes to hours. A sparse sweep that repeats
quickly therefore finds it sooner than a dense sweep that repeats slowly.

The sentinel runs three sweeps from the airports in `sentinel.origins`. A Kiwi request covers every
date of the travel horizon. An Explore or Skiplagged request covers one random date.

| Sweep | Slot | Covers |
|---|---|---|
| Kiwi | An origin, a trip type and an area. The areas are six continents, the countries of your destination groups, and single airports in your own country | Every date in economy, and round trips in business to the far gateways |
| Explore | An origin, one of six world regions and a cabin (economy or business) | The whole world, while Explore answers |
| Skiplagged | An origin and one of the busiest airports of a destination group (`sentinel.gateways` per group) | The places you want, in economy |

The next slot of a sweep is the one with the largest product of age since its last answered request
and the weight of your destination groups there. A refused slot is passed over for 5 minutes, and
for up to 80 minutes after 10 refusals in a row. A continent counts four times its weight in the
Kiwi sweep, because a mistake fare is among the cheapest fares of its continent. Two of every three
scanning requests to Explore and to Skiplagged go to the sentinel. An Explore cycle takes 20 minutes
to an hour when Explore answers. A Skiplagged cycle of 108 slots takes about an hour at one request
every 20 seconds.

Every third Kiwi request looks for fares home. It asks for one-way fares from a watched country or
airport to all your origins, for one quarter of the horizon at a time. These fares are kept for the
Search view and for the trips on two one-way tickets there. They cannot become deals.

Refusals come in runs. After the second refusal in a row the spacing between Explore requests
grows by half, up to three times the base interval, and it shrinks by a fifth after each answer.

A price is compared only with earlier prices of the same route, cabin, trip type and source. It is
flagged as a collapse in four cases.

1. The route has at least 8 earlier prices for random dates, and the new price is half their median
   or less and no higher than any of them.
2. The route has at least 4 earlier cheapest dates from Kiwi and the new one is 30% or more below
   their median. The cheapest date of a whole horizon moves less than the price of a random date, so
   a smaller fall counts.
3. The route is longer than 4,000 km and the price is below 1.2 cents per km flown in economy or 4.5
   cents per km in business. This case needs no history.
4. A business fare on such a long route is at most 1.5 times the typical economy fare for its month.
   On a route that has earlier business prices, it must also be 20% below their median.

A collapse is alerted at once and marked unconfirmed. All collapses of one sweep share one message.
Live searches then run before anything else. For a one-way they cover the same day and round trips
of 7 and 10 nights. For a round trip they cover its own dates and the outbound alone. When the last
search has ended, a second message says CONFIRMED if the live price is at most 10% above the swept
one, and NOT CONFIRMED otherwise. Explore prices can be stale, so the live price is the one to
trust.

## PUBLISHED DEALS

People find most mistake fares before any scan does. flighty reads deal feeds (`tips.feeds`), the
Secret Flying pages (`tips.pages`), Bluesky accounts (`tips.bluesky`), general travel blogs
(`tips.news_feeds`) and a newsletter mailbox every 2 minutes. General blogs are kept only when a post says mistake fare,
error fare or pricing error. A source that has not changed answers with an empty reply. The Secret
Flying pages are read once an hour. A source that answers with an HTTP error is left alone for 15
minutes, or for as long as it asks, and the pause doubles up to 6 hours while the errors continue.

The mailbox is one you subscribe to fare newsletters with and use for nothing else. Set the
`FLIGHTY_MAIL` variables (see ENVIRONMENT) to turn it on. flighty reads the unread messages of the
folder over IMAP, which marks them as read. The subject line is read as the title of the deal and
the first link of the text as its address. A subject that names no city or country is stored and
raises no alert. A server that refuses the login is tried again after 15 minutes.

Each title is split into a departure and an arrival. "ERROR FARE: Paris, France to Los Angeles, USA
for only €198" is a fare from Paris, so it raises no alert for an owner in Los Angeles. Cities are
recognised with or without accents, by airport code (LAX-NRT) and by city code (TYO). A named city
counts before its country. A price is stored when it is in US dollars. A
second post of the same route at the same price within 3 days raises no second alert.

An alert is sent for a deal from one of your origins, and for a mistake fare from anywhere to one of
your destinations. A filing error usually affects an airline's whole market, so a mistake fare from
another city still matters.

flighty also prices the destination from your own origins with 8 round-trip searches over the next 9
months, each on a different weekday from the one before. They run at top priority when the post
raised an alert, and after the routes of a sale when it did not. A deal from home is priced wherever
it goes. A deal from elsewhere is priced only when it goes to one of your destination groups.

The System view holds the recall table. It lists the published deals of the last 30 days that
named one of your origins and one of your destinations, with one of three outcomes.

| Outcome | Meaning |
|---|---|
| found first | flighty had a confirmed fare to the destination before the post. |
| found after the post | flighty found one later. The delay is shown. |
| missed | Nothing was confirmed within 2 days of the post. |

A deal or a collapse counts when a live search confirmed it, its trip type is the one the post
names, and it costs at most 25% more than the published price.

Each deal that was found late or missed carries a cause. The cause names the sweep slot that
would have covered the trip, how long before the post that slot last ran, and the price and score
when the fare was seen and judged to be no deal.

## WATCH RULES

A watch rule names origins, destinations, a trip type, an optional departure window, a range of
nights, a price ceiling and a stop limit. The `limits` column of the Setup view opens the optional
limits of a rule. They are the latest return, the weekdays and hours of departure, the longest
flight, airlines to leave out, and whether the ceiling includes a carry-on bag. A limit whose
detail is unknown for a fare is taken as met. Any confirmed fare that fits is listed under watched
trips and alerted, deal or no deal. Each destination, trip type and departure month of a rule is
alerted on its own, and alerted again only when a fare beats the best price announced for it by 3%.

### Hunts

Each enabled rule runs a hunt, which is a set of searches reserved for that trip. The first rounds
cover every fifth day of the rule's dates, each with stays of 4, 7, 10, 14 and 21 nights where the
rule allows them. A rule for certain weekdays searches every such day.
Each search sends up to 7 origin and 7 destination airports at once and stores the cheapest price
for the date pair. Later rounds search the days and stay lengths next to the 3 cheapest date
pairs. When nothing new is left, the 40 cheapest pairs are searched again after 24 hours and the
others after a week. A round is 12 searches (`hunt.searches_per_round`).

### Split tickets

For the 2 cheapest round-trip date pairs of each hunt, flighty prices the trip as separate
tickets in two ways.

1. Two one-way tickets, out and back. This also covers flying into one airport and home from
   another, and mixing airlines.
2. A detour through a hub (`split.hubs`). A round trip to the hub is joined with a round trip from
   the hub onward, with one night at the hub in each direction.

A plan is shown only when it beats the through fare of the same dates by 15% and by $75. Separate
tickets carry no protection. A missed connection is at the traveller's cost.

## BOOKED TRIPS

A fare can fall after it is bought. Add a trip in the Setup view right after buying it, with its
route, dates, cabin, airline and the price paid. flighty searches it on Google and sends an alert
when it costs at least $25 less. It alerts again after a further fall of 5%.

The rules differ by age. US rules let a traveller cancel a ticket for free within 24 hours when it
was bought from the airline at least 7 days before departure. The 24 hours are counted from the
moment the trip is added. During that time flighty searches every hour and compares the fares of all
airlines. Later it searches every 12 hours and compares only the airline of the ticket, because many
airlines credit the difference on fares above basic economy. Without an airline it goes on comparing
all of them.

Google does not tell basic economy from ordinary economy in these results, so a lower price can
carry stricter conditions.

## HIDDEN-CITY FARES

A hidden-city fare is a ticket to a further city that costs less than a ticket to its layover. The
traveller leaves at the layover. It works only as a one-way with carry-on bags, because the airline
cancels the remaining flights after a skipped leg. Airlines forbid the practice in their conditions
of carriage (see DISCLAIMER).

flighty prices the way home as a separate ordinary one-way. Every 15 minutes it takes the 6
hidden-city fares with the largest saving. For stays of 4 and 7 nights it searches a one-way from
the layover city back to your origins and the ordinary round trip on the same dates. The Feed
lists a pair when it costs at least 15% and $40 less than that round trip.

## OTHER GATEWAYS

A long flight can cost less from another airport of the country, even with a separate ticket to get
there. flighty sweeps the round trips abroad from the airports in `positioning.gateways` through
Kiwi, at a quarter of the weight of a sweep from home.

Every 15 minutes it adds the typical price of the flight from home to each swept fare and compares
the sum with the cheapest round trip from home on any dates. For the 3 largest savings it searches
both tickets on Google. The flight to the gateway leaves the day before the long flight, and the
flight home leaves the day after the return date.

The Skiplag view lists a trip when the two live prices together are at least 15% and $75 below the
best fare from home. The total leaves out bag fees and the two nights at the gateway. A missed
connection is at the traveller's cost. A price collapse from a gateway is alerted only when it beats
home in the same way, by any amount.

## CHAINS

The chain builder takes a home airport set, a list of stops with minimum and maximum nights, and a
date window. It returns the cheapest sequence of one-way flights that visits every stop in any
order and comes home. The solver is an exact dynamic programme over the set of visited stops, the
current stop and the day. It handles up to 9 stops. It reads stored one-way fares, so a new trip
starts with the scan button, which queues one search per leg and day, up to 900 searches.

## TIMING MODEL

A LightGBM quantile model learns how lead time, weekday, month and trip length move a fare around
the typical price of its route. It trains once a day when at least 3,000 price points exist.
Google's 60-day history of each searched trip counts toward that number.

The Route view shows the expected price by days before departure and a buy, hold or wait signal.
The System view reports the model's error beside the error of the route median alone. Both are
measured on the newest fifth of the prices, on trips left out of the training, and both take the
route median from the older prices. A model that does worse than the median is withheld.

The signal comes from a backtest after each training. The model is refitted on prices older than
30 days and sorts one later price of each trip into fares likely to fall, unlikely to fall and in
between. The share of each group that did fall 10% within 14 days is then counted. The signal of a
current fare is wait when at least 50% of its group fell, buy when at most 25% did, and hold
otherwise. A group of fewer than 30 fares gives no signal. Google's histories exist only for trips
that flighty searched, which are cheaper than average, so the shares lean toward such trips.

## SCHEDULING

The scanner divides the search space into slices. A slice is an origin, a destination or region, a
departure month and a trip type. The scanner first draws a destination group in proportion to its
weight, so Europe with 251 airports and Seattle with one get the shares you gave them. Thompson
sampling then picks a slice within the group. It favours slices that recently produced deals or new
lows, main airports and slices not visited for a while.

Searches that something else asked for wait in a priority queue. Every fourth Google request is a
slice, and the others come from the queue while it holds any. Searches of
priority 9.5 and above never wait for a slice. A search that gets no answer is tried again after 10 minutes and dropped after the third
attempt. A search still waiting after 3 days is dropped too.

| Priority | Search |
|---|---|
| 10.5 | Cheapest trips of a live search |
| 10 | Published deal check, collapse confirmation |
| 9.5 | Other dates of a live search, check requested from a fare row |
| | Re-check of a live deal |
| 9 | Live price of a cached fare that a watch rule wants |
| 8 | Date sweep of a route |
| 7 | Chain legs, booked trips |
| 6 | Source accuracy audit |
| 5 | Dates and airports next to a new deal |
| 4.5 | One-way home for the best-now table |
| 4 | Other routes of a sale |
| 3.8 | Published deal from another city |
| 3.5 | Hidden-city return and comparison |
| 3.3 | Trips from other gateways |
| 3.2 | Split tickets |
| 3 | Hunt |
| 2 | Follow-up round trip of an Explore result |

## ALERTS

Ordinary deals go to Discord in a digest every 60 minutes (`alert.digest_interval_min`). Mistake
fares, deals at least 60% below the typical price (`alert.phone_percent_below`), price collapses,
watch-rule matches, published deals and cheaper fares for booked trips are posted at once.

`travel.windows` lists the periods you can travel in, for example `2027-03-10 to 2027-03-25,
2027-06-01 to 2027-08-31`. A deal outside all of them is not announced, and the Feed leaves it out
until you choose "all dates". A round trip has to start and end in one period, and a one-way has to
leave in one. Mistake fares, price collapses, published deals and watch-rule matches are announced
for any date.

Mistake fares, deals below that threshold, collapses and published mistake fares also go to a phone
through [ntfy](https://ntfy.sh). Subscribe to a topic name that is hard to guess in the ntfy app and
store its address in `alert.ntfy_url`, for example `https://ntfy.sh/<topic>`. The messages are sent
at the highest priority.

After an alert, other deals of the same route that depart within 14 days of it stay quiet for 24
hours (`alert.route_cooldown_h`) unless they are 10% cheaper. A fare that comes back more than 3
hours after it was reported gone is announced again.

A message that Discord or ntfy does not take is sent again every minute for up to 6 hours.

`flighty alert-test` sends a test message through both channels.

A watchdog checks every minute for the last successful request to Google search, Explore and
Skiplagged. A source that has not answered for 60 minutes (`alert.silence_after_min`) is reported
once, and again only after it has answered in between.

## SETTINGS

All settings are edited in the Setup view or through `PUT /api/settings`.

| Key | Default | Meaning |
|---|---|---|
| `scan.enabled` | true | Runs the scanner. |
| `scan.min_interval_s` | 6.0 | Seconds between Google search requests. |
| `scan.daily_budget` | 12000 | Google requests per local day. Searches of priority 9.5 and above run even when it is spent. |
| `scan.verify_budget_share` | 0.3 | Share of the budget reserved for confirming and re-checking fares. |
| `scan.arm_max_age_h` | 96 | Hours after which an unvisited slice is forced to run. |
| `trip.min_nights`, `trip.max_nights` | 1, 60 | Stay lengths that scans sample. |
| `trip.min_lead_days` | 5 | Earliest departure, in days from today. |
| `trip.horizon_days` | 330 | Latest departure, in days from today. |
| `trip.max_stops` | 2 | Stop limit of every search. |
| `travel.windows` | empty | Periods you can travel in. Empty means any time. |
| `deal.z_threshold` | -2.0 | z at or below which a fare is a deal. |
| `deal.mistake_z` | -3.5 | z at or below which a fare can be a mistake fare. |
| `deal.mistake_ratio` | 0.35 | Highest share of the typical price for a mistake fare. |
| `deal.min_price` | 15.0 | Fares below this price are ignored. |
| `deal.min_history` | 8 | Observations a route needs before it can produce a deal. |
| `fare.stale_after_h` | 72 | Hours without a sighting before a fare is marked stale. |
| `fare.expire_after_h` | 240 | Hours without a sighting before a fare is dropped. |
| `skiplag.min_saving_ratio` | 0.2 | Smallest saving of a stored hidden-city fare. |
| `alert.digest_interval_min` | 60 | Minutes between deal digests. |
| `alert.route_cooldown_h` | 24 | Hours before the same route is alerted again for nearby dates. |
| `alert.phone_percent_below` | 60 | Percent below the typical price at which a deal is sent at once and to the phone. |
| `alert.discord_webhook_url` | empty | Discord webhook. |
| `alert.ntfy_url` | empty | ntfy topic address. |
| `alert.silence_after_min` | 60 | Minutes without a reply from a source before the watchdog fires. |
| `audit.min_match_rate` | 0.8 | Match rate below which a source is excluded. |
| `sentinel.origins` | LAX, SAN | Origins of the sentinel sweep. |
| `sentinel.gateways` | 4 | Airports of each destination group that the Skiplagged sweep covers. |
| `hunt.searches_per_round` | 12 | Searches per hunt round. |
| `split.hubs` | 20 hubs | Hubs tried for split tickets. |
| `positioning.gateways` | SFO, LAS, PHX, SEA, JFK | Airports whose fares abroad are compared with yours. Empty turns this off. |
| `tips.enabled` | true | Reads published deals. |
| `tips.feeds`, `tips.pages`, `tips.bluesky`, `tips.news_feeds` | see `config.py` | Sources of published deals. |
| `tips.keywords` | Orange County, Southern California | Extra phrases that mark a post as local. |

`sentinel.origins`, `tips.keywords` and the seeded groups describe Southern California and need
changing elsewhere.

## HTTP API

The interface uses a JSON API on the same port. It has no authentication. A request body that does
not fit answers 422, an unknown id answers 404, and a duplicate group name answers 409. The schema
of every request and response is served at `/api/openapi.json`.

| Method and path | Result |
|---|---|
| `GET /api/overview` | Counters of the status line. |
| `GET /api/deals` | Deals, filtered by `state`. |
| `GET /api/best-now` | Complete trips per destination group. |
| `GET /api/radar` | Best fare per destination from the given origins. |
| `GET /api/seasons` | Price of each departure month against the year, per destination group. |
| `GET /api/fares` | Stored fares that fit the filters of the Search view. |
| `GET /api/route` | Fares, history, timing and tracked flights of one route. |
| `GET /api/collapses` | Sentinel hits. |
| `GET /api/hunts` | Cheapest date pairs and split plans of each watch rule. |
| `GET /api/hidden-city`, `GET /api/skiplag`, `GET /api/throwaways` | Hidden-city trips, hidden-city one-ways, round trips cheaper than a one-way. |
| `GET /api/gateway-trips` | Trips from other gateways that beat the fares from home. |
| `GET /api/tips`, `GET /api/recall` | Published deals and the recall table. |
| `GET /api/system` | Source health, audit, scheduler and model state. |
| `GET /api/airports` | Airport search. |
| `GET`, `PUT /api/settings` | Reads and changes settings. |
| `GET`, `POST /api/groups`, `PUT`, `DELETE /api/groups/{id}` | Origin and destination groups. |
| `POST /api/groups/resolve` | Airports that a group text resolves to. |
| `GET`, `POST /api/rules`, `PUT`, `DELETE /api/rules/{id}`, `GET /api/rules/matches` | Watch rules and their matches. |
| `GET`, `POST /api/bookings`, `DELETE /api/bookings/{id}` | Booked trips and their fares now. |
| `POST /api/route/sweep` | Queues a date sweep of a route. |
| `POST /api/fares/search` | Queues live searches of the dates a filter covers. |
| `POST /api/fare/check` | Queues a live check of one fare. |
| `POST /api/chains/solve`, `POST /api/chains/scan` | Solves a chain, queues its searches. |
| `GET /api/events` | Server-sent events for live updates. |
| `GET /api/health` | Seconds since each scanner lane last made progress. Answers 503 once a lane has been quiet for 15 minutes. |

## ARCHITECTURE

    src/flighty/
        providers/   fare sources and request pacing
        scan/        scanner lanes, job queue, sentinel, hunts, split tickets, flight log
        analysis/    typical prices, deal lifecycle, source audit, recall
        learn/       timing model
        chain/       multi-stop solver
        tips/        published-deal reader
        geo/         airport index and place groups
        alerts/      Discord, ntfy, watch rules
        api/         HTTP API
        db/          schema, connection and typed rows
    web/src/         Svelte interface
    tests/           test suite

One process runs the HTTP server and the scanner. The scanner has one thread per lane, and each
lane spends the request budget of one source at that source's pace. A maintenance lane ages fares,
sends digests, reads published deals and trains the model. All threads share one SQLite database
in WAL mode. The interface receives changes over server-sent events.

## DEVELOPMENT

    uv run ruff check src tests scripts
    uv run ruff format --check src tests scripts
    uv run pytest
    uv run python scripts/benchmark.py --searches 1000
    cd web && npm run lint && npm run check && npm test && npm run build

`pytest` prints line coverage of the package. The tests use hand-written sample data and never call
a live fare source. They include a contract test that compares every API response model with its
TypeScript type in `web/src/lib/types.ts`, and query plan tests that fail when a hot query scans a
whole table. `scripts/benchmark.py` fills a temporary database and prints the median time of
ingest and of the main read endpoints. `npm run dev` serves the interface with hot reload, and the
variable `FLIGHTY_API` points it at a running flighty.

## LIMITS

- The interface and the API have no authentication. Anyone who can reach the port can change
  settings and queue searches.
- The Google and Skiplagged sources are read through undocumented endpoints. They can break
  without notice.
- All prices are in US dollars.
- A price is a snapshot. A fare can be gone when an alert arrives, and the price at checkout can
  differ.
- Typical prices, carry-on fees, collapse floors and the timing model are estimates. The carry-on
  fees are a hand-kept table in `src/flighty/bags.py`. They change with the route and the day of
  purchase, which the table ignores.
- Scans price economy for one adult. Business class appears only in the sentinel sweep.
- Multi-city tickets on one booking are not priced, because Google returns them only to a request
  signed by its own page. A watch rule prices flying into one airport and home from another as
  separate one-way tickets.
- Deals are scored per route and date pair. The flight log records prices per flight number and
  does not yet feed the score.
- Fares from Explore sweeps carry no departure time and no flight number.

## DISCLAIMER

flighty is provided as is, without warranty of any kind, as stated in the LICENSE file.

The author and contributors accept no responsibility and no liability for the actions of any
person who installs, runs, modifies or distributes this software, for any use of it, or for any
consequence of its use. This covers, without limitation, violations of the terms of service of
any website or data provider, breaches of an airline's conditions of carriage, cancelled or
refused tickets, closed loyalty accounts, blocked network addresses, missed connections, wrong or
outdated prices, and any financial loss.

Whoever runs flighty is solely responsible for how they run it and for complying with the laws,
contracts and terms of service that apply to them. Automated access may be against the terms of
the sites that flighty reads. Hidden-city ticketing is against the conditions of carriage of most
airlines.

flighty is not affiliated with, endorsed by or sponsored by Google, Skiplagged, Travelpayouts, any
airline or any site it reads. All product names belong to their owners. Nothing in this project is
travel, legal or financial advice.

## LICENSE

Copyright (C) 2026 jklingspon

flighty is free software. You may redistribute it and modify it under the terms of the GNU General
Public License as published by the Free Software Foundation, either version 3 of the License or,
at your option, any later version. It is distributed without any warranty, including the implied
warranties of merchantability and fitness for a particular purpose. See [LICENSE](LICENSE) for the
full text.

The bundled Iosevka typeface is under the SIL Open Font License 1.1.
