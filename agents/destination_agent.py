import logging
import re
from dataclasses import dataclass
from urllib.parse import quote, urlparse

import httpx


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BriefingResult:
    text: str
    source_url: str = ""
    fallback: bool = False


def demo_brief(city: str, country: str, fallback: bool = False) -> BriefingResult:
    label = "Offline demo" if fallback else "Demo"
    place = ", ".join(part for part in (city, country) if part) or "this stop"
    return BriefingResult(
        f"{label}: illustrative tips for {place}.\n"
        "• Check opening hours and book popular sights ahead.\n"
        "• Learn a few local phrases and follow local customs.\n"
        "• Check local transport, payment options, and travel advice before departure.",
        fallback=fallback,
    )


class DestinationAgent:
    def __init__(self, client: httpx.Client, demo: bool):
        self.client = client
        self.demo = demo
        self.cache = {}

    def briefing(self, city: str, country: str) -> BriefingResult:
        if self.demo:
            return demo_brief(city, country)
        key = (city, country)
        if key not in self.cache:
            try:
                self.cache[key] = self._fetch(city, country)
            except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
                logger.warning("Destination lookup failed; using offline demo data", exc_info=True)
                self.cache[key] = demo_brief(city, country, fallback=True)
        return self.cache[key]

    def _fetch(self, city: str, country: str) -> BriefingResult:
        name = city.split(",")[0].strip()
        response = self.client.get(
            "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(name, safe="")
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Invalid destination response")
        title = payload.get("title")
        if payload.get("type") == "disambiguation" or not isinstance(title, str) or title.casefold() != name.casefold():
            raise ValueError("Ambiguous destination")
        extract = payload.get("extract")
        if not isinstance(extract, str) or not extract.strip():
            raise ValueError("No destination summary")
        if not country or country.casefold() not in extract.casefold():
            raise ValueError("Destination country could not be verified")
        sentences = [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", extract) if sentence.strip()]
        bullets = sentences[:3]
        generic = [
            "Check opening hours and book popular sights ahead.",
            "Check local transport and payment options before departure.",
            "Follow local customs and current travel advice.",
        ]
        while len(bullets) < 3:
            bullets.append(generic[len(bullets)])
        content_urls = payload.get("content_urls")
        desktop = content_urls.get("desktop") if isinstance(content_urls, dict) else None
        url = desktop.get("page") if isinstance(desktop, dict) else None
        if not isinstance(url, str) or urlparse(url).scheme != "https" or urlparse(url).hostname != "en.wikipedia.org":
            raise ValueError("Missing or invalid Wikipedia attribution")
        return BriefingResult("\n".join("• " + bullet for bullet in bullets), source_url=url)
