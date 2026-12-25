# K-Beauty Brand Store Catalog (K-뷰티 공식몰 카탈로그)

Collect **normalized product data from 30 K-beauty brand Shopify stores** — COSRX, Beauty of Joseon, Anua, Innisfree (US), Laneige (US), Sulwhasoo (US), TIRTIR, Medicube, Mixsoon, Round Lab, Soko Glam and more — using each store's **public `products.json`** endpoint.

Each product row includes price, compare-at price, discount %, all variants and stock, parsed size in mL/g, **price per 10 mL/g**, tags, images and description text — ready for CSV, Excel, JSON or AI agents.

A free **mock / dry-run mode** lets you try the Actor with synthetic sample data and no network call.

> This is an independent tool and is **not affiliated with, endorsed by, or sponsored by Shopify, Apify, or any of the brands**.

---

## Why these 30 stores (data source & compliance)

K-beauty's biggest Korean retailers could not be used lawfully and reliably from an automated crawler, as measured on **2026-12-25**:

| Site | What we measured | Result |
|---|---|---|
| `oliveyoung.co.kr` (올리브영) | `robots.txt` and pages return **HTTP 403** Cloudflare challenge (`cf-mitigated: challenge`) | Blocked — excluded |
| `global.oliveyoung.com` | **HTTP 403** "Access restricted" | Blocked — excluded |
| `musinsa.com` (무신사) | `robots.txt` allows only a whitelist of named bots; `User-agent: * → Disallow: /` | Disallowed — excluded |
| `hwahae.co.kr`, `hwahae.com` (화해), `glowpick.com` | **HTTP 202** AWS WAF challenge (`x-amzn-waf-action: challenge`); hwahae.co.kr robots.txt also disallows the ranking/search paths | Blocked — excluded |

This Actor does **not** bypass bot protection, solve CAPTCHAs, log in, or touch checkout / personal data.

Instead it reads the **public Shopify storefront JSON** that the brands themselves publish:

- `GET https://{domain}/products.json?limit=250&page=N` — the public product catalog
- `GET https://{domain}/meta.json` — store name and currency
- `GET https://{domain}/robots.txt` — checked before every store

Every Shopify store's `robots.txt` (HTTP 200 on all 30 stores) starts with *"Shopify storefront. Public product, collection, page, blog, policy, cart, and localized HTML is crawlable."* and lists `User-agent: *` / `Allow: /` with Disallow rules for `/admin`, `/cart/`, `/checkout`, `/orders`, `/account` and filter parameters. **`/products.json` is not in the Disallow list.**

How this Actor follows Shopify's agent guidance (`agents.md`: identify agent traffic, back off on 429, respect `Retry-After`):

- Honest bot User-Agent: `KBeautyBrandCatalogBot/0.1 (Apify Actor; +https://apify.com/upbeat_guidance)`
- `respectRobotsTxt` (default **on**): robots.txt is downloaded first and a store is skipped when `/products.json` is disallowed for this user agent (a 404 robots.txt is treated as allowed; any other non-200 status skips the store)
- `requestDelayMs` default **400 ms** between HTTP requests
- HTTP 429 / 5xx / network errors are retried with exponential backoff + jitter (`maxRetries`, default 4); `Retry-After` is honored on 429. HTTP 400/401/403/404 are never retried and are recorded in `SUMMARY` → `stats.brandErrors`

### What this Actor does not provide

- **Full INCI ingredient lists** — not present in Shopify `products.json`; `descriptionText` is the merchant's own description text only
- **Reviews or ratings** — not in `products.json`
- **Personal data, account login or checkout access**
- **Coupon codes**
- **Currency conversion** — prices stay in each store's own currency (`currency` from `/meta.json`; all 30 curated stores are USD)

---

## Quick start

**First time here?** Run with `"mode": "mock"` to preview synthetic rows (6 per brand) without any network call. For real data, switch `"mode"` to `"live"`: the `brands` picker lists all 30 stores with their domains, and leaving it empty scans all 30.

### 1) Try it without any network call (mock / dry-run)

```json
{
  "brands": ["cosrx", "beauty-of-joseon"],
  "mode": "mock",
  "onSaleOnly": false,
  "inStockOnly": false,
  "excludeZeroPrice": true
}
```

Mock mode returns deterministic synthetic products (6 per brand, titles start with `[MOCK]`). Every row has `mock: true` and `dataSource: "mock"`. **Mock runs never charge the per-row `product-result` event** (only Apify's synthetic `apify-actor-start` event of $0.00005 per run start applies). Only the selected brands are simulated, or 4 sample brands (`cosrx`, `beauty-of-joseon`, `anua`, `tirtir`) when no brand is selected.

### 2) Live run — all 30 stores

```json
{
  "mode": "live"
}
```

Leave `brands` empty to scan all 30 stores. A full scan on 2026-12-25 read **3,457 products** from 30 stores in 93 HTTP requests (about 45 s at `requestDelayMs: 250`) and returned **3,233 rows** after the default `excludeZeroPrice` filter removed 224 zero-price gift/placeholder listings.

### 3) Live run — a focused query

```json
{
  "brands": ["cosrx", "tirtir"],
  "keywords": ["snail", "sunscreen"],
  "onSaleOnly": true,
  "inStockOnly": true,
  "minPrice": 15,
  "maxPrice": 40,
  "publishedSince": "2026-11-01",
  "maxProductsPerBrand": 50,
  "requestDelayMs": 400,
  "mode": "live"
}
```

---

## Supported stores (verified 2026-12-25)

| brandId | Brand | Domain | Products (2026-12-25) |
|---|---|---|---:|
| `cosrx` | COSRX | www.cosrx.com | 245 |
| `beauty-of-joseon` | Beauty of Joseon | beautyofjoseon.com | 159 |
| `sokoglam` | Soko Glam | sokoglam.com | 494 |
| `peach-and-lily` | Peach & Lily | peachandlily.com | 141 |
| `anua` | Anua | anua.com | 107 |
| `medicube` | Medicube | medicube.us | 306 |
| `iunik` | iUNIK | iunik.com | 49 |
| `roundlab` | Round Lab | roundlab.com | 129 |
| `torriden` | Torriden | torriden.us | 86 |
| `haruharuwonder` | Haruharu Wonder | haruharuwonder.com | 52 |
| `krave-beauty` | Krave Beauty | kravebeauty.com | 41 |
| `glow-recipe` | Glow Recipe | glowrecipe.com | 120 |
| `aprilskin` | Aprilskin | aprilskin.us | 58 |
| `mediheal` | Mediheal | mediheal.com | 112 |
| `by-wishtrend` | By Wishtrend | bywishtrend.com | 19 |
| `then-i-met-you` | Then I Met You | thenimetyou.com | 24 |
| `celimax` | Celimax | celimax.com | 50 |
| `rovectin` | Rovectin | rovectin.com | 43 |
| `house-of-hur` | House of Hur | houseofhur.com | 19 |
| `mixsoon` | Mixsoon | mixsoon.us | 270 |
| `tirtir` | TIRTIR | tirtir.us | 175 |
| `innisfree-us` | Innisfree (US) | us.innisfree.com | 95 |
| `sulwhasoo-us` | Sulwhasoo (US) | us.sulwhasoo.com | 127 |
| `laneige-us` | Laneige (US) | us.laneige.com | 100 |
| `biodance` | Biodance | biodance.com | 45 |
| `holika-holika` | Holika Holika | holikaholika.com | 73 |
| `klairs` | Dear, Klairs | klairs.com | 166 |
| `seoulceuticals` | Seoul Ceuticals | seoulceuticals.com | 56 |
| `wishtrend` | Wishtrend | wishtrend.com | 32 |
| `manyo` | Ma:nyo | manyo.us | 64 |
| **Total** | | | **3,457** |

Need another store? Add its domain in `customStores` (it must be a public Shopify storefront whose robots.txt allows `/products.json`). Stores that are not Shopify are reported in `SUMMARY` → `stats.brandErrors` and do not stop the run.

---

## Input

| Field | Type | Default | Description |
|---|---|---|---|
| `brands` | string[] (multiselect) | `[]` = all 30 | Curated brand IDs from the table above. Selected brands and `customStores` are combined. Unknown IDs raise an input error. |
| `customStores` | string[] (stringList) | `[]` | Extra Shopify store domains, e.g. `yourbrand.com` or `https://www.yourbrand.com` (scheme and path are stripped). Max 50. |
| `keywords` | string[] (stringList) | `[]` | Keep only products whose title, tags, productType, vendor or descriptionText contains **any** keyword (case-insensitive substring). Max 200. |
| `excludeKeywords` | string[] (stringList) | `[]` | Drop products matching any of these keywords (same fields). Applied after `keywords`. Max 200. |
| `onSaleOnly` | boolean | `false` | Keep only products where at least one variant has a compare-at price higher than its price. |
| `inStockOnly` | boolean | `false` | Keep only products where at least one variant is available. |
| `minPrice` | number | – | Minimum product price (the lowest variant price) in the store's own currency. |
| `maxPrice` | number | – | Maximum product price in the store's own currency. Must be ≥ `minPrice`. |
| `publishedSince` | string (datepicker, `YYYY-MM-DD`) | – | Keep only products first published on or after this date (UTC). `published_at` values with offsets are converted to UTC first. |
| `excludeZeroPrice` | boolean | `true` | Skip products whose lowest variant price is 0 (free-gift / "100% off" placeholder listings). |
| `maxProductsPerBrand` | integer | `0` | Stop after this many matched products per brand (after filtering). `0` = no limit. Handy to cap pay-per-event cost. |
| `mode` | `"live"` \| `"mock"` | `"live"` | `mock` uses synthetic sample data; no network call, no `product-result` charge. |
| `requestDelayMs` | integer 0–10000 | `400` | Pause between consecutive HTTP requests. |
| `maxRetries` | integer 0–8 | `4` | Retries (exponential backoff + jitter) on 429 / 5xx / network errors. 400/401/403/404 are not retried. |
| `respectRobotsTxt` | boolean | `true` | Download robots.txt first and skip the store if `/products.json` is disallowed. Keep on. |
| `maxPagesPerBrand` | integer 1–200 | `40` | Safety cap on `products.json` pages (250 products per page → 10,000 products per brand). |

---

## Output (default dataset)

One flat row per matched product. Product-level fields describe the **representative variant** = the variant with the **lowest price** (first one on ties).

| Field | Type | Description |
|---|---|---|
| `productId` | string | Shopify product ID |
| `brand` / `brandId` | string | Brand display name / registry ID (or normalized domain for custom stores) |
| `storeDomain` | string | Storefront domain, e.g. `www.cosrx.com` |
| `productUrl` | string | `https://{storeDomain}/products/{handle}` |
| `title` / `handle` | string | Product title and URL handle |
| `vendor` / `productType` | string \| null | Shopify vendor / product_type (`null` when empty) |
| `tags` / `tagCount` | string[] / integer | De-duplicated tags and their count |
| `price` | number \| null | Lowest variant price in the store currency (`null` when the product has no variants) |
| `compareAtPrice` | number \| null | Compare-at price of the representative variant, **only when higher than `price`** |
| `discountPercent` | number | `(compareAtPrice − price) / compareAtPrice × 100`, 1 decimal; `0` when not on sale |
| `onSale` | boolean | Any variant has `compare_at_price > price` |
| `priceMax` | number \| null | Highest variant price |
| `currency` | string \| null | ISO code from `/meta.json` (all 30 curated stores: USD) |
| `variantCount` / `variantsInStock` / `inStock` | integer / integer / boolean | Variant counts and availability (any variant available) |
| `variantTitles` | string[] | Variant titles in store order (e.g. `["50ml", "100ml"]`) |
| `variants` | object[] | Per variant: `id`, `title`, `sku`, `price`, `compareAtPrice`, `available`, `grams`, `sizeMl`, `sizeG`, `pricePer10ml`, `pricePer10g` |
| `sizeSource` | string \| null | Where the product-level size came from: `variant` (representative variant title) → `title` (product title) → `description` (description text) |
| `sizeText` | string \| null | The size token that was parsed, e.g. `100 mL`, `1.69 fl oz` |
| `sizeMl` | number \| null | Volume in mL: `ml`=×1, `l`=×1000, `fl oz`=×29.5735 |
| `sizeG` | number \| null | Weight in g: `g`=×1, `kg`=×1000, `oz`=×28.3495 |
| `pricePer10ml` / `pricePer10g` | number \| null | `price / size × 10` (rounded to 2 decimals); `null` when the size or a positive price is missing |
| `imageCount` / `featuredImage` / `imageUrls` | integer / string \| null / string[] | Product images |
| `descriptionText` | string | `body_html` as plain text (scripts/styles removed, entities decoded), max 4,000 characters |
| `publishedAt` / `createdAt` / `updatedAt` | string \| null | UTC ISO-8601 timestamps (e.g. `2026-12-21T07:18:09Z`) |
| `dataSource` | string | `shopify-products-json` (live) or `mock` |
| `mock` | boolean | `true` for synthetic mock rows |
| `fetchedAt` | string | UTC timestamp of the run |

Example row (real live data, 2026-12-25; `imageUrls` shortened):

```json
{
  "productId": "9461297381592",
  "brand": "COSRX",
  "brandId": "cosrx",
  "storeDomain": "www.cosrx.com",
  "productUrl": "https://www.cosrx.com/products/advanced-snail-96-mucin-power-essence-new-original",
  "title": "Advanced Snail 96 Mucin Power Essence",
  "handle": "advanced-snail-96-mucin-power-essence-new-original",
  "vendor": "COSRX official",
  "productType": null,
  "tags": ["Acne & Blemishes", "BEST", "Disrupt", "Redness & Irritation", "Serums", "Snail Mucin", "YGroup_SnailEssence"],
  "tagCount": 7,
  "price": 25.0,
  "compareAtPrice": null,
  "discountPercent": 0.0,
  "onSale": false,
  "priceMax": 25.0,
  "currency": "USD",
  "variantCount": 1,
  "variantsInStock": 1,
  "inStock": true,
  "variantTitles": ["3.38 fl.oz / 100mL"],
  "variants": [
    {
      "id": "52392652669144",
      "title": "3.38 fl.oz / 100mL",
      "sku": "113021317",
      "price": 25.0,
      "compareAtPrice": null,
      "available": true,
      "grams": 190,
      "sizeMl": 99.96,
      "sizeG": null,
      "pricePer10ml": 2.5,
      "pricePer10g": null
    }
  ],
  "sizeSource": "variant",
  "sizeText": "3.38 fl.oz",
  "sizeMl": 99.96,
  "sizeG": null,
  "pricePer10ml": 2.5,
  "pricePer10g": null,
  "imageCount": 13,
  "featuredImage": "https://cdn.shopify.com/s/files/.../james_800x1067_1_1.jpg",
  "imageUrls": ["https://cdn.shopify.com/s/files/.../james_800x1067_1_1.jpg"],
  "descriptionText": "K-Beauty Favorite Essence for Glass Skin\nThe New York Post Most Wanted 2024 Award winning Advanced Snail 96 Mucin Power Essence by COSRX ...",
  "publishedAt": "2026-09-15T04:13:07Z",
  "createdAt": "2026-09-08T01:27:13Z",
  "updatedAt": "2026-12-24T23:58:45Z",
  "dataSource": "shopify-products-json",
  "mock": false,
  "fetchedAt": "2026-12-24T23:59:05.681Z"
}
```

The dataset schema defines three Console table views: **Overview** (brand, title, price, discount, stock, size, price per 10 mL), **Pricing & sizes** and **All fields (CSV-ready)**.

### Run summary (`SUMMARY` key-value record)

`stats` (brands requested/scanned/failed, `brandErrors`, apiCalls, productsFetched, productsMatched, productsPushed, `filteredOut` breakdown by filter reason, registry/custom store counts), `totals` (count, inStock, onSale, withSizeMl, withSizeG, withPricePer10ml), `priceStats` (min/median/mean/max), `currencyCounts`, `topBrandsByProducts`, `saleHighlights` (top 10 discounts), `newestProducts` (top 10 by `publishedAt`), `brandStats` (per-store fetched/matched/apiCalls), `options` and `billing` (`enabled`, `billedEvents`, `limitReached`, `pushedRows`).

---

## Pricing / monetization

The Actor uses Apify's **pay-per-event** pricing (`.actor/pay_per_event.json`):

| Event | Price | Charged when |
|---|---|---|
| `product-result` | **$0.001** per event | One matched product row is pushed to the dataset in **live** mode |
| `apify-actor-start` (Apify synthetic event) | **$0.00005** per run start | Charged automatically once per run start (up to 1 GB RAM); covers the first 5 s of compute |

- **$1 per 1,000 product rows.** For comparison (Apify Store, 2026-12-25): K-beauty retailer scrapers charge $0.002–$0.004 per row (Olive Young $0.004 + $0.005 start, Hwahae $0.002–$0.004, Musinsa $0.002), generic Shopify product scrapers $0.0009–$0.001 per product.
- **`product-result` is not charged for:** mock mode, products filtered out (`keywords`, `onSaleOnly`, `inStockOnly`, price/date filters, `excludeZeroPrice`, `maxProductsPerBrand`), store errors and stores skipped by robots.txt.
- Apify's synthetic `apify-actor-start` event ($0.00005) is charged once per run start by the platform (also for mock runs) and covers the first 5 seconds of compute.
- Set `maxProductsPerBrand` (or the run's max cost option) to cap your spend. When the Apify cost limit is reached the Actor stops charging cleanly and pushes only the billed rows.
- Standard Apify platform usage (compute) applies in addition — this Actor uses 256 MB and a full 30-store scan takes under a minute.

---

## Troubleshooting

| Symptom | Meaning / fix |
|---|---|
| `Unknown brand id(s): …` | `brands` only accepts the IDs in the table above. Use `customStores` for another Shopify domain. |
| A store is missing from the dataset | Check `SUMMARY` → `stats.brandErrors`. Common causes: robots.txt disallows `/products.json` for this user agent, the domain is not a Shopify store (`HTTP 404`), or the store is behind a bot challenge (`non-JSON` response). |
| `No store could be read` (run fails) | Nothing could be fetched at all — check the domain spelling, network access, and whether the store allows `/products.json` in robots.txt. |
| `No product matched the filters` | Your filter combination is too narrow — clear `keywords` / price / date filters, or try `mode: "mock"`. |
| Fewer rows than expected | `excludeZeroPrice` (default true) removes $0 gift/placeholder products; `maxProductsPerBrand`, `excludeKeywords` and `publishedSince` also reduce rows — see `stats.filteredOut`. |
| HTTP 429 rate limiting | Raise `requestDelayMs` (e.g. 1000) and try again. 429 is retried with `Retry-After` / exponential backoff. |
| A size is `null` | About half of the products carry no text size in `products.json` (it may only be in images or variant SKUs). See Limitations. |

---

## Local development

```bash
pip install -r requirements.txt          # apify SDK 4.x (only needed to run the Actor)
python -m unittest discover -s tests     # 132 unit / pipeline tests, stdlib-only for core

# Local mock run using the Apify SDK's local storage
mkdir -p storage/key_value_stores/default
cp tests/mock_input.json storage/key_value_stores/default/INPUT.json
APIFY_LOCAL_STORAGE_DIR=./storage python -m src.main
# -> dataset rows in storage/datasets/default/, summary in storage/key_value_stores/default/SUMMARY
```

Source layout:

```
.actor/actor.json           actor definition
.actor/input_schema.json    input UI + validation
.actor/output_schema.json   output links (dataset results + SUMMARY record)
.actor/dataset_schema.json  dataset fields + 3 table views
.actor/pay_per_event.json   pay-per-event pricing definition
Dockerfile                  apify/actor-python:3.12
requirements.txt            apify >= 4.4, < 5
src/core.py                 HTTP client, robots check, parsers, size parser, filters, mock data, summary (stdlib only)
src/main.py                 Apify Actor entry point + process() pipeline
tests/                      unit tests, pipeline tests, mock input
```

---

## Limitations

- **Size parsing is a best-effort text heuristic.** It reads the representative variant title → product title → description text, takes the **first** size token and does not multiply/sum pack counts (`"50ml x 2"` → 50 mL, `"200ml+50ml"` → 200 mL). Bundle/set prices therefore can show a higher price per 10 mL than a single item. On 2026-12-25 a size was found for about 49% of matched products (1,407 in mL + 181 in g of 3,233 rows).
- **Bare "oz"** is treated as fl oz (volume) unless a sibling gram value shows it is a mass; `fl oz` is converted at 29.5735 mL and `oz` at 28.3495 g.
- **`compareAtPrice` / `discountPercent`** describe the representative (lowest-priced) variant. A product is `onSale` when any variant is discounted; see the `variants` array for per-variant compare-at prices.
- **Prices are never converted** between currencies; all 30 curated stores currently use USD. `priceStats` in SUMMARY mixes currencies if a custom store uses another one (see `currencyCounts`).
- **No full INCI ingredient list, reviews or ratings** — Shopify `products.json` does not include them.
- **Stock is a snapshot** at run time (`available` flag from Shopify); it can change immediately after the run.
- Product counts, prices and store availability change daily; the counts in the store table are from 2026-12-25.
- Shopify may change its storefront JSON or rate limits without notice. The Actor retries 429/5xx, skips failing stores and reports them in `SUMMARY`.
- Mock mode data is synthetic and must never be presented as real product data.

---

## 한국어 핵심 안내

**무엇을 하나요**: K-뷰티 공식 브랜드의 **Shopify 공개 스토어 30곳**(COSRX, Beauty of Joseon, Anua, Innisfree US, Laneige US, Sulwhasoo US, TIRTIR, Medicube, Mixsoon, Round Lab, Soko Glam 등)에서 공개 `products.json`을 읽어 **가격, 정가(compare-at), 할인율, variant·재고, 용량(mL/g), 10mL당 가격, 태그, 이미지, 설명 텍스트**를 평탄한 표(JSON/CSV/Excel)로 돌려줍니다.

**왜 올리브영·무신사·화해가 아닌가요** — 2026-12-25 직접 실측 결과:
- 올리브영(`oliveyoung.co.kr`)은 robots.txt와 페이지 모두 **HTTP 403 Cloudflare 챌린지**, 글로벌 올리브영(`global.oliveyoung.com`)은 **HTTP 403 "Access restricted"** 로 막혀 있습니다.
- 무신사(`musinsa.com`)는 robots.txt가 화이트리스트 봇(Googlebot, NaverBot, ChatGPT-User 등)만 허용하고 `User-agent: *`는 `Disallow: /` 입니다.
- 화해(`hwahae.co.kr`, `hwahae.com`)와 글로우픽(`glowpick.com`)은 **HTTP 202 AWS WAF 챌린지**가 뜨고, 화해 한국 사이트 robots.txt는 랭킹·검색 경로를 Disallow 합니다.

이 액터는 **봇 차단 우회·캡차 풀기·로그인·결제를 하지 않습니다.** 대신 브랜드가 직접 공개한 Shopify JSON(`/products.json`, `/meta.json`)만 읽습니다. Shopify 스토어 robots.txt는 `User-agent: * → Allow: /` 이며 `/products.json`은 금지 목록에 없습니다(30곳 모두 HTTP 200 확인).

**지켜 주는 것**: 정직한 봇 User-Agent(`KBeautyBrandCatalogBot/0.1`) 사용, 요청 전 robots.txt 확인(`respectRobotsTxt`, 기본 켜짐 — `/products.json`이 금지된 스토어는 건너뜀), 요청 사이 지연(기본 400ms), 429/5xx 지수 백오프 재시도(`Retry-After` 존중). 400/401/403/404는 재시도하지 않고 `SUMMARY`의 `stats.brandErrors`에 기록합니다. Shopify `agents.md`의 에이전트 안내(에이전트 요청임을 밝히기, 429 백오프, Retry-After 준수)를 따릅니다.

**제공하지 않는 것**: 전성분(INCI) 전체 목록(products.json에 없음), 리뷰·평점, 개인정보, 로그인·결제, 쿠폰 코드, 통화 환산. `descriptionText`는 상품 설명 글만 담습니다.

**먼저 무료로 테스트**: `mode`를 `"mock"`으로 두면 네트워크 호출 없이 합성 샘플 6개/브랜드로 실행됩니다. 모든 행에 `mock: true`, `dataSource: "mock"`이 찍히고 **상품 행 과금(`product-result`)은 청구되지 않습니다**(Apify의 합성 `apify-actor-start` 이벤트 $0.00005만 실행 시작당 자동 청구). 브랜드를 비우면 `cosrx`·`beauty-of-joseon`·`anua`·`tirtir` 4개 브랜드가 시뮬레이션됩니다.

**입력 요약**:

| 입력 | 기본값 | 설명 |
|---|---|---|
| `brands` | 비움 = 30곳 전체 | 위 표의 브랜드 ID 멀티셀렉트. `customStores`와 합쳐집니다 |
| `customStores` | `[]` | 추가할 Shopify 도메인(예: `yourbrand.com`), 최대 50 |
| `keywords` | `[]` | 제목·태그·productType·vendor·설명 텍스트에 **하나 이상** 포함(대소문자 무시) |
| `excludeKeywords` | `[]` | 이 키워드가 있으면 제외 |
| `onSaleOnly` / `inStockOnly` | `false` | 할인 중 / 재고 있음만 |
| `minPrice` / `maxPrice` | – | 최저 variant 가격 기준, 스토어 통화 그대로(환산 없음) |
| `publishedSince` | – | `YYYY-MM-DD`(UTC) 이후 첫 게시 상품만 |
| `excludeZeroPrice` | `true` | 최저가 0원인 무료 증정/placeholder 상품 제외 |
| `maxProductsPerBrand` | `0` | 브랜드당 최대 행 수(0=제한 없음). 비용 상한용 |
| `mode` | `live` | `live` = 실제 수집 / `mock` = 합성 샘플(상품 행 과금 없음) |
| `requestDelayMs` | `400` | 요청 사이 지연(ms), 429 발생 시 1000 등으로 상향 |
| `maxRetries` | `4` | 429/5xx/네트워크 오류 재시도 횟수 |
| `respectRobotsTxt` | `true` | robots.txt 확인 후 허용된 스토어만 수집 |
| `maxPagesPerBrand` | `40` | 브랜드당 products.json 페이지 상한(250개/페이지 → 최대 10,000개) |

**출력 핵심 필드**: `productId`, `brand`, `brandId`, `storeDomain`, `productUrl`, `title`, `handle`, `vendor`, `productType`, `tags`, `tagCount`, `price`, `compareAtPrice`, `discountPercent`, `onSale`, `priceMax`, `currency`, `variantCount`, `variantsInStock`, `inStock`, `variantTitles`, `variants[]`, `sizeSource`, `sizeText`, `sizeMl`, `sizeG`, `pricePer10ml`, `pricePer10g`, `imageCount`, `featuredImage`, `imageUrls`, `descriptionText`, `publishedAt`, `createdAt`, `updatedAt`, `dataSource`, `mock`, `fetchedAt`.

**해석 규칙**:
- 대표 variant = **최저가 variant**(동률이면 첫 번째). `price`·`compareAtPrice`·`discountPercent`·`sizeMl`·`pricePer10ml`은 대표 variant 기준입니다. `compareAtPrice`는 `price`보다 클 때만 값이 있고 아니면 `null`입니다.
- `onSale`은 어느 variant라도 `compare_at_price > price`이면 `true`, `inStock`은 어느 variant라도 `available`이면 `true`입니다.
- 용량은 대표 variant 제목 → 상품 제목 → 설명 텍스트 순으로 **첫 번째 용량 토큰**을 씁니다. 묶음 표기(`50ml x 2`, `200ml+50ml`)는 곱하거나 합하지 않습니다. `ml/L/fl oz`는 mL로, `g/kg/oz`는 g으로 환산합니다(`1 fl oz = 29.5735 mL`, `1 oz = 28.3495 g`). 크기를 못 찾으면 `null`입니다(2026-12-25 실측 약 49% 상품에서 발견).
- `descriptionText`는 HTML을 벗긴 설명 텍스트(최대 4,000자)입니다. **전성분(INCI)이 아닙니다.**

**요금(페이퍼 이벤트)**: live 모드에서 데이터셋에 **매칭 상품 1행당 $0.001**($1/1,000행). mock 모드·필터로 제외된 상품·스토어 오류·robots로 건너뛴 스토어는 상품 행 과금이 없습니다. Apify 합성 `apify-actor-start` 이벤트($0.00005)는 실행 시작마다 자동 청구됩니다. 실행 옵션의 최대 비용이나 `maxProductsPerBrand`로 상한을 둘 수 있습니다.

**참고(2026-12-25 실측)**: 30곳 전체 스캔은 HTTP 요청 93회, 약 45초(지연 250ms)에 상품 3,457개를 읽어 3,233행을 돌려줍니다(0원 상품 224개는 기본 필터로 제외). Apify 내 K-뷰티 경쟁 액터 가격: 올리브영 $0.004/행, 화해 $0.002~0.004/행, 무신사 $0.002/행, 범용 Shopify 스크래퍼 $0.0009~0.001/상품.
