import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parent.parent


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(url, process, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Server exited with code {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"Server did not become ready: {url}")


@pytest.fixture(scope="module")
def browser_pages():
    local_port = available_port()
    env = os.environ.copy()
    env.update(DEMO_MODE="true", WEATHER_MODE="demo")
    local = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(local_port),
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT))
    cloud = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=cloud.serve_forever, daemon=True)
    thread.start()
    try:
        local_url = f"http://127.0.0.1:{local_port}"
        wait_for_server(local_url, local)
        yield local_url, f"http://127.0.0.1:{cloud.server_port}"
    finally:
        cloud.shutdown()
        cloud.server_close()
        thread.join(timeout=5)
        local.terminate()
        try:
            local.wait(timeout=10)
        except subprocess.TimeoutExpired:
            local.kill()
            local.wait(timeout=5)


def assert_no_horizontal_overflow(page):
    values = page.evaluate(
        """() => ({
            viewport: window.innerWidth,
            document: document.documentElement.scrollWidth
        })"""
    )
    assert values["document"] <= values["viewport"]


def assert_home_controls(page):
    assert_no_horizontal_overflow(page)
    button = page.get_by_role("button", name="Create trip")
    assert button.is_visible()
    assert button.bounding_box()["height"] >= 44
    assert page.locator("input").first.evaluate(
        "(element) => parseFloat(getComputedStyle(element).fontSize)"
    ) >= 16


def assert_dashboard_controls(page):
    assert_no_horizontal_overflow(page)
    editing_hint = page.locator("[data-editing-hint]").first
    assert editing_hint.is_visible()
    dismiss_hint = page.get_by_role("button", name="Dismiss editing tips")
    assert dismiss_hint.is_visible()
    assert dismiss_hint.bounding_box()["height"] >= 44

    edit_day = page.get_by_role("button", name="Edit day 1 details")
    assert edit_day.is_visible()
    assert edit_day.bounding_box()["height"] >= 44
    edit_day.click()
    assert page.locator(".day-editor[open] .day-editor-content form").first.is_visible()
    assert page.locator(".day-editor[open] input[name='theme']").first.is_visible()

    logistics = page.get_by_role("button", name="Manage Logistics & Stay").first
    assert logistics.is_visible()
    assert logistics.bounding_box()["height"] >= 44
    assert logistics.locator(".summary-action").inner_text() == "Edit / Manage"

    accordion = page.locator(".drawers > details > summary").first
    assert accordion.evaluate("(element) => element.getAttribute('aria-label')") == "Manage Logistics & Stay"
    accordion.click()
    add_item = page.get_by_text("Add itinerary item", exact=True).first
    add_item.click()
    gps = page.locator("[data-use-current-location]:visible").first
    assert gps.is_visible()
    assert gps.bounding_box()["height"] >= 44
    route = page.locator("[data-route-map]").first
    assert route.is_visible()
    assert route.bounding_box()["height"] == 260
    route_button = page.get_by_text("Open full route in Google Maps").first
    assert route_button.is_visible()
    assert route_button.bounding_box()["height"] >= 44


def test_local_mobile_home_and_dashboard(browser_pages):
    local_url, _cloud_url = browser_pages
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(local_url, wait_until="domcontentloaded")
        assert_home_controls(page)

        response = page.request.post(f"{local_url}/trips/sample", max_redirects=0)
        assert response.status == 303
        page.goto(local_url + response.headers["location"], wait_until="domcontentloaded")
        assert_dashboard_controls(page)
        browser.close()


def test_cloud_mobile_home_and_dashboard(browser_pages):
    _local_url, cloud_url = browser_pages
    sample = json.loads((ROOT / "sample_data" / "sample_trip.json").read_text(encoding="utf-8"))
    access_key = "ab" * 16
    sample.update(
        id="mobile-trip",
        trip_id="mobile-trip",
        cloud_id=access_key,
        access_key=access_key,
    )
    firebase_app = """
        export function getApps() { return [{}]; }
        export function getApp() { return {}; }
        export function initializeApp() { return {}; }
    """
    firebase_database = """
        export function getDatabase() { return {}; }
        export function ref(_database, path) { return path; }
        export function onValue(reference, callback) {
          const key = reference.split("/").pop();
          callback({ val: () => (globalThis.__TRIPSYNC_FIREBASE__ || {})[key] || null });
          return () => {};
        }
        export async function get(reference) {
          const key = reference.split("/").pop();
          return { val: () => (globalThis.__TRIPSYNC_FIREBASE__ || {})[key] || null };
        }
        export async function set() {}
        export function push(_reference) { return { key: "new-mobile-trip" }; }
        export async function update() {}
        export async function remove() {}
    """
    fixture = {access_key: sample}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.add_init_script(
            "globalThis.__TRIPSYNC_FIREBASE__ = %s" % json.dumps(fixture)
        )
        page.route(
            "**/firebase-app.js",
            lambda route: route.fulfill(
                content_type="application/javascript", body=firebase_app
            ),
        )
        page.route(
            "**/firebase-database.js",
            lambda route: route.fulfill(
                content_type="application/javascript", body=firebase_database
            ),
        )
        page.goto(f"{cloud_url}/index.html", wait_until="domcontentloaded")
        page.wait_for_selector("[data-create-trip]")
        assert_home_controls(page)

        page.goto(
            f"{cloud_url}/index.html?access={access_key}",
            wait_until="domcontentloaded",
        )
        page.wait_for_selector("[data-trip-dashboard]")
        assert_dashboard_controls(page)
        browser.close()


def test_shared_helpers_produce_calendar_totals_and_navigation_links():
    shared = (ROOT / "static" / "shared.js").read_text(encoding="utf-8")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.add_script_tag(content=shared)
        result = page.evaluate(
            """() => {
              const helpers = globalThis.TripSyncHelpers;
              const totals = helpers.expenseTotalsByCategoryCurrency([
                { category: "Food", currency: "eur", amount: "12.50" },
                { category: "Food", currency: "EUR", amount: 2.5 },
                { category: "Leisure", currency: "USD", amount: "8" },
              ]);
              const calendar = helpers.buildIcsCalendar({
                id: "trip-1",
                title: "Dinner, train; details",
                days: [{
                  date: "2027-06-01",
                  activities: [
                    { id: "timed", title: "Train", time: "09:30", location: "Station" },
                    { id: "all-day", title: "Walk", is_timed: false, notes: "a,b" },
                  ],
                }],
              }, { timestamp: "2026-12-27T09:42:01Z" });
              return {
                totals,
                currencyTotals: helpers.totalsByCurrency([
                  { currency: "EUR", amount: 3 },
                  { currency: "USD", amount: 4 },
                  { currency: "EUR", amount: 2 },
                ]),
                navigation: helpers.navigationLinks("Rome, Italy"),
                directions: helpers.directionsLinks("Rome", "Paris"),
                route: helpers.googleRouteUrl(["Rome", "Milan", "Paris"]),
                calendar,
              };
            }"""
        )
        browser.close()

    assert result["totals"] == [
        {"category": "Food", "currency": "EUR", "amount": 15},
        {"category": "Leisure", "currency": "USD", "amount": 8},
    ]
    assert result["currencyTotals"] == {"EUR": 5, "USD": 4}
    assert "query=Rome%2C+Italy" in result["navigation"]["google"]
    assert "navigate=yes" in result["navigation"]["waze"]
    assert "origin=Rome" in result["directions"]["google"]
    assert "from=Rome" in result["directions"]["waze"]
    assert "waypoints=Milan" in result["route"]
    assert "X-WR-CALNAME:Dinner\\, train\\; details" in result["calendar"]
    assert "DTSTART:20270601T093000" in result["calendar"]
    assert "DTSTART;VALUE=DATE:20270601" in result["calendar"]
    assert "DESCRIPTION:a\\,b" in result["calendar"]
