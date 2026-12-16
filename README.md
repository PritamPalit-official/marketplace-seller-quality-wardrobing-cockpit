# Marketplace Seller Quality, Wardrobing Return-Fraud & Buy-Box Cockpit

**Live Streamlit App:** [https://pritampalit-official-marketplace-seller-quality-ward-app-izwcmg.streamlit.app/](https://pritampalit-official-marketplace-seller-quality-ward-app-izwcmg.streamlit.app/)

An end-to-end **PL-300 Power BI, DuckDB SQL, Python & Streamlit Governance Cockpit** that scores **500 marketplace sellers** for automated Buy-Box eligibility, detects **wardrobing / serial-returner abuse** across **28,000 buyer accounts** (`> 3×` category peer-median return rate), and quantifies **reverse-logistics & refurbishment margin erosion** across **240,000 order ledger transactions** (`2025-01-01` to `2026-06-30`).

---

## Measured Executive Readout (`assets/readout_snapshot.json`)

| Governance Pillar | Key Metric | Measured Value |
| :--- | :--- | :--- |
| **Dataset Scale** | Orders / Sellers / Buyers / Categories | **240,000** orders · **500** sellers · **28,000** buyers · **5** categories |
| **Buy-Box Eligible (`>= 75`)** | Compliant Sellers & Gross GMV | **324 sellers (64.80%)** · **\$18,753,419.05** GMV |
| **Buy-Box Watchlist (`60–74.99`)** | At-Risk Sellers & Gross GMV | **112 sellers (22.40%)** · **\$6,562,786.68** GMV |
| **Buy-Box Suspended (`< 60`)** | Suspended Sellers & Gross GMV | **64 sellers (12.80%)** · **\$3,296,337.77** GMV |
| **Total GMV at Risk** | Watchlist + Suspended Exposure | **\$9,859,124.45** (Avg Seller Health Index: **79.91 / 100**) |
| **Wardrobing Detection (`> 3×`)** | Flagged Serial-Returner Accounts | **1,522 accounts (5.44%)** · **66.09%** avg return rate vs **16.29%** normal |
| **Wardrobing Leakage** | Reverse-Logistics + Refurbishment Loss | **\$522,537.90** (**22.88%** of total return drag; **\$38,100.33** net margin post-returns) |
| **Unit Economics** | Gross GMV → Net Margin Pre-Returns | **\$28,612,543.50** GMV → **\$10,514,934.05** Pre-Return Margin (**58.10%** ROI) |
| **Return Drag** | Reverse Logistics + Refurbishment | **\$488,979.54** rev-log + **\$1,794,776.10** refurb = **\$2,283,755.64** (**21.72%** erosion) |
| **Post-Return Margin & ROI** | Net Margin Post-Returns & Adjusted ROI | **\$8,231,178.41** Post-Return Margin · **40.39%** Return-Adjusted ROI |

---

## Visual Governance & Star Schema Architecture

### 1. Power BI PL-300 Star Schema (`1:*` Single-Direction)
![Power BI PL-300 Star Schema](docs/star_schema_diagram.png)

### 2. Buy-Box Governance & Composite Seller Health Index
Every seller is scored `0–100` using **`0.40 × On-Time Dispatch % + 0.35 × (100 - Defect/Return Rate %) + 0.25 × (Avg Rating / 5 × 100)`**.

![Buy-Box Governance Overview](images/buybox_governance_overview.png)
![Composite Seller Health Distribution](images/seller_health_distribution.png)

### 3. Wardrobing & Serial-Returner Forensics (`> 3×` Category Peer Median)
Buyers with `>= 3` orders are benchmarked against their primary category's median return rate; accounts exceeding **`3.0×`** peer median are flagged (`is_wardrobing_account = 1`) and isolated for `Thu/Fri` pre-weekend event-window surges.

![Wardrobing Peer Median Analysis](images/wardrobing_peer_median_analysis.png)

### 4. Reverse-Logistics Margin Bridge & Category ROI Compression
![Reverse-Logistics Margin Bridge](images/reverse_logistics_margin_bridge.png)

| Category | Orders | Return Rate | Peer Median | 3× Cutoff | Flagged Accts | Gross GMV | Net Margin Post-Returns | Return-Adj ROI |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Electronics** (`CAT-02`) | 47,338 | 18.10% | 14.29% | 42.86% | 448 | \$12,164,197.53 | \$2,485,711.19 | 25.68% |
| **Apparel & Footwear** (`CAT-01`) | 71,670 | 22.14% | 20.00% | 60.00% | 381 | \$6,434,139.88 | \$2,279,249.62 | 54.86% |
| **Home & Kitchen** (`CAT-04`) | 43,967 | 17.52% | 14.29% | 42.86% | 236 | \$5,122,160.67 | \$1,452,017.57 | 39.56% |
| **Accessories** (`CAT-05`) | 38,459 | 21.99% | 20.00% | 60.00% | 197 | \$2,747,595.13 | \$1,091,956.10 | 65.95% |
| **Beauty & Personal Care** (`CAT-03`) | 38,566 | 13.44% | 11.11% | 33.33% | 260 | \$2,144,450.29 | \$922,243.93 | 75.46% |

---

## Project Structure & Deliverables

- `mktkit/` — Modular Python analytics package (`config.py`, `generator.py`, `metrics.py`, `charts.py`, `pipeline.py`).
- `sql/marketplace_governance.sql` — DuckDB analytical SQL views for Buy-Box scoring, `PERCENTILE_CONT(0.50)` category peer-median wardrobing detection, and `Thu/Fri` event-window auditing.
- `powerquery/etl_marketplace.m` — Power Query M ingestion & type-shaping layer for all 5 Star Schema tables.
- `dax/measures_and_buybox.dax` — PL-300 DAX measures including `Composite Seller Health Index`, `Buy-Box Eligibility Status`, `Category Peer Median Return Rate`, and the **`Metric Switcher` Field Parameter** (`Gross GMV`, `Net Margin Post-Returns`, `Return-Adjusted ROI`).
- `powerbi/marketplace_powerbi_spec.md` — Full PL-300 data model, 4-page cockpit wireframe, and Row-Level Security (`RegionalCategoryManager`, `TrustAndSafetyAnalyst`) specification.
- `app.py` — Interactive Streamlit governance cockpit with Field Parameter switcher and live in-memory DuckDB SQL query tabs.
- `tests/test_marketplace_cockpit.py` — Automated pytest suite (`6 passed in 5.02s`) validating deterministic generation, Star Schema `1:*` integrity, exact Buy-Box formula/cutoffs, `3×` wardrobing logic, and Python-vs-DuckDB SQL parity.

---

## Quickstart

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 1. Generate 240K-row Star Schema, JSON snapshot, and publication PNG charts
python -m mktkit.pipeline

# 2. Run automated verification suite (including live DuckDB SQL parity)
pytest -v

# 3. Launch interactive Streamlit Buy-Box & Wardrobing Cockpit
streamlit run app.py
```
