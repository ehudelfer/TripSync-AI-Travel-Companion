import logging
import os
import json
from pathlib import Path

import httpx
from dotenv import load_dotenv
from sqlalchemy import exists, select, update
from sqlalchemy.orm import sessionmaker

from agents.destination_agent import DestinationAgent
from agents.enrichment_agent import ITEM_TYPES, USER_AGENT, VENUE_CATEGORIES, enrich_venue
from agents.weather_agent import WeatherAgent
from database import Activity, DayPlan, Trip


logger = logging.getLogger(__name__)


def demo_mode() -> bool:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    value = os.getenv("DEMO_MODE", "true").strip().lower()
    if value not in ("true", "false"):
        raise ValueError("DEMO_MODE must be true or false")
    return value == "true"


def weather_demo_mode() -> bool:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    value = os.getenv("WEATHER_MODE", "live").strip().lower()
    if value not in ("live", "demo"):
        raise ValueError("WEATHER_MODE must be live or demo")
    return value == "demo"


def refresh_trip(session_factory: sessionmaker, trip_id: int, generation: int):
    try:
        _refresh_trip(session_factory, trip_id, generation)
    except Exception:
        logger.exception("Background agent refresh failed for trip %s", trip_id)
        try:
            with session_factory() as session:
                session.execute(
                    update(Trip).where(Trip.id == trip_id, Trip.agent_generation == generation)
                    .values(agent_status="Agent refresh failed. Check server logs and retry.")
                )
                session.commit()
        except Exception:
            logger.exception("Could not save agent failure status for trip %s", trip_id)


def _refresh_trip(session_factory: sessionmaker, trip_id: int, generation: int):
    demo = demo_mode()
    weather_demo = weather_demo_mode()
    with session_factory() as session:
        trip = session.get(Trip, trip_id)
        if trip is None or trip.agent_generation != generation:
            return
        try:
            trip_countries = json.loads(trip.countries_json or "[]")
            trip_cities = json.loads(trip.cities_json or "[]")
        except (TypeError, json.JSONDecodeError):
            trip_countries, trip_cities = [], []
        days = [
            (
                day.id,
                day.city,
                _day_country(day, trip_countries, trip_cities),
                day.date,
            )
            for day in session.scalars(select(DayPlan).where(DayPlan.trip_id == trip_id))
        ]
        venues = [
            (
                activity.id,
                activity.location or activity.title,
                activity.city_tag or day.city,
                day.country,
            )
            for activity, day in session.execute(
                select(Activity, DayPlan)
                .join(DayPlan, Activity.day_id == DayPlan.id)
                .where(
                    DayPlan.trip_id == trip_id,
                    (Activity.item_type.in_(ITEM_TYPES) | Activity.category.in_(VENUE_CATEGORIES)),
                )
            )
        ]
    day_results, venue_results = [], []
    with httpx.Client(timeout=5.0, headers={"User-Agent": USER_AGENT}) as client:
        weather = WeatherAgent(client, weather_demo)
        destination = DestinationAgent(client, demo)
        for day_id, city, country, day_date in days:
            day_results.append((day_id, weather.forecast(city, country, day_date), destination.briefing(city, country)))
        for activity_id, name, city, country in venues:
            venue_results.append((
                activity_id, enrich_venue(client, name, city, country, demo, os.getenv("LLM_API_KEY", ""))
            ))
    fallback = any(weather_result.fallback or brief.fallback for _, weather_result, brief in day_results)
    fallback = fallback or any(result.fallback for _, result in venue_results)
    generation_matches = exists(select(Trip.id).where(Trip.id == trip_id, Trip.agent_generation == generation))
    with session_factory() as session:
        for day_id, weather_result, brief in day_results:
            session.execute(
                update(DayPlan).where(DayPlan.id == day_id, DayPlan.trip_id == trip_id, generation_matches)
                .values(
                    weather_summary=weather_result.summary, packing_tip=weather_result.tip,
                    destination_brief=brief.text, brief_source_url=brief.source_url,
                )
            )
        for activity_id, result in venue_results:
            session.execute(
                update(Activity).where(Activity.id == activity_id, generation_matches)
                .values(
                    enriched_address=result.address, enriched_phone=result.phone,
                    enriched_website=result.website, enriched_checkin=result.checkin,
                    enriched_summary=result.summary, enrichment_hours=result.hours,
                    enrichment_source=result.source, enrichment_source_url=result.source_url,
                    enrichment_confidence=result.confidence,
                )
            )
        if demo and weather_demo:
            status = "Complete (demo data)"
        elif fallback:
            status = "Live sync completed with offline fallback; verify details."
        elif demo:
            status = "Live weather synced; venue and destination demo data retained."
        else:
            status = "Complete (live data)"
        session.execute(
            update(Trip).where(Trip.id == trip_id, Trip.agent_generation == generation)
            .values(agent_status=status)
        )
        session.commit()


def _day_country(day: DayPlan, trip_countries: list, trip_cities: list) -> str:
    if day.country.strip():
        return day.country
    try:
        day_cities = json.loads(day.cities_json or "[]")
    except (TypeError, json.JSONDecodeError):
        day_cities = []
    day_countries = {
        city.get("country", "").strip().upper()
        for city in day_cities if isinstance(city, dict) and city.get("country")
    }
    if len(day_countries) == 1:
        return next(iter(day_countries))
    city_names = {
        str(city.get("name", "")).strip().casefold()
        for city in day_cities if isinstance(city, dict)
    }
    matched = {
        city.get("country", "").strip().upper()
        for city in trip_cities
        if isinstance(city, dict)
        and str(city.get("name", "")).strip().casefold() in city_names
        and city.get("country")
    }
    if len(matched) == 1:
        return next(iter(matched))
    normalized_trip_countries = [
        country.strip().upper() for country in trip_countries
        if isinstance(country, str) and country.strip()
    ]
    return normalized_trip_countries[0] if len(normalized_trip_countries) == 1 else ""
