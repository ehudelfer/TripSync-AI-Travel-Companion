import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import main
from database import Activity, DayPlan, Expense, Trip, initialize_database


@pytest.fixture
def phase1(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    database = create_engine(
        "sqlite:///" + (tmp_path / "phase1.db").as_posix(),
        connect_args={"check_same_thread": False},
    )
    sessions = sessionmaker(bind=database, expire_on_commit=False)

    def override_db():
        with sessions() as session:
            yield session

    monkeypatch.setattr(main, "initialize_database", lambda: initialize_database(database))
    main.app.dependency_overrides[main.get_db] = override_db
    with TestClient(main.app) as client:
        yield client, sessions, database
    main.app.dependency_overrides.clear()
    database.dispose()


@pytest.fixture
def trip_data():
    return {
        "title": "Asia", "destination": "Tokyo", "start_date": "2027-06-01",
        "end_date": "2027-06-02", "timezone": "Asia/Tokyo",
        "countries": ["JAPAN", "SOUTH KOREA"],
        "participants": "  alex@example.com , sam@example.org  ",
    }


def create_trip(client, data):
    response = client.post("/trips", data=data, follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.headers["location"]


def test_sample_trip(phase1):
    client, sessions, _ = phase1
    response = client.post("/trips/sample", follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert page.text.count('class="day-card"') == 14
    assert "Tokyo" in page.text and "Fujikawaguchiko" in page.text and "Nara" in page.text
    assert 'href="tel:+81332051111"' in page.text
    assert "mailto:traveler1@example.com" in page.text
    assert "https://www.google.com/maps/search/" in page.text and "https://waze.com/ul?" in page.text
    with sessions() as session:
        trip = session.scalar(select(Trip))
        assert json.loads(trip.countries_json) == ["JAPAN"]
        assert trip.currency == "JPY" and trip.timezone == "Asia/Tokyo"
        assert [day.country for day in trip.days] == ["JAPAN"] * 14
        assert [city["name"] for city in json.loads(trip.days[9].cities_json)] == ["Osaka", "Nara"]


def test_countries_autocomplete_and_validation(phase1, trip_data):
    client, sessions, _ = phase1
    assert client.get("/api/countries").json() == []
    assert client.get("/api/countries", params={"q": "ja"}).json() == client.get(
        "/api/countries", params={"q": "JA"}
    ).json()
    names = {country["name"] for country in client.get("/api/countries", params={"q": "ja"}).json()}
    assert "JAPAN" in names and "JAMAICA" in names
    assert "FRANCE" not in names
    create_trip(client, trip_data)
    with sessions() as session:
        trip = session.scalar(select(Trip))
        assert json.loads(trip.countries_json) == ["JAPAN", "SOUTH KOREA"]
        assert json.loads(trip.participants_json) == ["alex@example.com", "sam@example.org"]
    for countries in ([], ["NOT A COUNTRY"]):
        assert client.post("/trips", data={**trip_data, "countries": countries}).status_code == 422
    client.post("/trips", data={**trip_data, "countries": ["JAPAN", "japan"]})
    with sessions() as session:
        trips = session.scalars(select(Trip).order_by(Trip.id)).all()
        assert json.loads(trips[-1].countries_json) == ["JAPAN"]


@pytest.mark.parametrize(("end", "days"), [
    ("2027-06-01", 1), ("2027-06-04", 4), ("2028-05-31", 366),
])
def test_trip_day_boundaries(phase1, trip_data, end, days):
    client, sessions, _ = phase1
    url = create_trip(client, {**trip_data, "end_date": end})
    assert client.get(url).text.count('class="day-card"') == days
    with sessions() as session:
        assert len(session.scalars(select(DayPlan)).all()) == days


def test_invalid_date_and_emails(phase1, trip_data):
    client, _, _ = phase1
    response = client.post("/trips", data={**trip_data, "end_date": "2027-05-31"})
    assert response.status_code == 422
    assert "end date" in response.text.lower() and "start date" in response.text.lower()
    html = client.post(
        "/trips", data={**trip_data, "end_date": "2027-05-31"},
        headers={"accept": "text/html"},
    )
    assert html.status_code == 422 and "text/html" in html.headers["content-type"]
    assert client.post("/trips", data={**trip_data, "end_date": "2028-06-01"}).status_code == 422
    for email in ("bad", "a..b@example.com", "a@-example.com", "a@example..com"):
        assert client.post("/trips", data={**trip_data, "participants": email}).status_code == 422


def test_activity_crud_missing_details_and_closed_drawers(phase1, trip_data):
    client, sessions, _ = phase1
    url = create_trip(client, trip_data)
    with sessions() as session:
        day_id = session.scalar(select(DayPlan.id))
    base = f"{url}/days/{day_id}/activities"
    assert client.post(base, data={"time": "15:00", "title": "Later", "category": "Activity"}).status_code == 200
    assert client.post(base, data={"time": "08:00", "title": "Earlier", "category": "Activity"}).status_code == 200
    assert client.post(base, data={"time": "09:00", "title": "Invalid", "category": "Activity", "phone": "+"}).status_code == 422
    page = client.get(url).text
    assert page.index("Earlier") < page.index("Later")
    assert "Confirmation: —" in page
    assert "unverified demo" in page
    assert ">None<" not in page and 'value="None"' not in page
    assert 'href="tel:"' not in page and 'href="tel:+"' not in page
    assert (
        '<details><summary role="button" aria-label="Manage Logistics &amp; Stay">'
        '<span>Logistics &amp; Stay</span>'
    ) in page
    assert (
        '<details><summary aria-label="Manage expenses">'
        '<span>Expenses</span>'
    ) in page
    for label in ("Navigate &amp; Explore", "Contacts"):
        assert f"<details><summary>{label}</summary>" in page
    with sessions() as session:
        activity_id = session.scalar(select(Activity.id).where(Activity.title == "Earlier"))
    assert client.post(f"{base}/{activity_id}/edit", data={
        "time": "08:00", "title": "Breakfast", "category": "Activity",
        "address": "1 Main St", "phone": "+39 (123)",
    }).status_code == 200
    page = client.get(url).text
    assert "Breakfast" in page and 'href="tel:+39123"' in page
    assert "Google Maps" in page and "Waze" in page
    assert client.post(f"{base}/{activity_id}/delete").status_code == 200
    assert "Breakfast" not in client.get(url).text


def test_expense_crud_daily_totals_and_exact_decimals(phase1, trip_data):
    client, sessions, _ = phase1
    url = create_trip(client, trip_data)
    expense = {
        "day_date": "2027-06-01", "title": "Tea", "amount": "0.10",
        "currency": "EUR", "category": "Food",
    }
    for amount in ("0", "-1", "abc", "NaN", "Infinity"):
        assert client.post(f"{url}/expenses", data={**expense, "amount": amount}).status_code == 422
    assert client.post(f"{url}/expenses", data=expense).status_code == 200
    assert client.post(f"{url}/expenses", data={**expense, "title": "Cake", "amount": "0.20"}).status_code == 200
    assert client.post(f"{url}/expenses", data={**expense, "title": "Yen", "amount": "2.00", "currency": "JPY"}).status_code == 200
    page = client.get(url).text
    assert "Daily total: EUR 0.30" in page and "Daily total: JPY 2.00" in page
    assert "<span>Food</span><strong>EUR 0.30</strong>" in page
    with sessions() as session:
        item = session.scalar(select(Expense).where(Expense.title == "Tea"))
        item_id = item.id
        assert item.amount == Decimal("0.10")
    assert client.post(f"{url}/expenses/{item_id}/edit", data={**expense, "amount": "0.40"}).status_code == 200
    page = client.get(url).text
    assert "Daily total: EUR 0.60" in page
    assert "<span>Food</span><strong>EUR 0.60</strong>" in page
    assert client.post(f"{url}/expenses/{item_id}/edit", data={**expense, "amount": "0"}).status_code == 422
    assert client.post(f"{url}/expenses", data={**expense, "day_date": "2027-06-03"}).status_code == 422
    assert client.post(f"{url}/expenses/{item_id}/delete").status_code == 200
    page = client.get(url).text
    assert "Daily total: EUR 0.20" in page
    assert "<span>Food</span><strong>EUR 0.20</strong>" in page


@pytest.mark.parametrize("category", ["Food", "Transportation", "Accommodation", "Leisure", "Other"])
def test_each_expense_category_has_a_separate_exact_breakdown(phase1, trip_data, category):
    client, _, _ = phase1
    url = create_trip(client, trip_data)
    assert client.post(f"{url}/expenses", data={
        "day_date": "2027-06-02", "title": "Expense", "amount": "9999999999.99",
        "currency": "EUR", "category": category,
    }).status_code == 200
    page = client.get(url).text
    assert "Daily total: EUR 9999999999.99" in page
    assert f"<span>{category}</span><strong>EUR 9999999999.99</strong>" in page


def test_sqlite_persists_across_restart_and_sessions_close(phase1, trip_data):
    client, sessions, engine = phase1
    url = create_trip(client, trip_data)
    with TestClient(main.app) as restarted:
        assert "Asia" in restarted.get(url).text
        assert restarted.post(f"{url}/expenses", data={
            "day_date": "2027-06-01", "title": "Lunch", "amount": "1.25",
            "currency": "EUR", "category": "Food",
        }).status_code == 200
    with TestClient(main.app) as restarted:
        assert "Lunch" in restarted.get(url).text
    with sessions() as session:
        assert session.scalar(select(Expense)).amount == Decimal("1.25")
    assert engine.pool.checkedout() == 0
