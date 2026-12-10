import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache
from django.test import override_settings

from apps.execution import github

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()


class FakeProject:
    pk = "0192aaaa-bbbb-7ccc-8ddd-eeeeffff1234"
    title = "Clinic Booking System!"


@pytest.fixture
def http(monkeypatch):
    cache.clear()
    sent = []

    def respond(method, url, headers=None, json=None, timeout=None):
        sent.append((method, url, headers, json))
        if url.endswith("/access_tokens"):
            claims = jwt.decode(headers["Authorization"].split()[1], KEY.public_key(), algorithms=["RS256"])
            assert claims["iss"] == "42"
            return httpx.Response(201, json={"token": "inst-token"})
        if url.endswith("/protection"):
            return httpx.Response(403, json={"message": "Upgrade to GitHub Pro"})
        if url.endswith("/invitations"):
            return httpx.Response(200, json=[{"id": 9, "invitee": {"login": "Prog-GH"}}])
        if method == "POST" and url.endswith("/repos"):
            return httpx.Response(201, json={"full_name": "kashad-org/" + json["name"]})
        return httpx.Response(204)

    monkeypatch.setattr(httpx, "post", lambda url, **kw: respond("POST", url, **kw))
    monkeypatch.setattr(httpx, "request", lambda method, url, **kw: respond(method, url, **kw))
    return sent


@override_settings(
    GITHUB_APP_ID="42",
    GITHUB_APP_INSTALLATION_ID="7",
    GITHUB_ORG="kashad-org",
    GITHUB_APP_PRIVATE_KEY=PEM,
    GITHUB_TEMPLATE_REPO="",
)
def test_client_creates_private_repo_invites_and_revokes(http):
    assert github.enabled()
    full = github.create_repo(FakeProject())
    assert full == "kashad-org/kashad-ffff1234-clinic-booking-system"
    create = next(r for r in http if r[1].endswith("/orgs/kashad-org/repos"))
    assert create[3]["private"] is True
    assert create[2]["Authorization"] == "Bearer inst-token"
    # Branch protection failing (free plan) does not break repo creation.

    github.invite(full, "prog-gh")
    assert http[-1][0] == "PUT" and http[-1][3] == {"permission": "push"}

    github.revoke(full, "prog-gh")
    methods = [(m, u.rsplit("/", 2)[-2:]) for m, u, *_ in http[-3:]]
    assert methods[-1] == ("DELETE", ["invitations", "9"])  # pending invitation cancelled too
    # The installation token is fetched once and cached.
    assert sum(1 for r in http if r[1].endswith("/access_tokens")) == 1
