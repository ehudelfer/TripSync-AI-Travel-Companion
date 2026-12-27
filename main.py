import json
import logging
import math
import os
import re
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
import httpx
import pycountry
from dotenv import load_dotenv
from email_validator import EmailNotValidError
from pydantic import BaseModel, ConfigDict, Field
from fastapi import BackgroundTasks, Body, Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, selectinload, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from database import (
    Activity,
    Country,
    CountryTimezone,
    DayPlan,
    DigestDispatch,
    Expense,
    SessionLocal,
    Trip,
    canonical_name,
    find_trips_by_participant_email,
    initialize_database,
    seed_country_catalog,
)
from agents import refresh_trip
from agents.briefing_agent import dispatch_trip_created, deliver_trip_created, export_calendar
from agents.enrichment_agent import ITEM_TYPES
from email_utils import normalize_email, normalize_recipients
from travel_links import (
    activity_navigation_location,
    activity_phone,
    activity_website,
    directions_url,
    navigation_url,
    phone_url,
    route_directions_url,
    normalize_website_url,
    safe_website_url,
)


ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
logger = logging.getLogger(__name__)
ACTIVITY_CATEGORIES = (
    "Accommodation", "Transportation", "Activity", "Admin", "Restaurant",
    "Rental", "Food", "Leisure", "Shopping", "Other",
)
EXPENSE_CATEGORIES = ("Food", "Transportation", "Accommodation", "Leisure", "Other")
ITEM_CATEGORY_DEFAULTS = {
    "destination": "Transportation",
    "attraction": "Leisure",
    "activity": "Leisure",
    "accommodation": "Accommodation",
    "dining": "Food",
    "transit": "Transportation",
    "rental": "Rental",
    "ticket": "Leisure",
    "shopping": "Other",
}
COUNTRY_CURRENCY_CODES = {
    "AD": "EUR", "AE": "AED", "AF": "AFN", "AG": "XCD", "AL": "ALL", "AM": "AMD",
    "AO": "AOA", "AR": "ARS", "AT": "EUR", "AU": "AUD", "AZ": "AZN", "BA": "BAM",
    "BB": "BBD", "BD": "BDT", "BE": "EUR", "BF": "XOF", "BG": "BGN", "BH": "BHD",
    "BI": "BIF", "BJ": "XOF", "BN": "BND", "BO": "BOB", "BR": "BRL", "BS": "BSD",
    "BT": "BTN", "BW": "BWP", "BY": "BYN", "BZ": "BZD", "CA": "CAD", "CD": "CDF",
    "CF": "XAF", "CG": "XAF", "CH": "CHF", "CI": "XOF", "CL": "CLP", "CM": "XAF",
    "CN": "CNY", "CO": "COP", "CR": "CRC", "CU": "CUP", "CV": "CVE", "CY": "EUR",
    "CZ": "CZK", "DE": "EUR", "DJ": "DJF", "DK": "DKK", "DM": "XCD", "DO": "DOP",
    "DZ": "DZD", "EC": "USD", "EE": "EUR", "EG": "EGP", "ER": "ERN", "ES": "EUR",
    "ET": "ETB", "FI": "EUR", "FJ": "FJD", "FM": "USD", "FR": "EUR", "GA": "XAF",
    "GB": "GBP", "GD": "XCD", "GE": "GEL", "GH": "GHS", "GM": "GMD", "GN": "GNF",
    "GQ": "XAF", "GR": "EUR", "GT": "GTQ", "GW": "XOF", "GY": "GYD", "HN": "HNL",
    "HR": "EUR", "HT": "HTG", "HU": "HUF", "ID": "IDR", "IE": "EUR", "IL": "ILS",
    "IN": "INR", "IQ": "IQD", "IR": "IRR", "IS": "ISK", "IT": "EUR", "JM": "JMD",
    "JO": "JOD", "JP": "JPY", "KE": "KES", "KG": "KGS", "KH": "KHR", "KI": "AUD",
    "KM": "KMF", "KN": "XCD", "KP": "KPW", "KR": "KRW", "KW": "KWD", "KZ": "KZT",
    "LA": "LAK", "LB": "LBP", "LC": "XCD", "LI": "CHF", "LK": "LKR", "LR": "LRD",
    "LS": "LSL", "LT": "EUR", "LU": "EUR", "LV": "EUR", "LY": "LYD", "MA": "MAD",
    "MC": "EUR", "MD": "MDL", "ME": "EUR", "MG": "MGA", "MH": "USD", "MK": "MKD",
    "ML": "XOF", "MM": "MMK", "MN": "MNT", "MR": "MRU", "MT": "EUR", "MU": "MUR",
    "MV": "MVR", "MW": "MWK", "MX": "MXN", "MY": "MYR", "MZ": "MZN", "NA": "NAD",
    "NE": "XOF", "NG": "NGN", "NI": "NIO", "NL": "EUR", "NO": "NOK", "NP": "NPR",
    "NR": "AUD", "NZ": "NZD", "OM": "OMR", "PA": "PAB", "PE": "PEN", "PG": "PGK",
    "PH": "PHP", "PK": "PKR", "PL": "PLN", "PS": "ILS", "PT": "EUR", "PW": "USD",
    "PY": "PYG", "QA": "QAR", "RO": "RON", "RS": "RSD", "RU": "RUB", "RW": "RWF",
    "SA": "SAR", "SB": "SBD", "SC": "SCR", "SD": "SDG", "SE": "SEK", "SG": "SGD",
    "SI": "EUR", "SK": "EUR", "SL": "SLE", "SM": "EUR", "SN": "XOF", "SO": "SOS",
    "SR": "SRD", "SS": "SSP", "ST": "STN", "SV": "USD", "SY": "SYP", "SZ": "SZL",
    "TD": "XAF", "TG": "XOF", "TH": "THB", "TJ": "TJS", "TL": "USD", "TM": "TMT",
    "TN": "TND", "TO": "TOP", "TR": "TRY", "TT": "TTD", "TV": "AUD", "TW": "TWD",
    "TZ": "TZS", "UA": "UAH", "UG": "UGX", "US": "USD", "UY": "UYU", "UZ": "UZS",
    "VC": "XCD", "VE": "VES", "VN": "VND", "VU": "VUV", "WS": "WST", "YE": "YER",
    "ZA": "ZAR", "ZM": "ZMW", "ZW": "USD",
}
CURRENCY_SYMBOLS = {
    "AED": "د.إ", "ARS": "$", "AUD": "$", "BRL": "R$", "CAD": "$", "CHF": "Fr",
    "CNY": "¥", "CZK": "Kč", "DKK": "kr", "EGP": "£", "EUR": "€", "GBP": "£",
    "HKD": "$", "HUF": "Ft", "IDR": "Rp", "ILS": "₪", "INR": "₹", "JPY": "¥",
    "KRW": "₩", "MXN": "$", "NOK": "kr", "NZD": "$", "PLN": "zł", "RUB": "₽",
    "SEK": "kr", "SGD": "$", "THB": "฿", "TRY": "₺", "TWD": "$", "UAH": "₴",
    "USD": "$", "ZAR": "R",
}
@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="TripSync", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://ehudelfer.github.io",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:8001",
        "http://localhost:8001",
    ],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/sample_data", StaticFiles(directory=ROOT / "sample_data"), name="sample_data")
templates = Jinja2Templates(directory=ROOT / "templates")


templates.env.globals.update(navigation_url=navigation_url, phone_url=phone_url, quote=quote)
templates.env.globals.update(activity_website=activity_website)
templates.env.filters["money"] = lambda value: format(value, ".2f")


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException):
    if "application/json" in request.headers.get("accept", ""):
        if isinstance(exc.detail, dict):
            field = str(exc.detail.get("field", "form"))
            detail = str(exc.detail.get("message", "Request could not be completed"))
        else:
            field, detail = "form", str(exc.detail or "Request could not be completed")
        return JSONResponse(status_code=exc.status_code, content={
            "detail": detail, "errors": [{"field": field, "message": detail}],
        })
    if "text/html" in request.headers.get("accept", ""):
        return templates.TemplateResponse(
            request=request, name="error.html",
            context={"message": str(exc.detail)}, status_code=exc.status_code, headers=exc.headers,
        )
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def handle_form_error(request: Request, exc: RequestValidationError):
    errors = []
    for error in exc.errors():
        location = [str(part) for part in error.get("loc", []) if part not in ("body", "query")]
        field = location[-1] if location else "form"
        messages = {
            "check_in_date": "Enter a valid check-in date or leave it blank",
            "check_out_date": "Enter a valid check-out date or leave it blank",
            "projected_amount": "Projected cost must be a valid number of 0 or greater",
            "website": "Enter a valid website URL or leave it blank",
            "time": "Enter a valid time using HH:MM, or leave it blank",
        }
        errors.append({
            "field": field,
            "message": messages.get(field, error.get("msg", "Invalid value")),
        })
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse(status_code=422, content={
            "detail": "Check the highlighted fields and try again.",
            "errors": errors,
        })
    if "text/html" in request.headers.get("accept", ""):
        return templates.TemplateResponse(
            request=request, name="error.html",
            context={"message": "Invalid input. Check the form fields and try again."}, status_code=422,
        )
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception):
    logger.exception("Unhandled request failure", exc_info=exc)
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse(status_code=500, content={
            "detail": "The dashboard could not save this change. Please try again.",
            "errors": [{
                "field": "form",
                "message": "The dashboard could not save this change. Please try again.",
            }],
        })
    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context={"message": "Something went wrong. Please reload and try again."},
        status_code=500,
    )


def get_db():
    with SessionLocal() as db:
        yield db


@app.get("/service-worker.js", include_in_schema=False)
def service_worker():
    return FileResponse(
        ROOT / "static" / "service-worker.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/agents/cloud_agent.js", include_in_schema=False)
def cloud_agent():
    return FileResponse(
        ROOT / "agents" / "cloud_agent.js",
        media_type="application/javascript",
    )


def trip_or_404(db: Session, trip_id: int) -> Trip:
    trip = db.scalar(
        select(Trip)
        .options(selectinload(Trip.days).selectinload(DayPlan.activities), selectinload(Trip.expenses))
        .where(Trip.id == trip_id)
    )
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


def parse_day_cities(day: DayPlan) -> list[dict]:
    try:
        cities = json.loads(day.cities_json or "[]")
    except (TypeError, json.JSONDecodeError):
        cities = []
    if cities:
        return [
            city if isinstance(city, dict) else {"name": str(city), "label": str(city)}
            for city in cities
        ]
    if day.city:
        return [{"name": day.city, "label": day.city}]
    return []


def normalize_day_cities(
    values: list[str], trip: Trip, day: Optional[DayPlan] = None
) -> list[dict]:
    available = {
        canonical_name(city["name"]): city
        for city in json.loads(trip.cities_json or "[]")
        if isinstance(city, dict) and city.get("name")
    }
    if day:
        available.update({
            canonical_name(city["name"]): city
            for city in parse_day_cities(day)
            if city.get("name")
        })
    selected = []
    seen = set()
    for raw in values:
        try:
            item = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=422, detail="Select day cities from the trip's city suggestions"
            ) from exc
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Select valid day cities")
        name = " ".join(str(item.get("name", "")).split())
        key = canonical_name(name)
        if key not in available:
            raise HTTPException(
                status_code=422,
                detail=f"{name or 'City'} is not part of this trip",
            )
        if key not in seen:
            selected.append(available[key])
            seen.add(key)
    return selected


def redirect_to_trip(trip_id: int):
    return RedirectResponse(url=f"/trips/{trip_id}", status_code=303)


def schedule_refresh(db: Session, tasks: BackgroundTasks, trip_id: int):
    db.flush()
    db.execute(
        update(Trip).where(Trip.id == trip_id)
        .values(agent_generation=Trip.agent_generation + 1, agent_status="Refreshing")
    )
    generation = db.scalar(select(Trip.agent_generation).where(Trip.id == trip_id))
    db.commit()
    tasks.add_task(refresh_trip, sessionmaker(bind=db.get_bind()), trip_id, generation)


@app.post("/trips/{trip_id}/refresh-agents")
def refresh_agents(trip_id: int, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    trip_or_404(db, trip_id)
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.get("/trips/{trip_id}/agent-status")
def agent_status(trip_id: int, db: Session = Depends(get_db)):
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    return {"status": trip.agent_status}


def ensure_country_catalog(db: Session):
    if db.scalar(select(Country.code).limit(1)) is None:
        seed_country_catalog(db)


def validate_countries(countries: list[str], db: Session) -> tuple[list[str], list[Country]]:
    ensure_country_catalog(db)
    requested = [canonical_name(country) for country in countries if canonical_name(country)]
    if not requested:
        raise HTTPException(status_code=422, detail="Select at least one valid country")
    records = db.scalars(
        select(Country).where(Country.normalized_name.in_(set(requested)))
    ).all()
    by_name = {record.normalized_name: record for record in records}
    if any(name not in by_name for name in requested):
        raise HTTPException(status_code=422, detail="Select at least one valid country")
    selected = []
    seen_codes = set()
    for name in requested:
        record = by_name[name]
        if record.code not in seen_codes:
            selected.append(record)
            seen_codes.add(record.code)
    return [record.name for record in selected], selected


def currency_catalog() -> list[dict[str, str]]:
    currencies = []
    for code in sorted(set(COUNTRY_CURRENCY_CODES.values())):
        currency = pycountry.currencies.get(alpha_3=code)
        if currency:
            currencies.append({
                "code": code,
                "name": currency.name,
                "symbol": CURRENCY_SYMBOLS.get(code, ""),
                "label": f"{code} – {currency.name}" + (
                    f" ({CURRENCY_SYMBOLS[code]})" if code in CURRENCY_SYMBOLS else ""
                ),
            })
    known = {item["code"] for item in currencies}
    for currency in sorted(pycountry.currencies, key=lambda item: item.alpha_3):
        if currency.alpha_3 and currency.alpha_3 not in known:
            currencies.append({
                "code": currency.alpha_3,
                "name": currency.name,
                "symbol": CURRENCY_SYMBOLS.get(currency.alpha_3, ""),
                "label": f"{currency.alpha_3} – {currency.name}" + (
                    f" ({CURRENCY_SYMBOLS[currency.alpha_3]})"
                    if currency.alpha_3 in CURRENCY_SYMBOLS else ""
                ),
            })
    return currencies


def validate_currency(value: str) -> str:
    code = " ".join(value.split()).upper()
    if not re.fullmatch(r"[A-Z]{3}", code) or not any(
        item["code"] == code for item in currency_catalog()
    ):
        raise HTTPException(status_code=422, detail="Select a valid ISO 4217 currency")
    return code


def default_currency(country_records: list[Country]) -> str:
    if not country_records:
        return "EUR"
    return COUNTRY_CURRENCY_CODES.get(country_records[0].code, "USD")


def derive_timezones(country_records: list[Country], db: Session) -> tuple[str, list[str]]:
    if not country_records:
        return "", []
    primary = ""
    applicable = []
    seen = set()
    for index, country in enumerate(country_records):
        records = db.scalars(
            select(CountryTimezone)
            .where(CountryTimezone.country_code == country.code)
            .order_by(CountryTimezone.is_primary.desc(), CountryTimezone.timezone)
        ).all()
        zones = [record.timezone for record in records] or ["Etc/UTC"]
        if index == 0:
            primary = zones[0]
        for timezone in zones:
            if timezone not in seen:
                applicable.append(timezone)
                seen.add(timezone)
    return primary, applicable


def validate_cities(
    values: list[str], selected_records: list[Country], destination: str
) -> list[dict[str, str]]:
    countries_by_code = {record.code: record for record in selected_records}
    selected = []
    seen = set()
    for raw in values:
        try:
            item = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail="Select cities from the suggestions") from exc
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Select cities from the suggestions")
        name = " ".join(str(item.get("name", "")).split())
        region = " ".join(str(item.get("region", "")).split())
        code = str(item.get("country_code", "")).strip().upper()
        if not name or code not in countries_by_code:
            raise HTTPException(
                status_code=422, detail="Each city must belong to a selected country"
            )
        if len(name) > 200 or len(region) > 200:
            raise HTTPException(status_code=422, detail="City or region is too long")
        country = countries_by_code[code]
        label_parts = [name]
        if region and canonical_name(region) != canonical_name(name):
            label_parts.append(region)
        if canonical_name(country.name) != canonical_name(label_parts[-1]):
            label_parts.append(country.name)
        key = (canonical_name(name), canonical_name(region), code)
        if key in seen:
            continue
        seen.add(key)
        selected.append({
            "name": name,
            "region": region,
            "country": country.name,
            "country_code": code,
            "label": ", ".join(label_parts),
        })
    if not selected and destination.strip():
        name = " ".join(destination.split())
        if len(name) > 200:
            raise HTTPException(status_code=422, detail="Destination is too long")
        country = selected_records[0] if len(selected_records) == 1 else None
        selected.append({
            "name": name,
            "region": "",
            "country": country.name if country else "",
            "country_code": country.code if country else "",
            "label": name,
        })
    if not selected:
        raise HTTPException(status_code=422, detail="Select at least one city from the suggestions")
    return selected


def trip_timezone_state(selected_records: list[Country], db: Session) -> tuple[str, str]:
    primary, applicable = derive_timezones(selected_records, db)
    return primary, json.dumps(applicable)


@app.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    trips = db.scalars(select(Trip).order_by(Trip.id.desc())).all()
    return templates.TemplateResponse(
        request=request, name="index.html",
        context={"trips": trips, "trip": None, "currencies": currency_catalog()},
    )


@app.get("/api/countries")
def list_countries(q: str = Query("", max_length=100), db: Session = Depends(get_db)):
    query = canonical_name(q)
    if not query:
        return []
    ensure_country_catalog(db)
    records = db.scalars(
        select(Country)
        .where(Country.normalized_name.contains(query))
        .order_by(Country.name)
        .limit(20)
    ).all()
    return [{"code": record.code, "name": record.name} for record in records]


@app.get("/api/currencies")
def list_currencies(q: str = Query("", max_length=100)):
    query = canonical_name(q)
    currencies = currency_catalog()
    if query:
        currencies = [
            item for item in currencies
            if query in canonical_name(f"{item['code']} {item['name']} {item['symbol']}")
        ]
    return currencies


def normalize_lookup_email(value: str) -> str:
    email = value.strip()
    if not email or len(email) > 320:
        raise HTTPException(
            status_code=422,
            detail={"field": "email", "message": "Enter a valid email address"},
        )
    try:
        return normalize_email(email)
    except EmailNotValidError as exc:
        raise HTTPException(
            status_code=422,
            detail={"field": "email", "message": "Enter a valid email address"},
        ) from exc


def stored_list(value: str) -> list:
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def trip_lookup_response(value: str, db: Session):
    email = normalize_lookup_email(value)
    matches = find_trips_by_participant_email(db, email)
    return {
        "email": email,
        "count": len(matches),
        "trips": [{
            "id": trip.id,
            "title": trip.title,
            "destination": trip.destination,
            "countries": stored_list(trip.countries_json),
            "cities": stored_list(trip.cities_json),
            "start_date": trip.start_date.isoformat(),
            "end_date": trip.end_date.isoformat(),
            "url": f"/trips/{trip.id}",
        } for trip in matches],
    }


class TripConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str = Field(min_length=1, max_length=128)
    access_key: str = Field(pattern=r"^[0-9a-f]{32}$")
    title: str = Field(default="TripSync trip", max_length=200)
    destination: str = Field(default="", max_length=200)
    countries: list[str] = Field(default_factory=list)
    cities: list[dict] = Field(default_factory=list)
    start_date: date
    end_date: date
    timezone: str = Field(default="Etc/UTC", max_length=100)
    timezones: list[str] = Field(default_factory=list)
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    recipients: list[str] = Field(min_length=1)


def derive_dashboard_url(
    request: Request, trip_id: str, access_key: str
) -> str:
    configured_base = os.getenv("TRIPSYNC_DASHBOARD_BASE_URL", "").strip()
    if configured_base:
        parsed = urlsplit(configured_base)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise RuntimeError("TRIPSYNC_DASHBOARD_BASE_URL must be an absolute HTTP(S) URL")
        query = parse_qsl(parsed.query, keep_blank_values=True)
        query = [
            item for item in query
            if item[0] not in {"trip", "trip_id", "access", "access_key"}
        ]
        query.extend([("trip_id", trip_id), ("access", access_key)])
        return urlunsplit((
            parsed.scheme, parsed.netloc, parsed.path or "/", urlencode(query), ""
        ))
    return (
        f"{str(request.base_url).rstrip('/')}/trips/{quote(trip_id, safe='')}"
        f"?access={quote(access_key, safe='')}"
    )


@app.post("/trips/lookup")
def lookup_trips_by_email(
    email: str = Form(...),
    db: Session = Depends(get_db),
):
    return trip_lookup_response(email, db)


@app.get("/api/trips/by-email")
def api_lookup_trips_by_email(
    email: str = Query(..., max_length=320),
    db: Session = Depends(get_db),
):
    return trip_lookup_response(email, db)


@app.post("/api/trips/send-confirmation")
def api_send_trip_confirmation(
    request: Request,
    payload: TripConfirmationRequest = Body(...),
):
    try:
        recipients = normalize_recipients(payload.recipients)
    except EmailNotValidError as exc:
        raise HTTPException(status_code=422, detail={
            "field": "recipients",
            "message": "Enter valid participant email addresses",
        }) from exc
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=422, detail="End date must be on or after start date")
    trip = Trip(
        id=None,
        access_key=payload.access_key,
        title=" ".join(payload.title.split()),
        destination=payload.destination,
        countries_json=json.dumps(payload.countries),
        cities_json=json.dumps(payload.cities),
        timezones_json=json.dumps(payload.timezones),
        start_date=payload.start_date,
        end_date=payload.end_date,
        timezone=payload.timezone,
        participants_json=json.dumps(recipients),
    )
    dashboard_url = derive_dashboard_url(request, payload.trip_id, payload.access_key)
    try:
        status = deliver_trip_created(trip, dashboard_url, recipients=recipients)
        logger.info(
            "Static trip confirmation request completed status=%s recipients=%s",
            status, recipients,
        )
        return {"status": status, "recipients": recipients}
    except Exception as exc:
        logger.error(
            "Static trip confirmation failed recipients=%s: %s",
            recipients, exc, exc_info=True,
        )
        raise HTTPException(
            status_code=502,
            detail=f"Confirmation email could not be sent: {exc}",
        ) from exc


@app.get("/api/timezones")
def list_timezones(
    countries: list[str] = Query([]), db: Session = Depends(get_db)
):
    selected_names, selected_records = validate_countries(countries, db)
    primary, applicable = derive_timezones(selected_records, db)
    return {
        "primary": primary,
        "timezones": applicable,
        "countries": selected_names,
        "currency": default_currency(selected_records),
        "fallback": "Etc/UTC is used only when IANA has no country-specific entry.",
    }


@app.get("/api/trips/{trip_id}/itinerary")
def itinerary_api(trip_id: int, response: Response, db: Session = Depends(get_db)):
    trip = trip_or_404(db, trip_id)
    response.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    days = []
    for day in trip.days:
        activities = []
        for activity in day.activities:
            place = activity_navigation_location(activity)
            address = activity.address or (
                activity.enriched_address if activity.enrichment_source == "OpenStreetMap" else ""
            )
            activities.append({
                "id": activity.id, "time": activity.time.isoformat(timespec="minutes"),
                "is_timed": activity.is_timed, "city_tag": activity.city_tag,
                "title": activity.title, "item_type": activity.item_type,
                "sort_order": activity.sort_order, "category": activity.category,
                "location": activity.location, "address": address,
                "latitude": activity.latitude, "longitude": activity.longitude,
                "phone": activity_phone(activity),
                "website": activity_website(activity),
                "confirmation_code": activity.confirmation_code, "notes": activity.notes,
                "projected_amount": format(activity.projected_amount, ".2f"),
                "projected_currency": activity.projected_currency,
                "check_in_date": activity.check_in_date, "check_out_date": activity.check_out_date,
                "summary": activity.enriched_summary, "hours": activity.enrichment_hours,
                "enrichment_source": activity.enrichment_source,
                "enrichment_source_url": activity.enrichment_source_url,
                "enrichment_confidence": activity.enrichment_confidence,
                "manual_overrides": [
                    field for field in ("address", "phone", "website", "notes")
                    if getattr(activity, field)
                ],
                "data_source": (
                    "user"
                    if any((activity.address, activity.phone, activity.website, activity.notes))
                    else "demo" if "demo" in activity.enrichment_source.casefold()
                    else "enriched" if activity.enrichment_source
                    else "none"
                ),
                "checkin": activity.enriched_checkin if activity.enrichment_source == "OpenStreetMap" else "",
                "google_maps_url": navigation_url(place, "google") if place else "",
                "waze_url": navigation_url(place, "waze") if place else "",
            })
        days.append({
            "id": day.id, "date": day.date, "city": day.city,
            "cities": parse_day_cities(day), "country": day.country,
            "name": day.theme, "theme": day.theme,
            "weather_summary": day.weather_summary, "packing_tip": day.packing_tip,
            "destination_brief": day.destination_brief, "activities": activities,
        })
    return {
        "id": trip.id, "access_key": trip.access_key,
        "title": trip.title, "destination": trip.destination,
        "countries": json.loads(trip.countries_json), "cities": json.loads(trip.cities_json or "[]"),
        "currency": trip.currency, "currency_customized": trip.currency_customized,
        "start_date": trip.start_date,
        "end_date": trip.end_date, "timezone": trip.timezone,
        "timezones": json.loads(trip.timezones_json or "[]"),
        "participants": json.loads(trip.participants_json), "days": days,
        "expenses": [{
            "id": expense.id, "day_date": expense.day_date, "title": expense.title,
            "amount": format(expense.amount, ".2f"), "currency": expense.currency,
            "category": expense.category, "paid_by": expense.paid_by,
        } for expense in trip.expenses],
    }


@app.get("/api/places")
async def search_places(
    q: str = Query(..., min_length=2, max_length=200),
    city: str = Query("", max_length=200),
    country: list[str] = Query([]),
):
    country_codes = []
    for code in country:
        normalized = code.strip().upper()
        country_record = pycountry.countries.get(alpha_2=normalized)
        if normalized and country_record is None:
            try:
                country_record = pycountry.countries.lookup(code)
            except LookupError:
                country_record = None
        if normalized and country_record is None:
            raise HTTPException(status_code=422, detail="Invalid country code")
        resolved = country_record.alpha_2 if country_record else ""
        if resolved and resolved not in country_codes:
            country_codes.append(resolved)
    query = ", ".join(part for part in (q.strip(), city.strip()) if part)
    params = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "namedetails": 1,
        "limit": 6,
        "accept-language": "en",
    }
    if country_codes:
        params["countrycodes"] = ",".join(country_codes[:20]).lower()
    try:
        async with httpx.AsyncClient(timeout=5.0, headers={
            "User-Agent": "TripSync/1.0 (travel itinerary planner)"
        }) as client:
            response = await client.get("https://nominatim.openstreetmap.org/search", params=params)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Place search is unavailable") from exc
    if not isinstance(payload, list):
        raise HTTPException(status_code=503, detail="Place search returned an invalid response")
    results = []
    for place in payload:
        if not isinstance(place, dict):
            continue
        display_name = " ".join(str(place.get("display_name") or "").split())
        namedetails = place.get("namedetails")
        name = place.get("name")
        if not name and isinstance(namedetails, dict):
            name = namedetails.get("name")
        name = " ".join(str(name or display_name.split(",")[0]).split())
        try:
            latitude = float(place["lat"])
            longitude = float(place["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if display_name and name:
            results.append({
                "place_name": name,
                "location": name,
                "address": display_name,
                "lat": latitude,
                "lon": longitude,
            })
    return results


@app.get("/api/geo/reverse")
async def reverse_geocode(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    params = {
        "lat": lat,
        "lon": lon,
        "format": "jsonv2",
        "addressdetails": 1,
        "namedetails": 1,
        "accept-language": "en",
    }
    try:
        async with httpx.AsyncClient(timeout=5.0, headers={
            "User-Agent": "TripSync/1.0 (travel itinerary planner)"
        }) as client:
            response = await client.get(
                "https://nominatim.openstreetmap.org/reverse", params=params
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail="Address lookup is unavailable"
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=503, detail="Address lookup returned an invalid response"
        )
    address = " ".join(str(payload.get("display_name") or "").split())
    details = payload.get("address") if isinstance(payload.get("address"), dict) else {}
    namedetails = (
        payload.get("namedetails")
        if isinstance(payload.get("namedetails"), dict) else {}
    )
    place_name = (
        payload.get("name")
        or namedetails.get("name")
        or details.get("amenity")
        or details.get("tourism")
        or details.get("building")
        or details.get("road")
        or (address.split(",")[0] if address else "")
    )
    place_name = " ".join(str(place_name or "").split())
    return {
        "place_name": place_name,
        "location": place_name,
        "address": address,
        "lat": lat,
        "lon": lon,
    }


@app.get("/destinations")
async def search_destinations(
    q: str = Query(..., min_length=2, max_length=100),
    country: list[str] = Query([]),
):
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two characters")
    country_codes = []
    for code in country:
        normalized = code.strip().upper()
        if normalized and pycountry.countries.get(alpha_2=normalized) is None:
            raise HTTPException(status_code=422, detail="Invalid country code")
        if normalized and normalized not in country_codes:
            country_codes.append(normalized)
    if len(country) > 20:
        raise HTTPException(status_code=422, detail="Invalid country code")
    results = []
    seen = set()
    search_codes = country_codes or [""]
    for country_code in search_codes:
        params = {"name": q, "count": 10, "language": "en", "format": "json"}
        if country_code:
            params["countryCode"] = country_code
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search", params=params
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(status_code=503, detail="Destination search is unavailable") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("results", []), list):
            raise HTTPException(
                status_code=503, detail="Destination search returned an invalid response"
            )
        for location in payload.get("results", []):
            if not isinstance(location, dict):
                continue
            name, region, country_name, timezone = (
                location.get("name"), location.get("admin1"),
                location.get("country"), location.get("timezone"),
            )
            result_code = location.get("country_code", country_code)
            if not all(
                isinstance(value, str) and value
                for value in (name, country_name, timezone)
            ):
                continue
            if not isinstance(result_code, str):
                result_code = ""
            result_code = result_code.upper()
            if country_codes and result_code not in country_codes:
                result_code = country_code
            parts = [name]
            if isinstance(region, str) and region and region.casefold() != name.casefold():
                parts.append(region)
            else:
                region = ""
            if country_name.casefold() != parts[-1].casefold():
                parts.append(country_name)
            key = (canonical_name(name), canonical_name(region), result_code)
            if key in seen:
                continue
            seen.add(key)
            results.append({
                "name": name,
                "region": region,
                "country": country_name,
                "country_code": result_code,
                "label": ", ".join(parts),
                "timezone": timezone,
            })
    return results


@app.get("/trips/{trip_id}")
def view_trip(trip_id: int, request: Request, db: Session = Depends(get_db)):
    trip = trip_or_404(db, trip_id)
    totals = defaultdict(Decimal)
    daily_totals = defaultdict(Decimal)
    for expense in trip.expenses:
        totals[(expense.currency, expense.category)] += expense.amount
        daily_totals[(expense.day_date, expense.currency)] += expense.amount
    projected_totals = defaultdict(Decimal)
    projected_daily = defaultdict(Decimal)
    for day in trip.days:
        for activity in day.activities:
            if activity.projected_amount:
                key = (activity.projected_currency, activity.item_type)
                projected_totals[key] += activity.projected_amount
                projected_daily[(day.date, activity.projected_currency)] += activity.projected_amount
    routes = {}
    day_route_stops = {}
    for day in trip.days:
        previous = ""
        stops = []
        for activity in sorted(
            day.activities,
            key=lambda item: (
                not item.is_timed,
                item.time if item.is_timed else time.max,
                item.sort_order,
                item.id or 0,
            ),
        ):
            current = activity_navigation_location(activity)
            if activity.latitude is not None and activity.longitude is not None:
                stops.append({
                    "lat": float(activity.latitude),
                    "lon": float(activity.longitude),
                    "time": activity.time.isoformat(timespec="minutes")
                    if activity.is_timed else "Any time",
                    "title": activity.title,
                    "location": activity.location or activity.address,
                    "address": activity.address,
                    "google_url": navigation_url(current, "google"),
                    "waze_url": navigation_url(current, "waze"),
                    "sort_order": activity.sort_order,
                })
            if previous and current:
                routes[activity.id] = {
                    "google": directions_url(previous, current, "google"),
                    "waze": directions_url(previous, current, "waze"),
                    "origin": previous,
                }
            if current:
                previous = current
        day_route_stops[day.id] = {
            "stops": stops,
            "google_route_url": route_directions_url([
                f"{stop['lat']},{stop['lon']}" for stop in stops
            ]),
        }
    trip_cities = json.loads(trip.cities_json or "[]")
    breakdown = [
        {"currency": currency, "category": category, "amount": amount}
        for (currency, category), amount in sorted(totals.items())
    ]
    return templates.TemplateResponse(
        request=request, name="index.html",
        context={
            "trip": trip,
            "trips": db.scalars(select(Trip).order_by(Trip.id.desc())).all(),
            "participants": json.loads(trip.participants_json),
            "breakdown": breakdown,
            "daily_totals": [
                {"date": day, "currency": currency, "amount": amount}
                for (day, currency), amount in sorted(daily_totals.items())
            ],
            "projected_breakdown": [
                {"currency": currency, "category": item_type, "amount": amount}
                for (currency, item_type), amount in sorted(projected_totals.items())
            ],
            "projected_daily_totals": [
                {"date": day, "currency": currency, "amount": amount}
                for (day, currency), amount in sorted(projected_daily.items())
            ],
            "routes": routes,
            "day_route_stops": day_route_stops,
            "activity_categories": ACTIVITY_CATEGORIES,
            "expense_categories": EXPENSE_CATEGORIES,
            "item_types": ITEM_TYPES,
            "trip_countries": json.loads(trip.countries_json),
            "trip_timezones": json.loads(trip.timezones_json or "[]"),
            "trip_cities": trip_cities,
            "trip_currency": trip.currency,
            "day_city_lists": {day.id: parse_day_cities(day) for day in trip.days},
            "currencies": currency_catalog(),
            "item_category_defaults": ITEM_CATEGORY_DEFAULTS,
        },
    )


@app.get("/trips/{trip_id}/export.ics")
def export_trip_calendar(trip_id: int, db: Session = Depends(get_db)):
    trip = trip_or_404(db, trip_id)
    return Response(
        content=export_calendar(trip),
        media_type="text/calendar",
        headers={
            "Content-Disposition": f'attachment; filename="tripsync-trip-{trip_id}.ics"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/trips/{trip_id}/delete")
def delete_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = trip_or_404(db, trip_id)
    db.execute(delete(DigestDispatch).where(DigestDispatch.trip_id == trip_id))
    db.delete(trip)
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@app.post("/trips")
def create_trip(
    tasks: BackgroundTasks,
    request: Request,
    title: str = Form(..., min_length=1, max_length=200),
    destination: str = Form("", max_length=200),
    start_date: date = Form(...),
    end_date: date = Form(...),
    countries: list[str] = Form([]),
    cities: list[str] = Form([]),
    currency: str = Form(""),
    currency_manual: bool = Form(False),
    participants: str = Form(""),
    db: Session = Depends(get_db),
):
    title = title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Trip name is required")
    selected_countries, selected_records = validate_countries(countries, db)
    selected_cities = validate_cities(cities, selected_records, destination)
    primary_timezone, timezones_json = trip_timezone_state(selected_records, db)
    derived_currency = default_currency(selected_records)
    selected_currency = validate_currency(currency) if currency.strip() else derived_currency
    destination = " · ".join(city["name"] for city in selected_cities)
    duration = (end_date - start_date).days
    if duration < 0:
        raise HTTPException(status_code=422, detail="End date must be on or after the start date")
    if duration > 365:
        raise HTTPException(status_code=422, detail="Trip must be between 1 and 366 days")
    try:
        emails = normalize_recipients(
            email for email in re.split(r"[,;\n]", participants) if email.strip()
        )
    except EmailNotValidError as exc:
        raise HTTPException(
            status_code=422, detail="Enter valid participant email addresses"
        ) from exc
    trip = Trip(
        title=title, destination=destination, start_date=start_date, end_date=end_date,
        timezone=primary_timezone, timezones_json=timezones_json,
        participants_json=json.dumps(emails),
        countries_json=json.dumps(selected_countries, ensure_ascii=False),
        cities_json=json.dumps(selected_cities, ensure_ascii=False),
        currency=selected_currency,
        currency_customized=currency_manual or selected_currency != derived_currency,
    )
    first_city = selected_cities[0]
    trip.days = [
        DayPlan(
            date=start_date + timedelta(days=offset), city=first_city["name"],
            cities_json=json.dumps([first_city], ensure_ascii=False),
            country=first_city["country"] if len(selected_cities) == 1 else "",
        )
        for offset in range(duration + 1)
    ]
    db.add(trip)
    db.flush()
    trip_id = trip.id
    dashboard_url = str(request.base_url).rstrip("/") + f"/trips/{trip_id}"
    tasks.add_task(
        dispatch_trip_created,
        sessionmaker(bind=db.get_bind()),
        trip_id,
        dashboard_url,
    )
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.post("/trips/sample")
def load_sample(tasks: BackgroundTasks, db: Session = Depends(get_db)):
    with (ROOT / "sample_data" / "sample_trip.json").open(encoding="utf-8") as file:
        sample = json.load(file)
    selected_countries, selected_records = validate_countries(sample["countries"], db)
    primary_timezone, timezones_json = trip_timezone_state(selected_records, db)
    sample_cities = validate_cities(
        [json.dumps(city) for city in sample.get("cities", [])],
        selected_records,
        sample.get("destination", ""),
    )
    trip = Trip(
        title=sample["title"], destination=sample["destination"],
        start_date=date.fromisoformat(sample["start_date"]),
        end_date=date.fromisoformat(sample["end_date"]), timezone=primary_timezone,
        timezones_json=timezones_json,
        participants_json=json.dumps(sample["participants"]),
        countries_json=json.dumps(selected_countries, ensure_ascii=False),
        cities_json=json.dumps(sample_cities, ensure_ascii=False),
        currency=validate_currency(sample.get("currency", ""))
        if sample.get("currency") else default_currency(selected_records),
    )
    for day_data in sample["days"]:
        available_cities = {
            canonical_name(city["name"]): city for city in sample_cities
        }
        day_city_names = day_data.get("cities", [day_data["city"]])
        day_cities = [
            available_cities[canonical_name(name)]
            for name in day_city_names
            if canonical_name(name) in available_cities
        ]
        day = DayPlan(
            date=date.fromisoformat(day_data["date"]), city=day_data["city"], country=day_data["country"],
            cities_json=json.dumps(day_cities, ensure_ascii=False),
            theme=day_data["theme"], weather_summary=day_data["weather_summary"],
            packing_tip=day_data["packing_tip"], destination_brief=day_data["destination_brief"],
        )
        for activity_data in day_data["activities"]:
            activity_data = dict(activity_data)
            activity_data["time"] = time.fromisoformat(activity_data["time"])
            for field in ("check_in_date", "check_out_date"):
                if activity_data.get(field):
                    activity_data[field] = date.fromisoformat(activity_data[field])
            day.activities.append(Activity(**activity_data))
        trip.days.append(day)
    for expense_data in sample["expenses"]:
        expense_data = dict(expense_data)
        expense_data["day_date"] = date.fromisoformat(expense_data["day_date"])
        expense_data["amount"] = Decimal(expense_data["amount"])
        trip.expenses.append(Expense(**expense_data))
    db.add(trip)
    db.flush()
    trip_id = trip.id
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/countries")
@app.post("/trips/{trip_id}/destinations")
def edit_trip_countries(
    trip_id: int, tasks: BackgroundTasks, countries: list[str] = Form([]),
    cities: Optional[list[str]] = Form(None), currency: str = Form(""),
    currency_manual: bool = Form(False), db: Session = Depends(get_db),
):
    selected_countries, selected_records = validate_countries(countries, db)
    trip = trip_or_404(db, trip_id)
    existing_cities = stored_list(trip.cities_json)
    if cities is None:
        selected_cities = [
            city for city in existing_cities
            if not city.get("country") or city.get("country") in selected_countries
        ]
    else:
        selected_cities = validate_cities(cities, selected_records, trip.destination)
    selected_city_keys = {
        (canonical_name(city.get("name", "")), str(city.get("country_code", "")).upper())
        for city in selected_cities
    }
    trip.countries_json = json.dumps(selected_countries, ensure_ascii=False)
    trip.timezone, trip.timezones_json = trip_timezone_state(selected_records, db)
    trip.cities_json = json.dumps(selected_cities, ensure_ascii=False)
    trip.destination = " · ".join(city["name"] for city in selected_cities)
    for day in trip.days:
        day_cities = [
            city for city in parse_day_cities(day)
            if ((
                canonical_name(city.get("name", "")),
                str(city.get("country_code", "")).upper(),
            ) in selected_city_keys or any(
                canonical_name(city.get("name", "")) == canonical_name(candidate.get("name", ""))
                and (
                    not city.get("country")
                    or canonical_name(city.get("country", ""))
                    == canonical_name(candidate.get("country", ""))
                )
                for candidate in selected_cities
            ))
        ]
        day.cities_json = json.dumps(day_cities, ensure_ascii=False)
        day.city = day_cities[0]["name"] if day_cities else ""
        if day.country not in selected_countries:
            day.country = ""
        valid_names = {canonical_name(city["name"]) for city in day_cities}
        for activity in day.activities:
            if activity.city_tag and canonical_name(activity.city_tag) not in valid_names:
                activity.city_tag = ""
    derived_currency = default_currency(selected_records)
    if currency.strip() and currency_manual:
        trip.currency = validate_currency(currency)
        trip.currency_customized = True
    if not trip.currency_customized:
        trip.currency = derived_currency
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


def activity_form(
    time_value: str = Form("", alias="time"),
    title: str = Form(..., min_length=1, max_length=200),
    item_type: Literal[
        "destination", "attraction", "activity", "accommodation", "dining",
        "transit", "rental", "ticket", "shopping",
    ] = Form("attraction"),
    category: str = Form("", max_length=30),
    location: str = Form("", max_length=200),
    latitude: str = Form(""),
    longitude: str = Form(""),
    city_tag: str = Form("", max_length=200),
    address: str = Form("", max_length=300),
    phone: str = Form("", max_length=50),
    website: str = Form("", max_length=500),
    confirmation_code: str = Form("", max_length=100),
    notes: str = Form(""),
    check_in_value: str = Form("", alias="check_in_date"),
    check_out_value: str = Form("", alias="check_out_date"),
    projected_amount: str = Form(""),
    projected_currency: str = Form("", max_length=3),
):
    if not title.strip():
        raise HTTPException(status_code=422, detail="Title is required")
    parsed_time = time.min
    is_timed = bool(time_value.strip())
    if is_timed:
        try:
            parsed_time = time.fromisoformat(time_value.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "field": "time",
                    "message": "Enter a valid time using the format HH:MM, or leave it blank",
                },
            ) from exc
    if phone.strip() and not phone_url(phone):
        raise HTTPException(status_code=422, detail="Enter a valid phone number")
    website = normalize_website_url(website)
    if website and not safe_website_url(website):
        raise HTTPException(status_code=422, detail={
            "field": "website",
            "message": "Enter a valid website URL or leave it blank",
        })
    def parse_optional_date(value: str, field: str):
        if not value.strip():
            return None
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={
                "field": field,
                "message": f"Enter a valid {field.replace('_', '-')} date or leave it blank",
            }) from exc
    check_in_date = parse_optional_date(check_in_value, "check_in_date")
    check_out_date = parse_optional_date(check_out_value, "check_out_date")
    if item_type not in ("accommodation", "rental"):
        check_in_date = check_out_date = None
    if check_in_date and check_out_date and check_out_date < check_in_date:
        raise HTTPException(status_code=422, detail={
            "field": "check_out_date",
            "message": "Check-out date must be on or after check-in date",
        })
    try:
        amount = Decimal(projected_amount.strip() or "0")
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=422, detail={
            "field": "projected_amount",
            "message": "Projected cost must be a valid number of 0 or greater",
        }) from exc
    if not amount.is_finite() or amount < 0:
        raise HTTPException(status_code=422, detail={
            "field": "projected_amount",
            "message": "Projected cost must be 0 or greater",
        })
    category = category.strip() or ITEM_CATEGORY_DEFAULTS[item_type]
    if category not in ACTIVITY_CATEGORIES:
        raise HTTPException(status_code=422, detail="Select a valid expense category")
    coordinates = []
    for raw, maximum in ((latitude, 90), (longitude, 180)):
        if not raw.strip():
            coordinates.append(None)
            continue
        try:
            coordinate = float(raw)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Select a place with valid coordinates") from exc
        if not math.isfinite(coordinate) or abs(coordinate) > maximum:
            raise HTTPException(status_code=422, detail="Select a place with valid coordinates")
        coordinates.append(coordinate)
    if (coordinates[0] is None) != (coordinates[1] is None):
        raise HTTPException(status_code=422, detail="Both latitude and longitude are required")
    return {
        "time": parsed_time, "is_timed": is_timed, "title": title.strip(),
        "item_type": item_type, "category": category,
        "location": location.strip(), "address": address.strip(), "phone": phone.strip(),
        "latitude": coordinates[0], "longitude": coordinates[1],
        "city_tag": " ".join(city_tag.split()), "website": website,
        "confirmation_code": confirmation_code.strip(),
        "notes": notes.strip(), "check_in_date": check_in_date,
        "check_out_date": check_out_date, "projected_amount": amount,
        "projected_currency": validate_currency(projected_currency) if projected_currency.strip() else "",
    }


def expense_form(
    day_date: date = Form(...),
    title: str = Form(..., min_length=1, max_length=200),
    amount: Decimal = Form(..., gt=0, max_digits=12, decimal_places=2),
    currency: str = Form("", max_length=3),
    category: Literal["Food", "Transportation", "Accommodation", "Leisure", "Other"] = Form(...),
    paid_by: str = Form("", max_length=200),
):
    if not title.strip() or not amount.is_finite():
        raise HTTPException(status_code=422, detail="A title and finite amount are required")
    return {
        "day_date": day_date, "title": title.strip(), "amount": amount,
        "currency": validate_currency(currency) if currency.strip() else "",
        "category": category, "paid_by": paid_by.strip(),
    }


def day_or_404(db: Session, trip_id: int, day_id: int) -> DayPlan:
    day = db.scalar(select(DayPlan).where(DayPlan.id == day_id, DayPlan.trip_id == trip_id))
    if day is None:
        raise HTTPException(status_code=404, detail="Trip day not found")
    return day


def activity_or_404(db: Session, trip_id: int, day_id: int, activity_id: int) -> Activity:
    day_or_404(db, trip_id, day_id)
    activity = db.scalar(select(Activity).where(Activity.id == activity_id, Activity.day_id == day_id))
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    return activity


def clear_activity_enrichment(activity: Activity):
    activity.enriched_address = ""
    activity.enriched_phone = ""
    activity.enriched_website = ""
    activity.enriched_checkin = ""
    activity.enriched_summary = ""
    activity.enrichment_hours = ""
    activity.enrichment_source = ""
    activity.enrichment_source_url = ""
    activity.enrichment_confidence = "unverified"


def validate_activity_dates(trip: Trip, values: dict):
    for key in ("check_in_date", "check_out_date"):
        value = values[key]
        if value and not trip.start_date <= value <= trip.end_date:
            raise HTTPException(
                status_code=422, detail="Accommodation dates must be within the trip"
            )


def validate_activity_city(day: DayPlan, values: dict):
    city_tag = values.get("city_tag", "")
    if not city_tag:
        return
    names = {canonical_name(city.get("name", "")) for city in parse_day_cities(day)}
    if canonical_name(city_tag) not in names:
        raise HTTPException(
            status_code=422, detail="Select a city from this day's city list"
        )


@app.post("/trips/{trip_id}/days/{day_id}/edit")
def edit_day(
    trip_id: int,
    day_id: int,
    tasks: BackgroundTasks,
    city: str = Form("", max_length=200),
    cities: list[str] = Form([]),
    theme: str = Form("", max_length=200),
    country: str = Form(""),
    db: Session = Depends(get_db),
):
    day = day_or_404(db, trip_id, day_id)
    selected_cities = normalize_day_cities(cities, day.trip, day)
    if not selected_cities and city.strip():
        try:
            selected_cities = normalize_day_cities([json.dumps({
                "name": city.strip(), "label": city.strip(),
            })], day.trip, day)
        except HTTPException:
            selected_cities = [{
                "name": " ".join(city.split()),
                "label": " ".join(city.split()),
                "country": country.strip().upper(),
            }]
    if not selected_cities:
        selected_cities = parse_day_cities(day)
    if not selected_cities:
        raise HTTPException(status_code=422, detail="Select at least one city for this day")
    country = country.strip().upper()
    trip_countries = json.loads(day.trip.countries_json)
    if country not in trip_countries and (trip_countries or country):
        raise HTTPException(status_code=422, detail="Select a country from this trip")
    primary_city = selected_cities[0]["name"]
    if day.city != primary_city or day.country != country:
        day.weather_summary = day.packing_tip = day.destination_brief = day.brief_source_url = ""
        for activity in day.activities:
            clear_activity_enrichment(activity)
    day.country = country
    day.city = primary_city
    day.cities_json = json.dumps(selected_cities, ensure_ascii=False)
    day.theme = theme.strip()
    valid_city_names = {
        canonical_name(city["name"]) for city in selected_cities
    }
    for activity in day.activities:
        if activity.city_tag and canonical_name(activity.city_tag) not in valid_city_names:
            activity.city_tag = ""
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/days/{day_id}/items")
@app.post("/trips/{trip_id}/days/{day_id}/activities")
def add_activity(trip_id: int, day_id: int, tasks: BackgroundTasks, values: dict = Depends(activity_form), db: Session = Depends(get_db)):
    day = day_or_404(db, trip_id, day_id)
    values["projected_currency"] = values["projected_currency"] or day.trip.currency
    validate_activity_dates(day.trip, values)
    validate_activity_city(day, values)
    activity = Activity(day_id=day_id, **values)
    ordered = sorted(
        day.activities, key=lambda item: (item.sort_order, item.time, item.id or 0)
    )
    insert_at = next(
        (index for index, item in enumerate(ordered) if values["time"] < item.time),
        len(ordered),
    )
    ordered.insert(insert_at, activity)
    for index, item in enumerate(ordered, start=1):
        item.sort_order = index
    db.add(activity)
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/days/{day_id}/items/{activity_id}/edit")
@app.post("/trips/{trip_id}/days/{day_id}/activities/{activity_id}/edit")
def edit_activity(trip_id: int, day_id: int, activity_id: int, tasks: BackgroundTasks, values: dict = Depends(activity_form), db: Session = Depends(get_db)):
    activity = activity_or_404(db, trip_id, day_id, activity_id)
    values["projected_currency"] = values["projected_currency"] or activity.projected_currency
    validate_activity_dates(activity.day.trip, values)
    validate_activity_city(activity.day, values)
    if any(
        getattr(activity, key) != values[key]
        for key in ("title", "location", "category", "item_type")
    ):
        clear_activity_enrichment(activity)
    for name, value in values.items():
        setattr(activity, name, value)
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/days/{day_id}/items/{activity_id}/delete")
@app.post("/trips/{trip_id}/days/{day_id}/activities/{activity_id}/delete")
def delete_activity(trip_id: int, day_id: int, activity_id: int, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    db.delete(activity_or_404(db, trip_id, day_id, activity_id))
    schedule_refresh(db, tasks, trip_id)
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/days/{day_id}/items/{activity_id}/move")
def move_activity(
    trip_id: int,
    day_id: int,
    activity_id: int,
    direction: Literal["up", "down"] = Form(...),
    db: Session = Depends(get_db),
):
    day = day_or_404(db, trip_id, day_id)
    items = sorted(day.activities, key=lambda item: (item.sort_order, item.time, item.id or 0))
    index = next((index for index, item in enumerate(items) if item.id == activity_id), None)
    if index is None:
        raise HTTPException(status_code=404, detail="Trip item not found")
    target = index - 1 if direction == "up" else index + 1
    if 0 <= target < len(items):
        items[index].sort_order, items[target].sort_order = (
            items[target].sort_order, items[index].sort_order
        )
        for index, item in enumerate(items, start=1):
            if item.sort_order <= 0:
                item.sort_order = index
        db.commit()
    return redirect_to_trip(trip_id)


def validate_expense_day(trip: Trip, day_date: date):
    if not trip.start_date <= day_date <= trip.end_date:
        raise HTTPException(status_code=422, detail="Expense date must be within the trip")


def expense_or_404(db: Session, trip_id: int, expense_id: int) -> Expense:
    expense = db.scalar(select(Expense).where(Expense.id == expense_id, Expense.trip_id == trip_id))
    if expense is None:
        raise HTTPException(status_code=404, detail="Expense not found")
    return expense


@app.post("/trips/{trip_id}/expenses")
def add_expense(trip_id: int, values: dict = Depends(expense_form), db: Session = Depends(get_db)):
    trip = trip_or_404(db, trip_id)
    values["currency"] = values["currency"] or trip.currency
    validate_expense_day(trip, values["day_date"])
    db.add(Expense(trip_id=trip_id, **values))
    db.commit()
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/expenses/{expense_id}/edit")
def edit_expense(trip_id: int, expense_id: int, values: dict = Depends(expense_form), db: Session = Depends(get_db)):
    trip = trip_or_404(db, trip_id)
    expense = expense_or_404(db, trip_id, expense_id)
    values["currency"] = values["currency"] or expense.currency
    validate_expense_day(trip, values["day_date"])
    for name, value in values.items():
        setattr(expense, name, value)
    db.commit()
    return redirect_to_trip(trip_id)


@app.post("/trips/{trip_id}/expenses/{expense_id}/delete")
def delete_expense(trip_id: int, expense_id: int, db: Session = Depends(get_db)):
    db.delete(expense_or_404(db, trip_id, expense_id))
    db.commit()
    return redirect_to_trip(trip_id)
