# Power BI PL-300 Architecture & Cockpit Specification

## 1. Star Schema Data Model (`1:*` Single-Direction)

The semantic model follows PL-300 best practices with one central transaction fact table (`FactMarketplaceOrders`, 240,000 rows) surrounded by four normalized dimension tables (`1:*` cardinality, single cross-filter direction):

| Dimension | Cardinality | Primary Key | Foreign Key on Fact | Filter Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `DimSeller` | `1 : *` | `seller_id` | `seller_id` | Seller Health Index (`0–100`), Buy-Box Tier (`Eligible`, `Watchlist`, `Buy-Box Suspended`), Seller Region |
| `DimBuyer` | `1 : *` | `buyer_id` | `buyer_id` | Wardrobing Classification (`> 3×` category peer median), Peer Multiplier, Buyer Region |
| `DimCategory` | `1 : *` | `category_id` | `category_id` | Category Peer Median Return Rate, `3×` Wardrobing Threshold, Category Return-Adjusted ROI |
| `DimDate` | `1 : *` | `date_key` | `date_key` | Calendar Hierarchy (`year`, `quarter`, `year_month`), Weekend & `Thu/Fri` Event Window flags |

Reference diagram: `../docs/star_schema_diagram.png`.

---

## 2. Composite Seller Health Index & Buy-Box Governance

Every seller is scored on a `0–100` scale using three weighted SLA & customer quality pillars:

$$\text{Seller Health Index} = 0.40 \times \text{On-Time Dispatch \%} + 0.35 \times (100 - \text{Defect \& Return Rate \%}) + 0.25 \times \left(\frac{\text{Avg Verified Rating}}{5.0} \times 100\right)$$

Automated Buy-Box enforcement tiers:
- **Eligible (`>= 75.0`)**: Full Buy-Box rotation eligibility and promotional placement.
- **Watchlist (`60.0 – 74.99`)**: Throttled Buy-Box share; seller operations remediation plan triggered.
- **Buy-Box Suspended (`< 60.0`)**: Immediate Buy-Box removal until SLA and defect metrics recover above `60.0`.

---

## 3. Wardrobing & Serial-Returner Detection (`3×` Peer Median)

1. Each buyer with `>= 3` orders is assigned to their `primary_category_id` (modal purchase category).
2. `category_peer_median_return_rate` is computed across eligible buyers within each `primary_category_id`.
3. Any buyer whose `buyer_return_rate > 3.0 × category_peer_median_return_rate` is flagged (`is_wardrobing_account = 1`) and routed to `data/export/wardrobing_watchlist.csv`.
4. `DimDate[is_thu_fri_event_window]` isolates pre-weekend purchases associated with `4–14` day post-event returns (`Opened / Minor Wear`, `Missing Tags / Repack Needed`).

---

## 4. Field Parameter & 4-Page Cockpit Layout

### Field Parameter (`Metric Switcher`)
Defined in `dax/measures_and_buybox.dax` allowing executives to toggle visuals dynamically between:
1. `Gross GMV`
2. `Net Margin Post-Returns`
3. `Return-Adjusted ROI`

### Report Pages
1. **Executive Buy-Box & Margin Overview**: KPI strip (Gross GMV, Net Margin Post-Returns, Return-Adjusted ROI, GMV at Risk), `Metric Switcher` slicer, Category performance bar chart, Monthly GMV vs. Return Drag trend.
2. **Seller Quality & Buy-Box Enforcement**: Scatter plot (`On-Time Dispatch %` vs `Defect & Return Rate %` colored by `buybox_status`), Health Index histogram with `60` / `75` reference lines, Seller remediation drill-through table.
3. **Wardrobing & Return-Fraud Forensics**: Category `Peer Median` vs `3× Threshold` vs `Flagged Wardrober Avg` grouped bar chart, `Thu/Fri` event-window return spike matrix, high-loss account watchlist table.
4. **Reverse-Logistics & Refurbishment Bridge**: Waterfall decomposition (`Gross GMV` → `COGS & Outbound` → `Net Margin Pre-Returns` → `Reverse Logistics` → `Refurbishment Loss` → `Net Margin Post-Returns`) plus Pre-Return vs. Return-Adjusted ROI by Category.

---

## 5. Row-Level Security (RLS) & Refresh Governance

- **Role: `RegionalCategoryManager`**: Filters `DimSeller[seller_region] = USERPRINCIPALNAME()` region mapping table so regional managers only inspect sellers in their territory.
- **Role: `TrustAndSafetyAnalyst`**: Unrestricted read access to `DimBuyer` watchlist and `FactMarketplaceOrders` for fraud escalation; masks PII if buyer attributes are extended.
- **Storage Mode**: Import Mode on `FactMarketplaceOrders` (`240K` rows compresses cleanly in VertiPaq) with incremental refresh partitioned on `order_date`.
