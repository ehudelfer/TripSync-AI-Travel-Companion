import re
from urllib.parse import quote, urlencode, urlsplit


def navigation_url(location: str, provider: str) -> str:
    if provider == "google":
        return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": location})
    return "https://waze.com/ul?" + urlencode({"q": location, "navigate": "yes"})


def directions_url(origin: str, destination: str, provider: str) -> str:
    if not origin or not destination:
        return ""
    if provider == "google":
        return "https://www.google.com/maps/dir/?" + urlencode({
            "api": 1, "origin": origin, "destination": destination,
        })
    return "https://waze.com/ul?" + urlencode({
        "from": origin, "to": destination, "navigate": "yes",
    })


def route_directions_url(locations: list[str], travelmode: str = "walking") -> str:
    locations = [location for location in locations if location]
    if len(locations) < 2:
        return ""
    params = {
        "api": 1,
        "origin": locations[0],
        "destination": locations[-1],
        "travelmode": travelmode if travelmode in ("walking", "driving") else "walking",
        "hl": "en",
    }
    if len(locations) > 2:
        params["waypoints"] = "|".join(locations[1:-1])
    return "https://www.google.com/maps/dir/?" + urlencode(params)


def phone_url(phone: str) -> str:
    if not phone or not re.fullmatch(r"\+?[0-9 ().-]+", phone.strip()) or not re.search(r"[0-9]", phone):
        return ""
    return "tel:" + quote(re.sub(r"[^0-9+]", "", phone), safe="+")


def activity_address(activity) -> str:
    return activity.address or (
        activity.enriched_address if activity.enrichment_source == "OpenStreetMap" else ""
    ) or activity.location or activity.title or ""


def activity_navigation_location(activity) -> str:
    if activity.latitude is not None and activity.longitude is not None:
        return f"{activity.latitude},{activity.longitude}"
    return activity_address(activity)


def activity_phone(activity) -> str:
    return activity.phone or (
        activity.enriched_phone if activity.enrichment_source == "OpenStreetMap" else ""
    ) or ""


def activity_website(activity) -> str:
    if activity.website:
        return activity.website
    if "demo" not in activity.enrichment_source.casefold():
        return activity.enriched_website
    return ""


def safe_website_url(value: str) -> str:
    value = normalize_website_url(value)
    parsed = urlsplit(value)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or any(character.isspace() for character in value)
    ):
        return ""
    return value


def normalize_website_url(value: str) -> str:
    value = value.strip()
    if not value or value.lower() == "https://" or value.lower() == "http://":
        return ""
    if not value.lower().startswith(("http://", "https://")):
        value = "https://" + value
    return value
