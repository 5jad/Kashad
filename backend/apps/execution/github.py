"""Minimal GitHub App client. Off unless GITHUB_APP_ID, the installation, org and key are configured."""

import hashlib
import hmac
import logging
import re
import time
from pathlib import Path

import httpx
import jwt
from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

API = "https://api.github.com"
TIMEOUT = httpx.Timeout(15.0)
_TOKEN_CACHE_KEY = "github:installation-token"


class GitHubError(Exception):
    pass


def _private_key() -> str:
    if settings.GITHUB_APP_PRIVATE_KEY:
        return settings.GITHUB_APP_PRIVATE_KEY
    if settings.GITHUB_APP_PRIVATE_KEY_PATH:
        return Path(settings.GITHUB_APP_PRIVATE_KEY_PATH).read_text()
    return ""


def enabled() -> bool:
    return bool(
        settings.GITHUB_APP_ID
        and settings.GITHUB_APP_INSTALLATION_ID
        and settings.GITHUB_ORG
        and (settings.GITHUB_APP_PRIVATE_KEY or settings.GITHUB_APP_PRIVATE_KEY_PATH)
    )


def verify_signature(body: bytes, signature_header: str | None) -> bool:
    """Check X-Hub-Signature-256. Without a configured secret every delivery is refused."""
    secret = settings.GITHUB_WEBHOOK_SECRET
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _app_jwt() -> str:
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + 9 * 60, "iss": str(settings.GITHUB_APP_ID)}
    return jwt.encode(payload, _private_key(), algorithm="RS256")


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "kashad-platform",
    }


def installation_token() -> str:
    token = cache.get(_TOKEN_CACHE_KEY)
    if token:
        return token
    url = f"{API}/app/installations/{settings.GITHUB_APP_INSTALLATION_ID}/access_tokens"
    resp = httpx.post(url, headers=_headers(_app_jwt()), timeout=TIMEOUT)
    if resp.status_code != 201:
        raise GitHubError(f"installation token: HTTP {resp.status_code}")
    token = resp.json()["token"]
    cache.set(_TOKEN_CACHE_KEY, token, timeout=50 * 60)  # tokens live 60 minutes
    return token


def _call(method: str, path: str, *, json: dict | None = None, ok=(200, 201, 202, 204)) -> httpx.Response:
    resp = httpx.request(
        method, f"{API}{path}", headers=_headers(installation_token()), json=json, timeout=TIMEOUT
    )
    if resp.status_code not in ok:
        # Never log the token; GitHub's message is enough to debug.
        message = resp.json().get("message", "") if resp.content else ""
        raise GitHubError(f"{method} {path}: HTTP {resp.status_code} {message}"[:500])
    return resp


def repo_name_for(project) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", project.title.lower()).strip("-")[:40] or "project"
    return f"kashad-{str(project.pk)[-8:]}-{slug}".strip("-")


def create_repo(project) -> str:
    """Create a private repository for the project in the org. Returns "owner/name"."""
    org, name = settings.GITHUB_ORG, repo_name_for(project)
    body = {
        "name": name,
        "private": True,
        "description": f"KASHAD project: {project.title}"[:350],
    }
    if settings.GITHUB_TEMPLATE_REPO:
        owner, template = settings.GITHUB_TEMPLATE_REPO.split("/", 1)
        resp = _call(
            "POST",
            f"/repos/{owner}/{template}/generate",
            json={**body, "owner": org, "include_all_branches": False},
        )
    else:
        resp = _call("POST", f"/orgs/{org}/repos", json={**body, "auto_init": True})
    full_name = resp.json()["full_name"]
    protect_main(full_name)
    return full_name


def protect_main(full_name: str) -> None:
    """main only changes through reviewed pull requests."""
    body = {
        "required_status_checks": None,
        "enforce_admins": False,
        "required_pull_request_reviews": {
            "required_approving_review_count": 1,
            "dismiss_stale_reviews": True,
        },
        "restrictions": None,
        "allow_force_pushes": False,
        "allow_deletions": False,
    }
    try:
        _call("PUT", f"/repos/{full_name}/branches/main/protection", json=body)
    except GitHubError as err:
        # Branch protection on private repos needs a paid GitHub plan; the repo is still usable.
        log.warning("branch protection skipped for %s: %s", full_name, err)


def invite(full_name: str, username: str) -> None:
    _call("PUT", f"/repos/{full_name}/collaborators/{username}", json={"permission": "push"})


def revoke(full_name: str, username: str) -> None:
    """Remove a collaborator, and cancel the invitation if it was never accepted."""
    _call("DELETE", f"/repos/{full_name}/collaborators/{username}", ok=(204, 404))
    invitations = _call("GET", f"/repos/{full_name}/invitations").json()
    for inv in invitations:
        if (inv.get("invitee") or {}).get("login", "").lower() == username.lower():
            _call("DELETE", f"/repos/{full_name}/invitations/{inv['id']}", ok=(204, 404))


def transfer(full_name: str, new_owner: str) -> str:
    """Hand the repository to the client. GitHub asks a personal account owner to accept it by email."""
    resp = _call("POST", f"/repos/{full_name}/transfer", json={"new_owner": new_owner})
    return resp.json().get("full_name", f"{new_owner}/{full_name.split('/', 1)[1]}")


def archive(full_name: str) -> None:
    _call("PATCH", f"/repos/{full_name}", json={"archived": True})


MAX_DIFF_BYTES = 400_000


def pr_diff(full_name: str, number: int) -> str:
    """The unified diff of one pull request in a KASHAD repo (for the AI pre-review)."""
    headers = {**_headers(installation_token()), "Accept": "application/vnd.github.diff"}
    resp = httpx.get(f"{API}/repos/{full_name}/pulls/{number}", headers=headers, timeout=TIMEOUT)
    if resp.status_code != 200:
        raise GitHubError(f"GET diff {full_name}#{number}: HTTP {resp.status_code}")
    if len(resp.content) > MAX_DIFF_BYTES:
        raise GitHubError("diff_too_large")
    return resp.text
