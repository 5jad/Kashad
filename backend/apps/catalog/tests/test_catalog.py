import pytest

pytestmark = pytest.mark.django_db


def test_technologies_are_seeded_and_public(client):
    resp = client.get("/api/v1/technologies")
    assert resp.status_code == 200
    slugs = {t["slug"] for t in resp.json()}
    assert {"python", "django", "react", "flutter", "git", "dotnet"} <= slugs


def test_filter_by_category(client):
    data = client.get("/api/v1/technologies", {"category": "mobile"}).json()
    assert data and all(t["category"] == "mobile" for t in data)
