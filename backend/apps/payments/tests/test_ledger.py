"""Design §14 mandatory tests: every transaction sums to zero, balances = sum of entries, no wallet below
zero, and rounding leftovers never reach the platform."""

from datetime import timedelta

import pytest
from django.db.models import Sum
from django.utils import timezone

from apps.core.errors import ApiError
from apps.execution.models import Milestone, Review, ReviewTarget, Task
from apps.hiring.models import Hire
from apps.organizations.models import Organization
from apps.payments import ledger, services
from apps.payments.ledger import LedgerError, Leg
from apps.payments.models import NON_NEGATIVE, LedgerAccount, LedgerEntry, LedgerTransaction, Payout
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Assignment, Project, ProjectReviewer, ProjectSeat

pytestmark = pytest.mark.django_db

PRICE = 1_000_001  # odd on purpose: every split has leftovers


def check_invariants():
    for tx in LedgerTransaction.objects.all():
        assert tx.entries.aggregate(s=Sum("amount"))["s"] == 0, tx.kind
        assert set(tx.entries.values_list("account__currency", flat=True)) == {tx.currency}
    for acc in LedgerAccount.objects.all():
        bal = ledger.balance(acc)
        assert bal == sum(acc.entries.values_list("amount", flat=True))
        if acc.kind in NON_NEGATIVE:
            assert bal >= 0, acc
    for cur in ("IQD", "USD"):
        assert (LedgerEntry.objects.filter(account__currency=cur).aggregate(s=Sum("amount"))["s"] or 0) == 0


@pytest.fixture
def paid(api_as):
    client, client_user = api_as(email="client@example.com", roles=("client",), full_name="العميل")
    org = Organization.objects.get(memberships__user=client_user)
    _, rev = api_as(email="rev@example.com", roles=("reviewer",), full_name="المشرف")
    admin, _ = api_as(email="admin@example.com", roles=("admin",), full_name="الإدارة")
    project = Project.objects.create(
        category="paid",
        mode="team",
        organization=org,
        created_by=client_user,
        title="Pharmacy",
        summary="متجر",
        description="x" * 120,
        expected_duration_days=20,
        price_amount=PRICE,
        currency="IQD",
        status="awaiting_deposit",
    )
    ProjectReviewer.objects.create(project=project, reviewer=rev)
    people = {}
    for pos, (key, weight) in enumerate((("lead", 40), ("front", 30), ("back", 30))):
        seat = ProjectSeat.objects.create(
            project=project,
            position=pos,
            role_title=key,
            weight_percent=weight,
            status="filled",
            is_lead=key == "lead",
        )
        call, user = api_as(email=f"{key}@example.com", roles=("programmer",), full_name=key)
        profile = ProgrammerProfile.objects.get(user=user)
        a = Assignment.objects.create(project=project, seat=seat, programmer=profile)
        people[key] = {"call": call, "user": user, "profile": profile, "assignment": a}
    return {
        "project": project,
        "client": client,
        "admin": admin,
        "rev": rev,
        "people": people,
        "api_as": api_as,
    }


def fund(p, amount=PRICE):
    r = p["client"](
        "post",
        f"/projects/{p['project'].pk}/deposits",
        {"amount": amount, "method": "bank", "reference": "TRX-001"},
    )
    assert r.status_code == 201, r.content
    r = p["admin"]("post", f"/admin/payments/deposits/{r.json()['id']}/confirm", {"amount": amount})
    assert r.status_code == 200, r.content
    p["project"].refresh_from_db()


def milestone(p, order, amount, ratings):
    """An approved milestone with one done task per programmer, rated by the reviewer."""
    m = Milestone.objects.create(
        project=p["project"],
        order=order,
        title=f"م{order}",
        due_date=timezone.localdate(),
        amount=amount,
        status="approved",
    )
    for i, (key, rating) in enumerate(ratings.items()):
        t = Task.objects.create(
            project=p["project"], milestone=m, number=order * 10 + i, title=key, status="done"
        )
        t.assignees.set([p["people"][key]["profile"]])
        Review.objects.create(
            project=p["project"],
            target_kind=ReviewTarget.TASK,
            task=t,
            reviewer=p["rev"],
            decision="approved",
            rating=rating,
        )
    return m


def wallet_of(p, key):
    return ledger.balance(services.wallet(p["people"][key]["user"], "IQD"))


def test_post_guards_write_nothing():
    a = ledger.external("IQD")
    b = ledger.platform("IQD")
    usd = ledger.platform("USD")
    with pytest.raises(LedgerError):
        ledger.post("deposit", "IQD", [Leg(a, -10), Leg(b, 9)], key="k1")  # unbalanced
    with pytest.raises(LedgerError):
        ledger.post("deposit", "IQD", [Leg(a, -10), Leg(usd, 10)], key="k2")  # mixed currency
    with pytest.raises(LedgerError):
        ledger.post("deposit", "IQD", [Leg(a, -10.0), Leg(b, 10.0)], key="k3")  # floats
    with pytest.raises(LedgerError):
        ledger.post("deposit", "IQD", [Leg(b, -10), Leg(a, 10)], key="k4")  # platform below zero
    assert LedgerTransaction.objects.count() == 0 and LedgerEntry.objects.count() == 0
    ledger.post("deposit", "IQD", [Leg(a, -10), Leg(b, 10)], key="ok")
    with pytest.raises(ApiError):
        ledger.post("deposit", "IQD", [Leg(a, -10), Leg(b, 10)], key="ok")  # same key twice
    assert ledger.balance(b) == 10
    check_invariants()


def test_deposits_open_the_project_only_when_covered(paid):
    p = paid
    fund(p, 400_000)
    assert p["project"].status == "awaiting_deposit"
    r = p["client"](
        "post",
        f"/projects/{p['project'].pk}/deposits",
        {"amount": 600_001, "method": "zaincash", "reference": "ZC-2"},
    )
    # A second pending deposit is refused until the first is decided.
    again = p["client"](
        "post",
        f"/projects/{p['project'].pk}/deposits",
        {"amount": 1, "method": "zaincash", "reference": "ZC-3"},
    )
    assert again.json()["code"] == "deposit_pending"
    p["admin"]("post", f"/admin/payments/deposits/{r.json()['id']}/confirm", {"amount": 600_001})
    p["project"].refresh_from_db()
    assert p["project"].status == "open" and p["project"].published_at
    escrow = p["client"]("get", f"/projects/{p['project'].pk}/escrow").json()
    assert escrow["held"] == PRICE and escrow["deposited"] == PRICE
    # Someone else's client can't see it.
    other, _ = p["api_as"](email="other@example.com", roles=("client",))
    assert other("get", f"/projects/{p['project'].pk}/escrow").status_code == 404
    check_invariants()


def test_release_split_and_rounding(paid):
    p = paid
    fund(p)
    p["project"].status = "in_progress"
    p["project"].save()
    m = milestone(p, 1, 600_001, {"lead": 5, "front": 4, "back": 5})
    other, _ = p["api_as"](email="stranger@example.com", roles=("client",))
    assert other("post", f"/milestones/{m.pk}/release").status_code == 404
    r = p["client"]("post", f"/milestones/{m.pk}/release")
    assert r.status_code == 200, r.content
    assert p["client"]("post", f"/milestones/{m.pk}/release").status_code == 409

    reviewer, platform = 600_001 * 10 // 100, 600_001 * 20 // 100
    team = 600_001 - reviewer - platform  # 420_001: the odd unit stays with the programmers
    assert ledger.balance(ledger.platform("IQD")) == platform == 120_000
    assert ledger.balance(services.wallet(p["rev"], "IQD", reviewer=True)) == reviewer
    lead = team * 40 // 100
    front_base = team * 30 // 100
    assert wallet_of(p, "lead") == lead
    assert wallet_of(p, "front") == front_base * 4 // 5  # quality factor 0.8
    assert wallet_of(p, "back") == front_base
    expected_pool = team - lead - front_base * 4 // 5 - front_base
    assert ledger.balance(services.pool(p["project"])) == expected_pool
    m.refresh_from_db()
    assert m.status == "released"
    check_invariants()


def test_platform_never_gets_rounding_leftovers(paid):
    p = paid
    fund(p)
    p["project"].status = "in_progress"
    p["project"].save()
    for order, amount in enumerate((333_333, 333_333), start=1):
        m = milestone(p, order, amount, {"lead": 5, "front": 5, "back": 5})
        services.release_milestone(m, p["rev"])
    assert ledger.balance(ledger.platform("IQD")) == 2 * (333_333 * 20 // 100)
    check_invariants()


def test_close_releases_rest_and_shares_the_pool(paid):
    p = paid
    fund(p)
    p["project"].status = "in_progress"
    p["project"].save()
    m = milestone(p, 1, 600_000, {"lead": 5, "front": 3, "back": 5})
    services.release_milestone(m, p["rev"])
    before = {k: wallet_of(p, k) for k in ("lead", "front", "back")}
    p["project"].status = "closed"
    p["project"].save()
    services.settle_on_close(p["project"])
    services.settle_on_close(p["project"])  # idempotent
    assert ledger.balance(services.escrow(p["project"])) == 0
    assert ledger.balance(services.pool(p["project"])) == 0
    factors = dict(
        Assignment.objects.filter(project=p["project"]).values_list("seat__role_title", "quality_factor")
    )
    assert factors["front"] == pytest.approx(0.6) and factors["lead"] == pytest.approx(1.0)
    # The low-quality member got only the final release; the pool went to the others.
    gained = {k: wallet_of(p, k) - before[k] for k in before}
    assert gained["lead"] > 0 and gained["back"] > 0
    assert gained["front"] < gained["back"]
    check_invariants()


def test_pool_goes_to_everyone_when_nobody_qualifies(paid):
    p = paid
    fund(p)
    p["project"].status = "in_progress"
    p["project"].save()
    m = milestone(p, 1, PRICE, {"lead": 3, "front": 3, "back": 3})
    services.release_milestone(m, p["rev"])
    before = {k: wallet_of(p, k) for k in ("lead", "front", "back")}
    pool = ledger.balance(services.pool(p["project"]))
    services.distribute_pool(p["project"])
    gained = [wallet_of(p, k) - before[k] for k in ("lead", "front", "back")]
    assert sum(gained) == pool and max(gained) - min(gained) <= 1
    assert ledger.balance(ledger.platform("IQD")) == PRICE * 20 // 100
    check_invariants()


def test_closing_through_the_state_machine_settles(paid, django_capture_on_commit_callbacks):
    p = paid
    fund(p)
    p["project"].status = "warranty"
    p["project"].save()
    with django_capture_on_commit_callbacks(execute=True):
        p["project"].transition("closed")
    assert ledger.balance(services.escrow(p["project"])) == 0
    check_invariants()


def test_payouts_reserve_encrypt_and_pay(paid):
    p = paid
    fund(p)
    p["project"].status = "in_progress"
    p["project"].save()
    services.release_milestone(milestone(p, 1, 500_000, {"lead": 5, "front": 5, "back": 5}), p["rev"])
    call = p["people"]["back"]["call"]
    have = wallet_of(p, "back")
    body = {"currency": "IQD", "amount": have + 1, "method": "zaincash", "destination": "07701234821"}
    assert call("post", "/me/payouts", body).json()["code"] == "insufficient_balance"
    r = call("post", "/me/payouts", {**body, "amount": have - 1000})
    assert r.status_code == 201 and r.json()["destination_hint"] == "…4821"
    payout = Payout.objects.get(pk=r.json()["id"])
    assert "07701234821" not in payout.destination_encrypted
    # The reserved amount can't be asked for twice.
    assert call("post", "/me/payouts", {**body, "amount": 2000}).json()["code"] == "insufficient_balance"
    w = call("get", "/me/wallets").json()[0]
    assert w["reserved"] == have - 1000 and w["available"] == 1000

    admin = p["admin"]
    assert (
        admin("get", f"/admin/payments/payouts/{payout.pk}/destination").json()["destination"]
        == "07701234821"
    )
    path = f"/admin/payments/payouts/{payout.pk}/decide"
    assert admin("post", path, {"to": "paid", "reference": "R-1"}).json()["code"] == "invalid_transition"
    admin("post", path, {"to": "approved"})
    assert admin("post", path, {"to": "paid"}).json()["code"] == "reference_required"
    assert admin("post", path, {"to": "paid", "reference": "ZC-998877"}).json()["status"] == "paid"
    assert wallet_of(p, "back") == 1000
    assert [row["kind"] for row in call("get", "/me/ledger").json()][:1] == ["payout"]
    check_invariants()


def test_refund_only_before_work_or_after_cancel(paid):
    p = paid
    fund(p)
    path = f"/admin/payments/projects/{p['project'].pk}/refund"
    assert (
        p["admin"]("post", path, {"amount": PRICE + 1, "note": "استرجاع كامل"}).json()["code"]
        == "escrow_short"
    )
    r = p["admin"]("post", path, {"amount": 100, "note": "فرق إيداع زايد"})
    assert r.json()["held"] == PRICE - 100
    p["project"].status = "in_progress"
    p["project"].save()
    assert p["admin"]("post", path, {"amount": 100, "note": "محاولة"}).json()["code"] == "not_refundable"
    check_invariants()


def test_hiring_fee_paid_goes_to_platform(paid):
    p = paid
    org = p["project"].organization
    hire = Hire.objects.create(
        organization=org,
        programmer=p["people"]["lead"]["profile"],
        reported_by=p["rev"],
        source="direct",
        role_title="dev",
        level_at_hire="beginner",
        start_date=timezone.localdate() - timedelta(days=1),
        status="fee_due",
        currency="IQD",
        fee_amount=450_000,
        base_fee=500_000,
    )
    r = p["admin"]("post", f"/admin/hires/{hire.pk}/status", {"to": "fee_paid", "note": "وصل 55"})
    assert r.json()["status"] == "fee_paid"
    assert ledger.balance(ledger.platform("IQD")) == 450_000
    summary = p["admin"]("get", "/admin/payments/summary").json()
    iqd = next(t for t in summary["totals"] if t["currency"] == "IQD")
    assert iqd["balanced"] and iqd["platform_revenue"] == 450_000
    check_invariants()
