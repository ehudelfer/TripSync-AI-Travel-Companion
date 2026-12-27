import json
import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import main
from agents import briefing_agent
from database import Base, Trip, find_trips_by_participant_email


@pytest.fixture
def email_app(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASS", raising=False)
    monkeypatch.setattr(
        briefing_agent,
        "CREATION_PREVIEW_PATH",
        tmp_path / "last_creation_email_preview.html",
    )
    monkeypatch.setattr(main, "refresh_trip", lambda *_args, **_kwargs: None)

    engine = create_engine(
        "sqlite:///" + (tmp_path / "email-workflows.db").as_posix(),
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        with sessions() as session:
            yield session

    main.app.dependency_overrides[main.get_db] = override_db
    client = TestClient(main.app)
    yield client, sessions, tmp_path
    client.close()
    main.app.dependency_overrides.clear()
    engine.dispose()


def trip_form(title="Summer trip", participants="Traveler@Example.com"):
    return {
        "title": title,
        "destination": "Rome",
        "countries": ["ITALY"],
        "start_date": "2027-06-01",
        "end_date": "2027-06-03",
        "participants": participants,
    }


def test_trip_creation_generates_confirmation_preview_without_blocking_redirect(email_app):
    client, sessions, tmp_path = email_app

    response = client.post("/trips", data=trip_form(), follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/trips/1"
    preview = (tmp_path / "last_creation_email_preview.html").read_text(encoding="utf-8")
    assert "Summer trip" in preview
    assert "ITALY" in preview and "Rome" in preview
    assert "01 Jun 2027" in preview and "03 Jun 2027" in preview
    assert "Europe/Rome" in preview
    assert "Traveler@example.com" in preview
    assert "http://testserver/trips/1" in preview
    with sessions() as session:
        trip = session.scalar(select(Trip))
        assert trip.id == 1
        assert len(trip.access_key) == 32
        assert trip.access_key in preview


def test_smtp_failure_is_logged_but_trip_creation_still_redirects(
    email_app, monkeypatch, caplog
):
    client, sessions, _ = email_app
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@example.org")
    monkeypatch.setenv("SMTP_PASS", "secret")

    def fail_smtp(*_args, **_kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(briefing_agent.smtplib, "SMTP", fail_smtp)
    with caplog.at_level(logging.ERROR, logger="agents.briefing_agent"):
        response = client.post("/trips", data=trip_form(), follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/trips/1"
    assert "Trip creation email failed for trip 1" in caplog.text
    assert "network unavailable" in caplog.text
    with sessions() as session:
        assert session.scalar(select(Trip)).title == "Summer trip"


def test_live_trip_creation_sends_exact_participants_with_gmail_starttls(
    email_app, monkeypatch, caplog
):
    client, sessions, _ = email_app
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "  sender@example.org  ")
    monkeypatch.setenv("SMTP_PASS", "  app-password  ")
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, **kwargs):
            calls.append(("connect", host, port, kwargs.get("timeout")))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self, **kwargs):
            calls.append(("starttls", "context" in kwargs))

        def login(self, user, password):
            calls.append(("login", user, password))

        def sendmail(self, sender, recipients, message):
            calls.append(("sendmail", sender, recipients, message))
            return {}

    monkeypatch.setattr(briefing_agent.smtplib, "SMTP", FakeSMTP)
    with caplog.at_level(logging.INFO):
        response = client.post(
            "/trips",
            data=trip_form(participants="One@Example.com, two@example.org"),
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert calls[0] == ("connect", "smtp.gmail.com", 587, 15)
    assert ("starttls", True) in calls
    assert ("login", "sender@example.org", "app-password") in calls
    send = next(call for call in calls if call[0] == "sendmail")
    assert send[1] == "sender@example.org"
    assert send[2] == ["One@example.com", "two@example.org"]
    assert "Summer trip" in send[3]
    assert "recipients=['One@example.com', 'two@example.org']" in caplog.text
    with sessions() as session:
        assert session.scalar(select(Trip)).title == "Summer trip"


def test_lookup_matches_trimmed_email_case_insensitively_and_returns_multiple_trips(email_app):
    client, _sessions, _tmp_path = email_app
    first = client.post(
        "/trips", data=trip_form("First trip", "owner@example.com"), follow_redirects=False
    )
    second = client.post(
        "/trips", data=trip_form("Second trip", "owner@example.com"), follow_redirects=False
    )
    assert first.status_code == second.status_code == 303

    response = client.post(
        "/trips/lookup",
        data={"email": "  OWNER@EXAMPLE.COM  "},
        headers={"accept": "application/json"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["email"] == "OWNER@example.com"
    assert payload["count"] == 2
    assert [item["title"] for item in payload["trips"]] == ["Second trip", "First trip"]
    assert all(item["url"].startswith("/trips/") for item in payload["trips"])
    assert payload["trips"][0]["countries"] == ["ITALY"]
    assert payload["trips"][0]["cities"][0]["name"] == "Rome"


def test_static_confirmation_api_derives_dashboard_url_and_dispatches_recipients(
    email_app, monkeypatch
):
    client, _sessions, _tmp_path = email_app
    access_key = "a1" * 16
    calls = []
    monkeypatch.setenv(
        "TRIPSYNC_DASHBOARD_BASE_URL",
        "https://ehudelfer.github.io/TripSync-AI-Travel-Companion/",
    )

    def fake_delivery(trip, dashboard_url, recipients):
        calls.append((trip, dashboard_url, recipients))
        return "sent"

    monkeypatch.setattr(main, "deliver_trip_created", fake_delivery)
    payload = {
        "trip_id": "cloud-trip-123",
        "access_key": access_key,
        "title": "Cloud trip",
        "destination": "Rome",
        "countries": ["ITALY"],
        "cities": [{"name": "Rome", "label": "Rome, ITALY"}],
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
        "timezone": "Europe/Rome",
        "timezones": ["Europe/Rome"],
        "currency": "EUR",
        "recipients": ["  Owner@Example.com "],
    }
    response = client.post("/api/trips/send-confirmation", json=payload)

    assert response.status_code == 200
    assert response.json() == {
        "status": "sent",
        "recipients": ["Owner@example.com"],
    }
    assert calls[0][1] == (
        "https://ehudelfer.github.io/TripSync-AI-Travel-Companion/"
        f"?trip_id=cloud-trip-123&access={access_key}"
    )
    assert calls[0][2] == ["Owner@example.com"]


def test_static_confirmation_rejects_caller_supplied_dashboard_url(
    email_app, monkeypatch
):
    client, _sessions, _tmp_path = email_app
    calls = []
    monkeypatch.setattr(
        main,
        "deliver_trip_created",
        lambda *_args, **_kwargs: calls.append(True),
    )

    response = client.post("/api/trips/send-confirmation", json={
        "trip_id": "cloud-trip-123",
        "access_key": "b2" * 16,
        "title": "Cloud trip",
        "start_date": "2027-06-01",
        "end_date": "2027-06-02",
        "recipients": ["owner@example.com"],
        "dashboard_url": "https://attacker.example/phishing",
    })

    assert response.status_code == 422
    assert calls == []


def test_lookup_handles_no_results_and_malformed_email_inputs(email_app):
    client, _sessions, _tmp_path = email_app
    client.post("/trips", data=trip_form(), follow_redirects=False)

    missing = client.get(
        "/api/trips/by-email",
        params={"email": "missing@example.com"},
    )
    assert missing.status_code == 200
    assert missing.json() == {
        "email": "missing@example.com",
        "count": 0,
        "trips": [],
    }

    for malformed in ("", "   ", "not-an-email", "a@-example.com"):
        response = client.post(
            "/trips/lookup",
            data={"email": malformed},
            headers={"accept": "application/json"},
        )
        assert response.status_code == 422
        assert response.json()["errors"] == [{
            "field": "email",
            "message": "Enter a valid email address",
        }]


def test_database_lookup_uses_exact_normalized_participants(email_app):
    _client, sessions, _tmp_path = email_app
    with sessions() as session:
        session.add_all([
            Trip(
                title="Exact",
                destination="Rome",
                start_date=date(2027, 1, 1),
                end_date=date(2027, 1, 2),
                timezone="Europe/Rome",
                participants_json=json.dumps(["Owner@Example.com"]),
            ),
            Trip(
                title="Substring",
                destination="Paris",
                start_date=date(2027, 2, 1),
                end_date=date(2027, 2, 2),
                timezone="Europe/Paris",
                participants_json=json.dumps(["other-owner@example.com"]),
            ),
        ])
        session.commit()

        matches = find_trips_by_participant_email(session, " owner@example.COM ")

    assert [trip.title for trip in matches] == ["Exact"]


def test_home_page_exposes_email_lookup_ui(email_app):
    client, _sessions, _tmp_path = email_app
    page = client.get("/")
    assert page.status_code == 200
    assert "Find / Load My Trip by Email" in page.text
    assert 'action="/trips/lookup"' in page.text
    assert 'placeholder="you@example.com"' in page.text
    assert "No trips found for this email address" in client.get("/static/app.js").text


def test_deleted_trip_creation_dispatch_is_a_safe_noop(email_app, caplog):
    _client, sessions, _tmp_path = email_app
    with caplog.at_level(logging.WARNING, logger="agents.briefing_agent"):
        briefing_agent.dispatch_trip_created(
            sessions,
            999,
            "http://testserver/trips/999",
        )
    assert "was deleted before its confirmation email could be sent" in caplog.text
