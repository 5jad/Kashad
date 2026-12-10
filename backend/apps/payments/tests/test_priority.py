"""Sprint 11: priority windows, pricing history, exchange rates, the AI price hint, fee reminders."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.ai import client as ai_client
from apps.ai.fake import FakeClient
from apps.hiring import services as hiring
from apps.hiring.models import Hire
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.payments import ledger, priority, services
from apps.payments.models import LedgerTransaction
from apps.payments.tests.test_ledger import check_invariants
from apps.profiles.models import ProgrammerProfile
from apps.projects import services as projects
from apps.projects.models import Assignment, PricingConfig, Project, ProjectSeat

pytestmark = pytest.mark.django_db

PRICE = 1_000_000
FEE = 150_000


@pytest.fixture
def setup(api_as):
    client, client_user = api_as(email="client@example.com", roles=("client",), full_name="العميل")
    org = Organization.objects.get(memberships__user=client_user)
    admin, admin_user = api_as(email="admin@example.com", roles=("admin",), full_name="الإدارة")
    PricingConfig.objects.create(
        currency="IQD",
        effective_from=timezone.now() - timedelta(days=1),
        min_price_beginner=100_000,
        min_price_intermediate=250_000,
        priority_fee=FEE,
    )

    def project(title="Clinic", status="awaiting_deposit", **kw):
        p = Project.objects.create(
            category="paid",
            mode=kw.pop("mode", "solo"),
            organization=org,
            created_by=client_user,
            title=title,
            summary="s",
            description="x" * 120,
            expected_duration_days=20,
            price_amount=PRICE,
            currency="IQD",
            status=status,
            **kw,
        )
        ProjectSeat.objects.create(project=p, position=0, role_title="dev", weight_percent=100, is_lead=True)
        return p

    return {"client": client, "admin": admin, "admin_user": admin_user, "org": org, "project": project}


def fund(s, p, amount):
    r = s["client"](
        "post", f"/projects/{p.pk}/deposits", {"amount": amount, "method": "bank", "reference": "TRX-1"}
    )
    assert r.status_code == 201, r.content
    r = s["admin"]("post", f"/admin/payments/deposits/{r.json()['id']}/confirm", {"amount": amount})
    assert r.status_code == 200, r.content
    p.refresh_from_db()


def test_pricing_history_picks_latest_effective_row(setup):
    later = PricingConfig.objects.create(
        currency="IQD",
        effective_from=timezone.now() + timedelta(days=3),
        min_price_beginner=900_000,
        min_price_intermediate=900_000,
    )
    assert PricingConfig.current("IQD").priority_fee == FEE  # the future row is not live yet
    assert PricingConfig.current("IQD", at=timezone.now() + timedelta(days=4)).pk == later.pk
    rows = setup["admin"]("get", "/admin/payments/pricing").json()
    assert [r["current"] for r in rows] == [False, True]
    body = {"currency": "IQD", "min_price_beginner": 200_000, "min_price_intermediate": 300_000}
    past = {**body, "effective_from": (timezone.now() - timedelta(days=1)).isoformat()}
    assert setup["admin"]("post", "/admin/payments/pricing", past).json()["code"] == "past_date"
    r = setup["admin"]("post", "/admin/payments/pricing", body)
    assert r.status_code == 201 and r.json()["current"] is True
    assert PricingConfig.current("IQD").min_price_beginner == 200_000
    assert PricingConfig.objects.count() == 3  # nothing edited in place


def test_priority_fee_taken_when_window_opens(setup):
    p = setup["project"]()
    r = setup["client"]("post", f"/projects/{p.pk}/priority", {"enabled": True})
    assert r.status_code == 200, r.content
    assert r.json()["required"] == PRICE + FEE
    fund(setup, p, PRICE)
    assert p.status == "awaiting_deposit"  # the fee is still missing
    fund(setup, p, FEE)
    assert p.status == "open" and p.priority_fee_paid
    assert p.priority_window_ends_at - timezone.now() > timedelta(hours=47)
    assert ledger.balance(services.escrow(p)) == PRICE  # releases still split exactly the price
    assert ledger.balance(ledger.platform("IQD")) == FEE
    assert LedgerTransaction.objects.filter(kind="priority_fee").count() == 1
    # Locked once open.
    assert setup["client"]("post", f"/projects/{p.pk}/priority", {"enabled": False}).status_code == 409
    check_invariants()


def test_priority_unpriced_currency_is_refused(setup):
    p = setup["project"]()
    Project.objects.filter(pk=p.pk).update(currency="USD")
    r = setup["client"]("post", f"/projects/{p.pk}/priority", {"enabled": True})
    assert r.json()["code"] == "priority_unpriced"


def test_platform_cap_queues_then_promotes(setup):
    running = setup["project"](
        "Running",
        status="open",
        priority_fee_paid=True,
        priority_window_ends_at=timezone.now() + timedelta(hours=5),
    )
    p = setup["project"]()
    setup["client"]("post", f"/projects/{p.pk}/priority", {"enabled": True})
    fund(setup, p, PRICE + FEE)
    assert p.status == "awaiting_deposit" and p.priority_queued_at  # 2 windows of 2 open > 30%
    assert priority.promote_queue() == 0
    Project.objects.filter(pk=running.pk).update(
        priority_window_ends_at=timezone.now() - timedelta(minutes=1)
    )
    assert priority.promote_queue() == 1
    p.refresh_from_db()
    assert p.status == "open" and p.priority_fee_paid and p.priority_queued_at is None
    assert Notification.objects.filter(kind="priority_opened").exists()
    check_invariants()


def test_refund_while_queued_leaves_queue(setup):
    setup["project"](
        "Running",
        status="open",
        priority_fee_paid=True,
        priority_window_ends_at=timezone.now() + timedelta(hours=5),
    )
    p = setup["project"]()
    setup["client"]("post", f"/projects/{p.pk}/priority", {"enabled": True})
    fund(setup, p, PRICE + FEE)
    r = setup["admin"](
        "post", f"/admin/payments/projects/{p.pk}/refund", {"amount": FEE, "note": "طلب العميل"}
    )
    assert r.status_code == 200, r.content
    p.refresh_from_db()
    assert p.priority_queued_at is None
    check_invariants()


def test_window_and_consecutive_rules(setup, api_as, monkeypatch):
    p = setup["project"](
        status="open", priority_fee_paid=True, priority_window_ends_at=timezone.now() + timedelta(hours=40)
    )
    seat = p.seats.get()
    _, user = api_as(email="prog@example.com", roles=("programmer",), full_name="زينب")
    profile = ProgrammerProfile.objects.get(user=user)
    monkeypatch.setattr(priority, "top_threshold", lambda seat: 2.0)  # nobody reaches it
    assert "priority_window" in projects.can_apply(profile, seat)
    assert "priority_window" not in projects.can_apply(profile, seat, for_selection=True)
    monkeypatch.setattr(priority, "top_threshold", lambda seat: 0.0)
    assert "priority_window" not in projects.can_apply(profile, seat)
    earlier = setup["project"]("Earlier", status="in_progress", priority_fee_paid=True)
    Assignment.objects.create(
        project=earlier, seat=earlier.seats.get(), programmer=profile, status="completed"
    )
    assert "consecutive_priority" in projects.can_apply(profile, seat)
    Project.objects.filter(pk=p.pk).update(priority_window_ends_at=timezone.now() - timedelta(hours=1))
    seat.project.refresh_from_db()
    assert "priority_window" not in projects.can_apply(profile, seat)


def test_exchange_rate_gives_approximate_revenue(setup):
    ledger.post(
        "hiring_fee",
        "IQD",
        [ledger.Leg(ledger.external("IQD"), -500_000), ledger.Leg(ledger.platform("IQD"), 500_000)],
        key="t:iqd",
    )
    ledger.post(
        "hiring_fee",
        "USD",
        [ledger.Leg(ledger.external("USD"), -10_000), ledger.Leg(ledger.platform("USD"), 10_000)],
        key="t:usd",
    )
    assert setup["admin"]("get", "/admin/payments/summary").json()["revenue_iqd_approx"] is None
    body = {"effective_on": str(timezone.localdate()), "iqd_per_usd": 1310, "source": "البنك المركزي"}
    assert setup["admin"]("post", "/admin/payments/rates", body).status_code == 201
    assert setup["admin"]("post", "/admin/payments/rates", body).json()["code"] == "duplicate"
    summary = setup["admin"]("get", "/admin/payments/summary").json()
    assert summary["revenue_iqd_approx"] == 500_000 + 100 * 1310
    assert summary["rate"]["iqd_per_usd"] == 1310


def test_price_hint_is_clamped_to_floor(setup, monkeypatch):
    monkeypatch.setattr(ai_client, "get_client", FakeClient)
    monkeypatch.setattr(ai_client, "enabled", lambda: True)
    PricingConfig.objects.create(
        currency="IQD", min_price_beginner=1_300_000, min_price_intermediate=1_800_000, priority_fee=FEE
    )
    body = {
        "currency": "IQD",
        "difficulty": "beginner",
        "mode": "team",
        "expected_duration_days": 30,
        "seats": 2,
        "technologies": ["django"],
        "title": "نظام مواعيد",
        "description": "نظام حجز مواعيد لعيادة أسنان مع لوحة للطبيب ورسائل تذكير.",
    }
    r = setup["client"]("post", "/ai/price-suggestion", body)
    assert r.status_code == 200, r.content
    hint = r.json()
    assert hint["floor"] == 1_300_000 and hint["low"] == 1_300_000  # fake low 1.2M lifted to the floor
    assert hint["low"] <= hint["suggested"] <= hint["high"]
    assert setup["admin"]("post", "/ai/price-suggestion", body).status_code == 403


def test_overdue_fee_reminded_once_a_week(setup, api_as):
    _, user = api_as(email="hired@example.com", roles=("programmer",), full_name="زينب")
    Hire.objects.create(
        organization=setup["org"],
        programmer=ProgrammerProfile.objects.get(user=user),
        reported_by=setup["admin_user"],
        source="direct",
        role_title="dev",
        level_at_hire="beginner",
        start_date=timezone.localdate() - timedelta(days=40),
        status="fee_due",
        currency="IQD",
        fee_amount=450_000,
        base_fee=500_000,
        fee_due_at=timezone.localdate() - timedelta(days=3),
    )
    assert hiring.remind_overdue_fees() == 1
    assert Notification.objects.filter(kind="hire_fee_overdue").count() == 2  # client + admin
    assert hiring.remind_overdue_fees() == 0
