"""Unit tests for src/core.py (standard library only)."""

from __future__ import annotations

import email.message
import io
import json
import os
import sys
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src import core  # noqa: E402
from src.core import (  # noqa: E402
    BRAND_IDS,
    BRANDS,
    BRANDS_BY_ID,
    FILTER_REASONS,
    InputError,
    RunOptions,
    ShopifyCatalogClient,
    StoreError,
    build_product_row,
    build_store_specs,
    collect_products,
    filter_product,
    filter_reason,
    is_valid_domain,
    mock_products_for_brand,
    normalize_domain,
    normalize_tags,
    parse_input,
    parse_money,
    parse_size,
    robots_text_allows,
    strip_html,
    summarize_rows,
    to_utc_iso,
)

FETCHED_AT = "2026-12-25T00:10:00.000Z"


def sample_product(**overrides):
    product = {
        "id": 123456789,
        "title": "Advanced Snail 96 Mucin Power Essence",
        "handle": "advanced-snail-96-mucin-power-essence",
        "body_html": "<p>Lightweight essence with 96% snail secretion filtrate.</p>",
        "published_at": "2026-12-21T16:18:09+09:00",
        "created_at": "2026-12-21T16:18:05+09:00",
        "updated_at": "2026-12-24T09:00:00+09:00",
        "vendor": "COSRX Official",
        "product_type": "Essence",
        "tags": ["snail", "essence", "best-seller"],
        "variants": [
            {
                "id": 111,
                "title": "50ml",
                "sku": "SKU-50",
                "available": True,
                "price": "19.00",
                "compare_at_price": None,
                "grams": 60,
            },
            {
                "id": 112,
                "title": "100ml",
                "sku": "SKU-100",
                "available": True,
                "price": "29.00",
                "compare_at_price": "35.00",
                "grams": 120,
            },
        ],
        "images": [
            {"src": "https://cdn.shopify.com/a.jpg"},
            {"src": "https://cdn.shopify.com/b.jpg"},
        ],
        "options": [{"name": "Size", "values": ["50ml", "100ml"]}],
    }
    product.update(overrides)
    return product


def build_row(product=None, **kwargs):
    params = dict(
        brand="COSRX",
        brand_id="cosrx",
        store_domain="www.cosrx.com",
        currency="USD",
        fetched_at=FETCHED_AT,
    )
    params.update(kwargs)
    return build_product_row(product or sample_product(), **params)


class FakeResponse:
    def __init__(self, body=b"", status=200, headers=None):
        self._body = body.encode("utf-8") if isinstance(body, str) else body
        self.status = status
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(url, code, body=b"", headers=None):
    hdrs = email.message.Message()
    for key, value in (headers or {}).items():
        hdrs[key] = value
    return urllib.error.HTTPError(url, code, f"HTTP {code}", hdrs, io.BytesIO(body))


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def __call__(self, request, timeout=None):
        self.urls.append(request.full_url)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class TestBrandRegistry(unittest.TestCase):
    def test_registry_has_30_brands(self):
        self.assertEqual(len(BRANDS), 30)
        self.assertEqual(len(BRAND_IDS), 30)

    def test_ids_are_unique_lowercase(self):
        self.assertEqual(len(set(BRAND_IDS)), 30)
        for brand_id in BRAND_IDS:
            self.assertEqual(brand_id, brand_id.lower())
            self.assertNotIn(" ", brand_id)

    def test_domains_are_unique(self):
        keys = [core.domain_key(b["domain"]) for b in BRANDS]
        self.assertEqual(len(set(keys)), 30)

    def test_domains_are_valid(self):
        for brand in BRANDS:
            self.assertTrue(is_valid_domain(brand["domain"]), brand["domain"])
            self.assertFalse(brand["domain"].startswith("http"))
            self.assertNotIn("/", brand["domain"])

    def test_brands_by_id_matches(self):
        self.assertEqual(set(BRANDS_BY_ID), set(BRAND_IDS))


class TestHelpers(unittest.TestCase):
    def test_normalize_domain(self):
        cases = {
            "https://www.Foo.com/path?x=1": "www.foo.com",
            "http://foo.com:8080/": "foo.com",
            "foo.com": "foo.com",
            "WWW.FOO.COM.": "www.foo.com",
            "  foo.com/products.json  ": "foo.com",
            "user:pass@foo.com": "foo.com",
            "": "",
            None: "",
        }
        for raw, expected in cases.items():
            self.assertEqual(normalize_domain(raw), expected, raw)

    def test_is_valid_domain(self):
        for good in ["foo.com", "www.foo.co.kr", "us.innisfree.com", "a-b.com"]:
            self.assertTrue(is_valid_domain(good), good)
        for bad in ["", "localhost", "foo", "foo..com", "-foo.com", "foo.com/x", "foo .com"]:
            self.assertFalse(is_valid_domain(bad), bad)

    def test_parse_money(self):
        self.assertEqual(parse_money("40.00"), 40.0)
        self.assertEqual(parse_money(" 1,234.50 "), 1234.5)
        self.assertEqual(parse_money("$19.90"), 19.9)
        self.assertEqual(parse_money(0), 0.0)
        self.assertEqual(parse_money(12), 12.0)
        self.assertIsNone(parse_money(None))
        self.assertIsNone(parse_money(""))
        self.assertIsNone(parse_money("abc"))
        self.assertIsNone(parse_money(True))

    def test_to_utc_iso(self):
        self.assertEqual(to_utc_iso("2026-12-21T16:18:09+09:00"), "2026-12-21T07:18:09Z")
        self.assertEqual(to_utc_iso("2026-12-24T01:42:04-08:00"), "2026-12-24T09:42:04Z")
        self.assertEqual(to_utc_iso("2026-12-24T01:42:04Z"), "2026-12-24T01:42:04Z")
        self.assertEqual(to_utc_iso("2026-12-24T01:42:04"), "2026-12-24T01:42:04Z")
        self.assertIsNone(to_utc_iso(None))
        self.assertIsNone(to_utc_iso(""))
        self.assertIsNone(to_utc_iso("not a date"))

    def test_strip_html(self):
        self.assertEqual(strip_html("<b>hello</b>"), "hello")
        self.assertEqual(strip_html("a &amp; b &#39;c&#39; d&nbsp;e"), "a & b 'c' d e")
        self.assertEqual(strip_html("<div><p>  x  </p></div>"), "x")
        self.assertEqual(strip_html("line1<br>line2"), "line1\nline2")
        self.assertEqual(strip_html("<p>a<br/>b</p>"), "a\nb")
        self.assertEqual(strip_html("<script>bad()</script><p>ok</p>"), "ok")
        self.assertEqual(strip_html("<style>p{color:red}</style><p>ok</p>"), "ok")
        self.assertEqual(strip_html(None), "")
        self.assertEqual(strip_html(""), "")
        self.assertEqual(strip_html("<p>one</p>\n\n<p>two</p>"), "one\ntwo")

    def test_normalize_tags(self):
        self.assertEqual(normalize_tags(["a", "b", "a"]), ["a", "b"])
        self.assertEqual(normalize_tags("a, b ,c,, "), ["a", "b", "c"])
        self.assertEqual(normalize_tags(["a,b", "c"]), ["a", "b", "c"])
        self.assertEqual(normalize_tags(None), [])
        self.assertEqual(normalize_tags([]), [])
        self.assertEqual(normalize_tags(123), ["123"])


class TestParseSize(unittest.TestCase):
    def assertSize(self, text, expected_ml, expected_g):
        ml, g, size_text = parse_size(text)
        if expected_ml is None:
            self.assertIsNone(ml, f"{text!r} -> ml={ml}")
        else:
            self.assertAlmostEqual(ml, expected_ml, places=2, msg=f"{text!r} -> ml={ml}")
        if expected_g is None:
            self.assertIsNone(g, f"{text!r} -> g={g}")
        else:
            self.assertAlmostEqual(g, expected_g, places=2, msg=f"{text!r} -> g={g}")
        if expected_ml is None and expected_g is None:
            self.assertIsNone(size_text)
        else:
            self.assertIsNotNone(size_text)

    def test_simple_volume(self):
        self.assertSize("50ml", 50.0, None)
        self.assertSize("50 mL", 50.0, None)
        self.assertSize("100ML", 100.0, None)
        self.assertSize("3ml", 3.0, None)
        self.assertSize("0.5 L", 500.0, None)
        self.assertSize("1 l", 1000.0, None)
        self.assertSize("1,000ml", 1000.0, None)

    def test_fl_oz(self):
        self.assertSize("1.69 fl oz", 1.69 * 29.5735295625, None)
        self.assertSize("1.7 FL OZ", 1.7 * 29.5735295625, None)
        self.assertSize("1.7 fl. oz.", 1.7 * 29.5735295625, None)
        self.assertSize("4.22 fl.oz / 125ml", 4.22 * 29.5735295625, None)
        self.assertSize("3.38 fl.oz.(100ml)", 3.38 * 29.5735295625, None)

    def test_first_token_wins(self):
        self.assertSize("100 mL / 3.38 fl. oz.", 100.0, None)
        self.assertSize("50ml / 1.69 fl oz", 50.0, None)
        self.assertSize("1.69 fl.oz / 50ml", 1.69 * 29.5735295625, None)
        self.assertSize("5.07 fl.oz / 150ml", 5.07 * 29.5735295625, None)
        self.assertSize("300 ml", 300.0, None)
        self.assertSize("50ml x 2ea", 50.0, None)
        self.assertSize("200ml+50ml", 200.0, None)
        self.assertSize("1 Pack x 50 mL", 50.0, None)
        self.assertSize("120mL / 2-Pack", 120.0, None)
        self.assertSize("30ml × 2", 30.0, None)
        self.assertSize("80mL Mist", 80.0, None)
        self.assertSize("10ml/ea", 10.0, None)
        self.assertSize("5ml*10ea", 5.0, None)
        self.assertSize("Refill - 200 mL", 200.0, None)

    def test_weights(self):
        self.assertSize("150g", None, 150.0)
        self.assertSize("80 g", None, 80.0)
        self.assertSize("0.5kg", None, 500.0)
        self.assertSize("100 g / 3.52 OZ.", None, 100.0)
        self.assertSize("50 g / 10 Pack (10 units)", None, 50.0)

    def test_bare_oz_defaults_to_volume(self):
        self.assertSize("0.67 oz / 20 ml", 0.67 * 29.5735295625, None)
        self.assertSize("1.02 oz", 1.02 * 29.5735295625, None)
        # a sibling gram value shows that this bare oz is a mass (3.52 oz = 100 g)
        self.assertSize("3.52 OZ. (100 g)", None, 3.52 * 28.349523125)

    def test_not_a_size(self):
        for text in ["2ea", "Default Title", "1+1 기획", "", None, "pH 5.5", "10%", "SPF 50", "8.5 x 6.5 in",
                     "10 Pack (10 units)", "2-Pack", "Cica Serum", "x2"]:
            ml, g, size_text = parse_size(text)
            self.assertIsNone(ml, text)
            self.assertIsNone(g, text)
            self.assertIsNone(size_text, text)

    def test_spf_and_percent_are_ignored(self):
        self.assertSize("Relief Sun SPF50+ PA++++ 50ml", 50.0, None)
        self.assertSize("Niacinamide 10% + TXA 4% Serum 30ml", 30.0, None)

    def test_nbsp(self):
        self.assertSize("100\u00a0mL", 100.0, None)

    def test_dimension_l_is_not_a_volume(self):
        self.assertSize("Dimensions: 9.5 L x 7.1 W x 3.6 H, 0.4 lbs", None, None)
        self.assertSize("10 L x 5 W", None, None)
        # a real volume next to a dimension string is still found
        self.assertSize("9.5 L x 7.1 W, bottle 500ml", 500.0, None)


class TestBuildProductRow(unittest.TestCase):
    def test_representative_variant_and_fields(self):
        row = build_row()
        self.assertEqual(row["productId"], "123456789")
        self.assertEqual(row["brand"], "COSRX")
        self.assertEqual(row["brandId"], "cosrx")
        self.assertEqual(row["storeDomain"], "www.cosrx.com")
        self.assertEqual(row["productUrl"], "https://www.cosrx.com/products/advanced-snail-96-mucin-power-essence")
        self.assertEqual(row["title"], "Advanced Snail 96 Mucin Power Essence")
        self.assertEqual(row["handle"], "advanced-snail-96-mucin-power-essence")
        self.assertEqual(row["vendor"], "COSRX Official")
        self.assertEqual(row["productType"], "Essence")
        self.assertEqual(row["tags"], ["snail", "essence", "best-seller"])
        self.assertEqual(row["tagCount"], 3)
        self.assertEqual(row["price"], 19.0)
        self.assertIsNone(row["compareAtPrice"])  # representative (50ml) is not on sale
        self.assertEqual(row["discountPercent"], 0.0)
        self.assertTrue(row["onSale"])  # the 100ml variant is on sale
        self.assertEqual(row["priceMax"], 29.0)
        self.assertEqual(row["currency"], "USD")
        self.assertEqual(row["variantCount"], 2)
        self.assertEqual(row["variantsInStock"], 2)
        self.assertTrue(row["inStock"])
        self.assertEqual(row["variantTitles"], ["50ml", "100ml"])
        self.assertEqual(row["sizeSource"], "variant")
        self.assertEqual(row["sizeText"], "50ml")
        self.assertEqual(row["sizeMl"], 50.0)
        self.assertIsNone(row["sizeG"])
        self.assertEqual(row["pricePer10ml"], 3.8)
        self.assertIsNone(row["pricePer10g"])
        self.assertEqual(row["imageCount"], 2)
        self.assertEqual(row["featuredImage"], "https://cdn.shopify.com/a.jpg")
        self.assertEqual(row["imageUrls"], ["https://cdn.shopify.com/a.jpg", "https://cdn.shopify.com/b.jpg"])
        self.assertEqual(row["publishedAt"], "2026-12-21T07:18:09Z")
        self.assertEqual(row["createdAt"], "2026-12-21T07:18:05Z")
        self.assertEqual(row["updatedAt"], "2026-12-24T00:00:00Z")
        self.assertEqual(row["dataSource"], "shopify-products-json")
        self.assertFalse(row["mock"])
        self.assertEqual(row["fetchedAt"], FETCHED_AT)
        self.assertIn("snail secretion", row["descriptionText"])

    def test_nested_variants(self):
        row = build_row()
        first, second = row["variants"]
        self.assertEqual(first["id"], "111")
        self.assertEqual(first["title"], "50ml")
        self.assertEqual(first["sku"], "SKU-50")
        self.assertEqual(first["price"], 19.0)
        self.assertIsNone(first["compareAtPrice"])
        self.assertTrue(first["available"])
        self.assertEqual(first["grams"], 60)
        self.assertEqual(first["sizeMl"], 50.0)
        self.assertEqual(first["pricePer10ml"], 3.8)
        self.assertEqual(second["price"], 29.0)
        self.assertEqual(second["compareAtPrice"], 35.0)
        self.assertEqual(second["sizeMl"], 100.0)
        self.assertEqual(second["pricePer10ml"], 2.9)

    def test_representative_is_lowest_price_regardless_of_order(self):
        product = sample_product(
            variants=[
                {"id": 1, "title": "100ml", "available": False, "price": "29.00", "compare_at_price": "35.00"},
                {"id": 2, "title": "50ml", "available": True, "price": "19.00", "compare_at_price": None},
            ]
        )
        row = build_row(product)
        self.assertEqual(row["price"], 19.0)
        self.assertIsNone(row["compareAtPrice"])
        self.assertEqual(row["discountPercent"], 0.0)
        self.assertTrue(row["onSale"])
        self.assertEqual(row["variantsInStock"], 1)

    def test_discount_percent(self):
        product = sample_product(
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "29.00", "compare_at_price": "35.00"}]
        )
        row = build_row(product)
        self.assertEqual(row["price"], 29.0)
        self.assertEqual(row["compareAtPrice"], 35.0)
        self.assertEqual(row["discountPercent"], 17.1)
        self.assertTrue(row["onSale"])

    def test_compare_at_equal_or_lower_is_not_a_sale(self):
        equal = sample_product(
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "28.00", "compare_at_price": "28.00"}]
        )
        row = build_row(equal)
        self.assertIsNone(row["compareAtPrice"])
        self.assertEqual(row["discountPercent"], 0.0)
        self.assertFalse(row["onSale"])

        lower = sample_product(
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "30.00", "compare_at_price": "20.00"}]
        )
        row = build_row(lower)
        self.assertIsNone(row["compareAtPrice"])
        self.assertFalse(row["onSale"])

    def test_zero_price(self):
        product = sample_product(
            variants=[{"id": 1, "title": "1ea", "available": True, "price": "0.00", "compare_at_price": None}]
        )
        row = build_row(product)
        self.assertEqual(row["price"], 0.0)
        self.assertIsNone(row["compareAtPrice"])
        self.assertFalse(row["onSale"])

    def test_no_variants(self):
        row = build_row(sample_product(variants=[]))
        self.assertIsNone(row["price"])
        self.assertIsNone(row["priceMax"])
        self.assertIsNone(row["compareAtPrice"])
        self.assertEqual(row["discountPercent"], 0.0)
        self.assertFalse(row["onSale"])
        self.assertFalse(row["inStock"])
        self.assertEqual(row["variantCount"], 0)
        self.assertEqual(row["variantsInStock"], 0)
        self.assertEqual(row["variantTitles"], [])
        self.assertEqual(row["variants"], [])

    def test_default_title_uses_product_title_for_size(self):
        product = sample_product(
            title="Relief Sun SPF50+ 50ml",
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "18.00", "compare_at_price": None}],
        )
        row = build_row(product)
        self.assertEqual(row["sizeSource"], "title")
        self.assertEqual(row["sizeMl"], 50.0)
        self.assertEqual(row["pricePer10ml"], 3.6)

    def test_size_from_description(self):
        product = sample_product(
            title="Retinol Eye Cream",
            body_html="<p>Size: 20ml</p>",
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "25.00", "compare_at_price": None}],
        )
        row = build_row(product)
        self.assertEqual(row["sizeSource"], "description")
        self.assertEqual(row["sizeMl"], 20.0)
        self.assertEqual(row["pricePer10ml"], 12.5)

    def test_no_size_found(self):
        product = sample_product(
            title="Rice Cleansing Foam",
            body_html="<p>Gentle foam.</p>",
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "14.00", "compare_at_price": None}],
        )
        row = build_row(product)
        self.assertIsNone(row["sizeSource"])
        self.assertIsNone(row["sizeText"])
        self.assertIsNone(row["sizeMl"])
        self.assertIsNone(row["sizeG"])
        self.assertIsNone(row["pricePer10ml"])
        self.assertIsNone(row["pricePer10g"])

    def test_weight_size(self):
        product = sample_product(
            title="Rice Cleansing Foam 150g",
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "14.00", "compare_at_price": None}],
        )
        row = build_row(product)
        self.assertIsNone(row["sizeMl"])
        self.assertEqual(row["sizeG"], 150.0)
        self.assertEqual(row["pricePer10g"], 0.93)

    def test_tags_as_string(self):
        row = build_row(sample_product(tags="new, hot , ,new"))
        self.assertEqual(row["tags"], ["new", "hot"])
        self.assertEqual(row["tagCount"], 2)

    def test_empty_vendor_and_type_become_null(self):
        row = build_row(sample_product(vendor="", product_type=""))
        self.assertIsNone(row["vendor"])
        self.assertIsNone(row["productType"])

    def test_images_missing(self):
        row = build_row(sample_product(images=[]))
        self.assertEqual(row["imageCount"], 0)
        self.assertIsNone(row["featuredImage"])
        self.assertEqual(row["imageUrls"], [])

        row = build_row(sample_product(images=[{"position": 1}, {"src": None}, {"src": "https://x/y.jpg"}]))
        self.assertEqual(row["imageCount"], 1)
        self.assertEqual(row["featuredImage"], "https://x/y.jpg")

    def test_handle_url_fallback(self):
        row = build_row(sample_product(handle=""))
        self.assertEqual(row["productUrl"], "https://www.cosrx.com")

    def test_size_token_not_from_variant_when_default(self):
        product = sample_product(
            title="Snail Essence 100ml",
            variants=[{"id": 1, "title": "Default Title", "available": True, "price": "29.00", "compare_at_price": None}],
        )
        row = build_row(product)
        self.assertEqual(row["variants"][0]["sizeMl"], None)
        self.assertEqual(row["sizeMl"], 100.0)
        self.assertEqual(row["sizeSource"], "title")

    def test_description_truncated_to_4000(self):
        row = build_row(sample_product(body_html="<p>" + ("x" * 5000) + "</p>"))
        self.assertEqual(len(row["descriptionText"]), 4000)

    def test_mock_flag(self):
        row = build_row(data_source="mock", mock=True)
        self.assertTrue(row["mock"])
        self.assertEqual(row["dataSource"], "mock")


class TestFilter(unittest.TestCase):
    def setUp(self):
        self.row = build_row()

    def test_default_passes(self):
        self.assertIsNone(filter_reason(self.row, RunOptions()))
        self.assertTrue(filter_product(self.row, RunOptions()))

    def test_zero_price_excluded_by_default(self):
        row = build_row(sample_product(variants=[{"title": "1ea", "price": "0.00", "available": True}]))
        self.assertEqual(filter_reason(row, RunOptions()), "zeroPrice")
        self.assertTrue(filter_product(row, RunOptions(exclude_zero_price=False)))

    def test_keywords(self):
        self.assertTrue(filter_product(self.row, RunOptions(keywords=["snail"])))
        self.assertTrue(filter_product(self.row, RunOptions(keywords=["cosrx official"])))  # vendor
        self.assertTrue(filter_product(self.row, RunOptions(keywords=["best-seller"])))  # tag
        self.assertTrue(filter_product(self.row, RunOptions(keywords=["essence"])))
        self.assertTrue(filter_product(self.row, RunOptions(keywords=["slime", "snail"])))  # any match
        self.assertEqual(filter_reason(self.row, RunOptions(keywords=["retinol"])), "keyword")

    def test_keyword_matches_description_case_insensitive(self):
        row = build_row(sample_product(body_html="<p>Contains RETINOL and peptide.</p>"))
        self.assertTrue(filter_product(row, RunOptions(keywords=["retinol"])))

    def test_exclude_keywords(self):
        self.assertEqual(filter_reason(self.row, RunOptions(exclude_keywords=["essence"])), "excludeKeyword")
        self.assertTrue(filter_product(self.row, RunOptions(exclude_keywords=["retinol"])))

    def test_keyword_beats_exclude_order(self):
        # keyword filter is evaluated before excludeKeyword
        self.assertEqual(filter_reason(self.row, RunOptions(keywords=["retinol"], exclude_keywords=["snail"])), "keyword")

    def test_on_sale_only(self):
        self.assertTrue(filter_product(self.row, RunOptions(on_sale_only=True)))
        product = sample_product(
            variants=[{"title": "50ml", "price": "19.00", "compare_at_price": None, "available": True}]
        )
        self.assertEqual(filter_reason(build_row(product), RunOptions(on_sale_only=True)), "onSaleOnly")

    def test_in_stock_only(self):
        self.assertTrue(filter_product(self.row, RunOptions(in_stock_only=True)))
        product = sample_product(
            variants=[{"title": "50ml", "price": "19.00", "compare_at_price": None, "available": False}]
        )
        self.assertEqual(filter_reason(build_row(product), RunOptions(in_stock_only=True)), "inStockOnly")

    def test_price_range(self):
        self.assertTrue(filter_product(self.row, RunOptions(min_price=19.0, max_price=19.0)))
        self.assertEqual(filter_reason(self.row, RunOptions(min_price=19.01)), "priceRange")
        self.assertEqual(filter_reason(self.row, RunOptions(max_price=18.99)), "priceRange")

    def test_price_range_with_missing_price(self):
        row = build_row(sample_product(variants=[]))
        self.assertEqual(filter_reason(row, RunOptions(min_price=1.0)), "priceRange")
        self.assertTrue(filter_product(row, RunOptions()))  # no price filter: kept

    def test_published_since(self):
        self.assertTrue(filter_product(self.row, RunOptions(published_since="2026-12-21")))
        self.assertEqual(filter_reason(self.row, RunOptions(published_since="2026-12-22")), "publishedSince")
        row = build_row(sample_product(published_at=None))
        self.assertEqual(filter_reason(row, RunOptions(published_since="2026-12-01")), "publishedSince")

    def test_all_filter_reasons_used(self):
        self.assertEqual(
            set(FILTER_REASONS),
            {"zeroPrice", "keyword", "excludeKeyword", "onSaleOnly", "inStockOnly", "priceRange", "publishedSince"},
        )


class TestParseInput(unittest.TestCase):
    def test_empty_input_defaults(self):
        mode, options = parse_input({})
        self.assertEqual(mode, "live")
        self.assertEqual(options.brands, [])
        self.assertEqual(options.custom_stores, [])
        self.assertEqual(options.keywords, [])
        self.assertFalse(options.on_sale_only)
        self.assertFalse(options.in_stock_only)
        self.assertIsNone(options.min_price)
        self.assertIsNone(options.max_price)
        self.assertIsNone(options.published_since)
        self.assertTrue(options.exclude_zero_price)
        self.assertEqual(options.max_products_per_brand, 0)
        self.assertEqual(options.request_delay_ms, 400)
        self.assertEqual(options.max_retries, 4)
        self.assertTrue(options.respect_robots_txt)
        self.assertEqual(options.max_pages_per_brand, 40)

    def test_mode(self):
        self.assertEqual(parse_input({"mode": "mock"})[0], "mock")
        self.assertEqual(parse_input({"mode": "LIVE"})[0], "live")
        with self.assertRaises(InputError):
            parse_input({"mode": "dry"})

    def test_brands_validation(self):
        mode, options = parse_input({"brands": ["COSRX", "tirtir", "cosrx"]})
        self.assertEqual(options.brands, ["cosrx", "tirtir"])
        with self.assertRaises(InputError):
            parse_input({"brands": ["cosrx", "unknown-brand"]})

    def test_brands_accept_string(self):
        _, options = parse_input({"brands": "cosrx, tirtir\nanua"})
        self.assertEqual(options.brands, ["cosrx", "tirtir", "anua"])

    def test_custom_stores(self):
        _, options = parse_input({"customStores": ["https://www.MyBrand.com/path", "other.com"]})
        self.assertEqual(options.custom_stores, ["www.mybrand.com", "other.com"])
        with self.assertRaises(InputError):
            parse_input({"customStores": ["not a domain"]})

    def test_keywords(self):
        _, options = parse_input({"keywords": ["Snail", "Sunscreen"], "excludeKeywords": "Gift\nBundle"})
        self.assertEqual(options.keywords, ["snail", "sunscreen"])
        self.assertEqual(options.exclude_keywords, ["gift", "bundle"])

    def test_price_validation(self):
        _, options = parse_input({"minPrice": 10, "maxPrice": 20.5})
        self.assertEqual(options.min_price, 10.0)
        self.assertEqual(options.max_price, 20.5)
        with self.assertRaises(InputError):
            parse_input({"minPrice": 30, "maxPrice": 20})
        with self.assertRaises(InputError):
            parse_input({"minPrice": -1})
        with self.assertRaises(InputError):
            parse_input({"minPrice": "abc"})

    def test_published_since_validation(self):
        _, options = parse_input({"publishedSince": "2026-11-01"})
        self.assertEqual(options.published_since, "2026-11-01")
        with self.assertRaises(InputError):
            parse_input({"publishedSince": "2026-13-01"})
        with self.assertRaises(InputError):
            parse_input({"publishedSince": "2026-11-01T00:00:00Z"})

    def test_int_bounds(self):
        _, options = parse_input({"maxProductsPerBrand": 5, "requestDelayMs": 0, "maxRetries": 8, "maxPagesPerBrand": 1})
        self.assertEqual(options.max_products_per_brand, 5)
        self.assertEqual(options.request_delay_ms, 0)
        self.assertEqual(options.max_retries, 8)
        self.assertEqual(options.max_pages_per_brand, 1)
        with self.assertRaises(InputError):
            parse_input({"maxPagesPerBrand": 0})
        with self.assertRaises(InputError):
            parse_input({"maxRetries": 9})
        with self.assertRaises(InputError):
            parse_input({"requestDelayMs": 10001})
        with self.assertRaises(InputError):
            parse_input({"maxProductsPerBrand": -1})

    def test_booleans(self):
        _, options = parse_input({"onSaleOnly": True, "inStockOnly": "true", "excludeZeroPrice": False, "respectRobotsTxt": "no"})
        self.assertTrue(options.on_sale_only)
        self.assertTrue(options.in_stock_only)
        self.assertFalse(options.exclude_zero_price)
        self.assertFalse(options.respect_robots_txt)

    def test_non_dict_input(self):
        with self.assertRaises(InputError):
            parse_input(["not", "a", "dict"])  # type: ignore[arg-type]


class TestBuildStoreSpecs(unittest.TestCase):
    def test_default_all_brands(self):
        specs = build_store_specs(RunOptions())
        self.assertEqual(len(specs), 30)
        self.assertEqual([s.brand_id for s in specs], BRAND_IDS)
        self.assertTrue(all(s.source == "registry" for s in specs))

    def test_subset(self):
        specs = build_store_specs(RunOptions(brands=["cosrx", "tirtir"]))
        self.assertEqual([s.brand_id for s in specs], ["cosrx", "tirtir"])
        self.assertEqual(specs[0].domain, "www.cosrx.com")

    def test_custom_store_added(self):
        specs = build_store_specs(RunOptions(brands=["cosrx"], custom_stores=["yourbrand.com"]))
        self.assertEqual(len(specs), 2)
        self.assertEqual(specs[1].brand_id, "yourbrand.com")
        self.assertEqual(specs[1].brand, "yourbrand.com")
        self.assertEqual(specs[1].source, "custom")

    def test_custom_store_duplicate_of_registry_is_dropped(self):
        specs = build_store_specs(RunOptions(brands=["cosrx"], custom_stores=["www.cosrx.com"]))
        self.assertEqual(len(specs), 1)

    def test_mock_default_brands(self):
        specs = build_store_specs(RunOptions(), mode="mock")
        self.assertEqual([s.brand_id for s in specs], ["cosrx", "beauty-of-joseon", "anua", "tirtir"])

    def test_mock_with_selected_brands(self):
        specs = build_store_specs(RunOptions(brands=["manyo"]), mode="mock")
        self.assertEqual([s.brand_id for s in specs], ["manyo"])


class TestRobots(unittest.TestCase):
    SHOPIFY_ROBOTS = (
        "# Shopify storefront.\n"
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /cart/\n"
        "Disallow: /checkout\n"
        "Disallow: /collections/*sort_by*\n"
    )
    MUSINSA_LIKE = (
        "User-agent: Googlebot\nAllow: /\n"
        "User-agent: *\nDisallow: /\n"
    )

    def test_shopify_style_allows_products_json(self):
        self.assertTrue(
            robots_text_allows(self.SHOPIFY_ROBOTS, "https://www.cosrx.com/products.json?limit=250&page=1")
        )

    def test_disallow_all_blocks(self):
        self.assertFalse(
            robots_text_allows(self.MUSINSA_LIKE, "https://www.musinsa.com/products.json?limit=250", "KBeautyBrandCatalogBot/0.1")
        )

    def test_explicit_disallow_blocks(self):
        robots = "User-agent: *\nDisallow: /products.json\n"
        self.assertFalse(robots_text_allows(robots, "https://x.com/products.json"))

    def test_empty_robots_allows(self):
        self.assertTrue(robots_text_allows("", "https://x.com/products.json"))


class TestClient(unittest.TestCase):
    def make_client(self, responses, **kwargs):
        sleeps = []
        opener = FakeOpener(responses)
        client = ShopifyCatalogClient(
            opener=opener,
            sleep=sleeps.append,
            random_fn=lambda: 0.0,
            max_retries=kwargs.pop("max_retries", 2),
            **kwargs,
        )
        return client, opener, sleeps

    def test_fetch_products_page(self):
        body = json.dumps({"products": [{"id": 1, "title": "A"}, {"id": 2}]}).encode()
        client, opener, _ = self.make_client([FakeResponse(body)])
        products = client.fetch_products_page("www.cosrx.com", 3)
        self.assertEqual(len(products), 2)
        self.assertEqual(
            opener.urls[0],
            "https://www.cosrx.com/products.json?limit=250&page=3",
        )

    def test_fetch_meta(self):
        body = json.dumps({"name": "COSRX Official", "currency": "USD"}).encode()
        client, opener, _ = self.make_client([FakeResponse(body)])
        meta = client.fetch_meta("www.cosrx.com")
        self.assertEqual(meta["currency"], "USD")
        self.assertEqual(opener.urls[0], "https://www.cosrx.com/meta.json")

    def test_non_json_response_raises_store_error(self):
        client, _, _ = self.make_client([FakeResponse("<html>challenge</html>", status=202)])
        with self.assertRaises(StoreError) as ctx:
            client.fetch_products_page("x.com", 1)
        self.assertIn("non-JSON", str(ctx.exception))

    def test_unexpected_json_raises_store_error(self):
        client, _, _ = self.make_client([FakeResponse(json.dumps({"foo": []}))])
        with self.assertRaises(StoreError):
            client.fetch_products_page("x.com", 1)

    def test_404_not_retried(self):
        err = http_error("u", 404, b"Not Found")
        client, opener, sleeps = self.make_client([err])
        with self.assertRaises(StoreError) as ctx:
            client.fetch_products_page("x.com", 1)
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(len(opener.urls), 1)
        self.assertEqual(sleeps, [])

    def test_403_not_retried(self):
        err = http_error("u", 403, b"Forbidden")
        client, opener, sleeps = self.make_client([err])
        with self.assertRaises(StoreError) as ctx:
            client.fetch_products_page("x.com", 1)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(len(opener.urls), 1)

    def test_429_honours_retry_after_then_succeeds(self):
        err = http_error("u", 429, b"Too Many Requests", headers={"Retry-After": "7"})
        ok = FakeResponse(json.dumps({"products": []}))
        client, opener, sleeps = self.make_client([err, ok])
        self.assertEqual(client.fetch_products_page("x.com", 1), [])
        self.assertEqual(sleeps, [7.0])
        self.assertEqual(len(opener.urls), 2)

    def test_500_retried_with_backoff(self):
        err = http_error("u", 500, b"oops")
        ok = FakeResponse(json.dumps({"products": []}))
        client, opener, sleeps = self.make_client([err, err, ok])
        self.assertEqual(client.fetch_products_page("x.com", 1), [])
        self.assertEqual(len(sleeps), 2)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_retries_exhausted_raises(self):
        errs = [http_error("u", 503, b"down") for _ in range(3)]
        client, opener, sleeps = self.make_client(errs, max_retries=2)
        with self.assertRaises(StoreError) as ctx:
            client.fetch_products_page("x.com", 1)
        self.assertEqual(ctx.exception.status, 503)
        self.assertEqual(len(opener.urls), 3)

    def test_network_error_retried(self):
        err = urllib.error.URLError("dns failure")
        ok = FakeResponse(json.dumps({"products": []}))
        client, opener, sleeps = self.make_client([err, ok])
        self.assertEqual(client.fetch_products_page("x.com", 1), [])
        self.assertEqual(len(sleeps), 1)

    def test_fetch_robots_404_is_none(self):
        client, _, _ = self.make_client([http_error("u", 404, b"")])
        self.assertIsNone(client.fetch_robots("x.com"))

    def test_fetch_robots_200(self):
        client, opener, _ = self.make_client([FakeResponse("User-agent: *\nAllow: /\n", status=200)])
        text = client.fetch_robots("x.com")
        self.assertIn("User-agent", text)
        self.assertEqual(opener.urls[0], "https://x.com/robots.txt")

    def test_robots_allows_via_client(self):
        client, _, _ = self.make_client(
            [FakeResponse("User-agent: *\nAllow: /\nDisallow: /admin\n", status=200)]
        )
        self.assertTrue(client.robots_allows("x.com"))

    def test_robots_disallowed_via_client(self):
        client, _, _ = self.make_client([FakeResponse("User-agent: *\nDisallow: /\n", status=200)])
        self.assertFalse(client.robots_allows("x.com"))

    def test_robots_500_raises(self):
        errs = [http_error("u", 500, b"") for _ in range(3)]
        client, _, _ = self.make_client(errs, max_retries=2)
        with self.assertRaises(StoreError):
            client.fetch_robots("x.com")


class FakeClient:
    """Duck-typed stand-in for ShopifyCatalogClient used by collect tests."""

    def __init__(self, stores):
        self.stores = stores
        self.calls = []
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def robots_allows(self, domain):
        self.calls.append(("robots", domain))
        return self.stores[domain].get("robots_allowed", True)

    def fetch_meta(self, domain):
        self.calls.append(("meta", domain))
        spec = self.stores[domain]
        if "meta_error" in spec:
            raise spec["meta_error"]
        return spec.get("meta", {"currency": "USD"})

    def fetch_products_page(self, domain, page, limit=250):
        self.calls.append(("page", domain, page))
        spec = self.stores[domain]
        if page == 1 and "page1_error" in spec:
            raise spec["page1_error"]
        pages = spec.get("pages", [])
        return pages[page - 1] if page <= len(pages) else []


def make_products(count, *, start_id=1, **overrides):
    products = []
    for index in range(count):
        product = sample_product(id=start_id + index, title=f"Product {start_id + index}")
        product.update(overrides)
        products.append(product)
    return products


class TestCollect(unittest.TestCase):
    def test_live_pagination_stops_on_short_page(self):
        stores = build_store_specs(RunOptions(brands=["cosrx"]))
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(250), make_products(30, start_id=1000)]}})
        rows, stats = collect_products(
            stores, RunOptions(brands=["cosrx"], request_delay_ms=0), client=client, fetched_at=FETCHED_AT
        )
        self.assertEqual(len(rows), 280)
        self.assertEqual(stats["apiCalls"], 4)  # robots, meta, page 1, page 2
        self.assertEqual([c[0] for c in client.calls], ["robots", "meta", "page", "page"])
        self.assertEqual(stats["brandsScanned"], 1)
        self.assertEqual(stats["brandsFailed"], 0)
        self.assertEqual(stats["productsFetched"], 280)

    def test_live_stops_on_empty_page(self):
        stores = build_store_specs(RunOptions(brands=["cosrx"]))
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(250)]}})
        rows, stats = collect_products(
            stores, RunOptions(brands=["cosrx"], request_delay_ms=0), client=client, fetched_at=FETCHED_AT
        )
        self.assertEqual(len(rows), 250)
        self.assertEqual(stats["apiCalls"], 4)  # robots, meta, page1 (250), page2 (empty)

    def test_max_pages_cap(self):
        stores = build_store_specs(RunOptions(brands=["cosrx"]))
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(250), make_products(250, start_id=1000)]}})
        rows, stats = collect_products(
            stores,
            RunOptions(brands=["cosrx"], request_delay_ms=0, max_pages_per_brand=1),
            client=client,
            fetched_at=FETCHED_AT,
        )
        self.assertEqual(len(rows), 250)
        self.assertEqual([c[0] for c in client.calls], ["robots", "meta", "page"])

    def test_robots_disallowed_store_is_skipped(self):
        stores = build_store_specs(RunOptions(brands=["cosrx", "tirtir"]))
        client = FakeClient(
            {
                "www.cosrx.com": {"robots_allowed": False},
                "tirtir.us": {"pages": [make_products(3)]},
            }
        )
        rows, stats = collect_products(
            stores, RunOptions(brands=["cosrx", "tirtir"], request_delay_ms=0), client=client, fetched_at=FETCHED_AT
        )
        self.assertEqual(len(rows), 3)
        self.assertEqual(stats["brandsScanned"], 1)
        self.assertEqual(stats["brandsFailed"], 1)
        self.assertEqual(stats["brandErrors"][0]["brandId"], "cosrx")
        self.assertIn("robots.txt", stats["brandErrors"][0]["error"])
        # cosrx: robots only (no meta request); tirtir: robots, meta, page
        self.assertEqual([c[0] for c in client.calls], ["robots", "robots", "meta", "page"])

    def test_store_404_does_not_stop_run(self):
        stores = build_store_specs(RunOptions(brands=["cosrx", "tirtir"]))
        client = FakeClient(
            {
                "www.cosrx.com": {"page1_error": StoreError("HTTP 404 from ...", status=404)},
                "tirtir.us": {"pages": [make_products(2)]},
            }
        )
        rows, stats = collect_products(
            stores, RunOptions(brands=["cosrx", "tirtir"], request_delay_ms=0), client=client, fetched_at=FETCHED_AT
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(stats["brandsFailed"], 1)
        self.assertEqual(stats["brandsScanned"], 1)

    def test_respect_robots_false_skips_robots(self):
        stores = build_store_specs(RunOptions(brands=["cosrx"]))
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(2)]}})
        rows, stats = collect_products(
            stores,
            RunOptions(brands=["cosrx"], request_delay_ms=0, respect_robots_txt=False),
            client=client,
            fetched_at=FETCHED_AT,
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual([c[0] for c in client.calls], ["meta", "page"])

    def test_request_delay_applied_between_requests(self):
        stores = build_store_specs(RunOptions(brands=["cosrx"]))
        client = FakeClient({"www.cosrx.com": {"pages": [make_products(2)]}})
        collect_products(
            stores, RunOptions(brands=["cosrx"], request_delay_ms=500), client=client, fetched_at=FETCHED_AT
        )
        # 3 requests (robots, meta, page) -> 2 delays
        self.assertEqual(client.sleeps, [0.5, 0.5])

    def test_filtering_and_counts(self):
        products = [
            sample_product(id=1, title="A", variants=[{"title": "50ml", "price": "19.00", "available": True}]),
            sample_product(id=2, title="B", variants=[{"title": "50ml", "price": "0.00", "available": True}]),
            sample_product(id=3, title="C", variants=[{"title": "50ml", "price": "10.00", "available": False}]),
        ]
        stores = build_store_specs(RunOptions(brands=["cosrx"]))
        client = FakeClient({"www.cosrx.com": {"pages": [products]}})
        rows, stats = collect_products(
            stores,
            RunOptions(brands=["cosrx"], request_delay_ms=0, in_stock_only=True),
            client=client,
            fetched_at=FETCHED_AT,
        )
        self.assertEqual([r["productId"] for r in rows], ["1"])
        self.assertEqual(stats["filteredOut"]["zeroPrice"], 1)
        self.assertEqual(stats["filteredOut"]["inStockOnly"], 1)

    def test_max_products_per_brand(self):
        stores = build_store_specs(RunOptions(brands=["cosrx", "tirtir"]))
        client = FakeClient(
            {
                "www.cosrx.com": {"pages": [make_products(5)]},
                "tirtir.us": {"pages": [make_products(5, start_id=100)]},
            }
        )
        rows, stats = collect_products(
            stores,
            RunOptions(brands=["cosrx", "tirtir"], request_delay_ms=0, max_products_per_brand=2),
            client=client,
            fetched_at=FETCHED_AT,
        )
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["brandId"] for r in rows], ["cosrx", "cosrx", "tirtir", "tirtir"])
        self.assertEqual(stats["brandStats"][0]["productsMatched"], 2)

    def test_mock_collect(self):
        stores = build_store_specs(RunOptions(), mode="mock")
        rows, stats = collect_products(
            stores, RunOptions(), client=None, fetched_at=FETCHED_AT, data_source="mock", mock=True
        )
        self.assertEqual(len(rows), 20)  # 4 brands x 6 samples - 4 zero-price samples
        self.assertTrue(all(r["mock"] and r["dataSource"] == "mock" for r in rows))
        self.assertEqual(stats["filteredOut"]["zeroPrice"], 4)
        self.assertEqual(stats["apiCalls"], 0)
        self.assertEqual(stats["brandsScanned"], 4)

    def test_mock_products_are_deterministic(self):
        first = mock_products_for_brand("cosrx", "COSRX")
        second = mock_products_for_brand("cosrx", "COSRX")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 6)
        other = mock_products_for_brand("tirtir", "TIRTIR")
        self.assertNotEqual(first[0]["id"], other[0]["id"])
        self.assertTrue(all(p["title"].startswith("[MOCK]") for p in first))


class TestSummary(unittest.TestCase):
    def rows_for_summary(self):
        a = build_row()
        b = build_row(
            sample_product(
                id=2,
                title="Retinol Eye Cream 20ml",
                handle="retinol-eye-cream",
                variants=[{"title": "Default Title", "price": "25.00", "compare_at_price": "32.00", "available": True}],
                published_at="2026-12-20T00:00:00Z",
            ),
            brand="Anua",
            brand_id="anua",
            store_domain="anua.com",
        )
        c = build_row(
            sample_product(
                id=3,
                title="Sold Out Mask",
                handle="sold-out-mask",
                variants=[{"title": "Default Title", "price": "22.00", "compare_at_price": None, "available": False}],
                published_at="2026-09-01T00:00:00Z",
            )
        )
        return [a, b, c]

    def test_summary_totals(self):
        rows = self.rows_for_summary()
        stats = {
            "brandsRequested": 2, "brandsScanned": 2, "brandsFailed": 0, "brandErrors": [], "apiCalls": 5,
            "productsFetched": 3, "productsMatched": 3, "filteredOut": {}, "brandStats": [], "storesFromRegistry": 2,
            "customStores": 0,
        }
        summary = summarize_rows(
            rows, stats=stats, mode="live", started_at="a", finished_at="b", options=RunOptions()
        )
        self.assertEqual(summary["mode"], "live")
        self.assertFalse(summary["mock"])
        self.assertEqual(summary["stats"]["productsPushed"], 3)
        self.assertEqual(summary["totals"]["count"], 3)
        self.assertEqual(summary["totals"]["onSale"], 2)
        self.assertEqual(summary["totals"]["inStock"], 2)
        self.assertEqual(summary["totals"]["withSizeMl"], 2)  # 50ml, 20ml
        self.assertEqual(summary["totals"]["withPricePer10ml"], 2)
        self.assertEqual(summary["priceStats"]["min"], 19.0)
        self.assertEqual(summary["priceStats"]["max"], 25.0)
        self.assertEqual(summary["priceStats"]["median"], 22.0)
        self.assertEqual(summary["currencyCounts"], {"USD": 3})
        self.assertEqual(summary["topBrandsByProducts"][0]["brandId"], "cosrx")
        self.assertEqual(summary["topBrandsByProducts"][0]["count"], 2)
        self.assertEqual(summary["saleHighlights"][0]["title"], "Retinol Eye Cream 20ml")
        self.assertEqual(summary["saleHighlights"][0]["discountPercent"], 21.9)
        # Snail (published 2026-12-21T07:18:09Z) is newer than Retinol (2026-12-20)
        self.assertEqual(summary["newestProducts"][0]["title"], "Advanced Snail 96 Mucin Power Essence")
        self.assertEqual(summary["options"]["excludeZeroPrice"], True)
        self.assertEqual(summary["notes"][:10], "Prices are")

    def test_summary_empty_rows(self):
        summary = summarize_rows(
            [], stats={"brandsRequested": 1, "brandsScanned": 0, "brandsFailed": 1, "brandErrors": [{"domain": "x"}]},
            mode="live", started_at="a", finished_at="b", options=RunOptions(),
        )
        self.assertEqual(summary["totals"]["count"], 0)
        self.assertEqual(summary["priceStats"], {"min": None, "median": None, "mean": None, "max": None})
        self.assertEqual(summary["currencyCounts"], {})
        self.assertEqual(summary["saleHighlights"], [])
        self.assertEqual(summary["stats"]["brandsFailed"], 1)

    def test_summary_mock_notes(self):
        rows, stats = collect_products(
            build_store_specs(RunOptions(), mode="mock"), RunOptions(), client=None, fetched_at=FETCHED_AT,
            data_source="mock", mock=True,
        )
        summary = summarize_rows(
            rows, stats=stats, mode="mock", started_at="a", finished_at="b", options=RunOptions()
        )
        self.assertTrue(summary["mock"])
        self.assertEqual(summary["dataSource"], "mock")
        self.assertIn("MOCK MODE", summary["notes"])
        self.assertEqual(summary["totals"]["onSale"], 8)


class TestSchemas(unittest.TestCase):
    def load(self, name):
        with open(os.path.join(ROOT, ".actor", name), encoding="utf-8") as handle:
            return json.load(handle)

    def test_dataset_schema_matches_row_keys(self):
        schema = self.load("dataset_schema.json")
        row = build_row()
        self.assertEqual(set(schema["fields"]["properties"].keys()), set(row.keys()))
        self.assertEqual(set(schema["fields"]["properties"].keys()), set(row.keys()))

    def test_dataset_views_reference_existing_fields(self):
        schema = self.load("dataset_schema.json")
        fields = set(schema["fields"]["properties"].keys())
        for view_id, view in schema["views"].items():
            for field in view["transformation"]["fields"]:
                self.assertIn(field, fields, f"{view_id}: {field}")
            for field in view.get("display", {}).get("properties", {}):
                self.assertIn(field, fields, f"{view_id}: display {field}")

    def test_variant_item_matches_variant_row_keys(self):
        schema = self.load("dataset_schema.json")
        item = schema["fields"]["properties"]["variants"]["items"]["properties"]
        variant_row = build_row()["variants"][0]
        self.assertEqual(set(item.keys()), set(variant_row.keys()))

    def test_input_schema_brand_enum_matches_registry(self):
        schema = self.load("input_schema.json")
        enum = schema["properties"]["brands"]["items"]["enum"]
        titles = schema["properties"]["brands"]["items"]["enumTitles"]
        self.assertEqual(enum, BRAND_IDS)
        self.assertEqual(len(titles), len(enum))

    def test_input_schema_defaults_match_code(self):
        schema = self.load("input_schema.json")
        props = schema["properties"]
        self.assertEqual(props["mode"]["default"], "live")
        self.assertEqual(props["excludeZeroPrice"]["default"], True)
        self.assertEqual(props["requestDelayMs"]["default"], 400)
        self.assertEqual(props["maxRetries"]["default"], 4)
        self.assertEqual(props["respectRobotsTxt"]["default"], True)
        self.assertEqual(props["maxPagesPerBrand"]["default"], 40)
        self.assertEqual(props["maxProductsPerBrand"]["default"], 0)
        self.assertEqual(props["onSaleOnly"]["default"], False)
        self.assertEqual(props["inStockOnly"]["default"], False)

    def test_actor_json(self):
        actor = self.load("actor.json")
        self.assertEqual(actor["name"], "kbeauty-brand-store-scraper")
        self.assertEqual(actor["version"], "0.1")
        self.assertEqual(actor["input"], "./input_schema.json")
        self.assertEqual(actor["output"], "./output_schema.json")
        self.assertEqual(actor["storages"]["dataset"], "./dataset_schema.json")
        self.assertEqual(actor["buildTag"], "latest")
        self.assertEqual(actor["dockerfile"], "../Dockerfile")

    def test_output_schema(self):
        output = self.load("output_schema.json")
        self.assertEqual(output["actorOutputSchemaVersion"], 1)
        self.assertEqual(output["properties"]["results"]["template"], "{{links.apiDefaultDatasetUrl}}/items")
        self.assertEqual(
            output["properties"]["summary"]["template"],
            "{{links.apiDefaultKeyValueStoreUrl}}/records/SUMMARY",
        )

    def test_pay_per_event(self):
        ppe = self.load("pay_per_event.json")
        self.assertIn("product-result", ppe)
        self.assertEqual(ppe["product-result"]["eventPriceUsd"], 0.001)
        self.assertIsInstance(ppe["product-result"]["eventTitle"], str)
        self.assertIsInstance(ppe["product-result"]["eventDescription"], str)


if __name__ == "__main__":
    unittest.main()
