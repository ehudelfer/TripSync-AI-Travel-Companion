import argparse
import json
import logging
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import selectinload

from agents import demo_mode
from agents.briefing_agent import deliver_digest, deliver_trip_created, smtp_settings
from database import Activity, DayPlan, DigestDispatch, SessionLocal, Trip, initialize_database


logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def dispatch_due_trips(now=None, session_factory=SessionLocal):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Scheduler time must be timezone-aware")
    with session_factory() as session:
        trips = session.execute(select(Trip.id, Trip.start_date, Trip.end_date, Trip.timezone)).all()
    for trip_id, start_date, end_date, timezone_name in trips:
        try:
            local = now.astimezone(ZoneInfo(timezone_name))
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            logger.exception("Invalid timezone for trip %s; skipping briefing", trip_id)
            continue
        tomorrow = local.date() + timedelta(days=1)
        if local.hour != 20 or local.minute != 0 or not start_date <= tomorrow <= end_date:
            continue
        with session_factory() as session:
            claimed = session.execute(
                insert(DigestDispatch)
                .values(trip_id=trip_id, digest_date=tomorrow, status="claimed")
                .on_conflict_do_nothing(index_elements=["trip_id", "digest_date"])
            ).rowcount
            session.commit()
        if not claimed:
            continue
        try:
            with session_factory() as session:
                trip = session.scalar(
                    select(Trip).where(Trip.id == trip_id)
                    .options(selectinload(Trip.days).selectinload(DayPlan.activities))
                )
                if trip is None:
                    logger.warning("Trip %s was deleted before its digest could be sent", trip_id)
                    continue
            status = deliver_digest(trip, tomorrow)
        except Exception:
            logger.exception("Digest failed for trip %s on %s", trip_id, tomorrow)
            status = "failed"
        with session_factory() as session:
            session.execute(
                update(DigestDispatch)
                .where(DigestDispatch.trip_id == trip_id, DigestDispatch.digest_date == tomorrow)
                .values(status=status)
            )
            session.commit()


def sample_digest():
    with (ROOT / "sample_data" / "sample_trip.json").open(encoding="utf-8") as file:
        sample = json.load(file)
    tomorrow = datetime.now(ZoneInfo(sample["timezone"])).date() + timedelta(days=1)
    day_data = sample["days"][0]
    trip = Trip(
        title="Sample: " + sample["title"], destination=sample["destination"],
        start_date=tomorrow, end_date=tomorrow, timezone=sample["timezone"],
        participants_json="[]",
    )
    day = DayPlan(
        date=tomorrow, city=day_data["city"], country=day_data["country"], theme=day_data["theme"],
        weather_summary=day_data["weather_summary"], packing_tip=day_data["packing_tip"],
        destination_brief=day_data["destination_brief"],
    )
    for data in day_data["activities"]:
        values = dict(data)
        values["time"] = time.fromisoformat(values["time"])
        day.activities.append(Activity(**values))
    trip.days.append(day)
    settings = None if demo_mode() else smtp_settings()
    recipients = [settings[2]] if settings else None
    status = deliver_digest(trip, tomorrow, recipients=recipients)
    logger.info("Sample digest %s", status)


def test_creation_email(recipient: str):
    with (ROOT / "sample_data" / "sample_trip.json").open(encoding="utf-8") as file:
        sample = json.load(file)
    trip = Trip(
        id=0,
        title="TripSync SMTP verification: " + sample["title"],
        destination=sample["destination"],
        countries_json=json.dumps(sample["countries"]),
        cities_json=json.dumps(sample["cities"]),
        timezones_json=json.dumps(sample["timezones"]),
        start_date=date.fromisoformat(sample["start_date"]),
        end_date=date.fromisoformat(sample["end_date"]),
        timezone=sample["timezone"],
        currency=sample["currency"],
        participants_json=json.dumps([recipient]),
    )
    status = deliver_trip_created(
        trip,
        "http://127.0.0.1:8000/trips/0",
        recipients=[recipient],
    )
    logger.info("Creation confirmation test result=%s recipient=%s", status, recipient)


def main():
    parser = argparse.ArgumentParser(description="Dispatch TripSync night-before briefings.")
    parser.add_argument("--test-digest", action="store_true", help="Generate the sample tomorrow briefing now.")
    parser.add_argument(
        "--test-creation",
        metavar="EMAIL",
        help="Send a trip-creation confirmation to EMAIL (or preview in demo mode).",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.test_digest:
        sample_digest()
        return
    if args.test_creation:
        test_creation_email(args.test_creation.strip())
        return
    initialize_database()
    scheduler = BlockingScheduler(timezone=timezone.utc)
    scheduler.add_job(
        dispatch_due_trips, "cron", minute="*", second=0, id="night-before",
        max_instances=1, coalesce=True, misfire_grace_time=30,
    )
    dispatch_due_trips()
    logger.info("Scheduler started; checking trips each minute")
    scheduler.start()


if __name__ == "__main__":
    main()
