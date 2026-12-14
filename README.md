# TripSync

**AI-powered mobile travel companion and collaborative itinerary manager**

TripSync is a proposed standalone web application for planning and managing multi-day trips together. It replaces scattered spreadsheets, messages, and booking details with a calm, mobile-friendly daily itinerary. Travelers see the essentials first and expand only the information they need, whether that is a hotel's address, a navigation link, or the day's expenses.

Designed for real trips beyond the classroom, TripSync aims to reduce repetitive data entry, keep everyone on the same page, and deliver useful information at the right moment—even when connectivity is limited.

> **Project status: proposal / pre-implementation.** This repository currently contains this README only. The architecture, features, files, configuration, and commands below describe the intended application; they are not yet implemented and cannot be run as written.

## Key features

- **A focused daily overview:** Browse mobile-friendly itinerary cards and use `+` / accordion drawers to reveal logistics, navigation, contacts, destination guides, and expenses only when needed.
- **Collaborative trip planning:** Organize destinations, dates, accommodation, transportation, activities, and participant details in a shared multi-day itinerary.
- **Expense tracking:** Record expenses and review breakdowns by **Food, Transportation, Accommodation, Leisure,** and **Other**.
- **Calendar and email coordination:** Plan for Google Calendar integration, SMTP email delivery, and portable `.ics` calendar export.
- **Mobile installation and offline access:** Install the Progressive Web App (PWA) on supported iOS and Android home screens. A web app manifest and service worker will support offline access to cached itinerary information; live updates and external services require connectivity.
- **Deterministic demo mode:** Explore the planned workflows with built-in sample data and simulated integrations, without paid API keys or real messages. Results will be repeatable and available offline after the necessary application assets are cached.

## Autonomous background agents

TripSync's planned lightweight Python agents will enrich and maintain trip information in the background. External data and AI-generated advice should be treated as helpful suggestions, not guaranteed facts.

| Agent | Planned responsibility |
| --- | --- |
| **Venue & Contact Enrichment** | When a traveler enters an accommodation, restaurant, or rental agency, retrieve available street address, phone number, and check-in details, and prepare one-tap Google Maps and Waze navigation links. Information depends on the selected data provider and may require review. |
| **Weather & Packing Advisor** | Check multi-day forecasts for temperature, precipitation probability, and wind speed; produce actionable clothing and activity tips for each day. Forecast availability depends on the destination and forecast horizon. |
| **Destination Briefing** | Gather concise cultural, historical, and practical visitor highlights for each itinerary stop. |
| **Night-Before Briefing Dispatcher** | At **20:00 in the trip's local time zone**, compile tomorrow's itinerary, forecast, tips, navigation links, and key vendor contacts for participants' email and synced calendars. |

The scheduler is intended to account for the trip's time zone, including daylight-saving changes. Email and calendar delivery require configured integrations; demo mode will simulate those actions instead of contacting external accounts.

## Inputs and expected outputs

| Inputs | Expected outputs |
| --- | --- |
| Trip destination or destinations, travel dates, and trip time zone | A multi-day itinerary with interactive, mobile-friendly daily cards |
| Participant email addresses | Participant coordination, calendar events, and automated 20:00 night-before email briefings |
| Daily accommodation, transportation, and activity entries | Expandable logistics, auto-populated contact details, and navigation links |
| Destinations and itinerary dates | Weather forecasts, AI-assisted packing and activity advice, and destination briefings |
| Categorized expenses and amounts | Expense summaries and category breakdowns |
| Optional calendar and email integration settings | `.ics` exports and, when configured, Google Calendar synchronization and SMTP delivery |

## System architecture

The proposed FastAPI application serves the itinerary interface and API. SQLAlchemy persists trip data in SQLite, while Python agents enrich itinerary entries using external services or deterministic demo data. APScheduler runs the nightly dispatcher in the trip's local time zone. The PWA caches itinerary assets and data for offline reading, and calendar/email adapters provide exports or optional external delivery.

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

### Planned technology stack

| Component | Technology | Purpose |
| --- | --- | --- |
| Language | Python 3.11+ | Application, agents, and scheduling |
| Web application | FastAPI and Uvicorn | HTTP API and local application server |
| Persistence | SQLAlchemy and SQLite | Store trips, participants, entries, and expenses |
| Scheduling | APScheduler | Run time-zone-aware nightly briefings |
| Weather | Open-Meteo API | Retrieve multi-day forecast data |
| Mobile interface | HTML, CSS, JavaScript, web app manifest, and service worker | Responsive PWA and offline itinerary caching |
| Integrations | Google Calendar, SMTP, and `.ics` export | Calendar coordination and email briefings |
| Testing | pytest | Automated application and integration tests |

### Planned repository structure

The following is a **target layout**, not a list of files currently available:

```text
TripSync-AI-Travel-Companion/
├── main.py                 # FastAPI application entry point
├── database.py             # Database setup and persistence
├── scheduler.py            # Scheduled and manual briefing dispatch
├── agents/                 # Enrichment, weather, and destination agents
├── static/
│   ├── manifest.json       # PWA installation metadata
│   ├── service-worker.js   # Offline caching
│   └── ...                 # CSS, JavaScript, and icons
├── templates/              # Itinerary and other web page templates
├── sample_data/            # Deterministic demo fixtures
├── tests/                  # Automated tests
├── .env.example            # Example optional integration configuration
├── requirements.txt        # Python dependencies
└── README.md
```

## Planned setup, running, and testing

These instructions describe the intended developer experience **after implementation**. Only cloning the existing repository is currently available; the dependency file, configuration example, application, scheduler, and tests still need to be created.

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

Then install the planned dependencies:

```bash
python -m pip install -r requirements.txt
```

### 3. Configure integrations

The intended default is a **zero-config demo mode**: sample data and simulated weather, enrichment, email, and calendar workflows require no paid API keys. For real integrations, the planned `.env.example` will document optional LLM, SMTP, and Google Calendar settings and any provider-specific credentials.

Once that example file exists, copy it before editing:

```bash
cp .env.example .env
```

On Windows PowerShell, use:

```powershell
Copy-Item .env.example .env
```

Keep credentials out of version control. Real email and calendar delivery will require valid configuration and participant authorization where applicable.

### 4. Run the application and test a briefing

Start the planned local server:

```bash
uvicorn main:app --reload
```

Then open `http://127.0.0.1:8000` in a browser. In a separate terminal with the environment activated, manually trigger the planned night-before briefing:

```bash
python scheduler.py --test-digest
```

In demo mode, the manual test is intended to simulate delivery rather than send real email or modify calendars.

### 5. Run automated tests

```bash
pytest
```

## Development roadmap

1. **Core backend and UI:** Define the trip data model, persistence, itinerary editing, categorized expenses, and progressive-disclosure daily cards.
2. **Background AI agents:** Add venue/contact enrichment, weather and packing advice, destination briefings, and deterministic demo providers.
3. **Email, calendar, and scheduler:** Add `.ics` export, optional Google Calendar and SMTP integrations, and the 20:00 local-time night-before dispatcher.
4. **PWA mobile polish and tests:** Add home-screen installation and offline caching, refine the mobile experience, and expand automated tests.

---

This project is being developed as the final project for the **Python Programming for AI** course at the Weizmann Institute of Science: [wis-python-course-2026-10](https://github.com/code-maven/wis-python-course-2026-10).
