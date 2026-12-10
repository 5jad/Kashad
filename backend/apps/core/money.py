"""Money is always (integer amount in the currency's smallest unit, currency). Never floats."""

from django.db import models


class Currency(models.TextChoices):
    IQD = "IQD", "دينار عراقي"
    USD = "USD", "دولار أمريكي"


# Smallest unit: IQD = dinar (exponent 0), USD = cent (exponent 2).
EXPONENT = {Currency.IQD: 0, Currency.USD: 2}

PROGRAMMERS_PERCENT = 70
REVIEWER_PERCENT = 10
PLATFORM_PERCENT = 20


def split_price(amount: int, seat_weights: list[int]) -> dict:
    """Split a project price 70/10/20 and the programmers' 70% across seats by weight.

    Integer maths only. Rounding remainders stay with the programmers (the quality pool),
    never with the platform.
    """
    if amount < 0:
        raise ValueError("amount must be positive")
    reviewer = amount * REVIEWER_PERCENT // 100
    platform = amount * PLATFORM_PERCENT // 100
    programmers = amount - reviewer - platform
    seats = [programmers * w // 100 for w in seat_weights]
    return {
        "total": amount,
        "programmers": programmers,
        "reviewer": reviewer,
        "platform": platform,
        "seats": seats,
        "quality_pool": programmers - sum(seats),
    }
