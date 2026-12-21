import json
import logging
import os
import smtplib
import ssl
from datetime import date, datetime, time, timezone
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from icalendar import Calendar, Event, Timezone
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import sessionmaker

from agents import demo_mode
from database import Trip
from email_utils import normalize_email, normalize_recipients
from travel_links import activity_address, activity_phone, navigation_url, phone_url


ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
PREVIEW_PATH = ROOT / "last_digest_preview.html"
CREATION_PREVIEW_PATH = ROOT / "last_creation_email_preview.html"
logger = logging.getLogger(__name__)
templates = Environment(
    loader=FileSystemLoader(ROOT / "templates"),
    autoescape=select_autoescape(("html", "xml")),
)


def render_digest(trip, digest_date):
    if not trip.start_date <= digest_date <= trip.end_date:
        raise ValueError("Digest date is outside the trip")
    day = next((item for item in trip.days if item.date == digest_date), None)
    activities = sorted(
        day.activities,
        key=lambda item: (item.sort_order, item.is_timed is False, item.time, item.id or 0),
    ) if day else []
    return templates.get_template("email_digest.html").render(
        trip=trip, day=day, digest_date=digest_date, activities=activities,
        activity_address=activity_address, activity_phone=activity_phone,
        navigation_url=navigation_url, phone_url=phone_url,
    )


def smtp_settings():
    host = os.getenv("SMTP_HOST", "").strip()
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASS", "").strip()
    if not all((host, user, password)):
        if any((host, user, password)):
            logger.warning("SMTP configuration is incomplete; saving an email preview instead")
        return None
    port_text = os.getenv("SMTP_PORT", "").strip() or "587"
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ValueError("SMTP_PORT must be a valid port number") from exc
    if not 1 <= port <= 65535:
        raise ValueError("SMTP_PORT must be between 1 and 65535")
    sender = normalize_email(user)
    return host, port, sender, password


def _deliver_html(subject, html, recipients, settings):
    host, port, sender, password = settings
    if not isinstance(recipients, list) or not recipients or not all(
        isinstance(item, str) for item in recipients
    ):
        raise ValueError("At least one valid participant email is required for delivery")
    recipients = normalize_recipients(recipients)
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content("Your TripSync information is available in the HTML part of this email.")
    message.add_alternative(html, subtype="html")
    context = ssl.create_default_context()
    if port == 465:
        connection = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
    else:
        connection = smtplib.SMTP(host, port, timeout=15)
    with connection as smtp:
        if port != 465:
            smtp.starttls(context=context)
        smtp.login(sender, password)
        refused = smtp.sendmail(sender, recipients, message.as_string())
        if refused:
            raise RuntimeError(f"SMTP rejected {len(refused)} recipient(s); no automatic retry")
    logger.info("SMTP send succeeded recipients=%s", recipients)
    return recipients


def deliver_digest(trip, digest_date, preview_path=None, recipients=None):
    html = render_digest(trip, digest_date)
    if demo_mode():
        settings = None
    else:
        settings = smtp_settings()
    if settings is None:
        path = Path(preview_path) if preview_path is not None else PREVIEW_PATH
        path.write_text(html, encoding="utf-8")
        logger.info("Digest preview saved to %s", path)
        return "previewed"

    if recipients is None:
        recipients = json.loads(trip.participants_json)
    _deliver_html(
        f"TripSync: {trip.title} — {digest_date.isoformat()}",
        html,
        recipients,
        settings,
    )
    logger.info("Digest sent for trip %s and date %s", trip.id, digest_date)
    return "sent"


def render_trip_created(trip, dashboard_url):
    countries = json.loads(trip.countries_json or "[]")
    cities = json.loads(trip.cities_json or "[]")
    timezones = json.loads(trip.timezones_json or "[]")
    participants = json.loads(trip.participants_json or "[]")
    return templates.get_template("email_trip_created.html").render(
        trip=trip,
        countries=countries,
        cities=cities,
        timezones=timezones or ([trip.timezone] if trip.timezone else []),
        participants=participants,
        dashboard_url=dashboard_url,
    )


def deliver_trip_created(trip, dashboard_url, preview_path=None, recipients=None):
    html = render_trip_created(trip, dashboard_url)
    if demo_mode():
        settings = None
    else:
        settings = smtp_settings()
    if settings is None:
        path = Path(preview_path) if preview_path is not None else CREATION_PREVIEW_PATH
        path.write_text(html, encoding="utf-8")
        logger.info("Trip creation email preview saved to %s", path)
        return "previewed"

    if recipients is None:
        recipients = json.loads(trip.participants_json)
    if not recipients:
        logger.info("Trip creation email skipped for trip %s; no participants are configured", trip.id)
        return "skipped"
    _deliver_html(
        f"TripSync: Your trip '{trip.title}' is ready",
        html,
        recipients,
        settings,
    )
    logger.info(
        "Trip creation confirmation sent for trip %s recipients=%s",
        trip.id, recipients,
    )
    return "sent"


def dispatch_trip_created(session_factory: sessionmaker, trip_id: int, dashboard_url: str):
    try:
        with session_factory() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                logger.warning(
                    "Trip %s was deleted before its confirmation email could be sent",
                    trip_id,
                )
                return
            recipients = json.loads(trip.participants_json or "[]")
            status = deliver_trip_created(trip, dashboard_url, recipients=recipients)
        logger.info(
            "Trip %s creation email dispatch completed with status=%s recipients=%s",
            trip_id,
            status,
            recipients,
        )
    except Exception as exc:
        logger.error(
            "Trip creation email failed for trip %s recipients=%s: %s",
            trip_id,
            locals().get("recipients", []),
            exc,
            exc_info=True,
        )


def export_calendar(trip) -> bytes:
    zone = ZoneInfo(trip.timezone)
    calendar = Calendar()
    calendar.add("prodid", "-//TripSync//Travel Itinerary//EN")
    calendar.add("version", "2.0")
    calendar.add("calscale", "GREGORIAN")
    calendar.add("x-wr-calname", trip.title)
    margin = 370
    first_date = date.fromordinal(max(date.min.toordinal(), trip.start_date.toordinal() - margin))
    last_date = date.fromordinal(min(date.max.toordinal(), trip.end_date.toordinal() + margin))
    calendar.add_component(Timezone.from_tzinfo(zone, first_date=first_date, last_date=last_date))
    for day in trip.days:
        for activity in sorted(
            day.activities,
            key=lambda item: (item.sort_order, item.is_timed is False, item.time, item.id or 0),
        ):
            event = Event()
            if not activity.calendar_uid:
                raise ValueError("Activity is missing its calendar UID; restart to upgrade the database")
            event.add("uid", f"{activity.calendar_uid}@tripsync.local")
            event.add("dtstamp", datetime.now(timezone.utc))
            event.add("dtstart", datetime.combine(
                day.date, activity.time if activity.is_timed else time.min, tzinfo=zone
            ))
            event.add("summary", activity.title)
            place = activity_address(activity)
            if place:
                event.add("location", place)
            details = []
            if activity.location and activity.location != place:
                details.append(f"Venue: {activity.location}")
            if activity.notes:
                details.append(activity.notes)
            if activity_phone(activity):
                details.append(f"Phone: {activity_phone(activity)}")
            if activity.confirmation_code:
                details.append(f"Confirmation: {activity.confirmation_code}")
            if details:
                event.add("description", "\n".join(details))
            calendar.add_component(event)
    return calendar.to_ical()
