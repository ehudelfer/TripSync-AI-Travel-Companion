import struct

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base
from main import app, get_db


def test_manifest_icons_and_service_worker_are_served():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    def override_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        page = client.get("/")
        assert 'rel="manifest"' in page.text
        assert 'rel="apple-touch-icon"' in page.text
        manifest = client.get("/static/manifest.json").json()
        assert (manifest["name"], manifest["short_name"], manifest["display"]) == (
            "TripSync", "TripSync", "standalone",
        )
        assert manifest["start_url"] == "/" and manifest["scope"] == "/"
        for size in (192, 512):
            icon = next(item for item in manifest["icons"] if item["sizes"] == f"{size}x{size}")
            response = client.get(icon["src"])
            assert response.headers["content-type"] == "image/png"
            assert response.content[:8] == b"\x89PNG\r\n\x1a\n"
            assert struct.unpack(">II", response.content[16:24]) == (size, size)
        worker = client.get("/service-worker.js")
        assert worker.status_code == 200
        assert "javascript" in worker.headers["content-type"]
        assert worker.headers["service-worker-allowed"] == "/"
        assert worker.headers["cache-control"] == "no-cache"
        assert 'tripsync-shell-v7' in worker.text
        assert "await fetch(request)" in worker.text
    finally:
        client.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_dashboard_icons_have_self_contained_dimensions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    def override_db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        client.post("/trips/sample")
        page = client.get("/trips/1")
        assert page.status_code == 200
        assert 'class="icon icon-calendar"' in page.text
        assert 'width="16" height="16" viewBox="0 0 24 24"' in page.text
        assert 'fill="none" stroke="currentColor"' in page.text
        assert 'focusable="false"' in page.text
        css = client.get("/static/styles.css").text
        assert "max-width: 1rem" in css and "flex: 0 0 1rem" in css
    finally:
        client.close()
        app.dependency_overrides.clear()
        engine.dispose()
