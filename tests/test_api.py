import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from icalendar import Calendar
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import (
    Activity,
    Base,
    Country,
    CountryTimezone,
    DayPlan,
    DigestDispatch,
    Expense,
    Trip,
    initialize_database,
)
from main import app, default_currency, get_db
from travel_links import directions_url, route_directions_url


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        with test_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    test_client = TestClient(app, raise_server_exceptions=True)
    yield test_client, test_session
    test_client.close()
    app.dependency_overrides.clear()
    engine.dispose()


def test_sample_trip_and_activity_crud(client):
    browser, sessions = client
    response = browser.post("/trips/sample", follow_redirects=False)
    assert response.status_code == 303
    trip_url = response.headers["location"]
    page = browser.get(trip_url)
    assert page.status_code == 200
    assert "Japan Winter Highlights: Tokyo, Mt. Fuji, Kyoto, Osaka &amp; Nara" in page.text
    assert "Tokyo" in page.text and "Fujikawaguchiko" in page.text and "Nara" in page.text
    assert "Google Maps" in page.text and "Waze" in page.text
    assert "mailto:traveler1@example.com" in page.text
    assert "tel:+81332051111" in page.text

    with sessions() as db:
        trip = db.scalar(select(Trip))
        assert json.loads(trip.countries_json) == ["JAPAN"]
        assert trip.currency == "JPY"
        assert [day.country for day in trip.days] == ["JAPAN"] * 14
        day_id = trip.days[0].id
    base = f"{trip_url}/days/{day_id}/activities"
    values = {"time": "07:00", "title": "Breakfast", "category": "Activity", "location": "A & B"}
    assert browser.post(base, data=values).status_code == 200
    with sessions() as db:
        activity_id = db.scalar(select(Activity).where(Activity.title == "Breakfast")).id
    page = browser.get(trip_url)
    assert page.text.index("Breakfast") < page.text.index("Arrive at Haneda Airport (HND)")
    assert "A+%26+B" in page.text

    values["title"] = "Coffee stop"
    assert browser.post(f"{base}/{activity_id}/edit", data=values).status_code == 200
    assert "Coffee stop" in browser.get(trip_url).text
    assert browser.post(f"{base}/{activity_id}/delete").status_code == 200
    assert "Coffee stop" not in browser.get(trip_url).text


def test_delete_trip_cascades_related_data_and_redirects_home(client):
    browser, sessions = client
    trip_url = browser.post("/trips/sample", follow_redirects=False).headers["location"]
    trip_id = int(trip_url.rsplit("/", 1)[-1])
    page = browser.get(trip_url)
    assert f'action="{trip_url}/delete"' in page.text
    assert "Delete this trip and all of its days, activities, and expenses?" in page.text
    with sessions() as db:
        db.add(DigestDispatch(
            trip_id=trip_id,
            digest_date=date(2027, 5, 14),
            status="claimed",
        ))
        db.commit()

    response = browser.post(f"{trip_url}/delete", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert browser.get(trip_url).status_code == 404
    assert browser.get(f"/api/trips/{trip_id}/itinerary").status_code == 404
    assert "Japan Winter Highlights" not in browser.get("/").text
    with sessions() as db:
        assert db.get(Trip, trip_id) is None
        assert db.scalars(select(DayPlan)).all() == []
        assert db.scalars(select(Activity)).all() == []
        assert db.scalars(select(Expense)).all() == []
        assert db.scalars(select(DigestDispatch)).all() == []

    assert browser.post(f"{trip_url}/delete", follow_redirects=False).status_code == 404
    assert browser.get(f"{trip_url}/delete").status_code == 405


def test_itinerary_api_and_calendar_export(client):
    browser, _ = client
    trip_url = browser.post("/trips/sample", follow_redirects=False).headers["location"]
    trip_id = trip_url.rsplit("/", 1)[-1]
    response = browser.get(f"/api/trips/{trip_id}/itinerary")
    assert response.status_code == 200
    payload = response.json()
    assert payload["title"] == "Japan Winter Highlights: Tokyo, Mt. Fuji, Kyoto, Osaka & Nara"
    assert [day["country"] for day in payload["days"]] == ["JAPAN"] * 14
    assert payload["currency"] == "JPY" and payload["timezone"] == "Asia/Tokyo"
    hotel = payload["days"][0]["activities"][2]
    assert hotel["phone"] == "+81 3 3205 1111"
    assert "google.com/maps" in hotel["google_maps_url"] and "waze.com" in hotel["waze_url"]
    assert payload["expenses"][0]["amount"] == "5000.00"
    calendar = browser.get(f"{trip_url}/export.ics")
    assert len(Calendar.from_ical(calendar.content).walk("VEVENT")) == 61
    assert browser.get("/api/trips/99999/itinerary").status_code == 404


def test_expenses_group_currencies_and_validate_dates(client):
    browser, sessions = client
    trip_url = browser.post("/trips/sample", follow_redirects=False).headers["location"]
    base = f"{trip_url}/expenses"
    values = {
        "day_date": "2026-12-02", "title": "Coffee", "amount": "5.25",
        "currency": "eur", "category": "Food", "paid_by": "Sam",
    }
    assert browser.post(base, data=values).status_code == 200
    values.update(title="Dollar snack", amount="3.00", currency="USD")
    assert browser.post(base, data=values).status_code == 200
    page = browser.get(trip_url)
    assert "EUR 5.25" in page.text
    assert "USD 3.00" in page.text
    with sessions() as db:
        expense_id = db.scalar(select(Expense).where(Expense.title == "Coffee")).id
    values.update(title="Coffee", currency="EUR", amount="7.50")
    assert browser.post(f"{base}/{expense_id}/edit", data=values).status_code == 200
    assert "EUR 7.50" in browser.get(trip_url).text
    values["day_date"] = "2026-12-15"
    assert browser.post(base, data=values).status_code == 422
    values.update(day_date="2026-12-02", amount="-1")
    assert browser.post(base, data=values).status_code == 422
    assert browser.post(f"{base}/{expense_id}/delete").status_code == 200
    assert "EUR 7.50" not in browser.get(trip_url).text


def test_created_trip_opens_dashboard_and_supports_typed_item_crud(client):
    browser, sessions = client
    response = browser.post("/trips", data={
        "title": "Managed trip",
        "destination": "Rome",
        "countries": ["ITALY"],
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
    }, follow_redirects=False)
    assert response.status_code == 303
    trip_url = response.headers["location"]
    dashboard = browser.get(trip_url).text
    assert 'data-trip-dashboard' in dashboard
    assert "DAY 1" in dashboard and "Destinations" in dashboard
    assert "Attractions" in dashboard and "Accommodations" in dashboard

    with sessions() as db:
        day_id = db.scalar(select(DayPlan.id))
    item_base = f"{trip_url}/days/{day_id}/items"
    items = [
        {
            "time": "09:00", "title": "Termini", "item_type": "destination",
            "category": "Transportation", "location": "Roma Termini",
            "projected_amount": "5.00", "projected_currency": "EUR",
        },
        {
            "time": "11:00", "title": "Municipal pool", "item_type": "attraction",
            "category": "Activity", "location": "Municipal Pool",
            "projected_amount": "12.00", "projected_currency": "EUR",
        },
        {
            "time": "16:00", "title": "Hotel Roma", "item_type": "accommodation",
            "category": "Accommodation", "location": "Hotel Roma",
            "check_in_date": "2027-06-01", "check_out_date": "2027-06-02",
            "projected_amount": "200.00", "projected_currency": "EUR",
        },
    ]
    for item in items:
        assert browser.post(item_base, data=item).status_code == 200
    with sessions() as db:
        saved = db.scalars(select(Activity).order_by(Activity.sort_order)).all()
        assert [item.item_type for item in saved] == [
            "destination", "attraction", "accommodation"
        ]
        assert [item.projected_amount for item in saved] == [
            Decimal("5.00"), Decimal("12.00"), Decimal("200.00")
        ]
        attraction_id = saved[1].id
        hotel_id = saved[2].id

    page = browser.get(trip_url).text
    assert "Projected item total: EUR 217.00" in page
    assert "Projected Attraction" in page and "EUR 12.00" in page
    assert "Projected Accommodation" in page and "EUR 200.00" in page
    assert "Google directions" in page and "Waze directions" in page

    edit = dict(items[1])
    edit.update(title="Pool and spa", projected_amount="18.50")
    assert browser.post(f"{item_base}/{attraction_id}/edit", data=edit).status_code == 200
    assert browser.post(
        f"{item_base}/{hotel_id}/move", data={"direction": "up"}
    ).status_code == 200
    with sessions() as db:
        ordered = db.scalars(select(Activity).order_by(Activity.sort_order)).all()
        assert ordered[1].id == hotel_id and ordered[2].id == attraction_id
        assert db.get(Activity, attraction_id).projected_amount == Decimal("18.50")
    assert browser.post(f"{item_base}/{hotel_id}/delete").status_code == 200
    with sessions() as db:
        assert db.get(Activity, hotel_id) is None


def test_projected_rollups_reject_invalid_accommodation_dates(client):
    browser, sessions = client
    trip_url = browser.post("/trips", data={
        "title": "Date checks",
        "destination": "Rome",
        "countries": ["ITALY"],
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(DayPlan.id))
    base = f"{trip_url}/days/{day_id}/items"
    response = browser.post(base, data={
        "time": "15:00", "title": "Hotel", "item_type": "accommodation",
        "check_in_date": "2027-06-02", "check_out_date": "2027-06-01",
    })
    assert response.status_code == 422
    response = browser.post(base, data={
        "time": "15:00", "title": "Hotel", "item_type": "accommodation",
        "check_in_date": "2027-05-31", "check_out_date": "2027-06-01",
    })
    assert response.status_code == 422


def test_day_supports_ordered_multiple_cities_and_item_city_tags(client):
    browser, sessions = client
    trip_cities = [
        {
            "name": "Tokyo", "region": "", "country": "JAPAN",
            "country_code": "JP", "label": "Tokyo, JAPAN",
        },
        {
            "name": "Osaka", "region": "", "country": "JAPAN",
            "country_code": "JP", "label": "Osaka, JAPAN",
        },
    ]
    trip_url = browser.post("/trips", data={
        "title": "Two-city day",
        "countries": ["JAPAN"],
        "cities": [json.dumps(city) for city in trip_cities],
        "start_date": "2027-06-01",
        "end_date": "2027-06-01",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day = db.scalar(select(DayPlan))
        day_id = day.id
        assert [city["name"] for city in json.loads(day.cities_json)] == ["Tokyo"]

    response = browser.post(f"{trip_url}/days/{day_id}/edit", data={
        "cities": [json.dumps(trip_cities[0]), json.dumps(trip_cities[1])],
        "country": "JAPAN",
    }, follow_redirects=False)
    assert response.status_code == 303
    with sessions() as db:
        day = db.get(DayPlan, day_id)
        assert [city["name"] for city in json.loads(day.cities_json)] == ["Tokyo", "Osaka"]
        assert day.city == "Tokyo"
    assert browser.post(f"{trip_url}/days/{day_id}/edit", data={
        "theme": "Capital to port day",
        "cities": [json.dumps(trip_cities[0]), json.dumps(trip_cities[1])],
        "country": "JAPAN",
    }).status_code == 200
    page = browser.get(trip_url).text
    assert "<h3>Capital to port day</h3>" in page
    assert "Tokyo → Osaka · 2 cities" in page
    itinerary = browser.get(f"/api/trips/{trip_url.rsplit('/', 1)[-1]}/itinerary").json()
    assert itinerary["days"][0]["name"] == "Capital to port day"

    assert browser.post(f"{trip_url}/days/{day_id}/items", data={
        "title": "Shinkansen", "item_type": "transit", "city_tag": "Osaka",
    }).status_code == 200
    with sessions() as db:
        item = db.scalar(select(Activity))
        assert item.city_tag == "Osaka"
    assert "city-indicator\">Osaka" in browser.get(trip_url).text

    assert browser.post(f"{trip_url}/days/{day_id}/edit", data={
        "cities": [json.dumps(trip_cities[1])], "country": "JAPAN",
    }).status_code == 200
    with sessions() as db:
        assert [city["name"] for city in json.loads(db.get(DayPlan, day_id).cities_json)] == ["Osaka"]
        assert db.scalar(select(Activity)).city_tag == "Osaka"
    assert browser.post(f"{trip_url}/days/{day_id}/edit", data={
        "cities": [json.dumps(trip_cities[0])], "country": "JAPAN",
    }).status_code == 200
    with sessions() as db:
        assert db.scalar(select(Activity)).city_tag == ""


def test_sparse_item_defaults_and_optional_website_normalization(client):
    browser, sessions = client
    trip_url = browser.post("/trips", data={
        "title": "Sparse entry",
        "countries": ["JAPAN"],
        "destination": "Tokyo",
        "start_date": "2027-06-01",
        "end_date": "2027-06-01",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(DayPlan.id))
    base = f"{trip_url}/days/{day_id}/items"
    response = browser.post(base, data={
        "title": "Evening promenade walk",
        "item_type": "activity",
        "website": "https://",
    }, follow_redirects=False)
    assert response.status_code == 303
    with sessions() as db:
        item = db.scalar(select(Activity))
        assert item.title == "Evening promenade walk"
        assert item.category == "Leisure"
        assert item.website == "" and item.phone == ""
        assert item.confirmation_code == ""
        assert item.check_in_date is None and item.check_out_date is None
        assert item.is_timed is False
        assert item.time.isoformat() == "00:00:00"

    response = browser.post(base, data={
        "title": "Restaurant", "item_type": "dining",
        "website": "example.com",
    }, follow_redirects=False)
    assert response.status_code == 303
    with sessions() as db:
        restaurant = db.scalar(
            select(Activity).where(Activity.title == "Restaurant")
        )
        assert restaurant.website == "https://example.com"
        assert restaurant.category == "Food"


@pytest.mark.parametrize(("payload", "field", "message"), [
    ({"website": "not a valid website"}, "website", "valid website URL"),
    ({"projected_amount": "-1"}, "projected_amount", "0 or greater"),
    ({
        "item_type": "accommodation",
        "check_in_date": "2027-06-02",
        "check_out_date": "2027-06-01",
    }, "check_out_date", "on or after"),
    ({"time": "25:90"}, "time", "valid time"),
])
def test_item_validation_errors_are_structured_and_preserve_inputs(
    client, payload, field, message
):
    browser, sessions = client
    trip_url = browser.post("/trips", data={
        "title": "Validation",
        "countries": ["ITALY"],
        "destination": "Rome",
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(DayPlan.id))
    values = {"title": "A partially entered item", **payload}
    response = browser.post(
        f"{trip_url}/days/{day_id}/items", data=values,
        headers={"accept": "application/json"},
    )
    assert response.status_code == 422
    error = next(item for item in response.json()["errors"] if item["field"] == field)
    assert message in error["message"]
    with sessions() as db:
        assert db.scalar(select(Activity)) is None


def test_navigation_directions_are_encoded_and_provider_specific():
    google = directions_url("Roma Termini", "Vatican Museums, Rome", "google")
    waze = directions_url("Roma Termini", "Vatican Museums, Rome", "waze")
    assert google.startswith("https://www.google.com/maps/dir/?")
    assert "origin=Roma+Termini" in google and "destination=Vatican+Museums%2C+Rome" in google
    assert "from=Roma+Termini" in waze and "to=Vatican+Museums%2C+Rome" in waze
    assert directions_url("", "Rome", "google") == ""


def test_multi_stop_route_url_and_empty_or_single_route_handling():
    assert route_directions_url([]) == ""
    assert route_directions_url(["41.9,12.5"]) == ""
    url = route_directions_url([
        "41.9000,12.5000",
        "41.9022,12.5030",
        "41.9060,12.5100",
    ])
    assert url.startswith("https://www.google.com/maps/dir/?api=1")
    assert "origin=41.9000%2C12.5000" in url
    assert "destination=41.9060%2C12.5100" in url
    assert "waypoints=41.9022%2C12.5030" in url
    assert "travelmode=walking" in url
    assert "hl=en" in url


def test_daily_route_stops_are_chronological_with_manual_order_ties(client):
    browser, sessions = client
    trip_url = browser.post("/trips", data={
        "title": "Mapped day", "destination": "Rome", "countries": ["ITALY"],
        "start_date": "2027-06-01", "end_date": "2027-06-01",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(DayPlan.id))
    endpoint = f"{trip_url}/days/{day_id}/items"
    for title, time_value, lat, lon in (
        ("Lunch", "12:00", "41.90", "12.50"),
        ("Hotel", "09:00", "41.80", "12.40"),
        ("Museum", "09:00", "41.85", "12.45"),
    ):
        assert browser.post(endpoint, data={
            "title": title, "time": time_value, "location": title,
            "latitude": lat, "longitude": lon,
        }).status_code == 200
    page = browser.get(trip_url).text
    route_start = page.index("data-daily-route")
    route_html = page[route_start:page.index("</section>", route_start)]
    assert route_html.index("Hotel") < route_html.index("Museum") < route_html.index("Lunch")
    assert "Open full route in Google Maps" in route_html
    assert "data-route-map" in route_html


def test_create_trip_validation_and_resource_ownership(client):
    browser, sessions = client
    values = {
        "title": "<script>alert(1)</script>", "destination": "Paris",
        "start_date": "2027-06-01", "end_date": "2027-06-02",
        "timezone": "Europe/Paris", "participants": "alex@example.com", "countries": ["FRANCE"],
    }
    response = browser.post("/trips", data=values, follow_redirects=False)
    assert response.status_code == 303
    trip_url = response.headers["location"]
    page = browser.get(trip_url)
    assert "&lt;script&gt;" in page.text
    assert "<script>alert(1)</script>" not in page.text
    with sessions() as db:
        first_trip = db.scalar(select(Trip))
        assert len(first_trip.days) == 2
        day_id = first_trip.days[0].id
    second_url = browser.post("/trips/sample", follow_redirects=False).headers["location"]
    activity_values = {"time": "10:00", "title": "Wrong trip", "category": "Activity"}
    assert browser.post(f"{second_url}/days/{day_id}/activities", data=activity_values).status_code == 404
    values["end_date"] = "2027-05-31"
    assert browser.post("/trips", data=values).status_code == 422
    values.update(end_date="2027-06-02", participants="not-an-email")
    assert browser.post("/trips", data=values).status_code == 422
    activity_values["category"] = "Invalid"
    assert browser.post(f"{trip_url}/days/{day_id}/activities", data=activity_values).status_code == 422


def test_destination_search_filters_by_country_and_returns_timezones(client, monkeypatch):
    browser, _ = client
    requested = {}

    async def fake_get(_self, url, *, params):
        requested.update(url=url, params=params)
        return httpx.Response(200, request=httpx.Request("GET", url), json={"results": [
            {"name": "London", "admin1": "Ohio", "country": "United States", "timezone": "America/New_York"},
            {"name": "London", "admin1": "Arkansas", "country": "United States", "timezone": "America/Chicago"},
            {"name": "Incomplete", "country": "United States"},
        ]})

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    response = browser.get("/destinations", params={"q": "London", "country": "US"})
    assert response.status_code == 200
    assert requested["params"]["countryCode"] == "US"
    assert response.json() == [
        {
            "name": "London", "region": "Ohio", "country": "United States",
            "country_code": "US", "label": "London, Ohio, United States",
            "timezone": "America/New_York",
        },
        {
            "name": "London", "region": "Arkansas", "country": "United States",
            "country_code": "US", "label": "London, Arkansas, United States",
            "timezone": "America/Chicago",
        },
    ]
    assert browser.get("/destinations", params={"q": "a"}).status_code == 422
    assert browser.get("/destinations", params={"q": "Rome", "country": "ZZ"}).status_code == 422


def test_city_search_is_deduplicated_across_country_filters(client, monkeypatch):
    browser, sessions = client

    async def fake_get(_self, url, *, params):
        code = params["countryCode"]
        return httpx.Response(200, request=httpx.Request("GET", url), json={"results": [
            {
                "name": "London", "admin1": "Central", "country": (
                    "United States" if code == "US" else "Canada"
                ), "country_code": code, "timezone": (
                    "America/New_York" if code == "US" else "America/Toronto"
                ),
            },
            {
                "name": "London", "admin1": "Central", "country": (
                    "United States" if code == "US" else "Canada"
                ), "country_code": code, "timezone": (
                    "America/New_York" if code == "US" else "America/Toronto"
                ),
            },
        ]})

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    results = browser.get(
        "/destinations",
        params=[("q", "London"), ("country", "US"), ("country", "CA")],
    ).json()
    assert len(results) == 2
    assert {item["country_code"] for item in results} == {"US", "CA"}
    assert {item["label"] for item in results} == {
        "London, Central, United States", "London, Central, Canada"
    }

    cities = [json.dumps(item) for item in results]
    response = browser.post("/trips", data={
        "title": "Two Londons",
        "countries": ["UNITED STATES", "CANADA"],
        "cities": cities + [cities[0]],
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
    }, follow_redirects=False)
    assert response.status_code == 303
    with sessions() as db:
        trip = db.scalar(select(Trip))
        assert len(json.loads(trip.cities_json)) == 2
        assert trip.destination == "London · London"
        assert {city["country_code"] for city in json.loads(trip.cities_json)} == {"US", "CA"}


def test_timezone_is_derived_without_manual_field(client):
    browser, sessions = client
    home = browser.get("/").text
    assert 'data-country-picker' in home and 'data-city-picker' in home
    assert 'name="timezone"' not in home
    assert 'multiple required' not in home

    japan = browser.get(
        "/api/timezones", params={"countries": "JAPAN"}
    ).json()
    assert japan == {
        "primary": "Asia/Tokyo",
        "timezones": ["Asia/Tokyo"],
        "countries": ["JAPAN"],
        "currency": "JPY",
        "fallback": "Etc/UTC is used only when IANA has no country-specific entry.",
    }
    multiple = browser.get(
        "/api/timezones", params={"countries": ["JAPAN", "UNITED STATES"]}
    ).json()
    assert multiple["primary"] == "Asia/Tokyo"
    assert "America/New_York" in multiple["timezones"]
    assert len(multiple["timezones"]) == len(set(multiple["timezones"]))

    response = browser.post("/trips", data={
        "title": "Automatic zones",
        "destination": "Tokyo",
        "countries": ["JAPAN"],
        "start_date": "2027-06-01",
        "end_date": "2027-06-01",
        "timezone": "Not/Selected-By-A-User",
    }, follow_redirects=False)
    assert response.status_code == 303
    with sessions() as db:
        trip = db.scalar(select(Trip))
        assert trip.timezone == "Asia/Tokyo"
        assert json.loads(trip.timezones_json) == ["Asia/Tokyo"]
        itinerary = browser.get(f"/api/trips/{trip.id}/itinerary").json()
        assert itinerary["timezone"] == "Asia/Tokyo"
        assert itinerary["timezones"] == ["Asia/Tokyo"]


def test_removing_country_clears_its_selected_cities(client):
    browser, sessions = client
    cities = [
        {
            "name": "Rome", "region": "Lazio", "country": "ITALY",
            "country_code": "IT", "label": "Rome, Lazio, ITALY",
        },
        {
            "name": "Zurich", "region": "Zurich", "country": "SWITZERLAND",
            "country_code": "CH", "label": "Zurich, SWITZERLAND",
        },
    ]
    trip_url = browser.post("/trips", data={
        "title": "Cross-border",
        "countries": ["ITALY", "SWITZERLAND"],
        "cities": [json.dumps(city) for city in cities],
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
    }, follow_redirects=False).headers["location"]
    assert browser.post(
        trip_url + "/countries", data={"countries": ["ITALY"]}
    ).status_code == 200
    with sessions() as db:
        trip = db.scalar(select(Trip))
        assert json.loads(trip.cities_json) == [cities[0]]
        assert trip.destination == "Rome"
        assert trip.timezone == "Europe/Rome"
        assert json.loads(trip.timezones_json) == ["Europe/Rome"]


def test_destination_search_failure_and_manual_timezone_is_ignored(client, monkeypatch):
    browser, sessions = client

    async def failed_get(_self, url, *, params):
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(httpx.AsyncClient, "get", failed_get)
    assert browser.get("/destinations", params={"q": "Rome"}).status_code == 503
    values = {
        "title": "Manual trip", "destination": "Rome", "start_date": "2027-06-01",
        "end_date": "2027-06-01", "timezone": "Europe/Rome", "countries": ["ITALY"],
    }
    response = browser.post("/trips", data=values, follow_redirects=False)
    assert response.status_code == 303
    with sessions() as db:
        assert db.scalar(select(Trip)).timezone == "Europe/Rome"
    values["timezone"] = "not-a-timezone"
    assert browser.post("/trips", data=values).status_code == 200


def test_multi_country_creation_and_editing(client):
    browser, sessions = client
    assert browser.get("/api/countries").json() == []
    assert {"code": "JP", "name": "JAPAN"} in browser.get(
        "/api/countries", params={"q": "jap"}
    ).json()
    assert {"code": "JM", "name": "JAMAICA"} in browser.get(
        "/api/countries", params={"q": "maica"}
    ).json()
    assert {"code": "KR", "name": "SOUTH KOREA"} in browser.get(
        "/api/countries", params={"q": "KOREA"}
    ).json()
    values = {
        "title": "East Asia", "destination": "Tokyo", "start_date": "2027-06-01",
        "end_date": "2027-06-02", "timezone": "Asia/Tokyo",
        "countries": ["japan", "south korea"],
    }
    trip_url = browser.post("/trips", data=values, follow_redirects=False).headers["location"]
    with sessions() as db:
        trip = db.scalar(select(Trip))
        assert json.loads(trip.countries_json) == ["JAPAN", "SOUTH KOREA"]
        assert trip.destination == "Tokyo"
        day_id = trip.days[0].id
        assert trip.days[0].country == ""
    day_url = f"{trip_url}/days/{day_id}/edit"
    assert browser.post(day_url, data={"city": "Seoul", "country": "SOUTH KOREA"}).status_code == 200
    assert "Seoul" in browser.get(trip_url).text
    assert browser.post(day_url, data={"city": "Seoul", "country": "FRANCE"}).status_code == 422
    assert browser.post(f"{trip_url}/countries", data={"countries": ["JAPAN"]}).status_code == 200
    assert browser.post(f"{trip_url}/countries", data={"countries": ["JAPAN", "SOUTH KOREA", "ITALY"]}).status_code == 200
    with sessions() as db:
        assert db.get(DayPlan, day_id).country == ""
    for invalid in ([], ["NOT A COUNTRY"]):
        values["countries"] = invalid
        assert browser.post("/trips", data=values).status_code == 422

    with sessions() as db:
        country_names = db.scalars(select(Country.name)).all()
        normalized_names = db.scalars(select(Country.normalized_name)).all()
        assert len(country_names) == len(set(country_names)) >= 249
        assert len(normalized_names) == len(set(normalized_names))
        assert db.query(CountryTimezone).count() > 0


def test_existing_sqlite_schema_upgrades_without_losing_trips(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE trips (id INTEGER PRIMARY KEY, title TEXT NOT NULL, destination TEXT NOT NULL, "
            "start_date DATE NOT NULL, end_date DATE NOT NULL, timezone TEXT NOT NULL, participants_json TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE day_plans (id INTEGER PRIMARY KEY, trip_id INTEGER NOT NULL, date DATE NOT NULL, "
            "city TEXT NOT NULL, theme TEXT NOT NULL, weather_summary TEXT NOT NULL, "
            "packing_tip TEXT NOT NULL, destination_brief TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO trips VALUES (1, 'Old trip', 'Rome, Italy', '2027-05-14', '2027-05-14', 'Europe/Rome', '[]')"
        )
        connection.exec_driver_sql("INSERT INTO day_plans VALUES (1, 1, '2027-05-14', 'Rome', '', '', '', '')")
    initialize_database(engine)
    initialize_database(engine)
    with sessionmaker(bind=engine)() as db:
        trip = db.get(Trip, 1)
        assert trip.destination == "Rome, Italy"
        assert json.loads(trip.countries_json) == []
        assert trip.days[0].city == "Rome"
        assert trip.days[0].country == ""
        assert trip.agent_generation == 0
        assert trip.agent_status == "Not yet run"
        assert trip.days[0].brief_source_url == ""
    engine.dispose()


def test_country_currency_defaults_and_manual_override_are_preserved(client):
    browser, sessions = client
    for country, destination, expected in (
        ("JAPAN", "Tokyo", "JPY"),
        ("ITALY", "Rome", "EUR"),
    ):
        response = browser.post("/trips", data={
            "title": f"{country} default", "destination": destination,
            "countries": [country], "start_date": "2027-06-01",
            "end_date": "2027-06-01",
        }, follow_redirects=False)
        assert response.status_code == 303
        trip_id = int(response.headers["location"].rsplit("/", 1)[-1])
        with sessions() as db:
            trip = db.get(Trip, trip_id)
            assert trip.currency == expected
            assert trip.currency_customized is False

    custom = browser.post("/trips", data={
        "title": "Custom currency", "destination": "Tokyo",
        "countries": ["JAPAN"], "currency": "USD", "currency_manual": "true",
        "start_date": "2027-06-01", "end_date": "2027-06-01",
    }, follow_redirects=False)
    custom_url = custom.headers["location"]
    rome = {
        "name": "Rome", "region": "Lazio", "country": "ITALY",
        "country_code": "IT", "label": "Rome, Lazio, ITALY",
    }
    assert browser.post(custom_url + "/destinations", data={
        "countries": ["ITALY"], "cities": [json.dumps(rome)],
        "currency": "USD", "currency_manual": "true",
    }).status_code == 200
    with sessions() as db:
        trip = db.get(Trip, int(custom_url.rsplit("/", 1)[-1]))
        assert trip.currency == "USD"
        assert trip.currency_customized is True
        assert trip.timezone == "Europe/Rome"


def test_dashboard_destination_edit_cleans_orphaned_cities(client):
    browser, sessions = client
    cities = [
        {"name": "Rome", "region": "Lazio", "country": "ITALY",
         "country_code": "IT", "label": "Rome, Lazio, ITALY"},
        {"name": "Zurich", "region": "Zurich", "country": "SWITZERLAND",
         "country_code": "CH", "label": "Zurich, Zurich, SWITZERLAND"},
    ]
    trip_url = browser.post("/trips", data={
        "title": "Dashboard destinations",
        "countries": ["ITALY", "SWITZERLAND"],
        "cities": [json.dumps(city) for city in cities],
        "start_date": "2027-06-01", "end_date": "2027-06-01",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(DayPlan)).id
    browser.post(f"{trip_url}/days/{day_id}/edit", data={
        "cities": [json.dumps(cities[1])], "country": "SWITZERLAND",
    })
    response = browser.post(f"{trip_url}/destinations", data={
        "countries": ["ITALY"], "cities": [json.dumps(cities[0])],
    })
    assert response.status_code == 200
    with sessions() as db:
        trip = db.scalar(select(Trip))
        day = db.get(DayPlan, day_id)
        assert json.loads(trip.cities_json) == [cities[0]]
        assert json.loads(day.cities_json) == []
        assert day.country == "" and day.city == ""
        assert trip.timezone == "Europe/Rome"
        assert trip.currency == "EUR"


def test_place_search_returns_branch_and_coordinates(client, monkeypatch):
    browser, sessions = client
    requested = {}

    async def fake_get(_self, url, *, params):
        requested.update(url=url, params=params)
        return httpx.Response(200, request=httpx.Request("GET", url), json=[{
            "name": "McDonald's Shibuya",
            "display_name": "McDonald's Shibuya, 1 Dogenzaka, Shibuya, Tokyo, Japan",
            "lat": "35.6595", "lon": "139.7004",
            "namedetails": {"name": "McDonald's Shibuya"},
        }])

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    payload = browser.get("/api/places", params={
        "q": "McDonald's", "city": "Tokyo", "country": "JP",
    })
    assert payload.status_code == 200
    assert requested["params"]["countrycodes"] == "jp"
    assert payload.json() == [{
        "place_name": "McDonald's Shibuya",
        "location": "McDonald's Shibuya",
        "address": "McDonald's Shibuya, 1 Dogenzaka, Shibuya, Tokyo, Japan",
        "lat": 35.6595,
        "lon": 139.7004,
    }]

    trip_url = browser.post("/trips", data={
        "title": "Place trip", "destination": "Tokyo", "countries": ["JAPAN"],
        "start_date": "2027-06-01", "end_date": "2027-06-01",
    }, follow_redirects=False).headers["location"]
    with sessions() as db:
        day_id = db.scalar(select(DayPlan)).id
    response = browser.post(f"{trip_url}/days/{day_id}/items", data={
        "title": "Dinner", "location": "McDonald's Shibuya",
        "address": "McDonald's Shibuya, 1 Dogenzaka, Shibuya, Tokyo, Japan",
        "latitude": "35.6595", "longitude": "139.7004",
    })
    assert response.status_code == 200
    with sessions() as db:
        activity = db.scalar(select(Activity))
        assert activity.projected_currency == "JPY"
        assert activity.latitude == 35.6595


def test_reverse_geocoding_endpoint_and_unavailable_fallback(client, monkeypatch):
    browser, _ = client
    requested = {}

    async def fake_get(_self, url, *, params):
        requested.update(url=url, params=params)
        return httpx.Response(200, request=httpx.Request("GET", url), json={
            "name": "Dizengoff Center",
            "display_name": "Dizengoff Center, 50 Dizengoff Street, Tel Aviv, Israel",
            "address": {"amenity": "Dizengoff Center"},
            "namedetails": {"name": "Dizengoff Center"},
        })

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    response = browser.get(
        "/api/geo/reverse", params={"lat": 32.0753, "lon": 34.7748}
    )
    assert response.status_code == 200
    assert requested["params"] == {
        "lat": 32.0753, "lon": 34.7748, "format": "jsonv2",
        "addressdetails": 1, "namedetails": 1, "accept-language": "en",
    }
    assert response.json() == {
        "place_name": "Dizengoff Center",
        "location": "Dizengoff Center",
        "address": "Dizengoff Center, 50 Dizengoff Street, Tel Aviv, Israel",
        "lat": 32.0753,
        "lon": 34.7748,
    }
    assert browser.get(
        "/api/geo/reverse", params={"lat": 91, "lon": 34.7}
    ).status_code == 422

    async def failed_get(_self, url, *, params):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.AsyncClient, "get", failed_get)
    failure = browser.get(
        "/api/geo/reverse", params={"lat": 32.0753, "lon": 34.7748}
    )
    assert failure.status_code == 503
    assert failure.json()["detail"] == "Address lookup is unavailable"


def test_search_provider_invalid_payloads_are_not_stringified(client, monkeypatch):
    browser, _sessions = client

    async def invalid_places(_self, url, *, params):
        return httpx.Response(200, request=httpx.Request("GET", url), json={"results": []})

    monkeypatch.setattr(httpx.AsyncClient, "get", invalid_places)
    assert browser.get(
        "/api/places", params={"q": "Hotel", "country": "ZZ"}
    ).status_code == 422
    invalid_places_response = browser.get(
        "/api/places", params={"q": "Hotel", "country": "JP"}
    )
    assert invalid_places_response.status_code == 503

    async def invalid_destination(_self, url, *, params):
        return httpx.Response(200, request=httpx.Request("GET", url), json={"results": {}})

    monkeypatch.setattr(httpx.AsyncClient, "get", invalid_destination)
    assert browser.get("/destinations", params={"q": "Tokyo"}).status_code == 503

    async def invalid_reverse(_self, url, *, params):
        return httpx.Response(200, request=httpx.Request("GET", url), json=[])

    monkeypatch.setattr(httpx.AsyncClient, "get", invalid_reverse)
    assert browser.get(
        "/api/geo/reverse", params={"lat": 35.0, "lon": 139.0}
    ).status_code == 503


def test_currency_fallback_and_cloud_agent_asset(client):
    browser, _sessions = client
    assert default_currency([]) == "EUR"
    assert browser.get("/agents/cloud_agent.js").status_code == 200
