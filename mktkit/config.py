"""Configuration constants and governance thresholds for Marketplace Cockpit."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = ROOT_DIR / "data" / "raw"
DATA_EXPORT_DIR = ROOT_DIR / "data" / "export"
IMAGES_DIR = ROOT_DIR / "images"
DOCS_DIR = ROOT_DIR / "docs"
ASSETS_DIR = ROOT_DIR / "assets"

SEED = 42
N_ORDERS = 240_000
N_SELLERS = 500
N_BUYERS = 28_000

DATE_START = "2025-01-01"
DATE_END = "2026-06-30"

# Buy-Box Composite Seller Health Index (0-100)
WEIGHT_ON_TIME_DISPATCH = 0.40
WEIGHT_DEFECT_RETURN = 0.35
WEIGHT_REVIEW_RATING = 0.25

BUYBOX_ELIGIBLE_MIN = 75.0
BUYBOX_WATCHLIST_MIN = 60.0

# Wardrobing / Serial-Returner detection threshold
WARDROBING_PEER_MULTIPLIER = 3.0
MIN_BUYER_ORDERS_FOR_PEER = 3

# Seller & Buyer cohort assumptions for synthetic ledger generation
REGIONS = ["North America - East", "North America - West", "North America - Central", "North America - South"]

CATEGORIES = [
    {
        "category_id": "CAT-01",
        "category_name": "Apparel & Footwear",
        "order_share": 0.30,
        "avg_price": 68.0,
        "price_std": 24.0,
        "gross_margin_pct": 0.44,
        "base_return_rate": 0.14,
        "rev_log_cost_per_return": 9.50,
        "refurb_loss_pct": 0.30,
    },
    {
        "category_id": "CAT-02",
        "category_name": "Electronics",
        "order_share": 0.20,
        "avg_price": 195.0,
        "price_std": 65.0,
        "gross_margin_pct": 0.28,
        "base_return_rate": 0.09,
        "rev_log_cost_per_return": 16.00,
        "refurb_loss_pct": 0.36,
    },
    {
        "category_id": "CAT-03",
        "category_name": "Beauty & Personal Care",
        "order_share": 0.16,
        "avg_price": 42.0,
        "price_std": 14.0,
        "gross_margin_pct": 0.52,
        "base_return_rate": 0.06,
        "rev_log_cost_per_return": 6.50,
        "refurb_loss_pct": 0.62,
    },
    {
        "category_id": "CAT-04",
        "category_name": "Home & Kitchen",
        "order_share": 0.18,
        "avg_price": 88.0,
        "price_std": 32.0,
        "gross_margin_pct": 0.36,
        "base_return_rate": 0.08,
        "rev_log_cost_per_return": 12.50,
        "refurb_loss_pct": 0.32,
    },
    {
        "category_id": "CAT-05",
        "category_name": "Accessories",
        "order_share": 0.16,
        "avg_price": 54.0,
        "price_std": 19.0,
        "gross_margin_pct": 0.48,
        "base_return_rate": 0.12,
        "rev_log_cost_per_return": 7.00,
        "refurb_loss_pct": 0.28,
    },
]

CATEGORY_LOOKUP = {c["category_id"]: c for c in CATEGORIES}
CATEGORY_NAME_LOOKUP = {c["category_name"]: c for c in CATEGORIES}
