# Sources

What each source is, how it is read, and which fields a read actually returns. Probed 2026-12-02 to 2026-12-24; re-probe before trusting a field that has changed.

## Coffee roasters — 22 shops, six platform adapters

**Nuvemshop** — Sydra, Veraz, Kafé, Bixo, Cafezices, Elizabete, No Name, Royalty, Astral, Ayó (10). The store's `/.well-known/ucp` names the live endpoint, `https://ucp.tiendanube.com/stores/<store-id>/mcp`; the `/api/ucp/mcp` path that `/agents.md` names 404s on every store probed. No auth, no `UCP-Version` header. The reply arrives twice: read `structuredContent`, not the JSON string in `content[0].text`. `search_catalog` returns `products[]` with `id`, `handle`, `url`, `title`, `description.plain`, `price_range{min,max}`, `media[]`, `variants[{id, title, sku, price{amount,currency}, availability, options}]`; prices are integer cents with a currency. No list price and no category or collection field on any store (`compare_at`, `list_price`, `original_price`, `regular_price`, `was_price`, `category`, `collection` all empty); category comes from the store's own collection pages, which the sitemap enumerates; a declared list price exists only on the rendered product page, in the instalment row, unlabelled. Traps: a variant is a pack size (Bixo's Vira-lata Caramelo carries 250 g at R$ 68,90 and 1 kg at R$ 189,90 in one record); the same pack is sometimes sold twice (Bixo 1 kg: R$ 189,90 as a variant, R$ 155,72 as its own product); a club price is not a price fact (Veroo prints R$ 42,90 / R$ 38,61 com clube); Ayó's collection card prints an empty struck-price slot as R$ 59,90 · R$ 0,00 · 0% OFF, so a scraped list price of R$ 0,00 means no discount; a store's read is scoped to its coffee collection, not the catalogue.

**Shopify** — Prosperium, Cafellow, Dropit, Velvy. `GET /products.json`: `compare_at_price` beside `price`, so a declared list price is in the payload. Prosperium's endpoint refused one client; confirm from the Homelab.

**WooCommerce** — Unique. `GET /wp-json/wc/store/v1/products`: `prices.price`, `prices.regular_price`, `on_sale`.

**VTEX** — Muffato, Festval, both supermarkets. `GET /api/catalog_system/pub/products/search` on the VTEX host (`muffatosupermercados.vtexcommercestable.com.br`; Festval storefront `festval.com.br`, account `meufestval`, API host `meufestval.vtexcommercestable.com.br` — `festval.com.br` and `festval.com` both answer 301 and do not serve the API): `Price`, `ListPrice`, `PriceWithoutDiscount`, `categories`, `productClusters`, plain JSON, no browser; `_from`/`_to` page inclusive and the `resources` response header carries `start-end/total` (206). `ListPrice` is the declared list price whenever positive (falling back to `PriceWithoutDiscount` when `ListPrice` is zero/missing) — Festval's Coca-Cola 200ml is `Price` 1.89 with `ListPrice` 2.19, while an undiscounted item returns both equal; a zero `ListPrice` means no list price. Traps: `unitMultiplier` makes `Price` and `FullSellingPrice` different units (pão francês 14.99 per kg against 1.19 per 80 g unit; banana 6.46 per kg against 0.97 per 150 g), so an item keyed by its `itemId` keeps the measurement unit its `Price` is expressed in (`kg` or `un`) and is never compared across units; sampled items report `AvailableQuantity: 0, IsAvailable: false` — regionalization, so availability needs a sales channel or a postal code before it means anything, and an unavailable item is still a product; `www.muffato.com.br/api/...` 404s and redirects to the storefront. Live 2026-12-28: Muffato declares 7,298 products and Festval 10,008, at most 50 items a page (a `_to` more than 49 past `_from` answers 400), and the legacy Search API caps results at 2,500 products (`_from` above 2,500 answers 400); a deep offset occasionally answers a transient 500. `fq=C:/<department>/<category>/.../` filters a category path, whose ids come from `/api/catalog_system/pub/category/tree/10`; the adapter narrows a `category eq` watch to that category path, splits a larger full catalog by top-level category (reading a split node's children, so a product attached directly to the split node can be missed and coverage stays `PARTIAL`), walks pages concurrently, retries a transient 5xx and reports the latest declared total it saw (re-probing the catalog total after a partitioned walk).

**Loja Integrada** — Dora: `GET /sitemap/product-1.xml` for product URLs then the page; no documented public JSON, no declared list price.

**Tray** — Fuzz: product pages; `/sitemap.xml` declared in robots, `/pricing/*` disallowed. Rendered only — the page carried "13% OFF" beside R$ 45,00 / R$ 39,00.

**Wix** — Certo: JS-rendered product pages only.

**Custom** — Manifesto (`/loja/cafes`, `/produto/{slug}`, `/sitemap.xml`), Veroo (`/loja/...`, `/api/files/...`), coffee&joy (`/store/categorias/...`): one adapter each.

**Unreachable** — Dude: both host forms failed to fetch.

**Condor** (supermarket, platform unknown): `/produtos/` and `/categorias/` allowed, `/*?*` disallowed, has a sitemap.

## Property portals — five, two readable

**Chaves na Mão** — plain HTTP. Result pages `/apartamentos-a-venda/pr-curitiba/<bairro>/`, 27 cards a page on 2026-12-28 (40 earlier), paged by `?pg=N`; robots.txt disallows every query string, waived for this watcher. The bairro heading declares its total (3,655 in Água Verde on 2026-12-28; the `/2-quartos` facet declares 3,263) and drifts as listings change during a walk, so the walker keeps the latest total it sees. A slashless result path 301s to the trailing-slash form and the shared HTTP client does not follow redirects, so the adapter builds trailing-slash facet URLs. Cloudflare answers 403 to `?pg=100` and beyond (2026-12-28), so a bairro over 99 result pages (e.g. Água Verde, 3,659 listings) cannot be walked fully; the walker ends at the 403 and keeps the pages read, closing `PARTIAL`, and a smaller bairro finishes. Cards: street + number or `Localização aproximada`, area, rooms, baths, parking, price, condominium fee. The result URL has no price or area filter — room count (`/2-quartos`) and street (`/bairros/<street-slug>`) path facets exist — so price and area filter locally. An unauthenticated MCP at `/api/mcp/` and `GET /.well-known/search?q=` (15 Markdown results) exist but are search-shaped and carry no condominium fee, street number or list price; the MCP caps at 400 results with no total.

**UNA / PipeImob** — plain HTTP, server-rendered. On 2026-12-28 the result grid is `/venda/todos/curitiba/<bairro>` — the earlier `/imoveis/curitiba/<bairro>` path now redirects to a 404 — paged by `?pagina=N`, 24 cards a page, total declared in `pi-toolbar__count` (139 in Água Verde unfiltered; 2 with `precoMax=350000&areaMin=60`). The portal's WAF answers 403 to a non-browser user agent (`python-httpx`, `curl`), so the adapter sends a browser user agent. Price and area filters go in the query string — `precoMin`, `precoMax`, `areaMin`, `areaMax`, `quartos`, AND-combined — and the declared total reflects the filter. Detail `/imovel/<slug>-<id>` still serves the same card grammar. The only declared old price found anywhere: an `Imóvel com desconto` badge with a struck old price on the card. The portal's own Ref (`Ref. 6409-RZ`) is the only reliable key: the same Ref renders R$ 749.000 on one broker domain and R$ 720.000 struck over R$ 749.000 on another.

**VivaReal** — not a v1 source. Path-only result pages `/venda/parana/curitiba/bairros/<bairro>/apartamento_residencial`; the GLUE API (`glue-api.vivareal.com/v2/listings`) answers 403 as `text/html` even with `x-domain` set.

**Zap** — not a v1 source; same GLUE family and card grammar as VivaReal.

**Imovelweb** — not a v1 source; `/apartamentos-venda-<bairro>-curitiba.html`, robots allows paging to page 5 only.

## Traps that apply everywhere

- A listing card can omit its private area (Chaves na Mão's Pinheirinho grid, 2026-12-28); the adapter drops a card without a price or private area instead of failing the read, leaving coverage `PARTIAL`.
- Cards mix Brazilian and dot-decimal numbers: Chaves na Mão card titles carry `R$429900.00` / `43.74 m2` beside the rendered `R$ 429.900` / `43,74 m²`; the markup parsers accept both formats.
- No used apartment listing publishes a declared list price except PipeImob's badge; a development's `A partir de` card is a floor price, not a listing's list price, and is dropped at the adapter.
- One listing, many sites: the PipeImob network duplicates every listing across broker domains at prices that are not identical.

## Declared read paths (v1 adapters, ADR 0007)

Every adapter reads plain HTTP. The rendered-only and custom shops fetch the product page HTML and
read its schema.org `Product` JSON-LD; no browser executes the page. These are the adapters' declared
read paths (implementation, not a re-probe): Wix and Tray render their body client-side, while their
server HTML carries the product's head metadata and JSON-LD. Shopify and WooCommerce record
the declared list price (`compare_at_price`, `regular_price` when `on_sale`); the rendered-only and
custom adapters declare `price` only and never scrape a struck price or percentage-off badge into a
list price.

- Nuvemshop (Sydra, Veraz, Kafé, Bixo, Cafezices, Elizabete, No Name, Royalty, Astral, Ayó):
  `/.well-known/ucp` → MCP `search_catalog` (plus collection pages for category).
- Shopify (Prosperium, Cafellow, Dropit, Velvy): `GET /products.json` until an empty page.
- WooCommerce (Unique): `GET /wp-json/wc/store/v1/products`, `X-WP-Total` as the declared total.
- Loja Integrada (Dora): `GET /sitemap/product-1.xml` then `/produto/...` product pages.
- Tray (Fuzz): `GET /sitemap.xml` then `/produto/...` rendered product pages.
- Wix (Certo): `GET /sitemap.xml` then `/product...` rendered product pages.
- Manifesto: `GET /sitemap.xml` then `/produto/{slug}` pages.
- Veroo: `GET /loja/cafes` then product pages (regular price, never the club price).
- coffee&joy: `GET /store/categorias/cafes` then product pages.
