from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

import agents
import main
from agents import weather_demo_mode
from agents.destination_agent import DestinationAgent
from agents.enrichment_agent import _nominatim_cache, enrich_venue
from agents.weather_agent import WeatherAgent
from database import Activity, Base, DayPlan, Trip, initialize_database


@pytest.fixture
def application(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("WEATHER_MODE", "demo")
    engine = create_engine(
        "sqlite:///" + (tmp_path / "agents.db").as_posix(),
        connect_args={"check_same_thread": False},
    )
    initialize_database(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        with sessions() as session:
            yield session

    main.app.dependency_overrides[main.get_db] = override_db
    client = TestClient(main.app)
    yield client, sessions
    client.close()
    main.app.dependency_overrides.clear()
    engine.dispose()


def test_demo_refresh_and_manual_data_are_safe(application):
    client, sessions = application
    url = client.post("/trips/sample", follow_redirects=False).headers["location"]
    with sessions() as session:
        trip = session.scalar(select(Trip))
        day = trip.days[0]
        day_id = day.id
        assert trip.agent_status == "Complete (demo data)"
        assert day.weather_summary.startswith("Demo:")
        assert day.destination_brief.count("•") == 3

    activity_url = f"{url}/days/{day_id}/activities"
    client.post(activity_url, data={
        "time": "12:00", "title": "Cafe", "category": "Restaurant",
        "location": "Cafe", "address": "Verified Address", "phone": "+39 123",
        "notes": "My reservation",
    })
    with sessions() as session:
        activity = session.scalar(select(Activity).where(Activity.title == "Cafe"))
        activity_id = activity.id
        assert activity.address == "Verified Address"
        assert activity.phone == "+39 123"
        assert activity.notes == "My reservation"
        assert activity.enrichment_source == "Demo"
        original_demo_address = activity.enriched_address

    response = client.post(f"{url}/refresh-agents", follow_redirects=False)
    assert response.status_code == 303
    html = client.get(url).text
    assert "Sync live weather &amp; trip data" in html
    assert "illustrative, not real contact details" in html
    assert "tel:+12025550100" not in html
    assert "Verified Address" in html
    with sessions() as session:
        assert session.get(Activity, activity_id).enriched_address == original_demo_address


def test_weather_defaults_to_live_independently_of_demo_enrichment(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.delenv("WEATHER_MODE", raising=False)
    assert agents.demo_mode() is True
    assert weather_demo_mode() is False
    monkeypatch.setenv("WEATHER_MODE", "demo")
    assert weather_demo_mode() is True


def test_weather_country_is_inferred_for_legacy_single_country_day():
    day = DayPlan(
        date=date(2026, 12, 21),
        city="Tel Aviv",
        country="",
        cities_json='[{"name": "Tel Aviv", "country": "ISRAEL"}]',
    )
    assert agents._day_country(day, ["ISRAEL"], [{
        "name": "Tel Aviv", "country": "ISRAEL",
    }]) == "ISRAEL"

    day.cities_json = "[]"
    assert agents._day_country(day, ["ISRAEL"], [{
        "name": "Tel Aviv", "country": "ISRAEL",
    }]) == "ISRAEL"


def test_demo_values_are_not_navigation_or_phone_links(application):
    client, sessions = application
    url = client.post("/trips/sample", follow_redirects=False).headers["location"]
    with sessions() as session:
        day_id = session.scalar(select(Trip)).days[0].id
    client.post(f"{url}/days/{day_id}/activities", data={
        "time": "11:00", "title": "Sample rental", "category": "Rental",
    })
    html = client.get(url).text
    assert "Example Street" in html
    assert "tel:+12025550100" not in html
    assert "Example+Street" not in html


def test_live_providers_and_forecast_horizon(monkeypatch):
    monkeypatch.setenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org")

    def handle(request):
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": [{
                "name": "Rome", "country_code": "IT", "latitude": 41.9, "longitude": 12.5,
            }]})
        if request.url.host == "api.open-meteo.com":
            return httpx.Response(200, json={"daily": {
                "time": ["2030-06-01", "2030-06-02"], "temperature_2m_min": [8, 12],
                "temperature_2m_max": [22, 30], "precipitation_probability_max": [50, 0],
                "wind_speed_10m_max": [40, 10],
            }})
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(200, json={
                "title": "Rome", "extract": "Rome is in Italy. It is historic. Visitors enjoy museums.",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Rome"}},
            })
        if request.url.host == "nominatim.openstreetmap.org":
            return httpx.Response(200, json=[{
                "name": "Hotel Roma", "address": {"house_number": "1", "road": "Via Roma",
                    "city": "Rome", "country": "Italy", "country_code": "it"},
                "extratags": {
                    "phone": "+39 123", "check_in": "15:00",
                    "website": "https://hotel.example.com",
                    "opening_hours": "Mo-Su 24/7",
                    "description": "A centrally located hotel.",
                },
                "osm_type": "node", "osm_id": 42,
            }])
        raise AssertionError(str(request.url))

    _nominatim_cache.clear()
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        weather = WeatherAgent(client, False)
        first = weather.forecast("Rome", "ITALY", date(2030, 6, 1))
        second = weather.forecast("Rome", "ITALY", date(2030, 6, 2))
        assert "rain 50%" in first.summary and "rain jacket" in first.tip
        assert "windproof" in first.tip and "water" in second.tip
        assert "unavailable" in weather.forecast("Rome", "ITALY", date(2031, 1, 1)).summary
        brief = DestinationAgent(client, False).briefing("Rome", "ITALY")
        assert brief.text.count("•") == 3 and brief.source_url.endswith("/Rome")
        venue = enrich_venue(client, "Hotel Roma", "Rome", "ITALY", False)
        assert venue.address.startswith("1 Via Roma")
        assert venue.phone == "+39 123" and venue.checkin == "15:00"
        assert venue.website == "https://hotel.example.com"
        assert venue.hours == "Mo-Su 24/7" and venue.summary == "A centrally located hotel."
        assert venue.confidence == "verified"
        assert venue.source_url.endswith("/node/42")


def test_offline_fallback_and_unverified_venue(monkeypatch):
    monkeypatch.setenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    def offline(request):
        raise httpx.ConnectError("offline", request=request)

    with httpx.Client(transport=httpx.MockTransport(offline)) as client:
        _nominatim_cache.clear()
        weather = WeatherAgent(client, False).forecast("Rome", "ITALY", date(2030, 1, 1))
        brief = DestinationAgent(client, False).briefing("Rome", "ITALY")
        venue = enrich_venue(client, "Hotel", "Rome", "ITALY", False)
        assert weather.fallback and "Offline demo" in weather.summary
        assert brief.fallback and "Offline demo" in brief.text
        assert venue.fallback and venue.source == "Offline demo"

    monkeypatch.setattr("agents.enrichment_agent._nominatim_search", lambda *_: [{
        "name": "Different Hotel", "address": {"country_code": "it", "road": "Via Roma"},
        "extratags": {"phone": "+39 123"},
    }])
    with httpx.Client() as client:
        venue = enrich_venue(client, "Hotel", "Rome", "ITALY", False)
    assert not venue.address and not venue.phone


def test_stale_background_result_does_not_replace_newer_data(application, monkeypatch):
    client, sessions = application
    client.post("/trips/sample")
    with sessions() as session:
        trip = session.scalar(select(Trip))
        trip_id = trip.id
        old_weather = trip.days[0].weather_summary
        trip.agent_generation = 100
        session.commit()

    original = agents.WeatherAgent.forecast
    changed = False

    def supersede(self, city, country, day):
        nonlocal changed
        if not changed:
            changed = True
            with sessions() as session:
                trip = session.get(Trip, trip_id)
                trip.agent_generation = 101
                trip.agent_status = "Newer refresh"
                session.commit()
        return original(self, city, country, day)

    monkeypatch.setattr(agents.WeatherAgent, "forecast", supersede)
    agents.refresh_trip(sessions, trip_id, 100)
    with sessions() as session:
        trip = session.get(Trip, trip_id)
        assert trip.agent_status == "Newer refresh"
        assert trip.days[0].weather_summary == old_weather


def test_refresh_failure_is_visible(application, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "invalid")
    assert agents.demo_mode() is False


def test_optional_llm_cannot_invent_checkin(monkeypatch):
    monkeypatch.setattr("agents.enrichment_agent._nominatim_search", lambda *_: [{
        "name": "Hotel", "address": {"country_code": "it", "road": "Via Roma"},
        "extratags": {"check_in": "Check in after 15:00"},
    }])

    def handle(request):
        assert request.url.host == "api.openai.com"
        return httpx.Response(200, json={"choices": [{"message": {"content": "09:00"}}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        venue = enrich_venue(client, "Hotel", "Rome", "ITALY", False, "test-key")
    assert venue.checkin == "Check in after 15:00"


def test_invalid_provider_payloads_use_offline_fallback():
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[]))) as client:
        assert WeatherAgent(client, False).forecast("Rome", "ITALY", date(2030, 1, 1)).fallback
        assert DestinationAgent(client, False).briefing("Rome", "ITALY").fallback


def test_agent_validation_edges_are_fail_safe(monkeypatch):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))) as client:
        missing_location = WeatherAgent(client, False).forecast(
            "", "ITALY", date(2030, 1, 1)
        )
        unknown_country = WeatherAgent(client, False).forecast(
            "Rome", "NOT A COUNTRY", date(2030, 1, 1)
        )
    assert missing_location.fallback and unknown_country.fallback

    def geocode_then_unverified(request):
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": [{
                "name": "Not Rome", "country_code": "IT",
                "latitude": 41.9, "longitude": 12.5,
            }]})
        raise AssertionError(str(request.url))

    with httpx.Client(transport=httpx.MockTransport(geocode_then_unverified)) as client:
        assert WeatherAgent(client, False).forecast(
            "Rome", "ITALY", date(2030, 1, 1)
        ).fallback

    monkeypatch.setattr(
        "agents.enrichment_agent._nominatim_search",
        lambda *_args: [{"name": 42, "address": {}, "extratags": {}}],
    )
    with httpx.Client() as client:
        missing_city = enrich_venue(client, "Hotel", "", "ITALY", False)
        invalid_match = enrich_venue(client, "Hotel", "Rome", "ITALY", False)
    assert "city and country required" in missing_city.source
    assert "no verified matching venue" in invalid_match.source


def test_destination_rejects_unverifiable_and_unattributed_results():
    payloads = [
        {
            "title": "Rome",
            "extract": "Rome is in France.",
            "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Rome"}},
        },
        {
            "title": "Rome",
            "extract": "Rome is in Italy.",
            "content_urls": {"desktop": {"page": "http://example.org/wiki/Rome"}},
        },
    ]
    for payload in payloads:
        client = httpx.Client(
            transport=httpx.MockTransport(
                lambda request, value=payload: httpx.Response(200, json=value)
            )
        )
        with client:
            assert DestinationAgent(client, False).briefing("Rome", "ITALY").fallback


def test_missing_nominatim_fields_are_not_stringified(monkeypatch):
    monkeypatch.setattr("agents.enrichment_agent._nominatim_search", lambda *_: [{
        "name": "Hotel", "address": {
            "country_code": "it", "house_number": None, "road": "Via Roma",
            "city": None, "country": "Italy",
        }, "extratags": {"phone": None, "check_in": None},
    }])
    with httpx.Client() as client:
        venue = enrich_venue(client, "Hotel", "Rome", "ITALY", False)
    assert venue.address == "Via Roma, Italy"
    assert venue.phone == "" and venue.checkin == ""


def test_forecast_message_explains_live_horizon():
    def handle(request):
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": [{
                "name": "Rome", "country_code": "IT", "latitude": 41.9, "longitude": 12.5,
            }]})
        return httpx.Response(200, json={"daily": {
            "time": ["2030-01-01"], "temperature_2m_min": [8], "temperature_2m_max": [20],
            "precipitation_probability_max": [0], "wind_speed_10m_max": [10],
        }})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = WeatherAgent(client, False).forecast("Rome", "ITALY", date(2030, 1, 17))
    assert "16 days" in result.summary
    assert "closer" in result.tip


def test_status_persistence_failure_does_not_escape_background_task(caplog):
    def unavailable_session():
        raise RuntimeError("database unavailable")
    agents.refresh_trip(unavailable_session, 1, 1)
    assert "database unavailable" in caplog.text


def test_demo_providers_are_deterministic_without_network():
    def unexpected_request(request):
        raise AssertionError(f"Demo mode contacted {request.url}")

    with httpx.Client(transport=httpx.MockTransport(unexpected_request)) as client:
        weather = WeatherAgent(client, True)
        destination = DestinationAgent(client, True)
        day = date(2030, 5, 1)
        assert weather.forecast("Rome", "ITALY", day) == weather.forecast("Rome", "ITALY", day)
        assert destination.briefing("Rome", "ITALY") == destination.briefing("Rome", "ITALY")
        assert enrich_venue(client, "Hotel", "Rome", "ITALY", True) == enrich_venue(
            client, "Hotel", "Rome", "ITALY", True
        )
        venue = enrich_venue(client, "Municipal Pool", "Rome", "ITALY", True)
        assert venue.summary and venue.hours
        assert venue.confidence == "unverified demo"
        assert venue.website == "https://example.invalid/venue"


@pytest.mark.parametrize("failure", ["timeout", "rate_limit"])
def test_provider_failures_are_labelled_and_non_null(failure, monkeypatch):
    monkeypatch.setenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    monkeypatch.setattr("agents.enrichment_agent._last_nominatim_request", 0.0)
    _nominatim_cache.clear()

    def handle(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(429)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        weather = WeatherAgent(client, False).forecast("Rome", "ITALY", date(2030, 1, 1))
        brief = DestinationAgent(client, False).briefing("Rome", "ITALY")
        venue = enrich_venue(client, "Hotel", "Rome", "ITALY", False)
    assert weather.fallback and "Offline demo" in weather.summary
    assert brief.fallback and "Offline demo" in brief.text
    assert venue.fallback and "demo" in venue.source
    assert all(isinstance(value, str) for value in (venue.address, venue.phone, venue.checkin))


def test_unknown_locations_do_not_produce_broken_values(monkeypatch):
    monkeypatch.setenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    monkeypatch.setattr("agents.enrichment_agent._last_nominatim_request", 0.0)
    _nominatim_cache.clear()

    def handle(request):
        if request.url.host == "nominatim.openstreetmap.org":
            return httpx.Response(200, json=[])
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        venue = enrich_venue(client, "Unknown Hotel", "Unknown", "ITALY", False)
        weather = WeatherAgent(client, False).forecast("Unknown", "ITALY", date(2030, 1, 1))
        brief = DestinationAgent(client, False).briefing("Unknown", "ITALY")
    assert (venue.address, venue.phone, venue.checkin) == ("", "", "")
    assert "no matching" in venue.source
    assert weather.fallback and brief.fallback


def test_user_edited_contact_and_confirmation_survive_refresh(application):
    client, sessions = application
    url = client.post("/trips/sample", follow_redirects=False).headers["location"]
    with sessions() as session:
        hotel = session.scalar(select(Activity).where(Activity.location == "Shinjuku Prince Hotel"))
        day_id, activity_id = hotel.day_id, hotel.id
    response = client.post(f"{url}/days/{day_id}/activities/{activity_id}/edit", data={
        "time": "12:00", "title": "My hotel", "category": "Accommodation",
        "location": "Shinjuku Prince Hotel", "address": "My edited address", "phone": "+81 555 123",
        "website": "https://manual.example.com",
        "confirmation_code": "USER-BOOKING", "notes": "My notes",
    }, follow_redirects=False)
    assert response.status_code == 303
    assert client.post(f"{url}/refresh-agents", follow_redirects=False).status_code == 303
    with sessions() as session:
        hotel = session.get(Activity, activity_id)
        assert (hotel.address, hotel.phone, hotel.website, hotel.confirmation_code, hotel.notes) == (
            "My edited address", "+81 555 123", "https://manual.example.com",
            "USER-BOOKING", "My notes",
        )
        assert hotel.enrichment_source in ("Demo", "Offline demo")
        assert hotel.enrichment_confidence == "unverified demo"


def test_item_types_enrich_without_overwriting_manual_fields(application):
    client, sessions = application
    url = client.post("/trips", data={
        "title": "Enriched items", "destination": "Rome", "countries": ["ITALY"],
        "start_date": "2027-06-01", "end_date": "2027-06-01",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(Trip)).days[0].id
    base = f"{url}/days/{day_id}/items"
    for item_type, title in (
        ("destination", "Rome station"),
        ("attraction", "Municipal pool"),
        ("accommodation", "Manual hotel"),
    ):
        values = {
            "time": "10:00", "title": title, "item_type": item_type,
            "location": title,
        }
        if item_type == "accommodation":
            values.update(address="Manual address", phone="+39 555", website="https://user.example")
        assert client.post(base, data=values).status_code == 200
    with sessions() as db:
        items = db.scalars(select(Activity).order_by(Activity.id)).all()
        assert {item.item_type for item in items} == {
            "destination", "attraction", "accommodation"
        }
        assert all(item.enriched_summary for item in items)
        assert all(item.enrichment_hours for item in items)
        assert all(item.enrichment_confidence == "unverified demo" for item in items)
        hotel = next(item for item in items if item.item_type == "accommodation")
        assert (hotel.address, hotel.phone, hotel.website) == (
            "Manual address", "+39 555", "https://user.example"
        )
        assert hotel.enriched_address and hotel.enriched_phone and hotel.enriched_website


def test_live_multi_country_refresh_uses_each_day_location(application, monkeypatch):
    client, sessions = application
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("WEATHER_MODE", "live")
    queries = []
    real_client = httpx.Client

    def handle(request):
        if request.url.host == "geocoding-api.open-meteo.com":
            name, code = request.url.params["name"], request.url.params["countryCode"]
            queries.append((name, code))
            return httpx.Response(200, json={"results": [{
                "name": name, "country_code": code, "latitude": 35, "longitude": 139,
            }]})
        if request.url.host == "api.open-meteo.com":
            low = 5
            return httpx.Response(200, json={"daily": {
                "time": [f"2026-12-{day:02d}" for day in range(1, 15)],
                "temperature_2m_min": [low] * 14, "temperature_2m_max": [low + 10] * 14,
                "precipitation_probability_max": [0] * 14, "wind_speed_10m_max": [10] * 14,
            }})
        if request.url.host == "en.wikipedia.org":
            city = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={
                "title": city, "extract": f"{city} is in Japan. It is historic. Visitors enjoy local culture.",
                "content_urls": {"desktop": {"page": f"https://en.wikipedia.org/wiki/{city}"}},
            })
        raise AssertionError(str(request.url))

    def mock_client(*args, **kwargs):
        return real_client(*args, transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(agents.httpx, "Client", mock_client)
    monkeypatch.setattr("agents.enrichment_agent._nominatim_search", lambda *_: [])
    url = client.post("/trips/sample", follow_redirects=False).headers["location"]
    with sessions() as session:
        trip = session.get(Trip, int(url.rsplit("/", 1)[-1]))
        assert all("5–15°C" in day.weather_summary for day in trip.days)
        assert all("is in Japan" in day.destination_brief for day in trip.days)
    assert set(queries) == {
        ("Tokyo", "JP"), ("Fujikawaguchiko", "JP"), ("Kyoto", "JP"),
        ("Osaka", "JP"),
    }


def test_background_rate_limits_complete_with_safe_fallback(application, monkeypatch):
    client, sessions = application
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("WEATHER_MODE", "live")
    monkeypatch.setenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    monkeypatch.setattr("agents.enrichment_agent._last_nominatim_request", 0.0)
    _nominatim_cache.clear()
    real_client = httpx.Client

    def mock_client(*args, **kwargs):
        return real_client(
            *args, transport=httpx.MockTransport(lambda request: httpx.Response(429)), **kwargs
        )

    monkeypatch.setattr(agents.httpx, "Client", mock_client)
    response = client.post("/trips/sample", follow_redirects=False)
    assert response.status_code == 303
    with sessions() as session:
        trip = session.scalar(select(Trip))
        assert "offline fallback" in trip.agent_status
        for day in trip.days:
            assert day.weather_summary.startswith("Offline demo")
            assert day.destination_brief.startswith("Offline demo")
            for activity in day.activities:
                assert activity.address is not None and activity.phone is not None
                assert activity.confirmation_code is not None


def test_partial_schema_is_upgraded_before_loading_sample(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite:///" + (tmp_path / "partial.db").as_posix(), connect_args={"check_same_thread": False}
    )
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE day_plans (id INTEGER PRIMARY KEY, trip_id INTEGER NOT NULL, date DATE NOT NULL, "
            "city TEXT NOT NULL, country TEXT NOT NULL DEFAULT '', theme TEXT NOT NULL, "
            "weather_summary TEXT NOT NULL, packing_tip TEXT NOT NULL, destination_brief TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE activities (id INTEGER PRIMARY KEY, day_id INTEGER NOT NULL, time TIME NOT NULL, "
            "title TEXT NOT NULL, category TEXT NOT NULL, location TEXT NOT NULL, address TEXT NOT NULL, "
            "phone TEXT NOT NULL, confirmation_code TEXT NOT NULL, notes TEXT NOT NULL, "
            "enriched_address TEXT NOT NULL DEFAULT '', enriched_phone TEXT NOT NULL DEFAULT '', "
            "enriched_checkin TEXT NOT NULL DEFAULT '')"
        )
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO trips (id, title, destination, start_date, end_date, timezone, participants_json) "
            "VALUES (999, 'Existing', 'Rome', '2030-01-01', '2030-01-01', 'Europe/Rome', '[]')"
        )
        connection.exec_driver_sql(
            "INSERT INTO day_plans VALUES (999, 999, '2030-01-01', 'Rome', 'ITALY', '', '', '', '')"
        )
        connection.exec_driver_sql(
            "INSERT INTO activities VALUES (999, 999, '09:00:00', 'Hotel', 'Accommodation', '', "
            "'Existing address', '+39 555', 'EXISTING', '', '', '', '')"
        )
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        with sessions() as session:
            yield session

    monkeypatch.setenv("DEMO_MODE", "true")
    main.app.dependency_overrides[main.get_db] = override_db
    client = TestClient(main.app)
    try:
        with pytest.raises(OperationalError, match="brief_source_url"):
            client.post("/trips/sample", follow_redirects=False)
        client.close()
        monkeypatch.setattr(main, "initialize_database", lambda: initialize_database(engine))
        with TestClient(main.app) as restarted_client:
            assert restarted_client.post("/trips/sample", follow_redirects=False).status_code == 303
        with sessions() as session:
            original_uid = session.get(Activity, 999).calendar_uid
        assert original_uid
        initialize_database(engine)
        with sessions() as session:
            existing = session.get(Activity, 999)
            assert (existing.address, existing.phone, existing.confirmation_code) == (
                "Existing address", "+39 555", "EXISTING",
            )
            assert existing.calendar_uid == original_uid
    finally:
        client.close()
        main.app.dependency_overrides.clear()
        engine.dispose()
