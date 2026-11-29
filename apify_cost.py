"""Estimate Actor event charges at FREE list prices, separately from usage."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any


def actor_charge_summary(
    client: Any, actor_id: str, run_id: str | None, *, has_items: bool,
) -> str:
    """Refresh billed events for up to ten seconds; never infer them from rows."""
    console_url = "https://console.apify.com/actors/runs/" + (run_id or "")
    unavailable = f"Charged events unavailable; check the run in Apify Console: {console_url}"
    if not run_id:
        return unavailable
    try:
        for attempt in range(11):
            run = client.run(run_id).get() or {}
            counts = run.get("chargedEventCounts")
            if isinstance(counts, dict) and counts and any(counts.values()):
                break
            if not has_items or attempt == 10:
                return unavailable
            time.sleep(1)

        if any(
            not isinstance(count, int) or isinstance(count, bool) or count < 0
            for count in counts.values()
        ):
            return unavailable
        actor = client.actor(actor_id).get() or {}
        pricing = next(
            info for info in reversed(actor.get("pricingInfos") or [])
            if info.get("pricingModel") == "PAY_PER_EVENT"
        )
        prices = pricing["pricingPerEvent"]["actorChargeEvents"]
        total = Decimal(0)
        events = []
        for event, count in counts.items():
            if not count:
                continue
            event_pricing = prices[event]
            price = event_pricing.get("eventPriceUsd")
            if price is None:
                price = event_pricing["eventTieredPricingUsd"]["FREE"]["tieredEventPriceUsd"]
            if isinstance(price, bool) or not isinstance(price, (int, float)):
                return unavailable
            price = Decimal(str(price))
            if not price.is_finite() or price < 0:
                return unavailable
            total += count * price
            events.append(f"{event} x {count}")
        return (
            f"Charged events: {', '.join(events)}. Estimated Actor charge: ${total:.4f} USD "
            "(list price; paid plans get a discount). "
            "The upstream Instagram scraper and platform usage are billed separately."
        )
    except Exception:
        # Billing lookup failures must not prevent exports or expose SDK request details.
        return unavailable
