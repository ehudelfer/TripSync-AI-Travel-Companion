# TripSync

**AI-powered mobile travel companion and collaborative itinerary manager**

TripSync is a standalone web application in development for planning and managing multi-day trips. It brings booking details and expenses together in a calm, mobile-friendly daily itinerary. Travelers see the essentials first and expand only the information they need, whether that is a hotel's address, a navigation link, or the day's expenses.

Designed for real trips beyond the classroom, TripSync aims to reduce repetitive data entry, keep everyone on the same page, and deliver useful information at the right moment—even when connectivity is limited.

Trip planning, background enrichment, SMTP briefings, calendar export, Firebase cloud trip snapshots, GitHub Pages access, and installable offline itinerary viewing are available. Direct Google Calendar synchronization and authenticated multi-user accounts are not yet implemented.

## Key features

- **A focused daily overview:** After **Create Trip**, open a date-based management dashboard with essentials first and expandable drawers for destinations/stops, attractions, accommodations, navigation, contacts, visitor guides, and expenses.
- **Structured itinerary management:** Add, edit, remove, and reorder per-day itinerary items. Accommodation items support check-in/out dates; every item can carry projected cost and currency.
- **Multi-city days:** Assign an ordered set of trip cities to each date, choose a specific city tag per item, and retain an untagged state for inter-city transitions.
- **Sparse, context-aware forms:** New entries require only a title and item type. Time, contacts, booking details, and projected cost are optional. Accommodation/rental fields and booking fields expand only when relevant, while all optional fields remain manually available.
- **Projected expense planning:** Review per-item projections, per-day totals, item-type rollups, and the existing trip-wide recorded-expense breakdown by currency without exchange-rate conversion.
- **Trip planning:** Add multiple countries and cities with database-backed, deduplicated autocomplete chips, assign a country and city to each day, and organize dates, activities, and participants. Multi-user accounts and synchronization are planned.
- **Trip access:** A local server trip creates a background confirmation email for its participant addresses and remains available through the local server's trimmed, case-insensitive participant-email lookup. A Firebase trip uses a private 128-bit capability key instead; open the exact key or access link rather than searching Firebase by email.
- **Destination search:** City search is restricted to the currently selected countries. Suggestions are deduplicated using city, region, and country metadata, and removing a country clears its selected cities. Search uses the Open-Meteo geocoding service and sends the entered search text and selected country codes to that service; it requires internet access. Location data is based on [GeoNames](https://www.geonames.org/).
- **Automatic time zones:** The trip's primary and applicable IANA zones are derived from selected countries using the installed IANA `zone.tab` data. There is no manual time-zone picker. For multi-zone countries, the first IANA country zone is the deterministic primary; zones from other selected countries are included in the read-only summary. `Etc/UTC` is the documented fallback only when a country has no IANA-specific entry.
- **Automated itinerary enrichment:** Background refreshes attach address, phone, website, visitor summary, hours/notes, source links, confidence, and deterministic Google Maps/Waze directions between consecutive items. Demo/offline fallbacks are clearly labeled and unverified.
- **Expense tracking:** Record expenses and review breakdowns by **Food, Transportation, Accommodation, Leisure,** and **Other**.
- **Calendar and email coordination:** Download a portable `.ics` itinerary for calendar import, receive a trip-creation confirmation, and send scheduled SMTP email briefings. Direct Google Calendar synchronization is planned.
- **Mobile installation and offline viewing:** Install the PWA on supported devices and read recently opened itineraries without a connection.
- **Private-capability cloud trips:** The local dashboard publishes full itinerary snapshots to Firebase Realtime Database, while the repository-root GitHub Pages frontend creates, retrieves, renames, and removes trips under `trips/{access_key}`. The access key is stored separately from the trip ID and included in confirmation access links.
- **Sample trip:** Load a deterministic 14-day Japan winter itinerary covering Tokyo, Mt. Fuji, Kyoto, Osaka, and Nara without API keys. Weather, bookings, and prices are illustrative and should be reconfirmed before travel.

## Autonomous background agents

TripSync refreshes the first three agents after a trip or activity is created or edited, when a day is edited, or when **Sync live weather & trip data** is pressed. Live Open-Meteo forecasts synchronize for dates within the 16-day forecast window. Results appear after reloading once the status reports completion. Packing tips use deterministic rules; destination briefings use source text rather than an LLM. External information and advice are suggestions, not guaranteed facts.

| Agent | Responsibility |
| --- | --- |
| **Venue & Contact Enrichment** | When a traveler enters an accommodation, restaurant, or rental agency, retrieve available street address, phone number, and check-in details, and prepare one-tap Google Maps and Waze navigation links. Information depends on the selected data provider and may require review. |
| **Weather & Packing Advisor** | Check multi-day forecasts for temperature, precipitation probability, and wind speed; produce actionable clothing and activity tips for each day. Forecast availability depends on the destination and forecast horizon. |
| **Destination Briefing** | Gather concise cultural, historical, and practical visitor highlights for each itinerary stop. |
| **Night-Before Briefing Dispatcher** | At **20:00 in the trip's local time zone**, compile tomorrow's itinerary, forecast, tips, navigation links, and key vendor contacts for participants' email, or save a local preview. |

The scheduler accounts for the trip's time zone, including daylight-saving changes. It must be running separately; demo mode saves a local preview instead of sending email.

## Inputs and expected outputs

| Inputs | Expected outputs |
| --- | --- |
| Selected countries, one or more suggested cities, and travel dates | A multi-day itinerary with country-derived IANA zones and mobile-friendly daily cards |
| Participant email addresses | Participant coordination, calendar events, and automated 20:00 night-before email briefings |
| Daily accommodation, transportation, and activity entries | Expandable logistics, auto-populated contact details, and navigation links |
| Destinations and itinerary dates | Weather forecasts, AI-assisted packing and activity advice, and destination briefings |
| Categorized expenses and amounts | Expense summaries and category breakdowns |
| Optional calendar and email integration settings | `.ics` exports and, when configured, Google Calendar synchronization and SMTP delivery |
| Destinations/stops, attractions, accommodations, order, and projected costs | A date-based dashboard with item CRUD, projected rollups, and route/contact enrichment |

## System architecture

The FastAPI application renders the itinerary interface and handles form submissions. SQLAlchemy persists local trips in SQLite. The browser publishes each opened local dashboard's full `/api/trips/{id}/itinerary` snapshot to a distinct `trips/{access_key}` capability path in Firebase Realtime Database; another browser needs that exact key. A scope-aware service worker caches static assets and recent pages at either the site root or a GitHub Pages repository subpath. Server-side agent orchestration, weather, destination, venue/contact enrichment, email rendering, delivery, and calendar export live under `agents/`. The GitHub Pages equivalent keeps its browser-only weather/destination enrichment in `agents/cloud_agent.js`; `static/shared.js` contains the shared calendar, expense-total, and navigation-link helpers used by the browser frontends. A separate scheduler triggers email dispatch or previews but delegates compilation and delivery to the briefing agent. Direct calendar API synchronization is planned.

Creating a trip validates and persists the selected countries, cities, and derived IANA zones, creates one `DayPlan` for every date, schedules a non-blocking confirmation email, and redirects with HTTP 303 to `/trips/{id}`. The trip page is the dashboard. The confirmation includes the trip places, dates, IANA zones, participants, and an absolute dashboard link. SMTP failures are logged without changing the saved trip or redirect. The home page also provides an inline, normalized participant-email lookup so users can open one or more saved trips from another device. Each `DayPlan` owns ordered `Activity` records; the `item_type` field identifies `destination`, `attraction`, or `accommodation` while retaining compatibility with existing activity endpoints and calendar/email consumers.

Each day now has `cities_json`, a backward-compatible ordered list seeded from the legacy `city` column during migration. Existing day behavior continues to expose the first city through `DayPlan.city`; newer clients use the complete list. Day-city chips only allow cities already selected for the trip, and removing a day city clears item city tags that no longer exist. Item `city_tag` is optional, so transit or inter-city entries can remain unassigned.

Adding, editing, or deleting an item schedules the same generation-guarded, non-blocking refresh pipeline used by trip-wide enrichment. The pipeline enriches only separate enriched columns. User address, phone, website, notes, and booking fields remain in independent manual columns and always take display priority. Results can be `user`, `enriched`, `demo`, or absent; demo/offline contacts are marked unverified and are never used to create navigation links or telephone links. Re-enrichment is deterministic and stale generation results are discarded.

`/trips/{trip_id}/days/{day_id}/items` accepts `item_type`, time/title, location/contact fields, projected amount/currency, and optional accommodation check-in/out dates. Existing `/activities` routes remain aliases. Reorder with `/trips/{trip_id}/days/{day_id}/items/{item_id}/move`; the dashboard computes consecutive Google Maps and Waze direction links from the saved order. Projected item amounts are rolled up separately from existing recorded expenses so existing expense behavior remains unchanged.

Item forms submit minimal entries without requiring time, phone, website, confirmation, or stay dates. Item types map to sensible expense defaults: attraction/activity/ticket → Leisure, dining → Food, transit/destination → Transportation, accommodation → Accommodation, rental → Rental, and shopping → Other. Users may override the expense category. A bare `https://` is treated as empty, and a domain is normalized to `https://domain`.

AJAX dashboard saves preserve the form DOM on failure and display field-specific inline errors plus a dismissible toast. Error responses requested with JSON accept headers include `detail` and an `errors` array with `field`/`message` pairs. Unexpected dashboard failures are logged and returned as structured HTTP 500 JSON rather than crashing the submission.

```text
Browser / installed PWA
        |
        v
FastAPI application ---- SQLAlchemy / SQLite
        |
        +---- Background agents ---- weather / venue / briefing providers
        |
        +---- APScheduler ---- email / calendar integrations
```

### Technology stack
| Component | Technology | Purpose |
| --- | --- | --- |
| Language | Python 3.11+ | Application, agents, and scheduling |
| Web application | FastAPI and Uvicorn | HTTP API and local application server |
| Persistence | SQLAlchemy and SQLite | Store trips, participants, entries, and expenses |
| Scheduling | APScheduler | Run time-zone-aware nightly briefings |
| Weather | Open-Meteo API | Retrieve multi-day forecast data |
| Mobile interface | HTML, CSS, JavaScript, web app manifest, and service worker | Responsive PWA and offline itinerary caching |
| Integrations | Google Calendar, SMTP, and `.ics` export | Calendar coordination and email briefings |
| Testing | pytest and Playwright | Automated application and integration tests |

### Local / GitHub Pages feature parity

| Workflow | Local FastAPI | GitHub Pages / PWA |
| --- | --- | --- |
| Multi-country and multi-city creation/editing | SQLite catalog, Open-Meteo city autocomplete, IANA zones | ISO country catalog, Open-Meteo city autocomplete, city-derived IANA zones |
| Day dashboard and ordered itinerary items | SQLAlchemy CRUD plus background agents | Firebase snapshots, local queued mutations, and client-side CRUD/reordering |
| Logistics, navigation, contacts, expenses | Server-rendered drawers | Matching accordion drawers and forms |
| Expense totals and categorized breakdowns | Server calculations | Live client calculations grouped by currency/category |
| Weather and destination briefings | Background Python agents | Open-Meteo and Wikipedia client requests with offline/demo fallback |
| Calendar export | Server `.ics` response | Browser-generated downloadable `.ics` |
| Trip lookup | SQLite participant JSON lookup; Firebase opens only with a saved capability key | Exact capability-key Firebase lookup plus the local browser cache |
| Offline behavior | Cached local pages and itinerary API | Cached shell/page snapshots plus full pending-trip queue in `localStorage` |
| Sync status | Agent status and cloud status | Shared **Live Sync** / **Offline Mode** status |

### Repository structure

The current source layout is:

```text
TripSync-AI-Travel-Companion/
├── main.py                 # FastAPI application entry point
├── database.py             # Database setup and persistence
├── scheduler.py            # Local-time briefing dispatch and test command
├── agents/                 # Server agents plus GitHub Pages cloud agent
├── static/
│   ├── styles.css          # Mobile-first styles
│   ├── app.js              # Interface interactions
│   ├── cloud-app.js        # GitHub Pages/Firebase interface
│   ├── shared.js           # Shared validation, calendar, expense, and map helpers
│   ├── manifest.json       # PWA installation metadata
│   ├── service-worker.js   # Offline caching
│   ├── icon-192.png        # PWA icon
│   └── icon-512.png        # PWA icon
├── templates/              # Itinerary and other web page templates
├── sample_data/            # Deterministic demo fixtures
├── tests/                  # Automated tests
├── .env.example            # Optional integration configuration
├── requirements.txt        # Python dependencies
└── README.md
```

## Setup, running, and testing

The application runs locally without API keys. Python 3.11 or newer is the intended runtime.

> [!WARNING]
> The local FastAPI prototype has no authentication. Do not expose it to an untrusted network or store sensitive real-world trip data. Email previews and calendar exports can contain participant emails, contacts, addresses, and booking details; keep those files private.

### 1. Clone the repository

```bash
git clone https://github.com/ehudelfer/TripSync-AI-Travel-Companion.git
cd TripSync-AI-Travel-Companion
```

### 2. Create an environment and install dependencies

With Python 3.11 or newer installed, create and activate a virtual environment:

```bash
python -m venv .venv
```

On macOS or Linux:

```bash
source .venv/bin/activate
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Then install the dependencies:

```bash
python -m pip install -r requirements.txt
```

### 3. Configure integrations

`DEMO_MODE=true` keeps destination and venue enrichment deterministic for offline development, while `WEATHER_MODE=live` is the default for real Open-Meteo forecasts. Weather can be forced to deterministic demo values with `WEATHER_MODE=demo`. Demo venue addresses and phone numbers are illustrations and are not used for contact or navigation links.

Optionally copy the example file for future configuration:

```bash
cp .env.example .env
```

On Windows PowerShell, use:

```powershell
Copy-Item .env.example .env
```

Set `DEMO_MODE=false` for live venue and destination lookups. `WEATHER_MODE=live` independently controls Open-Meteo synchronization. The app loads `.env` without overriding existing environment variables. Live mode sends venue names, cities, and countries to Nominatim/OpenStreetMap, cities and countries to Open-Meteo, and city names to Wikipedia. Do not enter private information in these fields. Optional `LLM_API_KEY` enables OpenAI extraction from public OpenStreetMap check-in tags; `LLM_MODEL` selects the model. The raw tag is sent to OpenAI, and extraction is accepted only when present verbatim in the tag. Keep credentials out of version control.

OpenStreetMap data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright); Wikipedia extracts are attributed in the interface. Live forecasts cover up to 16 days; other dates are marked unavailable. When a provider is unreachable, clearly labeled offline demo data is used; verify all details independently. User-entered contact and address fields are never overwritten.

The public [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/) limits use to one request per second and requires caching and identification. TripSync uses an in-memory cache and rate limiter in **one process only**; do not run multiple workers or instances against the public service. Avoid bulk use, and configure `NOMINATIM_URL` for an appropriate self-hosted or authorized service if necessary. Cache is lost on restart. FastAPI background tasks are not durable: a server restart can interrupt them; press **Sync live weather & trip data** to retry.

For email delivery, set `DEMO_MODE=false`, `SMTP_HOST`, `SMTP_USER` (an email address used as the sender and login), and `SMTP_PASS`. `SMTP_PORT` defaults to 587 with STARTTLS; port 465 uses implicit TLS. Other ports also require STARTTLS. In demo mode or with incomplete SMTP settings, a trip-creation confirmation is saved as `last_creation_email_preview.html`, and a digest is saved as `last_digest_preview.html`, rather than sent. The previews and exported calendars can contain private contacts and booking details; keep them private. Both previews are ignored by Git. `GOOGLE_CALENDAR_CREDENTIALS` is a placeholder for future API integration.

Firebase cloud access uses the public browser configuration in `static/firebase-config.js` and Firebase Web SDK v10+ modules loaded from the Google CDN. The checked-in `database.rules.json` denies reads and writes at the database root, including enumeration of `/trips`, and permits access only at a direct 128-bit `trips/{access_key}` path whose stored `access_key` and `trip_id` are valid. Deploy the checked-in rules with `firebase deploy --only database`; the repository cannot verify that a remote Firebase project has actually deployed them. If the remote rules are still older or open, capability keys do not add protection until deployment.

Capability access is intentionally a bearer-key, no-sign-up trade-off: anyone who obtains an exact access link can read, edit, or delete that shared trip snapshot. Keys are generated with browser cryptographic randomness, are kept separate from trip IDs, and must not be published in logs, public tickets, or shared screenshots. Participant email is used for delivery, not Firebase trip discovery. Existing records written before this layout cannot be enumerated and must be opened or migrated by an administrator rather than by email.

Set `TRIPSYNC_DASHBOARD_BASE_URL` to the public static origin/path that the confirmation API should link to, for example `https://ehudelfer.github.io/TripSync-AI-Travel-Companion/`. `/api/trips/send-confirmation` validates `trip_id` plus `access_key` and derives the dashboard URL from this server-owned setting; it rejects caller-supplied `dashboard_url` or `dashboard_link` fields.

### 4. Run the application

Start the local server:

```bash
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000` in a browser and select **Load Sample Trip**, or create a trip. Expand **Logistics & Stay** to add and edit activities or the day's city and theme; use **Expenses** to manage expenses. Each sample load creates a separate trip. Expenses must be positive; daily totals and category breakdowns are grouped by currency without exchange-rate conversion. New trips may span up to 366 days.

The same repository also contains a static `index.html` for GitHub Pages. Enable Pages from the repository root, then open `https://ehudelfer.github.io/TripSync-AI-Travel-Companion/`. That interface uses Firebase for capability-key trip creation, exact-key retrieval, itinerary detail, rename, and deletion. Local Python-created trips are copied to their capability path after their dashboard is opened while the browser is connected.

## Behaviour reference

> [!WARNING]
> The local application still has no authentication; never expose it to an untrusted network. Firebase capability links are bearer credentials and must remain private. Email previews, SMTP messages, offline caches, downloaded calendars, and itinerary exports can all contain private trip data—use secure devices and private storage.

Choose at least one country using the empty-input country autocomplete. Results are queried from the normalized SQLite country catalog as you type; the catalog and IANA mappings are seeded idempotently with uniqueness constraints by code and normalized name. Add or remove chips with the mouse or keyboard. The full country list is never rendered or returned for an empty query.

After countries are selected, add one or more cities using the same chip pattern. Enter at least two characters and choose a suggestion; unrecognized free-text values are not added. Search requests include every selected country code, and same-named cities in different regions or countries remain distinct. Removing a country clears its dependent selected cities. Use **Edit trip countries** for existing trips; days assigned to a removed country must be reassigned first.

Trip time zones are read-only and derived automatically from the selected countries. The primary zone is the first IANA zone for the first selected country, with a stable country/order fallback; all unique applicable zones are shown in the summary and persisted in `timezones_json`. Submitting a legacy `timezone` form value has no effect. A trip still stores one primary zone because calendar export and nightly briefings require one deterministic local clock.

The `POST /trips` form accepts repeated `countries` values and repeated `cities` values. Each city value is JSON metadata from `/destinations` (`name`, `region`, `country`, `country_code`, and `label`); duplicate metadata is collapsed by normalized city, region, and country code. The legacy `destination` string remains accepted when integrating older clients, but it is not used by the new UI. `/api/countries?q=...` performs case-insensitive partial matching and returns no records for an empty query. `/destinations` accepts repeated `country` codes.

Existing SQLite databases are upgraded automatically at startup without changing existing destinations or days. Restart the server after updating the application so pending schema upgrades can run. New trips store rich city selections; migrated trips retain an empty `cities_json` until edited. Existing trips retain their stored primary time zone until trip countries are edited; countries are never inferred from free-text destinations.

Download **Calendar (.ics)** from a trip page and import it into Apple Calendar, Google Calendar, or Outlook. Events use the trip time zone and start times; no duration is invented because activities do not have end times. Imports are snapshots, not ongoing synchronization.

The day dashboard groups items by **Destination**, **Attraction**, and **Accommodation**, with manual controls to reorder, edit, or remove them. Use arrow controls before items with the same time to change route order. Projected item costs appear in each item, the day's projected total, and the trip-wide projected item-type breakdown. Recorded expenses continue to appear in their original per-day and category/currency totals.

The dashboard now also supports Dining, Transit, Rental, Ticket, Activity, and Shopping badges and provides quick-add actions for each category. Inline SVG icons are used for item types, routes, weather, calendar, navigation, and quick actions without adding a frontend dependency.

Enrichment uses the existing weather and Wikipedia-backed destination agents plus OpenStreetMap/Nominatim for place address, official phone, website, opening hours/notes, and source identity. Demo mode uses deterministic clearly labelled fixtures without network calls. Live lookup failures fall back to unverified offline demo metadata without replacing manual fields. OpenStreetMap and Wikipedia attribution are retained in the expanded drawers.

### Install and use offline

Service workers and installation require HTTPS, or `localhost` on the device itself. A phone cannot reach a computer's `127.0.0.1`; use a trusted HTTPS deployment accessible to that phone. The app has no authentication, so do not expose it on an untrusted network.

- **Android:** Open the HTTPS site in a supported browser and choose **Install app** or **Add to Home screen** from its menu.
- **iPhone/iPad:** Open the HTTPS site in Safari, tap **Share**, then **Add to Home Screen**.

The manifest, icons, service worker, and asset URLs are relative to the deployment scope, so installation works both from a local root (`/`) and the GitHub Pages repository subpath (`/TripSync-AI-Travel-Companion/`). The latest cloud list is retained in browser local storage as a fallback if Firebase cannot be reached; the service worker caches the app shell and recently opened pages.

While connected, open each trip you want to take offline and wait for it to load. TripSync saves the home page and up to 20 recent itinerary HTML/API responses on that device. Offline, the home page links to saved trips; an unvisited or evicted trip shows an offline message. Cached pages are marked as potentially stale and are read-only: edits are not queued. Reconnect and reload before editing. Weather refreshes, search, calendar export, and external maps require connectivity.

Cached pages and API responses may contain participant emails, booking codes, addresses, and expenses. They are stored on the device and may be evicted by the browser; avoid shared devices and clear the site's browser data to remove them. The read-only endpoint `/api/trips/{trip_id}/itinerary` provides the same itinerary data as JSON; a cached offline response includes `X-TripSync-Offline: true`.

### Known limitations / failure modes

- FastAPI background tasks are not durable across process restarts; interrupted enrichment must be retried manually.
- The scheduler does not catch up if it is stopped during a trip's 20:00 dispatch window, and failed or interrupted attempts are not automatically retried.
- SMTP can partially accept a message; inspect delivery logs before deciding whether to retry.
- The Nominatim cache and one-request-per-second rate limiter are in memory and are lost on restart; they protect only one process.

In a second terminal with the environment activated, keep the scheduler running:

```bash
python scheduler.py
```

It checks each minute for trips with a day tomorrow and dispatches at 20:00 in each trip's time zone. A database record prevents repeated attempts for the same trip and date. The scheduler does not catch up if stopped at 20:00, and failed or interrupted attempts are logged but not automatically retried; a crash after a claim can prevent delivery. SMTP may partially accept a message, so inspect logs before any manual retry.

To generate a sample briefing immediately without modifying the trip database:

```bash
python scheduler.py --test-digest
```

To verify real SMTP creation-email delivery in one line (set `DEMO_MODE=false` and the
SMTP variables in `.env` first):

```bash
python scheduler.py --test-creation you@example.com
```

The GitHub Pages build uses the optional `emailDeliveryConfig.apiUrl` in
`static/firebase-config.js` when available. A local development default probes
`http://127.0.0.1:8000/api/trips/send-confirmation`; if neither a backend nor
`emailDeliveryConfig.webhookUrl` is configured/reachable, the dashboard explicitly
states that no email was sent and offers a prefilled `mailto:` draft plus `.ics`
download.

This uses tomorrow in the sample trip's time zone. It writes the preview in demo/unconfigured mode; with live SMTP configured, it sends only to `SMTP_USER`, never to the sample's placeholder participants.

The SQLite database is stored in `tripsync.db` in the project directory. This is a local prototype without authentication or access control; do not expose it to an untrusted network or use real sensitive trip data.

## Testing

```bash
pytest
```

Run the coverage gate used by the project audit with:

```bash
pytest --cov=. --cov-report=term-missing --cov-config=.coveragerc
```

## Development roadmap

1. **Core backend and UI:** Define the trip data model, persistence, itinerary editing, categorized expenses, and progressive-disclosure daily cards.
2. **Background AI agents:** Implemented venue/contact enrichment, weather and packing advice, destination briefings, and deterministic demo providers.
3. **Email, calendar, and scheduler:** Implemented `.ics` export, SMTP delivery, and the 20:00 local-time dispatcher; direct Google Calendar integration remains planned.
4. **PWA mobile polish and tests:** Implemented home-screen installation, read-only offline snapshots, and automated tests.

---

This project is being developed as the final project for the **Python Programming for AI** course at the Weizmann Institute of Science: [wis-python-course-2026-10](https://github.com/code-maven/wis-python-course-2026-10).
