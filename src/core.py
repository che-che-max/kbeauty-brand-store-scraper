"""Core logic for the K-Beauty Brand Store Catalog Actor.

This module has no Apify dependency on purpose: HTTP fetching, normalisation,
size parsing, filtering, mock data and the run summary live here so they can be
unit-tested with the Python standard library only.

Data source (verified 2026-12-25):
  * 30 curated official K-beauty brand Shopify storefronts expose the public
    storefront JSON endpoints:
        GET https://{domain}/products.json?limit=250&page=N   (max 250 per page)
        GET https://{domain}/meta.json                        (store name, currency, ...)
        GET https://{domain}/robots.txt
  * Each store's robots.txt begins with "Shopify storefront. Public product,
    collection, page, blog, policy, cart, and localized HTML is crawlable." and
    lists `User-agent: *` / `Allow: /` with Disallow rules for /admin, /cart/,
    /checkout, /orders, /account and filter parameters. /products.json is NOT
    in the Disallow list. The Actor still checks robots.txt before fetching
    (respectRobotsTxt) and skips a store when /products.json is disallowed for
    its user agent.
  * Shopify's agents.md asks agents to identify their requests and to back off
    on HTTP 429 and respect Retry-After. This Actor sends an honest bot
    User-Agent, retries 429/5xx with exponential backoff (honouring
    Retry-After), and waits requestDelayMs between requests (default 400 ms).

Blocked sources (measured 2026-12-25, deliberately NOT used):
  * oliveyoung.co.kr / m.oliveyoung.co.kr — HTTP 403 Cloudflare challenge on
    robots.txt and every page (cf-mitigated: challenge).
  * global.oliveyoung.com — HTTP 403 "Access restricted".
  * musinsa.com — robots.txt allows only a whitelist of named bots and
    disallows all other user agents (`User-agent: * Disallow: /`).
  * hwahae.co.kr / hwahae.com / glowpick.com — HTTP 202 AWS WAF challenge
    (x-amzn-waf-action: challenge); hwahae.co.kr robots.txt also disallows the
    product ranking/search paths.
  This Actor does not bypass bot protection, solve CAPTCHAs, log in, or touch
  checkout/personal data. It reads only public product JSON.
"""

from __future__ import annotations

import hashlib
import html
import json
import random
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Sequence

ACTOR_SLUG = "kbeauty-brand-store-scraper"
USER_AGENT = "KBeautyBrandCatalogBot/0.1 (Apify Actor; +https://apify.com/upbeat_guidance)"
DATA_SOURCE_LIVE = "shopify-products-json"
DATA_SOURCE_MOCK = "mock"

PRODUCTS_PATH = "/products.json"
PRODUCTS_PAGE_LIMIT = 250
DESCRIPTION_MAX_CHARS = 4000
MAX_PAGES_PER_BRAND_LIMIT = 200
MAX_CUSTOM_STORES = 50
MAX_KEYWORDS = 200

FL_OZ_TO_ML = 29.5735295625
OZ_TO_G = 28.349523125

# Curated registry of official K-beauty brand Shopify storefronts verified on
# 2026-12-25 (GET https://{domain}/products.json?limit=250 -> HTTP 200 JSON).
BRANDS: list[dict[str, str]] = [
    {"id": "cosrx", "name": "COSRX", "domain": "www.cosrx.com"},
    {"id": "beauty-of-joseon", "name": "Beauty of Joseon", "domain": "beautyofjoseon.com"},
    {"id": "sokoglam", "name": "Soko Glam", "domain": "sokoglam.com"},
    {"id": "peach-and-lily", "name": "Peach & Lily", "domain": "peachandlily.com"},
    {"id": "anua", "name": "Anua", "domain": "anua.com"},
    {"id": "medicube", "name": "Medicube", "domain": "medicube.us"},
    {"id": "iunik", "name": "iUNIK", "domain": "iunik.com"},
    {"id": "roundlab", "name": "Round Lab", "domain": "roundlab.com"},
    {"id": "torriden", "name": "Torriden", "domain": "torriden.us"},
    {"id": "haruharuwonder", "name": "Haruharu Wonder", "domain": "haruharuwonder.com"},
    {"id": "krave-beauty", "name": "Krave Beauty", "domain": "kravebeauty.com"},
    {"id": "glow-recipe", "name": "Glow Recipe", "domain": "glowrecipe.com"},
    {"id": "aprilskin", "name": "Aprilskin", "domain": "aprilskin.us"},
    {"id": "mediheal", "name": "Mediheal", "domain": "mediheal.com"},
    {"id": "by-wishtrend", "name": "By Wishtrend", "domain": "bywishtrend.com"},
    {"id": "then-i-met-you", "name": "Then I Met You", "domain": "thenimetyou.com"},
    {"id": "celimax", "name": "Celimax", "domain": "celimax.com"},
    {"id": "rovectin", "name": "Rovectin", "domain": "rovectin.com"},
    {"id": "house-of-hur", "name": "House of Hur", "domain": "houseofhur.com"},
    {"id": "mixsoon", "name": "Mixsoon", "domain": "mixsoon.us"},
    {"id": "tirtir", "name": "TIRTIR", "domain": "tirtir.us"},
    {"id": "innisfree-us", "name": "Innisfree (US)", "domain": "us.innisfree.com"},
    {"id": "sulwhasoo-us", "name": "Sulwhasoo (US)", "domain": "us.sulwhasoo.com"},
    {"id": "laneige-us", "name": "Laneige (US)", "domain": "us.laneige.com"},
    {"id": "biodance", "name": "Biodance", "domain": "biodance.com"},
    {"id": "holika-holika", "name": "Holika Holika", "domain": "holikaholika.com"},
    {"id": "klairs", "name": "Dear, Klairs", "domain": "klairs.com"},
    {"id": "seoulceuticals", "name": "Seoul Ceuticals", "domain": "seoulceuticals.com"},
    {"id": "wishtrend", "name": "Wishtrend", "domain": "wishtrend.com"},
    {"id": "manyo", "name": "Ma:nyo", "domain": "manyo.us"},
]

BRAND_IDS: list[str] = [brand["id"] for brand in BRANDS]
BRANDS_BY_ID: dict[str, dict[str, str]] = {brand["id"]: brand for brand in BRANDS}

# Brands simulated in mock mode when no brand is selected in the input.
MOCK_DEFAULT_BRAND_IDS: tuple[str, ...] = ("cosrx", "beauty-of-joseon", "anua", "tirtir")

FILTER_REASONS: tuple[str, ...] = (
    "zeroPrice",
    "keyword",
    "excludeKeyword",
    "onSaleOnly",
    "inStockOnly",
    "priceRange",
    "publishedSince",
)


class InputError(ValueError):
    """Raised when the Actor input is missing or invalid (user-fixable)."""


class StoreError(RuntimeError):
    """Raised when one store cannot be read (reported per store, run continues)."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


def utc_now_iso() -> str:
    """Current UTC time as an ISO-8601 string with millisecond precision."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Small parsers and normalisers (stdlib only)
# ---------------------------------------------------------------------------

def to_utc_iso(value: Any) -> str | None:
    """Convert a Shopify ISO timestamp (with any offset) to UTC Z form."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_money(value: Any) -> float | None:
    """Parse a Shopify money value ("40.00", 40, "1,234.50") to a float."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    text = str(value).strip().replace(",", "").replace("$", "")
    if not text:
        return None
    try:
        return round(float(text), 2)
    except ValueError:
        return None


_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_INLINE_SPACE_RE = re.compile(r"[ \t\f\v\u00a0]+")
_NEWLINE_SPACE_RE = re.compile(r"\s*\n\s*")


def strip_html(value: Any) -> str:
    """Convert body_html into plain text (entities decoded, whitespace tidy)."""
    if value is None:
        return ""
    text = str(value)
    text = _SCRIPT_STYLE_RE.sub(" ", text)
    text = _BR_RE.sub("\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = _INLINE_SPACE_RE.sub(" ", text)
    text = _NEWLINE_SPACE_RE.sub("\n", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def normalize_tags(raw: Any) -> list[str]:
    """Return Shopify tags as a de-duplicated list of trimmed strings.

    Shopify returns ``tags`` as a JSON array in current responses, but a
    comma-separated string is also handled for older stores / fixtures.
    """
    items: list[str] = []
    if raw is None:
        return items
    if isinstance(raw, str):
        items = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        for entry in raw:
            if entry is None:
                continue
            if isinstance(entry, str) and "," in entry:
                items.extend(entry.split(","))
            else:
                items.append(str(entry))
    else:
        items = [str(raw)]
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")


def normalize_domain(value: Any) -> str:
    """Normalize a store domain input ("https://www.Foo.com/a" -> "www.foo.com")."""
    if value is None:
        return ""
    text = str(value).strip().lower()
    if not text:
        return ""
    if "://" in text:
        text = urllib.parse.urlsplit(text).netloc
    text = text.split("/", 1)[0]
    text = text.split("@")[-1]
    text = text.split(":", 1)[0].rstrip(".")
    return text


def is_valid_domain(domain: str) -> bool:
    return bool(domain) and len(domain) <= 253 and bool(_DOMAIN_RE.match(domain))


def domain_key(domain: str) -> str:
    """Comparison key that ignores a leading www."""
    return domain.lower().removeprefix("www.")


# ---------------------------------------------------------------------------
# Size parsing (mL / g)
# ---------------------------------------------------------------------------

_SIZE_PATTERN = re.compile(
    r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*(fl\.?\s*oz\.?|ml|㎖|kg|gm|g|l|oz)(?![a-z])",
    re.IGNORECASE,
)
# Dimension strings such as "Dimensions: 9.5 L x 7.1 W x 3.6 H" use L as a
# length unit - a lowercase l followed by "x <number> W/H/D" is not a volume.
_DIMENSION_AFTER_L_RE = re.compile(r"\s*[x×]\s*\d+(?:\.\d+)?\s*[whd]\b", re.IGNORECASE)


def _close(a: float, b: float, tolerance: float = 0.08) -> bool:
    if a <= 0 or b <= 0:
        return False
    return abs(a - b) <= tolerance * max(a, b)


def parse_size(text: Any) -> tuple[float | None, float | None, str | None]:
    """Parse the first size token in ``text``.

    Returns (size_ml, size_g, size_text). Only one of size_ml / size_g is
    filled (the first size token decides it); both are None when nothing is
    found. Supported units:
        ml / mL / ㎖ -> mL, l / L -> x1000 mL, fl oz / fl. oz. -> x29.5735 mL
        g / gm -> g, kg -> x1000 g, oz -> mass (x28.3495 g) unless a sibling
        mL value shows it is really fl oz; a bare "oz" with no sibling is
        treated as fl oz (cosmetic volume convention).

    Bundle/multi-size strings ("50ml x 2", "200ml+50ml") return the first
    size token only — pack counts are not multiplied or summed.
    """
    if text is None:
        return (None, None, None)
    source = str(text)
    if not source.strip():
        return (None, None, None)

    entries: list[dict[str, Any]] = []
    for match in _SIZE_PATTERN.finditer(source):
        number_text = match.group(1).replace(",", "")
        try:
            value = float(number_text)
        except ValueError:
            continue
        if value <= 0:
            continue
        unit = re.sub(r"[\s.]+", " ", match.group(2).lower()).strip()
        if unit == "l" and _DIMENSION_AFTER_L_RE.match(source[match.end():match.end() + 24]):
            continue
        entries.append({"start": match.start(), "value": value, "unit": unit, "text": match.group(0).strip()})
    if not entries:
        return (None, None, None)

    normalized: list[dict[str, Any]] = []
    for entry in entries:
        unit = entry["unit"]
        item = dict(entry)
        item["ml"] = None
        item["g"] = None
        if unit in ("ml", "㎖"):
            item["ml"] = entry["value"]
        elif unit == "l":
            item["ml"] = entry["value"] * 1000.0
        elif unit == "fl oz":
            item["ml"] = entry["value"] * FL_OZ_TO_ML
        elif unit in ("g", "gm"):
            item["g"] = entry["value"]
        elif unit == "kg":
            item["g"] = entry["value"] * 1000.0
        elif unit == "oz":
            item["ambiguous"] = True
        else:  # pragma: no cover - the regex only yields the units above
            continue
        normalized.append(item)

    sibling_ml = [x["ml"] for x in normalized if x["ml"]]
    sibling_g = [x["g"] for x in normalized if x["g"]]
    for item in normalized:
        if not item.get("ambiguous"):
            continue
        as_ml = item["value"] * FL_OZ_TO_ML
        as_g = item["value"] * OZ_TO_G
        if any(_close(other, as_ml) for other in sibling_ml):
            item["ml"] = as_ml
        elif any(_close(other, as_g) for other in sibling_g):
            item["g"] = as_g
        else:
            item["ml"] = as_ml

    first = min(normalized, key=lambda x: x["start"])
    if first["ml"] is not None:
        return (round(float(first["ml"]), 2), None, first["text"])
    if first["g"] is not None:
        return (None, round(float(first["g"]), 2), first["text"])
    return (None, None, None)


# ---------------------------------------------------------------------------
# Row building
# ---------------------------------------------------------------------------

def _variant_row(variant: dict[str, Any]) -> dict[str, Any]:
    price = parse_money(variant.get("price"))
    compare_at = parse_money(variant.get("compare_at_price"))
    if compare_at is not None and (price is None or compare_at <= price):
        compare_at = None
    title = variant.get("title")
    title_text = str(title).strip() if title is not None else None
    size_ml, size_g, _size_text = parse_size(title_text or "")
    grams = variant.get("grams")
    if isinstance(grams, bool) or grams is None:
        grams_value: int | None = None
    else:
        try:
            grams_value = int(float(grams))
        except (TypeError, ValueError):
            grams_value = None
    sku = variant.get("sku")
    sku_text = str(sku).strip() if sku is not None else ""
    return {
        "id": str(variant.get("id")) if variant.get("id") is not None else None,
        "title": title_text or None,
        "sku": sku_text or None,
        "price": price,
        "compareAtPrice": compare_at,
        "available": bool(variant.get("available", False)),
        "grams": grams_value,
        "sizeMl": size_ml,
        "sizeG": size_g,
        "pricePer10ml": round(price / size_ml * 10.0, 2) if price and price > 0 and size_ml else None,
        "pricePer10g": round(price / size_g * 10.0, 2) if price and price > 0 and size_g else None,
    }


def _image_urls(images: Any) -> list[str]:
    urls: list[str] = []
    if not isinstance(images, (list, tuple)):
        return urls
    for image in images:
        if isinstance(image, dict):
            src = image.get("src")
            if src:
                urls.append(str(src))
        elif isinstance(image, str) and image:
            urls.append(image)
    return urls


def build_product_row(
    product: dict[str, Any],
    *,
    brand: str,
    brand_id: str,
    store_domain: str,
    currency: str | None,
    fetched_at: str,
    data_source: str = DATA_SOURCE_LIVE,
    mock: bool = False,
) -> dict[str, Any]:
    """Convert one Shopify product object into a flat output row.

    Representative variant = the variant with the lowest price (first one on
    ties). Product-level price / compareAtPrice / discountPercent / size /
    pricePer10ml describe that variant; onSale / inStock / priceMax /
    variantsInStock summarise all variants.
    """
    raw_variants = [v for v in (product.get("variants") or []) if isinstance(v, dict)]
    variants = [_variant_row(v) for v in raw_variants]

    representative: dict[str, Any] | None = None
    if variants:
        best_index = 0
        best_price = float("inf")
        for index, variant_row in enumerate(variants):
            price_value = variant_row.get("price")
            candidate = price_value if isinstance(price_value, (int, float)) else float("inf")
            if candidate < best_price:
                best_price = candidate
                best_index = index
        representative = variants[best_index]

    price = representative.get("price") if representative else None
    compare_at = representative.get("compareAtPrice") if representative else None
    discount_percent = 0.0
    if compare_at and price is not None and compare_at > price:
        discount_percent = round((compare_at - price) / compare_at * 100.0, 1)

    prices = [v["price"] for v in variants if isinstance(v.get("price"), (int, float))]
    price_max = round(max(prices), 2) if prices else None
    on_sale = any(v.get("compareAtPrice") is not None for v in variants)
    in_stock = any(v.get("available") for v in variants)
    variants_in_stock = sum(1 for v in variants if v.get("available"))
    variant_titles = [v["title"] for v in variants if v.get("title")]

    title = str(product.get("title") or "").strip()
    handle = str(product.get("handle") or "").strip()
    vendor = str(product.get("vendor") or "").strip() or None
    product_type = str(product.get("product_type") or "").strip() or None
    tags = normalize_tags(product.get("tags"))
    description_text = strip_html(product.get("body_html"))[:DESCRIPTION_MAX_CHARS]

    # Size: representative variant title -> product title -> description text
    size_ml: float | None = None
    size_g: float | None = None
    size_text: str | None = None
    size_source: str | None = None
    candidates: list[tuple[str, str]] = []
    if representative and representative.get("title"):
        candidates.append(("variant", str(representative["title"])))
    if title:
        candidates.append(("title", title))
    if description_text:
        candidates.append(("description", description_text))
    for source, text in candidates:
        parsed_ml, parsed_g, parsed_text = parse_size(text)
        if parsed_ml is not None or parsed_g is not None:
            size_ml, size_g, size_text, size_source = parsed_ml, parsed_g, parsed_text, source
            break

    price_per_10ml = round(price / size_ml * 10.0, 2) if price and price > 0 and size_ml else None
    price_per_10g = round(price / size_g * 10.0, 2) if price and price > 0 and size_g else None

    image_urls = _image_urls(product.get("images"))
    featured_image = image_urls[0] if image_urls else None

    product_id = product.get("id")
    return {
        "productId": str(product_id) if product_id is not None else None,
        "brand": brand,
        "brandId": brand_id,
        "storeDomain": store_domain,
        "productUrl": f"https://{store_domain}/products/{handle}" if handle else f"https://{store_domain}",
        "title": title,
        "handle": handle,
        "vendor": vendor,
        "productType": product_type,
        "tags": tags,
        "tagCount": len(tags),
        "price": price,
        "compareAtPrice": compare_at,
        "discountPercent": discount_percent,
        "onSale": on_sale,
        "priceMax": price_max,
        "currency": currency,
        "variantCount": len(variants),
        "variantsInStock": variants_in_stock,
        "inStock": in_stock,
        "variantTitles": variant_titles,
        "variants": variants,
        "sizeSource": size_source,
        "sizeText": size_text,
        "sizeMl": size_ml,
        "sizeG": size_g,
        "pricePer10ml": price_per_10ml,
        "pricePer10g": price_per_10g,
        "imageCount": len(image_urls),
        "featuredImage": featured_image,
        "imageUrls": image_urls,
        "descriptionText": description_text,
        "publishedAt": to_utc_iso(product.get("published_at")),
        "createdAt": to_utc_iso(product.get("created_at")),
        "updatedAt": to_utc_iso(product.get("updated_at")),
        "dataSource": data_source,
        "mock": bool(mock),
        "fetchedAt": fetched_at,
    }


# ---------------------------------------------------------------------------
# Options and filtering
# ---------------------------------------------------------------------------

@dataclass
class RunOptions:
    brands: list[str] = field(default_factory=list)           # [] = all brands
    custom_stores: list[str] = field(default_factory=list)    # normalized domains
    keywords: list[str] = field(default_factory=list)         # already lower-cased
    exclude_keywords: list[str] = field(default_factory=list)  # already lower-cased
    on_sale_only: bool = False
    in_stock_only: bool = False
    min_price: float | None = None
    max_price: float | None = None
    published_since: str | None = None  # YYYY-MM-DD (UTC)
    exclude_zero_price: bool = True
    max_products_per_brand: int = 0  # 0 = no limit
    request_delay_ms: int = 400
    max_retries: int = 4
    respect_robots_txt: bool = True
    max_pages_per_brand: int = 40

    def published_since_cutoff(self) -> datetime | None:
        if not self.published_since:
            return None
        year, month, day = (int(part) for part in self.published_since.split("-"))
        return datetime(year, month, day, tzinfo=timezone.utc)


def _row_haystack(row: dict[str, Any]) -> str:
    parts = [
        row.get("title") or "",
        row.get("vendor") or "",
        row.get("productType") or "",
        " ".join(row.get("tags") or []),
        row.get("descriptionText") or "",
    ]
    return "\n".join(parts).lower()


def filter_reason(row: dict[str, Any], options: RunOptions) -> str | None:
    """Return the first filter that rejects the row, or None when it passes."""
    if options.exclude_zero_price and row.get("price") == 0:
        return "zeroPrice"

    haystack: str | None = None
    if options.keywords or options.exclude_keywords:
        haystack = _row_haystack(row)
    if options.keywords:
        assert haystack is not None
        if not any(keyword in haystack for keyword in options.keywords):
            return "keyword"
    if options.exclude_keywords:
        assert haystack is not None
        if any(keyword in haystack for keyword in options.exclude_keywords):
            return "excludeKeyword"

    if options.on_sale_only and not row.get("onSale"):
        return "onSaleOnly"
    if options.in_stock_only and not row.get("inStock"):
        return "inStockOnly"

    if options.min_price is not None or options.max_price is not None:
        price = row.get("price")
        if not isinstance(price, (int, float)):
            return "priceRange"
        if options.min_price is not None and price < options.min_price:
            return "priceRange"
        if options.max_price is not None and price > options.max_price:
            return "priceRange"

    cutoff = options.published_since_cutoff()
    if cutoff is not None:
        published = row.get("publishedAt")
        if not published:
            return "publishedSince"
        try:
            published_dt = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
        except ValueError:
            return "publishedSince"
        if published_dt < cutoff:
            return "publishedSince"
    return None


def filter_product(row: dict[str, Any], options: RunOptions) -> bool:
    """True when the row passes all filters."""
    return filter_reason(row, options) is None


# ---------------------------------------------------------------------------
# Mock data (dry-run mode)
# ---------------------------------------------------------------------------

def _mock_variant(
    variant_id: int,
    title: str,
    price: float,
    compare_at: float | None,
    available: bool,
    sku: str,
    grams: int = 0,
) -> dict[str, Any]:
    return {
        "id": variant_id,
        "title": title,
        "option1": title,
        "option2": None,
        "option3": None,
        "sku": sku,
        "requires_shipping": True,
        "taxable": True,
        "featured_image": None,
        "available": available,
        "price": f"{price:.2f}",
        "compare_at_price": None if compare_at is None else f"{compare_at:.2f}",
        "grams": grams,
    }


def mock_products_for_brand(brand_id: str, brand_name: str) -> list[dict[str, Any]]:
    """Deterministic Shopify-shaped sample products for mock mode (6 per brand).

    Every sample is synthetic. Titles start with "[MOCK]" and every output row
    carries mock=true and dataSource="mock".
    """
    digest = hashlib.sha256(f"kbeauty-mock:{brand_id}".encode("utf-8")).digest()
    base = (int.from_bytes(digest[0:4], "big") % 1_000_000) * 100
    pid = 9_000_000_000 + base

    def product(
        index: int,
        title: str,
        handle: str,
        price: float,
        price_max: float | None,
        compare_at: float | None,
        available: bool,
        variants: list[dict[str, Any]],
        tags: list[str],
        product_type: str,
        body_html: str,
        published: str,
    ) -> dict[str, Any]:
        return {
            "id": pid + index,
            "title": title,
            "handle": handle,
            "body_html": body_html,
            "published_at": published,
            "created_at": published,
            "updated_at": published,
            "vendor": brand_name,
            "product_type": product_type,
            "tags": tags,
            "variants": variants,
            "images": [{"src": f"https://example.invalid/mock/{brand_id}/{handle}.jpg", "position": 1, "alt": None}],
            "options": [{"name": "Title", "values": [v["title"] for v in variants]}],
        }

    return [
        product(
            1,
            f"[MOCK] {brand_name} Snail Mucin Essence",
            f"mock-{brand_id}-snail-mucin-essence",
            19.0,
            29.0,
            None,
            True,
            [
                _mock_variant(pid + 101, "50ml", 19.0, None, True, f"MOCK-{brand_id}-50", 60),
                _mock_variant(pid + 102, "100ml", 29.0, 35.0, True, f"MOCK-{brand_id}-100", 120),
            ],
            ["mock", "essence", "snail"],
            "Essence",
            "<p>Synthetic sample: lightweight snail essence for testing the Actor.</p>",
            "2026-11-20T09:00:00+09:00",
        ),
        product(
            2,
            f"[MOCK] {brand_name} Relief Sun SPF50+ 50ml",
            f"mock-{brand_id}-relief-sun",
            18.0,
            18.0,
            None,
            True,
            [_mock_variant(pid + 201, "Default Title", 18.0, None, True, f"MOCK-{brand_id}-SUN")],
            ["mock", "sunscreen"],
            "Sunscreen",
            "<p>Synthetic sample: daily sunscreen, 50ml, no size on the variant title.</p>",
            "2026-12-10T09:00:00+09:00",
        ),
        product(
            3,
            f"[MOCK] {brand_name} Rice Cleansing Foam 150g",
            f"mock-{brand_id}-rice-cleansing-foam",
            14.0,
            14.0,
            None,
            True,
            [_mock_variant(pid + 301, "Default Title", 14.0, None, True, f"MOCK-{brand_id}-FOAM", 180)],
            ["mock", "cleanser"],
            "Cleanser",
            "<p>Synthetic sample: cleansing foam, 150g.</p>",
            "2026-10-05T09:00:00+09:00",
        ),
        product(
            4,
            f"[MOCK] {brand_name} Collagen Mask 35g x 5ea",
            f"mock-{brand_id}-collagen-mask",
            22.0,
            22.0,
            None,
            False,
            [_mock_variant(pid + 401, "Default Title", 22.0, None, False, f"MOCK-{brand_id}-MASK", 175)],
            ["mock", "mask"],
            "Mask",
            "<p>Synthetic sample: sold-out collagen mask.</p>",
            "2026-09-01T09:00:00+09:00",
        ),
        product(
            5,
            f"[MOCK] {brand_name} Vitamin C Serum 30mL",
            f"mock-{brand_id}-vitamin-c-serum",
            0.0,
            0.0,
            None,
            True,
            [_mock_variant(pid + 501, "Default Title", 0.0, None, True, f"MOCK-{brand_id}-VC")],
            ["mock", "serum"],
            "Serum",
            "<p>Synthetic sample: zero-price placeholder product (excluded by default).</p>",
            "2026-12-15T09:00:00+09:00",
        ),
        product(
            6,
            f"[MOCK] {brand_name} Retinol Eye Cream 20ml",
            f"mock-{brand_id}-retinol-eye-cream",
            25.0,
            25.0,
            32.0,
            True,
            [_mock_variant(pid + 601, "Default Title", 25.0, 32.0, True, f"MOCK-{brand_id}-EYE")],
            ["mock", "eye-care"],
            "Eye Cream",
            "<p>Synthetic sample: retinol eye cream on sale. Size: 20ml</p>",
            "2026-12-20T09:00:00+09:00",
        ),
    ]


# ---------------------------------------------------------------------------
# Shopify storefront client
# ---------------------------------------------------------------------------

def robots_text_allows(robots_text: str, url: str, user_agent: str = USER_AGENT) -> bool:
    """Return True when robots.txt allows ``url`` for ``user_agent``."""
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(robots_text.splitlines())
    return parser.can_fetch(user_agent, url)


class ShopifyCatalogClient:
    """Minimal synchronous client for public Shopify storefront JSON endpoints."""

    def __init__(
        self,
        *,
        user_agent: str = USER_AGENT,
        timeout: float = 30.0,
        max_retries: int = 4,
        base_backoff: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        opener: Callable[..., Any] = urllib.request.urlopen,
        random_fn: Callable[[], float] = random.random,
    ):
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_retries = max(0, int(max_retries))
        self.base_backoff = base_backoff
        self.sleep = sleep
        self._opener = opener
        self._random = random_fn

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"ShopifyCatalogClient(user_agent={self.user_agent!r}, max_retries={self.max_retries})"

    def _retry_delay(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                seconds = float(retry_after)
                if seconds > 0:
                    return min(seconds, 60.0)
            except (TypeError, ValueError):
                pass
        return float(self.base_backoff * (2 ** attempt) + self._random() * 0.5)

    @staticmethod
    def _error_snippet(error: urllib.error.HTTPError) -> str:
        try:
            raw = error.read()
        except Exception:  # pragma: no cover - defensive
            return ""
        if isinstance(raw, (bytes, bytearray)):
            text = raw.decode("utf-8", "replace")
        else:
            text = str(raw)
        return " ".join(text.split())[:200]

    def _request(self, url: str, *, accept: str = "application/json") -> tuple[bytes, int]:
        """GET ``url`` and return (body, status); retry 429/5xx/network errors."""
        attempt = 0
        last_error: StoreError | None = None
        while attempt <= self.max_retries:
            request = urllib.request.Request(
                url,
                headers={"User-Agent": self.user_agent, "Accept": accept},
                method="GET",
            )
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    body = response.read()
                    status = getattr(response, "status", None)
                    if status is None and hasattr(response, "getcode"):
                        status = response.getcode()
                    return body, int(status or 200)
            except urllib.error.HTTPError as error:
                status = error.code
                retry_after = error.headers.get("Retry-After") if error.headers is not None else None
                snippet = self._error_snippet(error)
                message = f"HTTP {status} from {url}"
                if snippet:
                    message += f": {snippet}"
                last_error = StoreError(message, status=status)
                retryable = status == 429 or 500 <= status < 600
                if retryable and attempt < self.max_retries:
                    self.sleep(self._retry_delay(attempt, retry_after))
                    attempt += 1
                    continue
                raise last_error from None
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = StoreError(f"Could not reach {url}: {getattr(error, 'reason', error)}")
                if attempt < self.max_retries:
                    self.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise last_error from None
        raise last_error or StoreError(f"Request failed: {url}")

    def fetch_robots(self, domain: str) -> str | None:
        """Return robots.txt text, or None when the store has no robots.txt."""
        url = f"https://{domain}/robots.txt"
        try:
            body, status = self._request(url, accept="text/plain")
        except StoreError as error:
            if error.status in (404, 410):
                return None
            raise
        if status in (404, 410):
            return None
        if status != 200:
            raise StoreError(f"robots.txt returned HTTP {status}; store skipped to stay safe.", status=status)
        return body.decode("utf-8", "replace")

    def robots_allows(self, domain: str, path: str = PRODUCTS_PATH) -> bool:
        text = self.fetch_robots(domain)
        if text is None:
            return True
        return robots_text_allows(text, f"https://{domain}{path}", self.user_agent)

    def fetch_meta(self, domain: str) -> dict[str, Any]:
        url = f"https://{domain}/meta.json"
        body, status = self._request(url)
        try:
            payload = json.loads(body.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            raise StoreError(
                f"{url} returned a non-JSON response (HTTP {status}); the store may be behind a bot challenge."
            ) from None
        if not isinstance(payload, dict):
            raise StoreError(f"{url} returned an unexpected JSON payload (not an object).")
        return payload

    def fetch_products_page(self, domain: str, page: int, limit: int = PRODUCTS_PAGE_LIMIT) -> list[dict[str, Any]]:
        query = urllib.parse.urlencode({"limit": limit, "page": page})
        url = f"https://{domain}{PRODUCTS_PATH}?{query}"
        body, status = self._request(url)
        try:
            payload = json.loads(body.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            raise StoreError(
                f"{url} returned a non-JSON response (HTTP {status}). The store may be behind a bot "
                "challenge or /products.json is disabled."
            ) from None
        if not isinstance(payload, dict) or not isinstance(payload.get("products"), list):
            raise StoreError(f"{url} returned an unexpected JSON payload (no products array).")
        return [item for item in payload["products"] if isinstance(item, dict)]


# ---------------------------------------------------------------------------
# Store list, collection orchestration
# ---------------------------------------------------------------------------

@dataclass
class StoreSpec:
    brand_id: str
    brand: str
    domain: str
    source: str = "registry"  # "registry" | "custom"


def build_store_specs(options: RunOptions, *, mode: str = "live") -> list[StoreSpec]:
    """Return the ordered, de-duplicated list of stores to scan."""
    specs: list[StoreSpec] = []
    seen: set[str] = set()

    if mode == "mock" and not options.brands and not options.custom_stores:
        selected_ids = list(MOCK_DEFAULT_BRAND_IDS)
    elif options.brands:
        selected_ids = list(options.brands)
    else:
        selected_ids = list(BRAND_IDS)

    for brand_id in selected_ids:
        brand = BRANDS_BY_ID.get(brand_id)
        if brand is None:  # pragma: no cover - parse_input already validates
            continue
        key = domain_key(brand["domain"])
        if key in seen:
            continue
        seen.add(key)
        specs.append(StoreSpec(brand_id=brand["id"], brand=brand["name"], domain=brand["domain"], source="registry"))

    for domain in options.custom_stores:
        key = domain_key(domain)
        if key in seen:
            continue
        seen.add(key)
        specs.append(StoreSpec(brand_id=key, brand=domain, domain=domain, source="custom"))
    return specs


def collect_products(
    stores: Sequence[StoreSpec],
    options: RunOptions,
    *,
    client: Any | None,
    fetched_at: str,
    data_source: str = DATA_SOURCE_LIVE,
    mock: bool = False,
    log: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch and filter products for every store; returns (rows, stats)."""
    rows: list[dict[str, Any]] = []
    brand_stats: list[dict[str, Any]] = []
    brand_errors: list[dict[str, Any]] = []
    filtered = {reason: 0 for reason in FILTER_REASONS}
    api_calls = 0
    products_fetched = 0
    brands_scanned = 0
    requests_so_far = 0

    for store in stores:
        matched_before = len(rows)
        fetched_here = 0
        store_api_calls = 0
        stop_store = False

        def before_request() -> None:
            nonlocal requests_so_far
            if requests_so_far > 0 and options.request_delay_ms > 0 and client is not None:
                client.sleep(options.request_delay_ms / 1000.0)
            requests_so_far += 1

        def consume(products: Sequence[dict[str, Any]], currency: str | None) -> None:
            nonlocal fetched_here, products_fetched, stop_store
            for product in products:
                fetched_here += 1
                products_fetched += 1
                row = build_product_row(
                    product,
                    brand=store.brand,
                    brand_id=store.brand_id,
                    store_domain=store.domain,
                    currency=currency,
                    fetched_at=fetched_at,
                    data_source=data_source,
                    mock=mock,
                )
                reason = filter_reason(row, options)
                if reason is not None:
                    filtered[reason] += 1
                    continue
                if options.max_products_per_brand and (len(rows) - matched_before) >= options.max_products_per_brand:
                    stop_store = True
                    break
                rows.append(row)

        try:
            if mock:
                consume(mock_products_for_brand(store.brand_id, store.brand), "USD")
            else:
                if client is None:  # pragma: no cover - guarded by the caller
                    raise StoreError("No HTTP client is available for live mode.")
                if options.respect_robots_txt:
                    before_request()
                    store_api_calls += 1
                    if not client.robots_allows(store.domain):
                        raise StoreError("robots.txt disallows /products.json for this user agent; store skipped.")
                before_request()
                meta = client.fetch_meta(store.domain)
                store_api_calls += 1
                currency = meta.get("currency") if isinstance(meta, dict) else None
                for page in range(1, options.max_pages_per_brand + 1):
                    before_request()
                    products = client.fetch_products_page(store.domain, page)
                    store_api_calls += 1
                    if not products:
                        break
                    consume(products, currency)
                    if stop_store or len(products) < PRODUCTS_PAGE_LIMIT:
                        break
            brands_scanned += 1
            brand_stats.append(
                {
                    "brandId": store.brand_id,
                    "brand": store.brand,
                    "domain": store.domain,
                    "source": store.source,
                    "productsFetched": fetched_here,
                    "productsMatched": len(rows) - matched_before,
                    "apiCalls": store_api_calls,
                }
            )
            api_calls += store_api_calls
        except StoreError as error:
            api_calls += store_api_calls
            brand_errors.append(
                {
                    "brandId": store.brand_id,
                    "brand": store.brand,
                    "domain": store.domain,
                    "source": store.source,
                    "error": str(error),
                }
            )
            if log is not None:
                log(f"Store {store.brand_id} ({store.domain}) failed: {error}")

    stats: dict[str, Any] = {
        "brandsRequested": len(stores),
        "brandsScanned": brands_scanned,
        "brandsFailed": len(brand_errors),
        "brandErrors": brand_errors,
        "apiCalls": api_calls,
        "productsFetched": products_fetched,
        "productsMatched": len(rows),
        "filteredOut": filtered,
        "brandStats": brand_stats,
        "storesFromRegistry": sum(1 for s in stores if s.source == "registry"),
        "customStores": sum(1 for s in stores if s.source == "custom"),
    }
    return rows, stats


# ---------------------------------------------------------------------------
# Run summary
# ---------------------------------------------------------------------------

def summarize_rows(
    rows: Sequence[dict[str, Any]],
    *,
    stats: dict[str, Any],
    mode: str,
    started_at: str,
    finished_at: str,
    options: RunOptions,
    top_n: int = 10,
) -> dict[str, Any]:
    """Aggregate run-level totals and highlights (stored in SUMMARY)."""
    prices = sorted(float(r["price"]) for r in rows if isinstance(r.get("price"), (int, float)))
    price_stats: dict[str, float | None] = {"min": None, "median": None, "mean": None, "max": None}
    if prices:
        price_stats = {
            "min": round(prices[0], 2),
            "median": round(float(statistics.median(prices)), 2),
            "mean": round(sum(prices) / len(prices), 2),
            "max": round(prices[-1], 2),
        }

    currency_counts: dict[str, int] = {}
    for row in rows:
        currency = row.get("currency") or "unknown"
        currency_counts[currency] = currency_counts.get(currency, 0) + 1

    brand_agg: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row.get("brandId") or ""
        entry = brand_agg.get(key)
        if entry is None:
            entry = {
                "brandId": key,
                "brand": row.get("brand"),
                "count": 0,
                "inStock": 0,
                "onSale": 0,
                "minPrice": None,
                "maxPrice": None,
            }
            brand_agg[key] = entry
        entry["count"] += 1
        if row.get("inStock"):
            entry["inStock"] += 1
        if row.get("onSale"):
            entry["onSale"] += 1
        price = row.get("price")
        if isinstance(price, (int, float)):
            entry["minPrice"] = price if entry["minPrice"] is None else min(entry["minPrice"], price)
            entry["maxPrice"] = price if entry["maxPrice"] is None else max(entry["maxPrice"], price)

    top_brands = sorted(brand_agg.values(), key=lambda item: (-item["count"], item["brandId"]))[:top_n]

    sale_rows = [r for r in rows if r.get("onSale") and isinstance(r.get("discountPercent"), (int, float))]
    sale_rows.sort(key=lambda r: (-float(r["discountPercent"]), float(r.get("price") or 0), str(r.get("title"))))
    sale_highlights = [
        {
            "brandId": r.get("brandId"),
            "brand": r.get("brand"),
            "title": r.get("title"),
            "price": r.get("price"),
            "compareAtPrice": r.get("compareAtPrice"),
            "discountPercent": r.get("discountPercent"),
            "productUrl": r.get("productUrl"),
        }
        for r in sale_rows[:top_n]
    ]

    dated_rows = [r for r in rows if r.get("publishedAt")]
    dated_rows.sort(key=lambda r: (str(r.get("publishedAt")), str(r.get("title"))), reverse=True)
    newest_products = [
        {
            "brandId": r.get("brandId"),
            "brand": r.get("brand"),
            "title": r.get("title"),
            "publishedAt": r.get("publishedAt"),
            "price": r.get("price"),
            "productUrl": r.get("productUrl"),
        }
        for r in dated_rows[:top_n]
    ]

    return {
        "mode": mode,
        "dataSource": DATA_SOURCE_MOCK if mode == "mock" else DATA_SOURCE_LIVE,
        "mock": mode == "mock",
        "startedAt": started_at,
        "finishedAt": finished_at,
        "options": {
            "brands": list(options.brands),
            "customStores": list(options.custom_stores),
            "keywords": list(options.keywords),
            "excludeKeywords": list(options.exclude_keywords),
            "onSaleOnly": options.on_sale_only,
            "inStockOnly": options.in_stock_only,
            "minPrice": options.min_price,
            "maxPrice": options.max_price,
            "publishedSince": options.published_since,
            "excludeZeroPrice": options.exclude_zero_price,
            "maxProductsPerBrand": options.max_products_per_brand,
            "requestDelayMs": options.request_delay_ms,
            "maxRetries": options.max_retries,
            "respectRobotsTxt": options.respect_robots_txt,
            "maxPagesPerBrand": options.max_pages_per_brand,
        },
        "stats": {
            "brandsRequested": stats.get("brandsRequested", 0),
            "brandsScanned": stats.get("brandsScanned", 0),
            "brandsFailed": stats.get("brandsFailed", 0),
            "apiCalls": stats.get("apiCalls", 0),
            "productsFetched": stats.get("productsFetched", 0),
            "productsMatched": stats.get("productsMatched", 0),
            "productsPushed": len(rows),
            "filteredOut": stats.get("filteredOut", {}),
            "brandErrors": stats.get("brandErrors", []),
            "storesFromRegistry": stats.get("storesFromRegistry", 0),
            "customStores": stats.get("customStores", 0),
        },
        "totals": {
            "count": len(rows),
            "inStock": sum(1 for r in rows if r.get("inStock")),
            "onSale": sum(1 for r in rows if r.get("onSale")),
            "withSizeMl": sum(1 for r in rows if r.get("sizeMl") is not None),
            "withSizeG": sum(1 for r in rows if r.get("sizeG") is not None),
            "withPricePer10ml": sum(1 for r in rows if r.get("pricePer10ml") is not None),
        },
        "priceStats": price_stats,
        "currencyCounts": currency_counts,
        "topBrandsByProducts": top_brands,
        "saleHighlights": sale_highlights,
        "newestProducts": newest_products,
        "brandStats": stats.get("brandStats", []),
        "notes": (
            "MOCK MODE: rows are synthetic sample data, not real store products."
            if mode == "mock"
            else "Prices are in each store's own currency from /meta.json (the 30 curated stores use USD; "
                 "no currency conversion is applied). priceStats mixes currencies when currencyCounts has "
                 "more than one currency. Sizes are parsed from the representative variant title, product "
                 "title or description text; the first size token wins and pack counts are not multiplied."
        ),
    }


# ---------------------------------------------------------------------------
# Input parsing and validation
# ---------------------------------------------------------------------------

def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "y", "on")
    return bool(value)


def _as_int(value: Any, default: int, *, name: str, minimum: int, maximum: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise InputError(f"'{name}' must be an integer (got {value!r}).")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise InputError(f"'{name}' must be an integer (got {value!r}).") from None
    if number < minimum or number > maximum:
        raise InputError(f"'{name}' must be between {minimum} and {maximum} (got {number}).")
    return number


def _as_number(value: Any, default: float | None, *, name: str, minimum: float = 0.0) -> float | None:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise InputError(f"'{name}' must be a number (got {value!r}).")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InputError(f"'{name}' must be a number (got {value!r}).") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise InputError(f"'{name}' must be a finite number (got {value!r}).")
    if number < minimum:
        raise InputError(f"'{name}' must be >= {minimum} (got {number}).")
    return number


def _string_list(raw: Any, *, name: str, split_commas: bool = False) -> list[str]:
    if raw is None:
        return []
    candidates: list[str] = []
    if isinstance(raw, str):
        text = raw.replace("\r", "\n")
        lines = text.split("\n")
        for line in lines:
            candidates.extend(line.split(",") if split_commas else [line])
    elif isinstance(raw, (list, tuple)):
        for entry in raw:
            if entry is None:
                continue
            text = str(entry)
            if "\n" in text or "\r" in text:
                for line in text.replace("\r", "\n").split("\n"):
                    candidates.extend(line.split(",") if split_commas else [line])
            else:
                candidates.extend(text.split(",") if split_commas else [text])
    else:
        raise InputError(f"'{name}' must be an array of strings (got {type(raw).__name__}).")

    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        text = str(candidate).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def parse_input(actor_input: dict[str, Any], *, env: dict[str, str] | None = None) -> tuple[str, RunOptions]:
    """Validate Actor input and return (mode, options)."""
    if not isinstance(actor_input, dict):
        raise InputError("Actor input must be a JSON object.")

    mode = str(actor_input.get("mode") or "live").strip().lower()
    if mode not in ("live", "mock"):
        raise InputError("'mode' must be either 'live' or 'mock'.")

    raw_brands = _string_list(actor_input.get("brands"), name="brands", split_commas=True)
    brands: list[str] = []
    unknown: list[str] = []
    for brand in raw_brands:
        brand_id = brand.strip().lower()
        if brand_id in BRANDS_BY_ID:
            if brand_id not in brands:
                brands.append(brand_id)
        else:
            unknown.append(brand)
    if unknown:
        raise InputError(
            "Unknown brand id(s): " + ", ".join(unknown) + ". Valid ids: " + ", ".join(BRAND_IDS)
            + ". To scan a Shopify store that is not in the registry, use 'customStores' instead."
        )

    custom_stores: list[str] = []
    for raw_domain in _string_list(actor_input.get("customStores"), name="customStores", split_commas=True):
        domain = normalize_domain(raw_domain)
        if not is_valid_domain(domain):
            raise InputError(
                f"'customStores' entry {raw_domain!r} is not a valid domain. Use a host name such as "
                "'yourbrand.com' (scheme and path are removed automatically)."
            )
        if domain not in custom_stores:
            custom_stores.append(domain)
    if len(custom_stores) > MAX_CUSTOM_STORES:
        raise InputError(f"Too many customStores ({len(custom_stores)}). The maximum is {MAX_CUSTOM_STORES}.")

    keywords = [k.lower() for k in _string_list(actor_input.get("keywords"), name="keywords")]
    exclude_keywords = [k.lower() for k in _string_list(actor_input.get("excludeKeywords"), name="excludeKeywords")]
    if len(keywords) > MAX_KEYWORDS or len(exclude_keywords) > MAX_KEYWORDS:
        raise InputError(f"Too many keywords (maximum {MAX_KEYWORDS} for each list).")

    min_price = _as_number(actor_input.get("minPrice"), None, name="minPrice")
    max_price = _as_number(actor_input.get("maxPrice"), None, name="maxPrice")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise InputError(f"'minPrice' ({min_price}) must not be greater than 'maxPrice' ({max_price}).")

    published_since: str | None = None
    raw_since = actor_input.get("publishedSince")
    if raw_since not in (None, ""):
        text = str(raw_since).strip()
        try:
            parsed_date = date.fromisoformat(text)
        except ValueError:
            raise InputError(
                f"'publishedSince' must be a date in YYYY-MM-DD format (got {raw_since!r})."
            ) from None
        if len(text) != 10:
            raise InputError(f"'publishedSince' must be a date in YYYY-MM-DD format (got {raw_since!r}).")
        published_since = parsed_date.isoformat()

    max_pages = _as_int(
        actor_input.get("maxPagesPerBrand"), 40,
        name="maxPagesPerBrand", minimum=1, maximum=MAX_PAGES_PER_BRAND_LIMIT,
    )

    options = RunOptions(
        brands=brands,
        custom_stores=custom_stores,
        keywords=keywords,
        exclude_keywords=exclude_keywords,
        on_sale_only=_as_bool(actor_input.get("onSaleOnly"), False),
        in_stock_only=_as_bool(actor_input.get("inStockOnly"), False),
        min_price=min_price,
        max_price=max_price,
        published_since=published_since,
        exclude_zero_price=_as_bool(actor_input.get("excludeZeroPrice"), True),
        max_products_per_brand=_as_int(
            actor_input.get("maxProductsPerBrand"), 0,
            name="maxProductsPerBrand", minimum=0, maximum=1_000_000,
        ),
        request_delay_ms=_as_int(
            actor_input.get("requestDelayMs"), 400,
            name="requestDelayMs", minimum=0, maximum=10_000,
        ),
        max_retries=_as_int(
            actor_input.get("maxRetries"), 4,
            name="maxRetries", minimum=0, maximum=8,
        ),
        respect_robots_txt=_as_bool(actor_input.get("respectRobotsTxt"), True),
        max_pages_per_brand=max_pages,
    )
    return mode, options
