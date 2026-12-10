from datetime import timedelta

import pytest
from django.utils import timezone

from apps.hiring import services
from apps.hiring.models import EngagementRequest, Hire
from apps.projects.models import Assignment, PricingConfig
from apps.tracks.models import SkillRequest
from apps.tracks.services import refresh_completion
from apps.tracks.tests.test_tracks import make_track, world  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def graduate(world):  # noqa: F811
    track = make_track(world, hires=1)
    call, profile = world["programmer"]("grad")
    call("post", f"/tracks/{track.pk}/enroll")
    Assignment.objects.create(
        project=world["project"], seat=world["seat"], programmer=profile, status="completed"
    )
    refresh_completion(profile)
    cards = world["client"]("get", f"/tracks/{track.pk}/candidates?organization_id={world['org'].pk}").json()
    return {**world, "track": track, "call": call, "profile": profile, "token": cards[0]["token"]}


def send(g, **extra):
    body = {
        "organization_id": str(g["org"].pk),
        "candidate": g["token"],
        "kind": "interview",
        "message": "نحب نسوي وياك مقابلة لوظيفة مطور Django.",
        "track_id": str(g["track"].pk),
        **extra,
    }
    return g["client"]("post", "/engagements", body)


def test_engagement_reveals_contact_only_after_accept(graduate):
    g = graduate
    g["org"].verified_at = None
    g["org"].save()
    assert send(g).json()["code"] == "org_not_verified"
    g["org"].verified_at = timezone.now()
    g["org"].save()

    r = send(g)
    assert r.status_code == 201 and r.json()["contact"] is None
    assert send(g).json()["code"] == "already_sent"
    assert g["profile"].user.notifications.filter(kind="engagement_received").exists()

    inbox = g["call"]("get", "/me/engagements").json()
    assert inbox[0]["organization_name"] == g["org"].name
    r = g["call"]("post", f"/engagements/{inbox[0]['id']}/accept", {})
    assert r.status_code == 200
    out = g["client"]("get", "/me/engagements?side=organization").json()[0]
    assert out["status"] == "accepted" and out["contact"]["email"] == "grad@example.com"


def test_token_is_bound_to_one_company(graduate):
    g = graduate
    other, other_user = g["api_as"](email="other@example.com", roles=("client",))
    from apps.organizations.models import Organization

    other_org = Organization.objects.get(memberships__user=other_user)
    other_org.verified_at = timezone.now()
    other_org.save()
    r = other(
        "post",
        "/engagements",
        {
            "organization_id": str(other_org.pk),
            "candidate": g["token"],
            "kind": "job_offer",
            "message": "عرض وظيفة مباشر لمطور Django مبتدئ.",
        },
    )
    assert r.status_code == 404


def accepted(g):
    eid = send(g).json()["id"]
    g["call"]("post", f"/engagements/{eid}/accept", {})
    return eid


def test_hire_fee_discounts_and_guarantee(graduate):
    g = graduate
    eid = accepted(g)
    body = {"engagement_id": eid, "start_date": str(timezone.localdate()), "role_title": "مطور Django"}
    assert g["client"]("post", "/hires", body).json()["code"] == "hiring_fee_unset"

    PricingConfig.objects.create(
        currency="IQD", min_price_beginner=1, min_price_intermediate=1, hiring_fee_base=1_000_000
    )
    r = g["client"]("post", "/hires", body)
    assert r.status_code == 201, r.content
    h = r.json()
    # First hire for this company, from its own track: 10% off.
    assert h["status"] == "fee_due" and h["base_fee"] == 1_000_000 and h["discount_percent"] == 10
    assert h["fee_amount"] == 900_000
    assert SkillRequest.objects.get(track=g["track"]).status == "fulfilled"
    # The programmer is told, and never sees the fee.
    mine = g["call"]("get", "/me/hires?side=programmer").json()[0]
    assert mine["fee_amount"] is None and mine["fee_breakdown"] == {}

    # Second hire in 12 months: 15%; experienced level: x1.5.
    hire = Hire.objects.get(pk=h["id"])
    second = Hire(organization=g["org"], programmer=g["profile"], level_at_hire="experienced", track=None)
    second.start_date = timezone.localdate()
    fee = services.hiring_fee(second, "IQD")
    assert fee["hire_number"] == 2 and fee["discount"] == 15 and fee["fee"] == 1_275_000

    # Replacement inside the 60-day guarantee only.
    reason = {"note": "ما التزم بالدوام خلال أول أسبوعين ونحتاج بديل."}
    hire.guarantee_ends_at = timezone.localdate() - timedelta(days=1)
    hire.save()
    assert g["client"]("post", f"/hires/{hire.pk}/replacement", reason).json()["code"] == "guarantee_over"
    hire.guarantee_ends_at = timezone.localdate() + timedelta(days=30)
    hire.save()
    r = g["client"]("post", f"/hires/{hire.pk}/replacement", reason)
    assert r.json()["status"] == "replacement_requested"
    r = g["admin"]("post", f"/admin/hires/{hire.pk}/status", {"to": "replaced", "note": "بديل من نفس المسار"})
    assert r.json()["status"] == "replaced"


def test_programmer_reports_and_company_confirms(graduate):
    g = graduate
    PricingConfig.objects.create(
        currency="USD", min_price_beginner=1, min_price_intermediate=1, hiring_fee_base=40000
    )
    eid = accepted(g)
    body = {
        "engagement_id": eid,
        "start_date": str(timezone.localdate()),
        "role_title": "Backend",
        "currency": "USD",
    }
    r = g["call"]("post", "/hires", body)
    assert r.status_code == 201 and r.json()["status"] == "reported" and r.json()["source"] == "self_reported"
    assert g["call"]("post", "/hires", body).json()["code"] == "already_reported"
    hire_id = r.json()["id"]
    r = g["client"]("post", f"/hires/{hire_id}/confirm")
    assert r.json()["status"] == "fee_due" and r.json()["fee_amount"] == 36000  # own track, 10% off


def test_engagements_expire_after_seven_days(graduate):
    g = graduate
    eid = send(g).json()["id"]
    EngagementRequest.objects.filter(pk=eid).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert g["call"]("post", f"/engagements/{eid}/accept", {}).json()["code"] == "expired"
    assert services.expire_due() == 1
    assert EngagementRequest.objects.get(pk=eid).status == "expired"
