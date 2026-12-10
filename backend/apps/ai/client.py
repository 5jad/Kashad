"""The Claude client, per-request cost logging and a local fake for development without a key."""

from decimal import Decimal

import anthropic
from django.conf import settings

from .models import AIUsage

# $ per million tokens: (input, output, cache read). Cache writes cost 1.25x input (5-minute TTL).
PRICES = {
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10")),
    "claude-sonnet-5": (Decimal("2.00"), Decimal("10.00"), Decimal("0.20")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01")),
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00"), Decimal("0.20")),
}
MILLION = Decimal(1_000_000)


class AIDisabled(Exception):
    pass


def enabled() -> bool:
    return bool(settings.ANTHROPIC_API_KEY) or _fake_on()


def _fake_on() -> bool:
    return bool(settings.DEBUG and settings.AI_FAKE)


def get_client():
    if settings.ANTHROPIC_API_KEY:
        return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=180.0, max_retries=2)
    if _fake_on():
        from .fake import FakeClient

        return FakeClient()
    raise AIDisabled()


def cost(model: str, usage) -> Decimal:
    price_in, price_out, price_read = PRICES.get(model, PRICES["claude-sonnet-5-5"])
    read = usage.cache_read_input_tokens or 0
    write = usage.cache_creation_input_tokens or 0
    return (
        usage.input_tokens * price_in
        + write * price_in * Decimal("1.25")
        + read * price_read
        + usage.output_tokens * price_out
    ) / MILLION


def log(kind: str, response, *, user=None, project=None) -> AIUsage:
    usage = response.usage
    return AIUsage.objects.create(
        kind=kind,
        user=user,
        project=project,
        model=response.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
        cost_usd=cost(response.model, usage),
        ok=response.stop_reason not in {"refusal", "max_tokens"},
        error="" if response.stop_reason in {"end_turn", "stop_sequence"} else str(response.stop_reason),
        request_id=getattr(response, "_request_id", "") or "",
    )


def log_failure(kind: str, model: str, error: Exception, *, user=None, project=None) -> None:
    AIUsage.objects.create(
        kind=kind, user=user, project=project, model=model, ok=False, error=type(error).__name__[:300]
    )


def text_of(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text")
