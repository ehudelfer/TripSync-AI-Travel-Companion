import datetime as dt
import json
from importlib import resources
from decimal import Decimal
from pathlib import Path
from typing import Optional
from uuid import uuid4

import pycountry
from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, Numeric, String, Text, Time, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


DATABASE_PATH = Path(__file__).resolve().parent / "tripsync.db"
engine = create_engine(
    "sqlite:///" + DATABASE_PATH.as_posix(),
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def enable_foreign_keys(dbapi_connection, _connection_record):
    dbapi_connection.execute("PRAGMA foreign_keys=ON")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[int] = mapped_column(primary_key=True)
    access_key: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, unique=True, index=True,
        default=lambda: uuid4().hex
    )
    title: Mapped[str] = mapped_column(String(200))
    destination: Mapped[str] = mapped_column(String(200))
    countries_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    cities_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    timezones_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    currency: Mapped[str] = mapped_column(String(3), default="EUR", server_default="EUR")
    currency_customized: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0"
    )
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    timezone: Mapped[str] = mapped_column(String(100))
    participants_json: Mapped[str] = mapped_column(Text, default="[]")
    agent_generation: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    agent_status: Mapped[str] = mapped_column(String(300), default="Not yet run", server_default="Not yet run")
    days: Mapped[list["DayPlan"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", order_by="DayPlan.date"
    )
    expenses: Mapped[list["Expense"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", order_by="Expense.id"
    )


class DayPlan(Base):
    __tablename__ = "day_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    city: Mapped[str] = mapped_column(String(200), default="")
    cities_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    country: Mapped[str] = mapped_column(String(200), default="", server_default="")
    theme: Mapped[str] = mapped_column(String(200), default="")
    weather_summary: Mapped[str] = mapped_column(String(200), default="")
    packing_tip: Mapped[str] = mapped_column(Text, default="")
    destination_brief: Mapped[str] = mapped_column(Text, default="")
    brief_source_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    trip: Mapped["Trip"] = relationship(back_populates="days")
    activities: Mapped[list["Activity"]] = relationship(
        back_populates="day", cascade="all, delete-orphan",
        order_by="Activity.sort_order, Activity.time, Activity.id"
    )


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("day_plans.id", ondelete="CASCADE"))
    item_type: Mapped[str] = mapped_column(
        String(20), default="attraction", server_default="attraction"
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_timed: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    time: Mapped[dt.time] = mapped_column(Time)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(30))
    location: Mapped[str] = mapped_column(String(200), default="")
    city_tag: Mapped[str] = mapped_column(String(200), default="", server_default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    phone: Mapped[str] = mapped_column(String(50), default="")
    website: Mapped[str] = mapped_column(String(500), default="", server_default="")
    confirmation_code: Mapped[str] = mapped_column(String(100), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    check_in_date: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    check_out_date: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    projected_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0"), server_default="0"
    )
    projected_currency: Mapped[str] = mapped_column(
        String(3), default="EUR", server_default="EUR"
    )
    enriched_address: Mapped[str] = mapped_column(String(300), default="", server_default="")
    enriched_phone: Mapped[str] = mapped_column(String(50), default="", server_default="")
    enriched_website: Mapped[str] = mapped_column(String(500), default="", server_default="")
    enriched_checkin: Mapped[str] = mapped_column(Text, default="", server_default="")
    enriched_summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    enrichment_hours: Mapped[str] = mapped_column(Text, default="", server_default="")
    enrichment_source: Mapped[str] = mapped_column(String(100), default="", server_default="")
    enrichment_source_url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    enrichment_confidence: Mapped[str] = mapped_column(
        String(30), default="unverified", server_default="unverified"
    )
    calendar_uid: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid4()), server_default="")
    day: Mapped["DayPlan"] = relationship(back_populates="activities")


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"))
    day_date: Mapped[dt.date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    category: Mapped[str] = mapped_column(String(30))
    paid_by: Mapped[str] = mapped_column(String(200), default="")
    trip: Mapped["Trip"] = relationship(back_populates="expenses")


class DigestDispatch(Base):
    __tablename__ = "digest_dispatches"

    trip_id: Mapped[int] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), primary_key=True)
    digest_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="claimed")


class Country(Base):
    __tablename__ = "countries"

    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    normalized_name: Mapped[str] = mapped_column(String(200), unique=True)


class CountryTimezone(Base):
    __tablename__ = "country_timezones"

    country_code: Mapped[str] = mapped_column(
        ForeignKey("countries.code", ondelete="CASCADE"), primary_key=True
    )
    timezone: Mapped[str] = mapped_column(String(100), primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Integer, default=False)


def canonical_name(value: str) -> str:
    return " ".join(value.split()).casefold()


def find_trips_by_participant_email(db, email: str):
    normalized_email = email.strip().casefold()
    matches = []
    for trip in db.scalars(select(Trip).order_by(Trip.id.desc())):
        try:
            participants = json.loads(trip.participants_json or "[]")
        except (TypeError, json.JSONDecodeError):
            participants = []
        if any(
            isinstance(participant, str)
            and participant.strip().casefold() == normalized_email
            for participant in participants
        ):
            matches.append(trip)
    return matches


def _country_records():
    by_code = {}
    by_name = {}
    for country in pycountry.countries:
        name = " ".join(getattr(country, "common_name", country.name).split()).upper()
        normalized = canonical_name(name)
        code = country.alpha_2.upper()
        if code in by_code or normalized in by_name:
            raise RuntimeError(f"Duplicate canonical country source entry: {code} {name}")
        record = {"code": code, "name": name, "normalized_name": normalized}
        by_code[code] = record
        by_name[normalized] = record
    return list(by_code.values())


def _timezone_records():
    try:
        zone_tab = resources.files("tzdata.zoneinfo").joinpath("zone.tab")
        lines = zone_tab.read_text(encoding="utf-8").splitlines()
    except (ModuleNotFoundError, FileNotFoundError, AttributeError) as exc:
        raise RuntimeError("IANA timezone country mapping is unavailable; install the tzdata package") from exc
    records = []
    seen = set()
    for line in lines:
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 3:
            continue
        country_code, timezone = fields[0].strip().upper(), fields[2].strip()
        for code in country_code.split(","):
            key = (code, timezone.casefold())
            if key in seen:
                continue
            seen.add(key)
            records.append({"country_code": code, "timezone": timezone})
    return records


def seed_country_catalog(db):
    country_records = _country_records()
    existing_codes = set(db.scalars(select(Country.code)))
    existing_names = set(db.scalars(select(Country.normalized_name)))
    for record in country_records:
        if record["code"] not in existing_codes and record["normalized_name"] not in existing_names:
            db.add(Country(**record))
            existing_codes.add(record["code"])
            existing_names.add(record["normalized_name"])
    db.flush()

    existing_zones = set(db.execute(select(CountryTimezone.country_code, CountryTimezone.timezone)).all())
    records_by_country = {}
    for record in _timezone_records():
        if record["country_code"] in existing_codes:
            records_by_country.setdefault(record["country_code"], []).append(record["timezone"])
    for code, timezones in records_by_country.items():
        for index, timezone in enumerate(timezones):
            if (code, timezone) not in existing_zones:
                db.add(CountryTimezone(
                    country_code=code, timezone=timezone, is_primary=(index == 0)
                ))
    db.commit()


def initialize_database(database_engine=engine):
    Base.metadata.create_all(database_engine)
    with database_engine.begin() as connection:
        trip_columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(trips)")
        }
        day_columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info(day_plans)")
        }
        if "countries_json" not in trip_columns:
            connection.exec_driver_sql(
                "ALTER TABLE trips ADD COLUMN countries_json TEXT NOT NULL DEFAULT '[]'"
            )
        if "country" not in day_columns:
            connection.exec_driver_sql(
                "ALTER TABLE day_plans ADD COLUMN country VARCHAR(200) NOT NULL DEFAULT ''"
            )
        additions = {
            "trips": {
                "access_key": "VARCHAR(64) NOT NULL DEFAULT ''",
                "cities_json": "TEXT NOT NULL DEFAULT '[]'",
                "timezones_json": "TEXT NOT NULL DEFAULT '[]'",
                "currency": "VARCHAR(3) NOT NULL DEFAULT 'EUR'",
                "currency_customized": "INTEGER NOT NULL DEFAULT 0",
                "agent_generation": "INTEGER NOT NULL DEFAULT 0",
                "agent_status": "VARCHAR(300) NOT NULL DEFAULT 'Not yet run'",
            },
            "day_plans": {
                "brief_source_url": "TEXT NOT NULL DEFAULT ''",
                "cities_json": "TEXT NOT NULL DEFAULT '[]'",
            },
            "activities": {
                "item_type": "VARCHAR(20) NOT NULL DEFAULT 'attraction'",
                "sort_order": "INTEGER NOT NULL DEFAULT 0",
                "is_timed": "INTEGER NOT NULL DEFAULT 1",
                "website": "VARCHAR(500) NOT NULL DEFAULT ''",
                "city_tag": "VARCHAR(200) NOT NULL DEFAULT ''",
                "latitude": "REAL",
                "longitude": "REAL",
                "check_in_date": "DATE",
                "check_out_date": "DATE",
                "projected_amount": "NUMERIC(12, 2) NOT NULL DEFAULT 0",
                "projected_currency": "VARCHAR(3) NOT NULL DEFAULT 'EUR'",
                "enriched_address": "VARCHAR(300) NOT NULL DEFAULT ''",
                "enriched_phone": "VARCHAR(50) NOT NULL DEFAULT ''",
                "enriched_website": "VARCHAR(500) NOT NULL DEFAULT ''",
                "enriched_checkin": "TEXT NOT NULL DEFAULT ''",
                "enriched_summary": "TEXT NOT NULL DEFAULT ''",
                "enrichment_hours": "TEXT NOT NULL DEFAULT ''",
                "enrichment_source": "VARCHAR(100) NOT NULL DEFAULT ''",
                "enrichment_source_url": "VARCHAR(500) NOT NULL DEFAULT ''",
                "enrichment_confidence": "VARCHAR(30) NOT NULL DEFAULT 'unverified'",
                "calendar_uid": "VARCHAR(36) NOT NULL DEFAULT ''",
            },
        }
        for table, columns in additions.items():
            existing = {
                row[1] for row in connection.exec_driver_sql(
                    f"PRAGMA table_info({table})"
                ).fetchall()
            }
            for name, definition in columns.items():
                if name not in existing:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
                    existing.add(name)
    with database_engine.begin() as connection:
        trip_access_keys = connection.exec_driver_sql(
            "SELECT id FROM trips WHERE access_key = '' OR access_key IS NULL"
        ).fetchall()
        for (trip_id,) in trip_access_keys:
            connection.exec_driver_sql(
                "UPDATE trips SET access_key = ? WHERE id = ?",
                (uuid4().hex, trip_id),
            )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_trips_access_key ON trips(access_key)"
        )
        activity_ids = connection.exec_driver_sql(
            "SELECT id FROM activities WHERE calendar_uid = '' OR calendar_uid IS NULL"
        ).fetchall()
        for (activity_id,) in activity_ids:
            connection.exec_driver_sql(
                "UPDATE activities SET calendar_uid = ? WHERE id = ? AND (calendar_uid = '' OR calendar_uid IS NULL)",
                (str(uuid4()), activity_id),
            )
        connection.exec_driver_sql(
            "UPDATE activities SET item_type = CASE category "
            "WHEN 'Accommodation' THEN 'accommodation' "
            "WHEN 'Rental' THEN 'accommodation' "
            "ELSE 'attraction' END "
            "WHERE item_type IS NULL OR item_type = '' OR item_type = 'attraction'"
        )
        connection.exec_driver_sql(
            "UPDATE activities SET sort_order = id WHERE sort_order = 0 OR sort_order IS NULL"
        )
        day_rows = connection.exec_driver_sql(
            "SELECT id, city, cities_json FROM day_plans WHERE cities_json IS NULL OR cities_json = '[]'"
        ).fetchall()
        for day_id, city, _cities_json in day_rows:
            legacy = json.dumps([{"name": city, "label": city}]) if city else "[]"
            connection.exec_driver_sql(
                "UPDATE day_plans SET cities_json = ? WHERE id = ?", (legacy, day_id)
            )
    with sessionmaker(bind=database_engine)() as session:
        seed_country_catalog(session)
