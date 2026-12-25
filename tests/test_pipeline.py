"""Pipeline tests for src/main.py process() (no SDK, no network)."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from src.core import InputError  # noqa: E402
from src.main import process  # noqa: E402
from test_core import FakeClient, make_products, sample_product  # noqa: E402


def run(coro):
    return asyncio.run(coro)


class PipelineCase(unittest.TestCase):
    def setUp(self):
        self.pushed = []
        self.summary = None
        self.charged = 0

        async def push_rows(batch):
            self.pushed.extend(list(batch))

        async def set_summary(summary):
            self.summary = summary

        self.push_rows = push_rows
        self.set_summary = set_summary

    def make_charge(self, limit_after=None):
        calls = []

        async def charge_product(row):
            calls.append(row)
            if limit_after is not None and len(calls) > limit_after:
                return False
            return True

        return charge_product, calls

    def run_process(self, input_data, **kwargs):
        return run(
            process(
                input_data,
                push_rows=self.push_rows,
                set_summary=self.set_summary,
                **kwargs,
            )
        )


class TestMockPipeline(PipelineCase):
    def test_default_mock_run(self):
        summary = self.run_process({"mode": "mock"})
        self.assertEqual(len(self.pushed), 20)
        self.assertEqual(summary["stats"]["productsPushed"], 20)
        self.assertEqual(summary["stats"]["brandsRequested"], 4)
        self.assertEqual(summary["stats"]["brandsScanned"], 4)
        self.assertEqual(summary["stats"]["apiCalls"], 0)
        self.assertEqual(summary["stats"]["filteredOut"]["zeroPrice"], 4)
        self.assertEqual(summary["billing"]["enabled"], False)
        self.assertEqual(summary["billing"]["billedEvents"], 0)
        self.assertEqual(summary["billing"]["pushedRows"], 20)
        self.assertTrue(all(row["mock"] and row["dataSource"] == "mock" for row in self.pushed))
        self.assertEqual(summary["totals"]["onSale"], 8)
        self.assertEqual(summary["totals"]["inStock"], 16)
        self.assertEqual(len(self.summary["brandStats"]), 4)
        self.assertEqual(self.summary, summary)

    def test_mock_on_sale_only(self):
        summary = self.run_process({"mode": "mock", "onSaleOnly": True})
        self.assertEqual(len(self.pushed), 8)
        self.assertTrue(all(row["onSale"] for row in self.pushed))
        self.assertEqual(summary["stats"]["filteredOut"]["onSaleOnly"], 12)

    def test_mock_in_stock_only(self):
        summary = self.run_process({"mode": "mock", "inStockOnly": True})
        self.assertEqual(len(self.pushed), 16)
        self.assertTrue(all(row["inStock"] for row in self.pushed))
        self.assertEqual(summary["stats"]["filteredOut"]["inStockOnly"], 4)

    def test_mock_keywords(self):
        summary = self.run_process({"mode": "mock", "keywords": ["sun"]})
        self.assertEqual(len(self.pushed), 4)
        self.assertTrue(all("Sun" in row["title"] for row in self.pushed))
        self.assertEqual(summary["stats"]["filteredOut"]["keyword"], 16)

    def test_mock_exclude_keywords(self):
        summary = self.run_process({"mode": "mock", "excludeKeywords": ["mask"]})
        self.assertEqual(len(self.pushed), 16)
        self.assertEqual(summary["stats"]["filteredOut"]["excludeKeyword"], 4)

    def test_mock_max_products_per_brand(self):
        self.run_process({"mode": "mock", "maxProductsPerBrand": 1})
        self.assertEqual(len(self.pushed), 4)
        self.assertEqual({row["brandId"] for row in self.pushed}, {"cosrx", "beauty-of-joseon", "anua", "tirtir"})

    def test_mock_selected_brand_only(self):
        self.run_process({"mode": "mock", "brands": ["manyo"]})
        self.assertEqual(len(self.pushed), 5)
        self.assertTrue(all(row["brandId"] == "manyo" for row in self.pushed))

    def test_mock_price_range(self):
        self.run_process({"mode": "mock", "minPrice": 18, "maxPrice": 25})
        self.assertEqual(len(self.pushed), 16)
        self.assertTrue(all(18 <= row["price"] <= 25 for row in self.pushed))

    def test_mock_published_since(self):
        self.run_process({"mode": "mock", "publishedSince": "2026-12-01"})
        self.assertEqual(len(self.pushed), 8)
        self.assertTrue(all(row["publishedAt"] >= "2026-12-01" for row in self.pushed))

    def test_mock_custom_store(self):
        self.run_process({"mode": "mock", "customStores": ["yourbrand.com"]})
        self.assertTrue(any(row["brandId"] == "yourbrand.com" for row in self.pushed))

    def test_mock_never_charges(self):
        charge_product, calls = self.make_charge()
        summary = self.run_process(
            {"mode": "mock"}, charge_product=charge_product, charging_configured=True
        )
        self.assertEqual(calls, [])
        self.assertFalse(summary["billing"]["enabled"])


class TestLivePipeline(PipelineCase):
    def test_live_charges_per_product(self):
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(2)]}})
        charge_product, calls = self.make_charge()
        summary = self.run_process(
            {"brands": ["cosrx"], "requestDelayMs": 0},
            client=client,
            charge_product=charge_product,
            charging_configured=True,
        )
        self.assertEqual(len(self.pushed), 2)
        self.assertEqual(len(calls), 2)
        self.assertTrue(summary["billing"]["enabled"])
        self.assertEqual(summary["billing"]["billedEvents"], 2)
        self.assertFalse(summary["billing"]["limitReached"])
        self.assertEqual(summary["billing"]["pushedRows"], 2)
        self.assertEqual(summary["stats"]["apiCalls"], 3)  # robots, meta, page

    def test_live_charge_limit_reached(self):
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(3)]}})
        charge_product, calls = self.make_charge(limit_after=1)
        summary = self.run_process(
            {"brands": ["cosrx"], "requestDelayMs": 0},
            client=client,
            charge_product=charge_product,
            charging_configured=True,
        )
        self.assertEqual(len(self.pushed), 1)
        self.assertEqual(len(calls), 2)
        self.assertTrue(summary["billing"]["limitReached"])
        self.assertEqual(summary["billing"]["billedEvents"], 1)
        self.assertEqual(summary["stats"]["productsMatched"], 3)
        self.assertEqual(summary["stats"]["productsPushed"], 1)

    def test_live_without_pricing_does_not_charge(self):
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(2)]}})
        charge_product, calls = self.make_charge()
        summary = self.run_process(
            {"brands": ["cosrx"], "requestDelayMs": 0},
            client=client,
            charge_product=charge_product,
            charging_configured=False,
        )
        self.assertEqual(len(self.pushed), 2)
        self.assertEqual(calls, [])
        self.assertFalse(summary["billing"]["enabled"])
        self.assertEqual(summary["billing"]["billedEvents"], 0)

    def test_live_store_errors_reported(self):
        client = FakeClient({"www.cosrx.com": {"robots_allowed": False}})
        summary = self.run_process(
            {"brands": ["cosrx"], "requestDelayMs": 0},
            client=client,
            charging_configured=False,
        )
        self.assertEqual(len(self.pushed), 0)
        self.assertEqual(summary["stats"]["brandsFailed"], 1)
        self.assertEqual(summary["stats"]["brandsScanned"], 0)
        self.assertEqual(summary["stats"]["brandErrors"][0]["brandId"], "cosrx")

    def test_live_partial_failure_keeps_other_stores(self):
        client = FakeClient(
            {
                "www.cosrx.com": {"robots_allowed": False},
                "tirtir.us": {"pages": [make_products(2)]},
            }
        )
        self.run_process(
            {"brands": ["cosrx", "tirtir"], "requestDelayMs": 0},
            client=client,
            charging_configured=False,
        )
        self.assertEqual(len(self.pushed), 2)
        self.assertEqual(self.summary["stats"]["brandsScanned"], 1)
        self.assertEqual(self.summary["stats"]["brandsFailed"], 1)

    def test_live_skips_robots_when_option_off(self):
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(1)]}})
        self.run_process(
            {"brands": ["cosrx"], "requestDelayMs": 0, "respectRobotsTxt": False},
            client=client,
            charging_configured=False,
        )
        self.assertEqual([c[0] for c in client.calls], ["meta", "page"])

    def test_push_chunking(self):
        client = FakeClient(
            {"www.cosrx.com": {"pages": [make_products(250), make_products(250, start_id=1000), make_products(1, start_id=5000)]}}
        )
        self.run_process({"brands": ["cosrx"], "requestDelayMs": 0}, client=client, charging_configured=False)
        self.assertEqual(len(self.pushed), 501)
        # pushed list is extended batch by batch: the second batch has 1 item.
        # Re-run with an explicit batch recorder to assert the chunking.
        batches = []

        async def record(batch):
            batches.append(len(batch))

        asyncio.run(
            process(
                {"brands": ["cosrx"], "requestDelayMs": 0},
                push_rows=record,
                set_summary=self.set_summary,
                client=client,
                charging_configured=False,
            )
        )
        self.assertEqual(batches, [500, 1])

    def test_live_summary_and_row_shape(self):
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(1)]}})
        self.run_process({"brands": ["cosrx"], "requestDelayMs": 0}, client=client, charging_configured=False)
        row = self.pushed[0]
        self.assertFalse(row["mock"])
        self.assertEqual(row["dataSource"], "shopify-products-json")
        self.assertEqual(row["currency"], "USD")
        self.assertEqual(row["brand"], "COSRX")
        self.assertEqual(self.summary["dataSource"], "shopify-products-json")
        self.assertEqual(self.summary["mode"], "live")
        self.assertIn("options", self.summary)
        self.assertIn("notes", self.summary)


class TestChargingDetection(unittest.TestCase):
    def test_charging_configured_env_flag(self):
        from src.main import _charging_configured

        self.assertTrue(_charging_configured({"ACTOR_TEST_PAY_PER_EVENT": "true"}))
        self.assertFalse(_charging_configured({}))
        self.assertTrue(_charging_configured({"APIFY_ACTOR_PRICING_INFO": '{"pricingModel": "PAY_PER_EVENT"}'}))
        self.assertFalse(_charging_configured({"APIFY_ACTOR_PRICING_INFO": "{}"}))

    def test_actor_charging_configured_reads_per_event_prices(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        import src.main as main_module

        def manager_for(pricing):
            return SimpleNamespace(get_pricing_info=lambda: pricing)

        pricing = SimpleNamespace(
            pricing_model="PAY_PER_EVENT", is_pay_per_event=True, per_event_prices={"product-result": 0.001}
        )
        with patch.object(main_module.Actor, "get_charging_manager", return_value=manager_for(pricing)):
            self.assertTrue(main_module._actor_charging_configured())

        other_event = SimpleNamespace(
            pricing_model="PAY_PER_EVENT", is_pay_per_event=True, per_event_prices={"keyword-result": 0.002}
        )
        with patch.object(main_module.Actor, "get_charging_manager", return_value=manager_for(other_event)):
            self.assertFalse(main_module._actor_charging_configured())

        free = SimpleNamespace(pricing_model=None, is_pay_per_event=False, per_event_prices={})
        with patch.object(main_module.Actor, "get_charging_manager", return_value=manager_for(free)):
            self.assertFalse(main_module._actor_charging_configured())

        def boom():
            raise RuntimeError("no context")

        with patch.object(main_module.Actor, "get_charging_manager", side_effect=boom):
            self.assertFalse(main_module._actor_charging_configured())


class TestInputErrors(PipelineCase):
    def test_bad_mode_raises_input_error(self):
        with self.assertRaises(InputError):
            self.run_process({"mode": "wrong"})
        self.assertEqual(self.pushed, [])

    def test_unknown_brand_raises_input_error(self):
        with self.assertRaises(InputError):
            self.run_process({"brands": ["nope"]})

    def test_price_range_validation(self):
        with self.assertRaises(InputError):
            self.run_process({"minPrice": 20, "maxPrice": 10})


if __name__ == "__main__":
    unittest.main()
