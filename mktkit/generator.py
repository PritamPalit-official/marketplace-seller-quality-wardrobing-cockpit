"""Deterministic marketplace order & return ledger generator / raw CSV loader."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

from mktkit.config import (
    CATEGORIES,
    CATEGORY_LOOKUP,
    DATA_RAW_DIR,
    DATE_END,
    DATE_START,
    N_BUYERS,
    N_ORDERS,
    N_SELLERS,
    REGIONS,
    SEED,
)

REQUIRED_RAW_COLUMNS = {
    "order_id",
    "order_date",
    "seller_id",
    "seller_name",
    "seller_region",
    "buyer_id",
    "buyer_region",
    "category_id",
    "category_name",
    "quantity",
    "unit_price",
    "gross_gmv",
    "cogs_and_outbound",
    "net_margin_pre_returns",
    "is_on_time_dispatch",
    "is_defective",
    "is_returned",
    "return_reason",
    "return_condition",
    "days_to_return",
    "is_post_event_return",
    "reverse_logistics_cost",
    "refurbishment_loss",
    "net_margin_post_returns",
    "verified_review_rating",
}


def load_or_generate_orders(
    raw_dir: Path | None = None,
    seed: int = SEED,
    n_orders: int = N_ORDERS,
    n_sellers: int = N_SELLERS,
    n_buyers: int = N_BUYERS,
) -> tuple[pd.DataFrame, str]:
    """Load raw CSV from data/raw/ if present, otherwise generate deterministic ledger."""
    target_dir = raw_dir if raw_dir is not None else DATA_RAW_DIR
    if target_dir.exists():
        csv_files = sorted(target_dir.glob("*.csv"))
        if csv_files:
            df = pd.read_csv(csv_files[0])
            missing = REQUIRED_RAW_COLUMNS - set(df.columns)
            if missing:
                raise ValueError(
                    f"Raw CSV {csv_files[0].name} missing required columns: {sorted(missing)}"
                )
            df["order_date"] = pd.to_datetime(df["order_date"])
            if "date_key" not in df.columns:
                df["date_key"] = df["order_date"].dt.strftime("%Y%m%d").astype(int)
            return df, f"loaded:{csv_files[0].name}"

    df = generate_marketplace_orders(
        seed=seed,
        n_orders=n_orders,
        n_sellers=n_sellers,
        n_buyers=n_buyers,
    )
    return df, "generated_synthetic"


def generate_marketplace_orders(
    seed: int = SEED,
    n_orders: int = N_ORDERS,
    n_sellers: int = N_SELLERS,
    n_buyers: int = N_BUYERS,
) -> pd.DataFrame:
    """Deterministically generate 240,000 marketplace order/return ledger rows."""
    rng = np.random.default_rng(seed)

    # 1. Build 500 sellers with realistic quality cohorts
    seller_ids = np.array([f"SLR-{i:04d}" for i in range(1, n_sellers + 1)])
    seller_prefixes = [
        "Apex", "Vertex", "Loom", "Nova", "Crest", "Harbor", "Pulse", "Summit",
        "Atlas", "Aura", "Prism", "Beacon", "Vanguard", "Meridian", "Cobalt", "Zenith",
    ]
    seller_suffixes = [
        "Goods", "Retail", "Direct", "Supply", "Brands", "Studio", "Co", "Trading",
        "Collective", "Merchants", "Outlet", "Exchange",
    ]
    seller_names = np.array([
        f"{seller_prefixes[i % len(seller_prefixes)]} "
        f"{seller_suffixes[(i // len(seller_prefixes)) % len(seller_suffixes)]} #{i + 1:03d}"
        for i in range(n_sellers)
    ])
    seller_regions = rng.choice(REGIONS, size=n_sellers)

    # Cohort mix: 64% Premier/Compliant, 22% Watchlist, 14% Suspended-risk
    seller_archetypes = rng.choice(
        ["compliant", "watchlist", "suspended"],
        size=n_sellers,
        p=[0.64, 0.22, 0.14],
    )
    seller_otd_prob = np.empty(n_sellers)
    seller_defect_prob = np.empty(n_sellers)
    seller_rating_mean = np.empty(n_sellers)

    comp_mask = seller_archetypes == "compliant"
    watch_mask = seller_archetypes == "watchlist"
    susp_mask = seller_archetypes == "suspended"

    seller_otd_prob[comp_mask] = rng.uniform(0.90, 0.99, comp_mask.sum())
    seller_defect_prob[comp_mask] = rng.uniform(0.01, 0.04, comp_mask.sum())
    seller_rating_mean[comp_mask] = rng.uniform(4.25, 4.92, comp_mask.sum())

    seller_otd_prob[watch_mask] = rng.uniform(0.64, 0.76, watch_mask.sum())
    seller_defect_prob[watch_mask] = rng.uniform(0.11, 0.18, watch_mask.sum())
    seller_rating_mean[watch_mask] = rng.uniform(3.25, 3.80, watch_mask.sum())

    seller_otd_prob[susp_mask] = rng.uniform(0.35, 0.56, susp_mask.sum())
    seller_defect_prob[susp_mask] = rng.uniform(0.24, 0.42, susp_mask.sum())
    seller_rating_mean[susp_mask] = rng.uniform(1.85, 2.85, susp_mask.sum())

    cat_ids = np.array([c["category_id"] for c in CATEGORIES])
    cat_shares = np.array([c["order_share"] for c in CATEGORIES])
    seller_primary_cat_idx = rng.choice(len(CATEGORIES), size=n_sellers, p=cat_shares)

    # 2. Build 28,000 buyers with injected wardrobing / serial-returner cohort
    buyer_ids = np.array([f"BYR-{i:05d}" for i in range(1, n_buyers + 1)])
    buyer_regions = rng.choice(REGIONS, size=n_buyers)
    buyer_primary_cat_idx = rng.choice(len(CATEGORIES), size=n_buyers, p=cat_shares)

    # ~4.8% wardrobing / serial-returners (elevated in Apparel, Accessories, Electronics)
    wardrobe_probs = np.where(
        np.isin(buyer_primary_cat_idx, [0, 4, 1]),
        0.062,
        0.018,
    )
    is_wardrober_buyer = rng.random(n_buyers) < wardrobe_probs

    buyer_base_cat_rate = np.array(
        [CATEGORIES[idx]["base_return_rate"] for idx in buyer_primary_cat_idx]
    )
    buyer_return_propensity = np.where(
        is_wardrober_buyer,
        rng.uniform(0.52, 0.78, n_buyers),
        np.clip(buyer_base_cat_rate * rng.uniform(0.65, 1.35, n_buyers), 0.02, 0.24),
    )

    # 3. Allocate exact n_orders across 28,000 buyers (min 4 orders/buyer for clean peer medians)
    min_orders_per_buyer = 4
    base_alloc = np.full(n_buyers, min_orders_per_buyer, dtype=np.int64)
    remaining_orders = n_orders - int(base_alloc.sum())
    if remaining_orders < 0:
        raise ValueError("n_orders too small for minimum orders per buyer")
    buyer_weights = rng.dirichlet(np.full(n_buyers, 2.2))
    extra_alloc = rng.multinomial(remaining_orders, buyer_weights)
    orders_per_buyer = base_alloc + extra_alloc

    buyer_order_idx = np.repeat(np.arange(n_buyers), orders_per_buyer)
    rng.shuffle(buyer_order_idx)

    # Assign category per order (82% buyer's primary category so peer medians stay sharp)
    same_cat_mask = rng.random(n_orders) < 0.82
    random_cat_idx = rng.choice(len(CATEGORIES), size=n_orders, p=cat_shares)
    order_cat_idx = np.where(
        same_cat_mask,
        buyer_primary_cat_idx[buyer_order_idx],
        random_cat_idx,
    )

    # Assign seller per order matching category where possible (with mild volume skew)
    seller_weights = rng.dirichlet(np.full(n_sellers, 1.8))
    sellers_by_cat = [np.where(seller_primary_cat_idx == c_i)[0] for c_i in range(len(CATEGORIES))]
    order_seller_idx = np.empty(n_orders, dtype=np.int64)
    for c_i in range(len(CATEGORIES)):
        c_mask = order_cat_idx == c_i
        c_count = int(c_mask.sum())
        pool = sellers_by_cat[c_i]
        p = seller_weights[pool]
        p = p / p.sum()
        order_seller_idx[c_mask] = rng.choice(pool, size=c_count, p=p)

    # 4. Dates (Thursday/Friday surge for wardrobing orders)
    date_range = pd.date_range(DATE_START, DATE_END, freq="D")
    n_days = len(date_range)
    thu_fri_days = np.where(np.isin(date_range.dayofweek, [3, 4]))[0]
    order_is_wardrober = is_wardrober_buyer[buyer_order_idx]

    day_indices = rng.integers(0, n_days, size=n_orders)
    surge_mask = order_is_wardrober & (rng.random(n_orders) < 0.65)
    day_indices[surge_mask] = rng.choice(thu_fri_days, size=int(surge_mask.sum()))
    order_dates = date_range[day_indices]
    date_keys = order_dates.strftime("%Y%m%d").astype(int)

    # 5. Pricing & Unit Economics
    cat_avg_price = np.array([c["avg_price"] for c in CATEGORIES])[order_cat_idx]
    cat_price_std = np.array([c["price_std"] for c in CATEGORIES])[order_cat_idx]
    cat_margin_pct = np.array([c["gross_margin_pct"] for c in CATEGORIES])[order_cat_idx]
    cat_rev_log = np.array([c["rev_log_cost_per_return"] for c in CATEGORIES])[order_cat_idx]
    cat_refurb_pct = np.array([c["refurb_loss_pct"] for c in CATEGORIES])[order_cat_idx]

    quantities = rng.choice([1, 2, 3], size=n_orders, p=[0.74, 0.20, 0.06])
    unit_prices = np.round(
        np.clip(rng.normal(cat_avg_price, cat_price_std), 12.0, 950.0),
        2,
    )
    gross_gmv = np.round(unit_prices * quantities, 2)
    cogs_and_outbound = np.round(gross_gmv * (1.0 - cat_margin_pct), 2)
    net_margin_pre_returns = np.round(gross_gmv - cogs_and_outbound, 2)

    # 6. Fulfillment SLA & Defects
    promised_dispatch = np.full(n_orders, 2, dtype=np.int64)
    otd_probs = seller_otd_prob[order_seller_idx]
    is_on_time_dispatch = (rng.random(n_orders) < otd_probs).astype(np.int64)
    actual_dispatch = np.where(
        is_on_time_dispatch == 1,
        rng.choice([1, 2], size=n_orders, p=[0.65, 0.35]),
        rng.choice([3, 4, 5, 6, 7], size=n_orders, p=[0.32, 0.28, 0.20, 0.12, 0.08]),
    )

    defect_probs = seller_defect_prob[order_seller_idx]
    is_defective = (rng.random(n_orders) < defect_probs).astype(np.int64)

    # 7. Returns & Wardrobing Post-Event Behavior
    buyer_ret_probs = buyer_return_propensity[buyer_order_idx]
    # Defective items have a very high return probability (82%)
    effective_return_prob = np.where(
        is_defective == 1,
        np.maximum(buyer_ret_probs, 0.82),
        buyer_ret_probs,
    )
    is_returned = (rng.random(n_orders) < effective_return_prob).astype(np.int64)

    # Return reasons, conditions & post-event tagging
    return_reason = np.full(n_orders, "Not Returned", dtype=object)
    return_condition = np.full(n_orders, "N/A", dtype=object)
    days_to_return = np.zeros(n_orders, dtype=np.int64)
    is_post_event_return = np.zeros(n_orders, dtype=np.int64)

    ret_mask = is_returned == 1
    ret_def_mask = ret_mask & (is_defective == 1)
    ret_ward_mask = ret_mask & (is_defective == 0) & order_is_wardrober
    ret_norm_mask = ret_mask & (is_defective == 0) & (~order_is_wardrober)

    # Defective returns
    n_ret_def = int(ret_def_mask.sum())
    return_reason[ret_def_mask] = rng.choice(
        ["Defective / Damaged on Arrival", "Wrong Item / Missing Parts"],
        size=n_ret_def,
        p=[0.72, 0.28],
    )
    return_condition[ret_def_mask] = rng.choice(
        ["Damaged / Unsellable", "Refurbish Needed"],
        size=n_ret_def,
        p=[0.58, 0.42],
    )
    days_to_return[ret_def_mask] = rng.integers(1, 10, size=n_ret_def)

    # Wardrobing returns (heavy 4-14 day post-event returns, tags detached / minor wear)
    n_ret_ward = int(ret_ward_mask.sum())
    post_event_ward = rng.random(n_ret_ward) < 0.78
    is_post_event_return[ret_ward_mask] = post_event_ward.astype(np.int64)
    return_reason[ret_ward_mask] = np.where(
        post_event_ward,
        rng.choice(
            ["Size/Fit Mismatch (Post-Event)", "Event Passed / No Longer Needed"],
            size=n_ret_ward,
            p=[0.54, 0.46],
        ),
        "Changed Mind",
    )
    return_condition[ret_ward_mask] = np.where(
        post_event_ward,
        rng.choice(
            ["Opened / Minor Wear", "Missing Tags / Repack Needed", "Damaged / Unsellable"],
            size=n_ret_ward,
            p=[0.50, 0.35, 0.15],
        ),
        "Refurbish Needed",
    )
    days_to_return[ret_ward_mask] = np.where(
        post_event_ward,
        rng.integers(4, 15, size=n_ret_ward),
        rng.integers(2, 18, size=n_ret_ward),
    )

    # Normal returns
    n_ret_norm = int(ret_norm_mask.sum())
    post_event_norm = rng.random(n_ret_norm) < 0.14
    is_post_event_return[ret_norm_mask] = post_event_norm.astype(np.int64)
    return_reason[ret_norm_mask] = rng.choice(
        ["Size/Fit Mismatch", "Changed Mind", "Better Price Found", "Description Mismatch"],
        size=n_ret_norm,
        p=[0.42, 0.28, 0.15, 0.15],
    )
    return_condition[ret_norm_mask] = rng.choice(
        ["New / Unopened", "Refurbish Needed", "Missing Tags / Repack Needed"],
        size=n_ret_norm,
        p=[0.60, 0.28, 0.12],
    )
    days_to_return[ret_norm_mask] = rng.integers(2, 22, size=n_ret_norm)

    # 8. Reverse Logistics & Refurbishment Losses
    cond_mult = np.zeros(n_orders, dtype=np.float64)
    cond_mult[return_condition == "New / Unopened"] = 0.25
    cond_mult[return_condition == "Refurbish Needed"] = 0.85
    cond_mult[return_condition == "Missing Tags / Repack Needed"] = 1.05
    cond_mult[return_condition == "Opened / Minor Wear"] = 1.35
    cond_mult[return_condition == "Damaged / Unsellable"] = 1.85

    reverse_logistics_cost = np.where(
        ret_mask,
        np.round(cat_rev_log * rng.uniform(0.90, 1.15, size=n_orders), 2),
        0.0,
    )
    refurbishment_loss = np.where(
        ret_mask,
        np.round(np.minimum(gross_gmv * 0.90, gross_gmv * cat_refurb_pct * cond_mult), 2),
        0.0,
    )
    net_margin_post_returns = np.round(
        net_margin_pre_returns - reverse_logistics_cost - refurbishment_loss,
        2,
    )

    # 9. Verified Review Ratings (1.0 - 5.0)
    base_ratings = seller_rating_mean[order_seller_idx]
    rating_penalty = (
        np.where(is_on_time_dispatch == 0, -0.55, 0.0)
        + np.where(is_defective == 1, -1.10, 0.0)
    )
    verified_review_rating = np.round(
        np.clip(rng.normal(base_ratings + rating_penalty, 0.35), 1.0, 5.0),
        2,
    )

    order_ids = np.array([f"ORD-{i:07d}" for i in range(1, n_orders + 1)])
    cat_names = np.array([CATEGORY_LOOKUP[cid]["category_name"] for cid in cat_ids[order_cat_idx]])

    df = pd.DataFrame(
        {
            "order_id": order_ids,
            "order_date": order_dates,
            "date_key": date_keys,
            "seller_id": seller_ids[order_seller_idx],
            "seller_name": seller_names[order_seller_idx],
            "seller_region": seller_regions[order_seller_idx],
            "buyer_id": buyer_ids[buyer_order_idx],
            "buyer_region": buyer_regions[buyer_order_idx],
            "category_id": cat_ids[order_cat_idx],
            "category_name": cat_names,
            "quantity": quantities,
            "unit_price": unit_prices,
            "gross_gmv": gross_gmv,
            "cogs_and_outbound": cogs_and_outbound,
            "net_margin_pre_returns": net_margin_pre_returns,
            "promised_dispatch_days": promised_dispatch,
            "actual_dispatch_days": actual_dispatch,
            "is_on_time_dispatch": is_on_time_dispatch,
            "is_defective": is_defective,
            "is_returned": is_returned,
            "is_defect_or_return": np.maximum(is_defective, is_returned),
            "return_reason": return_reason,
            "return_condition": return_condition,
            "days_to_return": days_to_return,
            "is_post_event_return": is_post_event_return,
            "reverse_logistics_cost": reverse_logistics_cost,
            "refurbishment_loss": refurbishment_loss,
            "net_margin_post_returns": net_margin_post_returns,
            "verified_review_rating": verified_review_rating,
        }
    )
    return df
