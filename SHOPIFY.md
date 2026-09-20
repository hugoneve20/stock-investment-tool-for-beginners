# Shopify store — build & import guide

This repo now contains a complete Shopify Online Store 2.0 theme plus the content
needed to stand the store up. Everything is designed to be uploaded straight into
a Shopify admin — no Shopify CLI required.

| What | Where | How it goes into Shopify |
| --- | --- | --- |
| Theme (uploadable zip) | `dist/investment-intelligence-theme.zip` | Online Store → Themes → Add theme → Upload zip file |
| Theme source | `shopify-theme/` | Edit here, then re-run `./build-shopify-theme.sh` |
| Products | `shopify-import/products.csv` | Products → Import → Upload CSV |
| Page copy | `shopify-import/pages/*.html` | Online Store → Pages → Add page → paste into the HTML view |

The theme passes Shopify's own `theme-check` recommended profile with zero errors
and zero warnings.

---

## 1. Upload the theme

1. Download `dist/investment-intelligence-theme.zip` from this repo.
2. In Shopify admin, go to **Online Store → Themes**.
3. **Add theme → Upload zip file**, choose the file, then **Upload file**.
4. Once it appears under *Theme library*, click **Customize** to preview it, and
   **Publish** when you're happy.

If you change anything under `shopify-theme/`, rebuild the zip with:

```bash
./build-shopify-theme.sh      # writes dist/investment-intelligence-theme.zip
```

## 2. Import the products

1. **Products → Import → Add file**, choose `shopify-import/products.csv`.
2. Tick *Overwrite any current products that have the same handle* only if you are
   re-importing.
3. **Upload and continue → Import products**.

The CSV creates five products (a guide, a two-variant subscription, a spreadsheet,
a course and a second guide). They are digital, so `Variant Requires Shipping` is
`FALSE` on every row — Shopify will skip shipping at checkout. Prices are in your
store's currency; edit the `Variant Price` column before importing if you don't
want GBP amounts. No images are included — add your own in the admin, or put
public image URLs in the `Image Src` column before importing.

To have the homepage's *Featured collection* section show them, create a collection
(e.g. "Guides & tools") and either add the products manually or use a smart
collection on the `digital` tag.

## 3. Create the pages

Shopify has no built-in CSV import for pages, so these are pasted in:

1. **Online Store → Pages → Add page**.
2. Click `<>` (*Show HTML*) in the content editor and paste the matching file.

| File | Page title | Handle | Template |
| --- | --- | --- | --- |
| `pages/screener.html` | The Screener | `screener` | `page.screener` |
| `pages/about.html` | About | `about` | `page` |
| `pages/risk-disclaimer.html` | Risk Disclaimer | `risk-disclaimer` | `page` |
| `pages/contact.html` | Contact | `contact` | `page.contact` |

Set the template in the **Theme template** dropdown on the right of the page editor.
`page.screener` renders the page copy *and* a full-width screener below it;
`page.contact` adds a working contact form.

## 4. Menus

**Online Store → Navigation**:

- **Main menu**: Home `/`, The Screener `/pages/screener`, Shop `/collections/all`,
  Blog `/blogs/news`, About `/pages/about`
- **Footer menu**: Risk Disclaimer `/pages/risk-disclaimer`, Contact `/pages/contact`,
  Search `/search`

## 5. Customise in the theme editor

Everything below is editable without touching code (**Themes → Customize**):

- **Theme settings → Colours / Typography / Layout** — two presets ship with the
  theme: *Editorial* (white, serif) and *Midnight* (black and gold).
- **Stock screener section** — default ticker list, minimum score shown,
  results per scorecard, the three scorecard titles, the broker research link
  and the disclaimer text.
- **Header / Footer / Announcement bar / Hero / FAQ / Newsletter** — all blocks
  and copy.

---

## About the screener data

The screener generates its scores **in the browser from a deterministic hash of the
ticker**. A given ticker always produces the same scorecard, which makes the tool
predictable to demo and to style — but the numbers are illustrative sample data,
not live market prices. This is stated on the page itself, in the section's
disclaimer setting.

To wire it to real data, replace `buildMetrics()` in
`shopify-theme/assets/stock-screener.js` with a `fetch()` against a market-data
API. Two practical routes on Shopify:

- a **Shopify app proxy**, so your API key stays server-side (recommended); or
- a CORS-enabled endpoint you control, called directly from the browser.

Everything downstream of `buildMetrics()` — weighting, ranking, rendering — stays
the same, so only that one function needs to change.

## Theme structure

```
shopify-theme/
├── assets/          theme.css, theme.js, stock-screener.js
├── config/          settings_schema.json, settings_data.json
├── layout/          theme.liquid, password.liquid
├── locales/         en.default.json, en.default.schema.json
├── sections/        21 sections incl. stock-screener.liquid
├── snippets/        product-card, price, pagination, meta-tags, theme-styles
└── templates/       index, product, collection, cart, search, blog, article,
                     page, page.contact, page.screener, 404, password,
                     gift_card, customers/*
```
