import struct
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from main import app, get_db


def test_manifest_icons_and_service_worker_are_served():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    def override_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        page = client.get("/")
        assert 'rel="manifest"' in page.text
        assert 'rel="apple-touch-icon"' in page.text
        manifest = client.get("/static/manifest.json").json()
        assert (manifest["name"], manifest["short_name"], manifest["display"]) == (
            "TripSync", "TripSync", "standalone",
        )
        assert manifest["start_url"] == "../" and manifest["scope"] == "../"
        for size in (192, 512):
            icon = next(item for item in manifest["icons"] if item["sizes"] == f"{size}x{size}")
            response = client.get(f"/static/{icon['src']}")
            assert response.headers["content-type"] == "image/png"
            assert response.content[:8] == b"\x89PNG\r\n\x1a\n"
            assert struct.unpack(">II", response.content[16:24]) == (size, size)
        worker = client.get("/service-worker.js")
        assert worker.status_code == 200
        assert "javascript" in worker.headers["content-type"]
        assert worker.headers["service-worker-allowed"] == "/"
        assert worker.headers["cache-control"] == "no-cache"
        assert 'tripsync-shell-v20' in worker.text
        assert "/sample_data/sample_trip.json" in worker.text
        assert "registration.scope" in worker.text
        assert "await fetch(request)" in worker.text
        sample = client.get("/sample_data/sample_trip.json")
        assert sample.status_code == 200
        assert sample.json()["title"] == "Japan Winter Highlights: Tokyo, Mt. Fuji, Kyoto, Osaka & Nara"
    finally:
        client.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_dashboard_icons_have_self_contained_dimensions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    def override_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        client.post("/trips/sample")
        page = client.get("/trips/1")
        assert page.status_code == 200
        assert 'class="icon icon-calendar"' in page.text
        assert 'width="16" height="16" viewBox="0 0 24 24"' in page.text
        assert 'fill="none" stroke="currentColor"' in page.text
        assert 'focusable="false"' in page.text
        css = client.get("/static/styles.css").text
        assert "max-width: 1rem" in css and "flex: 0 0 1rem" in css
    finally:
        client.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_github_pages_app_and_firebase_modular_sdk_are_available():
    repository = Path(__file__).resolve().parent.parent
    page = (repository / "index.html").read_text(encoding="utf-8")
    script = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")
    local = (repository / "static" / "app.js").read_text(encoding="utf-8")
    cloud_agent = (repository / "agents" / "cloud_agent.js").read_text(encoding="utf-8")
    shared = (repository / "static" / "shared.js").read_text(encoding="utf-8")
    config = (repository / "static" / "firebase-config.js").read_text(encoding="utf-8")
    worker = (repository / "service-worker.js").read_text(encoding="utf-8")
    worker_assets = (repository / "static" / "service-worker.js").read_text(encoding="utf-8")

    assert 'data-static-app' in page
    assert 'href="./static/manifest.json"' in page
    assert 'static/cloud-app.js' in page and 'data-static-app' in page
    assert "firebasejs/10.14.1/firebase-app.js" in script
    assert "firebasejs/10.14.1/firebase-database.js" in script
    for operation in ("ref", "onValue", "set", "get", "update", "remove"):
        assert operation in script
    assert 'databaseURL: "https://tripsync-37cbe-default-rtdb.europe-west1.firebasedatabase.app"' in config
    assert 'importScripts("./static/service-worker.js")' in worker

    for feature in (
        "Logistics &amp; Stay", "Navigate &amp; Explore", "Contacts", "Expenses",
        "data-activity-form", "data-expense-form", "data-edit-trip-destinations",
        "data-export-calendar", "data-refresh-weather", "data-trip-lookup",
        "geocoding-api.open-meteo.com", "api.open-meteo.com", "text/calendar",
        "Google Maps", "Waze", "Offline Mode", "Live Sync", "pendingTrips",
        "sendStaticConfirmation", "/api/trips/send-confirmation",
        "No confirmation backend is configured or reachable", "mailto:",
    ):
        assert feature in script or feature in cloud_agent
    assert "../agents/cloud_agent.js" in script
    assert "/agents/cloud_agent.js" in worker_assets
    assert "shared.js" in worker_assets
    assert "validEmail" in shared and "parseEmails" in shared
    for helper in (
        "buildIcsCalendar",
        "expenseTotalsByCategoryCurrency",
        "totalsByCurrency",
        "navigationLinks",
        "directionsLinks",
        "googleRouteUrl",
    ):
        assert helper in shared
    assert "buildIcsCalendar" in script and "expenseTotalsByCategoryCurrency" in script
    assert "navigationLinks" in local
    assert "emailDeliveryConfig" in config
    assert all(category in script for category in (
        "Food", "Transportation", "Accommodation", "Leisure", "Other"
    ))


def test_firebase_rules_require_exact_capability_keys_and_deny_listing():
    repository = Path(__file__).resolve().parent.parent
    rules = (repository / "database.rules.json").read_text(encoding="utf-8")
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")

    assert '"rules":' in rules
    assert '".read": false' in rules and '".write": false' in rules
    assert "$accessKey.matches" in rules
    assert "newData.val() === $accessKey" in rules
    assert 'ref(database, "trips")' not in cloud
    assert 'ref(database, `trips/${' in cloud


def test_readme_sections_and_security_warnings_are_structured():
    repository = Path(__file__).resolve().parent.parent
    readme = (repository / "README.md").read_text(encoding="utf-8")
    stack = readme.split("### Technology stack", 1)[1]
    parity = stack.split("### Local / GitHub Pages feature parity", 1)[0]

    assert parity.lstrip().startswith("| Component | Technology | Purpose |")
    assert readme.index("## Setup, running, and testing") < readme.index(
        "## Behaviour reference"
    )
    assert readme.count("> [!WARNING]") >= 2
    for warning in (
        "no authentication",
        "untrusted network",
        "contain private trip data",
        "Known limitations / failure modes",
        "SMTP may partially accept",
        "scheduler does not catch up",
        "Cache is lost on restart",
        "OpenStreetMap contributors",
        "Nominatim usage policy",
        "one request per second",
    ):
        assert warning in readme


def test_place_autocomplete_preserves_offline_free_text_and_queues_mutations():
    repository = Path(__file__).resolve().parent.parent
    local = (repository / "static" / "app.js").read_text(encoding="utf-8")
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")

    for script in (local, cloud):
        assert "navigator.onLine" in script
        assert "latitude" in script and "longitude" in script
        assert "address" in script
    assert 'if (!navigator.onLine) return;' in local
    assert "tripsync-offline-mutations-v1" in local
    assert "localStorage" in cloud and "pendingTrips" in cloud


def test_mobile_viewport_safe_areas_and_touch_ergonomics_are_present():
    repository = Path(__file__).resolve().parent.parent
    index = (repository / "index.html").read_text(encoding="utf-8")
    template = (repository / "templates" / "index.html").read_text(encoding="utf-8")
    css = (repository / "static" / "styles.css").read_text(encoding="utf-8")
    local = (repository / "static" / "app.js").read_text(encoding="utf-8")
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")

    for page in (index, template):
        assert "viewport-fit=cover" in page
    for rule in (
        "env(safe-area-inset-top",
        "env(safe-area-inset-bottom",
        "overflow-x: hidden",
        "overflow-x: clip",
        "min-width: 0",
        "overflow-wrap: anywhere",
        "min-height: 44px",
        "font-size: 16px",
        "height: 260px",
        "max-height: 240px",
        "grid-template-columns: minmax(0, 1fr)",
    ):
        assert rule in css
    assert 'window.addEventListener("resize"' in local
    assert 'window.addEventListener("resize"' in cloud
    assert "invalidateSize()" in local and "invalidateSize()" in cloud


def test_gps_location_option_and_fallback_are_present_on_all_frontends():
    repository = Path(__file__).resolve().parent.parent
    template = (repository / "templates" / "index.html").read_text(encoding="utf-8")
    local = (repository / "static" / "app.js").read_text(encoding="utf-8")
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")

    assert "Use my current location" in template
    assert "data-use-current-location" in template
    for script in (local, cloud):
        assert "navigator.geolocation.getCurrentPosition" in script
        assert "enableHighAccuracy: true, timeout: 10000, maximumAge: 60000" in script
        assert "📍 Use my current location" in script
        assert "Pinned Location (" in script
        assert "Location access denied" in script
        assert "Locating..." in script
    assert "/api/geo/reverse" in local
    assert "nominatim.openstreetmap.org/reverse" in cloud


def test_daily_route_maps_are_present_on_local_and_static_frontends():
    repository = Path(__file__).resolve().parent.parent
    template = (repository / "templates" / "index.html").read_text(encoding="utf-8")
    local = (repository / "static" / "app.js").read_text(encoding="utf-8")
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")
    index = (repository / "index.html").read_text(encoding="utf-8")

    for page in (template, index):
        assert "leaflet@1.9.4" in page
    for script in (local, cloud):
        assert "fitBounds" in script
        assert "polyline" in script
        assert "setView(points[0], 14)" in script
        assert "Open full route in Google Maps" in script or "Open full route in Google Maps" in template
        assert "route-map-status" in script or "route-map-status" in template
        assert "invalidateSize" in script
    assert "data-daily-route" in template
    assert "data-daily-route" in cloud
    assert "Add locations or GPS pins to see your daily route map." in template
    assert "Add locations or GPS pins to see your daily route map." in cloud


def test_route_maps_force_english_tiles_geocoding_and_directions():
    repository = Path(__file__).resolve().parent.parent
    local = (repository / "static" / "app.js").read_text(encoding="utf-8")
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")
    backend = (repository / "main.py").read_text(encoding="utf-8")
    enrichment = (repository / "agents" / "enrichment_agent.py").read_text(
        encoding="utf-8"
    )

    for script in (local, cloud):
        assert "server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map" in script
        assert "basemaps.cartocdn.com" not in script
        assert "tile.openstreetmap.org" not in script
        assert "Esri" in script and "HERE" in script
    assert '"accept-language": "en"' in cloud
    assert '"accept-language": "en"' in backend
    assert '"accept-language": "en"' in enrichment
    assert '"Accept-Language": "en"' in enrichment
    assert 'hl: "en"' in (repository / "static" / "shared.js").read_text(encoding="utf-8")
    assert '"hl": "en"' in (repository / "travel_links.py").read_text(encoding="utf-8")


def test_static_sample_uses_shared_japan_itinerary():
    repository = Path(__file__).resolve().parent.parent
    sample = __import__("json").loads(
        (repository / "sample_data" / "sample_trip.json").read_text(encoding="utf-8")
    )
    cloud = (repository / "static" / "cloud-app.js").read_text(encoding="utf-8")

    assert sample["title"] == "Japan Winter Highlights: Tokyo, Mt. Fuji, Kyoto, Osaka & Nara"
    assert len(sample["days"]) == 14
    assert sample["countries"] == ["JAPAN"]
    assert sample["currency"] == "JPY" and sample["timezone"] == "Asia/Tokyo"
    assert sample["days"][9]["cities"] == ["Osaka", "Nara"]
    assert all(
        activity["latitude"] is not None and activity["longitude"] is not None
        for day in sample["days"] for activity in day["activities"]
    )
    assert {activity["item_type"] for day in sample["days"] for activity in day["activities"]} >= {
        "transit", "accommodation", "attraction", "dining", "activity", "ticket", "shopping",
    }
    assert "./sample_data/sample_trip.json" in cloud
    assert "Rome to Zurich" not in cloud
