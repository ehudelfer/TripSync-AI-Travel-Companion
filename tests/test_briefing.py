import json
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, datetime, time, timezone
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from icalendar import Calendar
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import main
import scheduler
from agents import briefing_agent
from database import Activity, DayPlan, DigestDispatch, Trip, initialize_database


@pytest.fixture
def application(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    engine = create_engine(
        "sqlite:///" + (tmp_path / "phase3.db").as_posix(), connect_args={"check_same_thread": False}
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


def load_trip(client, sessions):
    url = client.post("/trips/sample", follow_redirects=False).headers["location"]
    with sessions() as session:
        trip = main.trip_or_404(session, int(url.rsplit("/", 1)[-1]))
        session.expunge_all()
    return url, trip


def test_digest_preview_is_chronological_escaped_and_avoids_demo_contacts(application, tmp_path):
    client, sessions = application
    _, trip = load_trip(client, sessions)
    day = trip.days[0]
    day.activities[0].title = "<script>unsafe</script>"
    preview = tmp_path / "preview.html"
    assert briefing_agent.deliver_digest(trip, day.date, preview_path=preview) == "previewed"
    html = preview.read_text(encoding="utf-8")
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in html
    assert "<script>unsafe</script>" not in html
    assert html.index("09:30") < html.index("11:15") < html.index("13:00")
    assert day.weather_summary in html and day.packing_tip in html
    assert "Google Maps" in html and "Waze" in html and "tel:+81332051111" in html
    assert "tel:+12025550100" not in html and "Example+Street" not in html
    assert "DEMO-TYO-1201" in html


def test_missing_smtp_configuration_previews_even_in_live_mode(application, tmp_path, monkeypatch):
    client, sessions = application
    _, trip = load_trip(client, sessions)
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("SMTP_USER", "")
    monkeypatch.setenv("SMTP_PASS", "")
    preview = tmp_path / "preview.html"
    assert briefing_agent.deliver_digest(trip, trip.start_date, preview_path=preview) == "previewed"
    assert preview.exists()


@pytest.mark.parametrize("port", [465, 587])
def test_smtp_delivery_is_encrypted_and_reaches_participants(application, monkeypatch, port):
    client, sessions = application
    _, trip = load_trip(client, sessions)
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_PORT", str(port))
    monkeypatch.setenv("SMTP_USER", "sender@example.org")
    monkeypatch.setenv("SMTP_PASS", "test-password")
    calls = []

    class FakeSMTP:
        def __init__(self, host, actual_port, **kwargs):
            calls.append(("connect", host, actual_port, "context" in kwargs))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, **kwargs):
            calls.append(("starttls", "context" in kwargs))

        def login(self, user, password):
            calls.append(("login", user, password))

        def sendmail(self, from_addr, to_addrs, message):
            calls.append(("send", from_addr, to_addrs, message))
            return {}

    monkeypatch.setattr(briefing_agent.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(briefing_agent.smtplib, "SMTP_SSL", FakeSMTP)
    assert briefing_agent.deliver_digest(trip, trip.start_date) == "sent"
    assert calls[0] == ("connect", "smtp.example.org", port, port == 465)
    assert any(call[0] == "starttls" for call in calls) == (port == 587)
    sent = next(call for call in calls if call[0] == "send")
    assert sent[1] == "sender@example.org"
    assert sent[2] == ["traveler1@example.com", "traveler2@example.com"]
    assert "Shinjuku Prince Hotel" in sent[3]


def test_calendar_export_round_trips_real_schedule_and_timezone(application):
    client, sessions = application
    url, trip = load_trip(client, sessions)
    response = client.get(f"{url}/export.ics")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/calendar")
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    calendar = Calendar.from_ical(response.content)
    events = calendar.walk("VEVENT")
    assert len(events) == sum(len(day.activities) for day in trip.days) == 61
    assert calendar.walk("VTIMEZONE")
    assert events[0].decoded("dtstart").isoformat() == "2026-12-01T09:30:00+09:00"
    assert events[0]["dtstart"].params["TZID"] == "Asia/Tokyo"
    assert str(events[0]["SUMMARY"]) == "Arrive at Haneda Airport (HND)"
    assert len({str(event["UID"]) for event in events}) == 61
    assert all(UUID(str(event["UID"]).split("@")[0]).version == 4 for event in events)
    assert client.get("/trips/99999/export.ics").status_code == 404
    assert "Download calendar (.ics)" in client.get(url).text


def test_calendar_export_preserves_dst_and_stable_event_ids(application):
    client, sessions = application
    with sessions() as session:
        trip = Trip(
            title="DST", destination="Rome", timezone="Europe/Rome",
            start_date=date(2027, 3, 28), end_date=date(2027, 3, 28),
            participants_json="[]", countries_json='["ITALY"]',
        )
        day = DayPlan(date=trip.start_date, city="Rome", country="ITALY")
        day.activities = [
            Activity(time=time(1, 30), title="Before", category="Activity"),
            Activity(time=time(3, 30), title="After", category="Activity"),
        ]
        trip.days.append(day)
        session.add(trip)
        session.commit()
        trip_id = trip.id
    url = f"/trips/{trip_id}/export.ics"
    calendar = Calendar.from_ical(client.get(url).content)
    first = calendar.walk("VEVENT")
    second = Calendar.from_ical(client.get(url).content).walk("VEVENT")
    assert [item.decoded("dtstart").isoformat() for item in first] == [
        "2027-03-28T01:30:00+01:00", "2027-03-28T03:30:00+02:00",
    ]
    assert calendar.walk("DAYLIGHT") and calendar.walk("STANDARD")
    assert [str(event["UID"]) for event in first] == [str(event["UID"]) for event in second]


def test_scheduler_respects_local_time_dst_and_is_idempotent(application, monkeypatch):
    _, sessions = application
    with sessions() as session:
        for title, zone in (("Rome", "Europe/Rome"), ("London", "Europe/London"), ("Bad", "Invalid/Zone")):
            session.add(Trip(
                title=title, destination=title, timezone=zone, countries_json="[]",
                participants_json=json.dumps(["traveler@example.org"]),
                start_date=date(2027, 3, 29), end_date=date(2027, 11, 2),
            ))
        session.commit()
    sent = []
    monkeypatch.setattr(scheduler, "deliver_digest", lambda trip, day: sent.append((trip.title, day)) or "sent")
    spring = datetime(2027, 3, 28, 18, 0, tzinfo=timezone.utc)
    scheduler.dispatch_due_trips(datetime(2027, 3, 28, 17, 59, tzinfo=timezone.utc), sessions)
    assert not sent
    scheduler.dispatch_due_trips(spring, sessions)
    scheduler.dispatch_due_trips(spring, sessions)
    assert sent == [("Rome", date(2027, 3, 29))]
    scheduler.dispatch_due_trips(datetime(2027, 3, 28, 19, 0, tzinfo=timezone.utc), sessions)
    scheduler.dispatch_due_trips(datetime(2027, 10, 31, 19, 0, tzinfo=timezone.utc), sessions)
    assert sent == [
        ("Rome", date(2027, 3, 29)), ("London", date(2027, 3, 29)), ("Rome", date(2027, 11, 1))
    ]
    with sessions() as session:
        assert len(session.scalars(select(DigestDispatch)).all()) == 3


def test_failed_digest_is_recorded_without_blocking_other_trips(application, monkeypatch):
    _, sessions = application
    with sessions() as session:
        for title in ("Fails", "Succeeds"):
            session.add(Trip(
                title=title, destination="Rome", timezone="Europe/Rome", countries_json="[]",
                participants_json="[]", start_date=date(2027, 5, 15), end_date=date(2027, 5, 15),
            ))
        session.commit()
    attempts = []

    def deliver(trip, day):
        attempts.append(trip.title)
        if trip.title == "Fails":
            raise OSError("SMTP unavailable")
        return "sent"

    monkeypatch.setattr(scheduler, "deliver_digest", deliver)
    now = datetime(2027, 5, 14, 18, 0, tzinfo=timezone.utc)
    scheduler.dispatch_due_trips(now, sessions)
    scheduler.dispatch_due_trips(now, sessions)
    assert attempts == ["Fails", "Succeeds"]
    with sessions() as session:
        assert [row.status for row in session.scalars(select(DigestDispatch).order_by(DigestDispatch.trip_id))] == [
            "failed", "sent",
        ]


def test_sample_test_digest_uses_tomorrow_and_never_targets_sample_addresses(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    path = tmp_path / "sample.html"
    monkeypatch.setattr(briefing_agent, "PREVIEW_PATH", path)
    scheduler.sample_digest()
    html = path.read_text(encoding="utf-8")
    assert "Sample: Japan Winter Highlights: Tokyo, Mt. Fuji, Kyoto, Osaka &amp; Nara" in html
    assert "Shinjuku Prince Hotel" in html
    tomorrow = datetime.now(ZoneInfo("Asia/Tokyo")).date().toordinal() + 1
    assert date.fromordinal(tomorrow).strftime("%A, %d %B %Y") in html
    assert "traveler1@example.com" not in html and "traveler2@example.com" not in html


def test_live_sample_digest_targets_only_configured_sender(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_USER", "sender@example.org")
    monkeypatch.setenv("SMTP_PASS", "test-password")
    calls = []
    monkeypatch.setattr(scheduler, "deliver_digest", lambda trip, day, recipients: calls.append(recipients) or "sent")
    scheduler.sample_digest()
    assert calls == [["sender@example.org"]]


def test_test_digest_cli_runs_in_demo_mode(tmp_path):
    preview = tmp_path / "last_digest_preview.html"
    script = Path(scheduler.__file__).resolve()
    program = (
        "import runpy, sys; from pathlib import Path; import agents.briefing_agent as agent; "
        "agent.PREVIEW_PATH = Path(sys.argv[2]); sys.argv = [sys.argv[1], '--test-digest']; "
        "runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    env = os.environ.copy()
    env["DEMO_MODE"] = "true"
    result = subprocess.run(
        [sys.executable, "-c", program, str(script), str(preview)],
        cwd=str(script.parent), env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "Sample: Japan Winter Highlights" in preview.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("port", "message"),
    [
        ("not-a-number", "valid port number"),
        ("0", "between 1 and 65535"),
        ("65536", "between 1 and 65535"),
    ],
)
def test_smtp_settings_reject_invalid_ports(monkeypatch, port, message):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_USER", "sender@example.org")
    monkeypatch.setenv("SMTP_PASS", "secret")
    monkeypatch.setenv("SMTP_PORT", port)
    with pytest.raises(ValueError, match=message):
        briefing_agent.smtp_settings()


def test_email_delivery_reports_rejected_recipients(monkeypatch):
    class RejectingSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self, **_kwargs):
            pass

        def login(self, *_args):
            pass

        def sendmail(self, *_args):
            return {"rejected@example.org": "5.1.1"}

    monkeypatch.setattr(briefing_agent.smtplib, "SMTP", RejectingSMTP)
    with pytest.raises(RuntimeError, match=r"rejected 1 recipient"):
        briefing_agent._deliver_html(
            "Subject",
            "<p>TripSync</p>",
            ["traveler@example.org", "traveler@example.org"],
            ("smtp.example.org", 587, "sender@example.org", "secret"),
        )


def test_creation_email_skips_an_empty_participant_list(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setattr(
        briefing_agent,
        "smtp_settings",
        lambda: ("smtp.example.org", 587, "sender@example.org", "secret"),
    )
    trip = Trip(
        id=1,
        title="No participants",
        destination="Rome",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 2),
        timezone="Europe/Rome",
        participants_json="[]",
        countries_json="[]",
        cities_json="[]",
        timezones_json="[]",
    )
    assert briefing_agent.deliver_trip_created(trip, "https://example.org/trips/1") == "skipped"


def test_digest_date_and_calendar_uid_are_validated(application):
    _client, sessions = application
    with sessions() as session:
        trip = Trip(
            title="Invalid calendar",
            destination="Rome",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 1, 1),
            timezone="Europe/Rome",
            participants_json="[]",
        )
        day = DayPlan(date=trip.start_date, city="Rome")
        day.activities.append(Activity(
            time=time(9), title="Missing UID", category="Activity", calendar_uid=""
        ))
        trip.days.append(day)
        session.add(trip)
        session.commit()
        session.expunge_all()
    with pytest.raises(ValueError, match="outside the trip"):
        briefing_agent.render_digest(trip, date(2027, 1, 2))
    with pytest.raises(ValueError, match="missing its calendar UID"):
        briefing_agent.export_calendar(trip)


def test_scheduler_rejects_naive_time_and_supports_creation_cli(monkeypatch):
    with pytest.raises(ValueError, match="timezone-aware"):
        scheduler.dispatch_due_trips(datetime(2027, 1, 1))

    calls = []
    monkeypatch.setattr(sys, "argv", ["scheduler.py", "--test-creation", " owner@example.org "])
    monkeypatch.setattr(scheduler, "test_creation_email", calls.append)
    scheduler.main()
    assert calls == ["owner@example.org"]


def test_scheduler_skips_trip_deleted_after_claim(application):
    _client, sessions = application
    with sessions() as session:
        trip = Trip(
            title="Deleted",
            destination="Rome",
            timezone="Europe/Rome",
            participants_json="[]",
            start_date=date(2027, 5, 15),
            end_date=date(2027, 5, 15),
        )
        session.add(trip)
        session.commit()
        trip_id = trip.id

    openings = 0

    @contextmanager
    def session_factory():
        nonlocal openings
        openings += 1
        if openings == 3:
            with sessions() as cleanup:
                cleanup.delete(cleanup.get(Trip, trip_id))
                cleanup.commit()
        with sessions() as session:
            yield session

    scheduler.dispatch_due_trips(
        datetime(2027, 5, 14, 18, 0, tzinfo=timezone.utc),
        session_factory,
    )
    with sessions() as session:
        assert session.get(Trip, trip_id) is None
        assert session.scalar(select(DigestDispatch)).status == "claimed"


def test_scheduler_default_startup_and_creation_probe(monkeypatch):
    created = []
    monkeypatch.setattr(scheduler, "deliver_trip_created", (
        lambda trip, dashboard_url, recipients: created.append(
            (trip.id, dashboard_url, recipients)
        ) or "sent"
    ))
    scheduler.test_creation_email("traveler@example.org")
    assert created == [(
        0,
        "http://127.0.0.1:8000/trips/0",
        ["traveler@example.org"],
    )]

    initialized, dispatched, jobs = [], [], []

    class FakeScheduler:
        def __init__(self, timezone):
            assert str(timezone) == "UTC"

        def add_job(self, function, trigger, **options):
            jobs.append((function, trigger, options))

        def start(self):
            jobs.append(("started",))

    monkeypatch.setattr(scheduler, "initialize_database", lambda: initialized.append(True))
    monkeypatch.setattr(scheduler, "dispatch_due_trips", lambda: dispatched.append(True))
    monkeypatch.setattr(scheduler, "BlockingScheduler", FakeScheduler)
    monkeypatch.setattr(sys, "argv", ["scheduler.py"])
    scheduler.main()
    assert initialized == dispatched == [True]
    assert jobs[0][0] is scheduler.dispatch_due_trips
    assert jobs[-1] == ("started",)
