import pytest

from apps.profiles.models import ProgrammerProfile, ProgrammerSkill, ProgrammerStatus

pytestmark = pytest.mark.django_db


def test_profile_created_with_programmer_role(make_user):
    user = make_user(roles=("programmer",))
    profile = user.programmer_profile
    assert profile.status == ProgrammerStatus.ASSESSMENT_PENDING
    assert profile.level == "beginner"
    assert profile.public_slug.startswith("p-")
    assert user.email.split("@")[0] not in profile.public_slug


def test_client_has_no_programmer_profile(make_user):
    user = make_user(roles=("client",))
    assert not ProgrammerProfile.objects.filter(user=user).exists()


def test_client_cannot_use_programmer_endpoints(api_as):
    call, _ = api_as(roles=("client",))
    assert call("get", "/me/programmer-profile").status_code == 403


def test_update_profile_and_completeness(api_as):
    call, _ = api_as()
    assert call("get", "/me/programmer-profile").json()["completeness"] == 0
    resp = call(
        "patch",
        "/me/programmer-profile",
        {
            "university": "جامعة الكفيل",
            "graduation_year": 2025,
            "github_username": "@sajjad-dev",
            "bio": "مطور باك إند مبتدئ أحب Django وأتعلم أشياء جديدة كل يوم.",
        },
    )
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["github_username"] == "sajjad-dev"
    assert body["completeness"] == 80  # everything but skills


@pytest.mark.parametrize("slug", ["ab", "-bad", "Bad", "has space", "x" * 31])
def test_slug_format_rejected(api_as, slug):
    call, _ = api_as()
    assert call("patch", "/me/programmer-profile", {"public_slug": slug}).status_code == 422


def test_slug_reserved_and_taken(api_as, make_user):
    other = make_user(email="other@example.com")
    other.programmer_profile.public_slug = "taken-slug"
    other.programmer_profile.save()
    call, _ = api_as()
    assert call("patch", "/me/programmer-profile", {"public_slug": "admin"}).json()["code"] == "slug_taken"
    assert call("patch", "/me/programmer-profile", {"public_slug": "taken-slug"}).status_code == 409
    assert call("patch", "/me/programmer-profile", {"public_slug": "my-name"}).status_code == 200


def test_invalid_github_username(api_as):
    call, _ = api_as()
    assert call("patch", "/me/programmer-profile", {"github_username": "bad_name!"}).status_code == 422


def test_declared_skills_replace_only_self_source(api_as):
    call, user = api_as()
    profile = user.programmer_profile
    from apps.catalog.models import Technology

    ProgrammerSkill.objects.create(
        programmer=profile, technology=Technology.objects.get(slug="git"), source="assessment", score=0.8
    )
    assert call("put", "/me/skills", {"technologies": ["python", "django"]}).status_code == 200
    resp = call("put", "/me/skills", {"technologies": ["react"]})
    skills = {(s["technology"], s["source"]) for s in resp.json()["skills"]}
    assert skills == {("react", "self"), ("git", "assessment")}


def test_unknown_skill_rejected(api_as):
    call, _ = api_as()
    resp = call("put", "/me/skills", {"technologies": ["python", "cobol-2077"]})
    assert resp.status_code == 422
    assert resp.json()["details"]["technologies"] == ["cobol-2077"]


def test_skills_limit(api_as):
    call, _ = api_as()
    assert call("put", "/me/skills", {"technologies": [f"t{i}" for i in range(16)]}).status_code == 422


def test_public_profile_hides_private_data(client, make_user):
    user = make_user(email="secret@example.com", phone="07700000000")
    resp = client.get(f"/api/v1/programmers/{user.programmer_profile.public_slug}")
    assert resp.status_code == 200
    assert "secret@example.com" not in resp.text and "07700000000" not in resp.text
    assert resp.json()["full_name"] == "Test User"


def test_public_profile_hidden_when_private_or_suspended(client, make_user):
    profile = make_user().programmer_profile
    profile.is_public = False
    profile.save()
    assert client.get(f"/api/v1/programmers/{profile.public_slug}").status_code == 404
    profile.is_public = True
    profile.status = ProgrammerStatus.SUSPENDED
    profile.save()
    assert client.get(f"/api/v1/programmers/{profile.public_slug}").status_code == 404
