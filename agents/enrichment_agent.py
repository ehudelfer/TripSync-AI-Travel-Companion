import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
import httpx
import pycountry


logger = logging.getLogger(__name__)
USER_AGENT = "TripSync/1.0 (https://github.com/ehudelfer/TripSync-AI-Travel-Companion)"
_nominatim_lock = threading.Lock()
_nominatim_cache = {}
_last_nominatim_request = 0.0
VENUE_CATEGORIES = {"Accommodation", "Restaurant", "Rental"}
ITEM_TYPES = (
    "destination", "attraction", "activity", "accommodation",
    "dining", "transit", "rental", "ticket", "shopping",
)


@dataclass(frozen=True)
class VenueResult:
    address: str
    phone: str
    checkin: str
    source: str
    fallback: bool = False
    website: str = ""
    summary: str = ""
    hours: str = ""
    source_url: str = ""
    confidence: str = "unverified"


def demo_venue(name: str, city: str, fallback: bool = False) -> VenueResult:
    number = 100 + int(hashlib.sha256(f"{name}|{city}".encode()).hexdigest()[:4], 16) % 800
    return VenueResult(
        f"{number} Example Street, {city or 'Sample City'}",
        "+1 202 555 0100",
        "Example only: confirm check-in or opening times with the venue.",
        "Offline demo" if fallback else "Demo",
        fallback,
        "https://example.invalid/venue",
        f"Demo visitor note for {name} in {city or 'this destination'}. Confirm all details before travel.",
        "Demo hours: verify directly with the operator.",
        "",
        "unverified demo",
    )


def _nominatim_search(client: httpx.Client, query: str):
    global _last_nominatim_request
    base_url = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org").rstrip("/")
    cache_key = (base_url, query.casefold())
    with _nominatim_lock:
        cached = _nominatim_cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < 86400:
            return cached[1]
        delay = 1.1 - (time.monotonic() - _last_nominatim_request)
        if delay > 0:
            time.sleep(delay)
        try:
            response = client.get(
                f"{base_url}/search",
                params={
                    "q": query,
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "extratags": 1,
                    "limit": 1,
                    "accept-language": "en",
                },
                headers={"Accept-Language": "en"},
            )
            response.raise_for_status()
            payload = response.json()
        finally:
            _last_nominatim_request = time.monotonic()
        if not isinstance(payload, list):
            raise ValueError("Invalid Nominatim response")
        if len(_nominatim_cache) >= 1024:
            _nominatim_cache.pop(next(iter(_nominatim_cache)))
        _nominatim_cache[cache_key] = (time.monotonic(), payload)
        return payload


def _extract_checkin(client: httpx.Client, raw: str, api_key: str) -> str:
    if not raw or not api_key:
        return raw
    try:
        response = client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": os.getenv("LLM_MODEL", "gpt-4o-mini"),
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": "Extract the check-in time verbatim. Return only the exact text, without adding facts."},
                    {"role": "user", "content": raw},
                ],
            },
        )
        response.raise_for_status()
        extracted = response.json()["choices"][0]["message"]["content"].strip()
        if extracted and extracted.casefold() in raw.casefold():
            return extracted
        logger.warning("LLM check-in extraction did not match the source; using the original tag")
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        logger.warning("LLM check-in extraction failed; using the original tag", exc_info=True)
    return raw


def _optional_text(values: dict, key: str) -> str:
    value = values.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        logger.warning("Invalid OpenStreetMap field: %s", key)
        return ""
    return value.strip()


def enrich_venue(
    client: httpx.Client, name: str, city: str, country: str, demo: bool, api_key: str = ""
) -> VenueResult:
    if demo:
        return demo_venue(name, city)
    if not city.strip() or not country.strip():
        return VenueResult(
            "", "", "", "OpenStreetMap: city and country required",
            confidence="unverified",
        )
    query = ", ".join(part for part in (name, city, country) if part)
    try:
        matches = _nominatim_search(client, query)
    except (httpx.HTTPError, ValueError, json.JSONDecodeError):
        logger.warning("Venue lookup failed; using clearly labelled offline demo data", exc_info=True)
        return demo_venue(name, city, fallback=True)
    if not matches:
        return VenueResult(
            "", "", "", "OpenStreetMap: no matching venue",
            confidence="unverified",
        )
    match = matches[0]
    if not isinstance(match, dict):
        logger.warning("Invalid venue lookup result; using offline demo data")
        return demo_venue(name, city, fallback=True)
    address = match.get("address") or {}
    tags = match.get("extratags") or {}
    if not isinstance(address, dict) or not isinstance(tags, dict):
        logger.warning("Invalid venue details; using offline demo data")
        return demo_venue(name, city, fallback=True)
    expected_country = next(
        (item.alpha_2.lower() for item in pycountry.countries
         if getattr(item, "common_name", item.name).upper() == country.upper()), ""
    )
    match_name = match.get("name")
    country_code = address.get("country_code")
    if (not isinstance(match_name, str) or match_name.strip().casefold() != name.strip().casefold()
            or not expected_country or not isinstance(country_code, str)
            or country_code.lower() != expected_country):
        return VenueResult(
            "", "", "", "OpenStreetMap: no verified matching venue",
            confidence="unverified",
        )
    street = " ".join(filter(None, (_optional_text(address, key) for key in ("house_number", "road"))))
    locality = ", ".join(filter(None, (_optional_text(address, key) for key in ("city", "postcode", "country"))))
    full_address = ", ".join(part for part in (street, locality) if part) if street else ""
    phone = _optional_text(tags, "phone") or _optional_text(tags, "contact:phone")
    raw_checkin = (_optional_text(tags, "check_in") or _optional_text(tags, "checkin")
                   or _optional_text(tags, "checkin:time"))
    website = (_optional_text(tags, "website") or _optional_text(tags, "contact:website"))
    if website and not website.lower().startswith(("http://", "https://")):
        website = ""
    hours = (_optional_text(tags, "opening_hours")
             or "Hours unavailable; check with the operator.")
    summary = (_optional_text(tags, "description")
               or f"{name} is a verified place match in {city}. Confirm current visitor details before travel.")
    osm_type = match.get("osm_type")
    osm_id = match.get("osm_id")
    source_url = (
        f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
        if osm_type in ("node", "way", "relation") and isinstance(osm_id, int)
        else ""
    )
    return VenueResult(
        full_address[:300],
        phone[:50],
        _extract_checkin(client, raw_checkin, api_key),
        "OpenStreetMap",
        website=website[:500],
        summary=summary[:1000],
        hours=hours[:1000],
        source_url=source_url,
        confidence="verified",
    )
