"""Offline checks for event billing, pricing selection and delayed counters."""

import unittest
from unittest.mock import MagicMock, patch

from apify_cost import actor_charge_summary


ACTOR = "zait_dioses/instagram-reels-transcript-scraper"


def pricing(events):
    return {"pricingModel": "PAY_PER_EVENT", "pricingPerEvent": {"actorChargeEvents": events}}


class ActorChargeTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.run.return_value.get.return_value = {
            "chargedEventCounts": {"reel-transcript": 2}, "usageTotalUsd": 0.0001,
        }
        self.client.actor.return_value.get.return_value = {"pricingInfos": [pricing({
            "reel-transcript": {"eventPriceUsd": 0.006},
        })]}
        self.sleeper = patch("apify_cost.time.sleep").start()
        self.addCleanup(patch.stopall)

    def summary(self, has_items=True):
        return actor_charge_summary(self.client, ACTOR, "test-run", has_items=has_items)

    def assert_unavailable(self, result):
        self.assertIn("Charged events unavailable; check the run in Apify Console", result)
        self.assertIn("https://console.apify.com/actors/runs/test-run", result)
        self.assertNotIn("$", result)

    def test_present_events_use_event_prices_instead_of_usage(self):
        result = self.summary()
        self.assertIn("reel-transcript x 2", result)
        self.assertIn("Estimated Actor charge: $0.0120 USD", result)
        self.assertIn("list price; paid plans get a discount", result)
        self.assertIn("upstream Instagram scraper and platform usage are billed separately", result)
        self.client.run.assert_called_once_with("test-run")
        self.client.actor.assert_called_once_with(ACTOR)
        self.sleeper.assert_not_called()

    def test_latest_event_pricing_uses_free_tier_and_direct_price_precedence(self):
        self.client.run.return_value.get.return_value = {"chargedEventCounts": {
            "reel-transcript": 2, "reel": 1, "extra-minute": 3, "ai-summary": 1,
        }}
        self.client.actor.return_value.get.return_value = {"pricingInfos": [
            pricing({"reel-transcript": {"eventPriceUsd": 99}}),
            pricing({
                "reel-transcript": {"eventTieredPricingUsd": {
                    "FREE": {"tieredEventPriceUsd": 0.006},
                    "BRONZE": {"tieredEventPriceUsd": 0.004},
                }},
                "reel": {"eventPriceUsd": 0.001, "eventTieredPricingUsd": {
                    "FREE": {"tieredEventPriceUsd": 99},
                }},
                "extra-minute": {"eventPriceUsd": 0.003},
                "ai-summary": {"eventPriceUsd": 0.003},
            }),
            {"pricingModel": "FLAT_PRICE_PER_MONTH"},
        ]}
        result = self.summary()
        self.assertIn("$0.0250 USD", result)
        for event, count in [("reel-transcript", 2), ("reel", 1), ("extra-minute", 3), ("ai-summary", 1)]:
            self.assertIn(f"{event} x {count}", result)

    def test_delayed_events_retry_empty_and_zero_counts(self):
        self.client.run.return_value.get.side_effect = [
            {}, {"chargedEventCounts": {}}, {"chargedEventCounts": {"reel-transcript": 0}},
            {"chargedEventCounts": {"reel-transcript": 2}},
        ]
        self.assertIn("$0.0120 USD", self.summary())
        self.assertEqual(self.client.run.return_value.get.call_count, 4)
        self.assertEqual(self.sleeper.call_count, 3)

    def test_missing_or_zero_events_stop_after_ten_seconds(self):
        for counts in [None, {}, {"reel-transcript": 0}]:
            with self.subTest(counts=counts):
                self.client.run.return_value.get.reset_mock()
                self.sleeper.reset_mock()
                self.client.run.return_value.get.return_value = {"chargedEventCounts": counts}
                self.assert_unavailable(self.summary())
                self.assertEqual(self.client.run.return_value.get.call_count, 11)
                self.assertEqual(self.sleeper.call_count, 10)
                self.assertEqual(sum(call.args[0] for call in self.sleeper.call_args_list), 10)
        self.client.actor.assert_not_called()

    def test_no_items_and_no_events_do_not_wait(self):
        self.client.run.return_value.get.return_value = {}
        self.assert_unavailable(self.summary(has_items=False))
        self.client.run.return_value.get.assert_called_once_with()
        self.sleeper.assert_not_called()

    def test_missing_pricing_never_estimates_partial_or_usage_cost(self):
        for actor in [None, {}, {"pricingInfos": []}, {"pricingInfos": [pricing({})]},
                      {"pricingInfos": [pricing({"reel-transcript": {"eventTieredPricingUsd": {
                          "BRONZE": {"tieredEventPriceUsd": 0.004},
                      }}})]}]:
            with self.subTest(actor=actor):
                self.client.actor.return_value.get.return_value = actor
                self.assert_unavailable(self.summary())

    def test_unknown_charged_event_prevents_partial_estimate(self):
        self.client.run.return_value.get.return_value = {"chargedEventCounts": {
            "reel-transcript": 2, "unknown-event": 1,
        }}
        self.assert_unavailable(self.summary())

    def test_lookup_errors_fall_back_without_exposing_sdk_details(self):
        for getter in [self.client.run.return_value.get, self.client.actor.return_value.get]:
            with self.subTest(getter=getter):
                getter.side_effect = RuntimeError("private request details")
                result = self.summary()
                self.assert_unavailable(result)
                self.assertNotIn("private", result)
                getter.side_effect = None

    def test_invalid_counts_or_prices_are_unavailable(self):
        for count in [-1, True, 1.5, "2"]:
            with self.subTest(count=count):
                self.client.run.return_value.get.return_value = {"chargedEventCounts": {"reel-transcript": count}}
                self.assert_unavailable(self.summary())
        self.client.run.return_value.get.return_value = {"chargedEventCounts": {"reel-transcript": 2}}
        for price in [-0.006, True, float("nan"), float("inf"), "0.006"]:
            with self.subTest(price=price):
                self.client.actor.return_value.get.return_value = {"pricingInfos": [pricing({
                    "reel-transcript": {"eventPriceUsd": price},
                })]}
                self.assert_unavailable(self.summary())

    def test_explicit_zero_price_is_valid(self):
        self.client.actor.return_value.get.return_value = {"pricingInfos": [pricing({
            "reel-transcript": {"eventPriceUsd": 0},
        })]}
        self.assertIn("$0.0000 USD", self.summary())
