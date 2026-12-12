"""Star schema builder, Seller Health Index, Buy-Box Eligibility & Wardrobing metrics."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd

from mktkit.config import (
    BUYBOX_ELIGIBLE_MIN,
    BUYBOX_WATCHLIST_MIN,
    CATEGORY_LOOKUP,
    MIN_BUYER_ORDERS_FOR_PEER,
    WARDROBING_PEER_MULTIPLIER,
    WEIGHT_DEFECT_RETURN,
    WEIGHT_ON_TIME_DISPATCH,
    WEIGHT_REVIEW_RATING,
)


@dataclass
class MarketplaceStarSchema:
    fact_orders: pd.DataFrame
    dim_seller: pd.DataFrame
    dim_buyer: pd.DataFrame
    dim_category: pd.DataFrame
    dim_date: pd.DataFrame


def classify_buybox_status(score: float) -> str:
    """Enforce Buy-Box Eligibility governance tiers."""
    if score >= BUYBOX_ELIGIBLE_MIN:
        return "Eligible"
    if score >= BUYBOX_WATCHLIST_MIN:
        return "Watchlist"
    return "Buy-Box Suspended"


def build_star_schema(raw_df: pd.DataFrame) -> MarketplaceStarSchema:
    """Transform order/return ledger into 1:* Star Schema with governance KPIs."""
    df = raw_df.copy()
    df["order_date"] = pd.to_datetime(df["order_date"])
    if "date_key" not in df.columns:
        df["date_key"] = df["order_date"].dt.strftime("%Y%m%d").astype(int)
    if "is_defect_or_return" not in df.columns:
        df["is_defect_or_return"] = np.maximum(
            df["is_defective"].astype(int), df["is_returned"].astype(int)
        )

    # 1. DimDate
    unique_dates = pd.Series(df["order_date"].dt.normalize().unique()).sort_values()
    dim_date = pd.DataFrame({"date": unique_dates})
    dim_date["date_key"] = dim_date["date"].dt.strftime("%Y%m%d").astype(int)
    dim_date["year"] = dim_date["date"].dt.year
    dim_date["quarter"] = "Q" + dim_date["date"].dt.quarter.astype(str)
    dim_date["month"] = dim_date["date"].dt.month
    dim_date["month_name"] = dim_date["date"].dt.strftime("%b")
    dim_date["year_month"] = dim_date["date"].dt.strftime("%Y-%m")
    dim_date["day_of_week"] = dim_date["date"].dt.day_name()
    dim_date["is_weekend"] = dim_date["date"].dt.dayofweek.isin([5, 6]).astype(int)
    dim_date["is_thu_fri_event_window"] = dim_date["date"].dt.dayofweek.isin([3, 4]).astype(int)
    dim_date = dim_date[
        [
            "date_key",
            "date",
            "year",
            "quarter",
            "month",
            "month_name",
            "year_month",
            "day_of_week",
            "is_weekend",
            "is_thu_fri_event_window",
        ]
    ].reset_index(drop=True)

    # 2. DimSeller & Composite Seller Health Index (0-100)
    seller_primary_cat = (
        df.groupby(["seller_id", "category_id"])["order_id"]
        .count()
        .reset_index()
        .sort_values(["seller_id", "order_id", "category_id"], ascending=[True, False, True])
        .drop_duplicates("seller_id")
        .rename(columns={"category_id": "primary_category_id"})[
            ["seller_id", "primary_category_id"]
        ]
    )

    seller_agg = (
        df.groupby(["seller_id", "seller_name", "seller_region"], as_index=False)
        .agg(
            total_orders=("order_id", "count"),
            on_time_orders=("is_on_time_dispatch", "sum"),
            defective_orders=("is_defective", "sum"),
            returned_orders=("is_returned", "sum"),
            defect_or_return_orders=("is_defect_or_return", "sum"),
            avg_review_rating=("verified_review_rating", "mean"),
            gross_gmv=("gross_gmv", "sum"),
            cogs_and_outbound=("cogs_and_outbound", "sum"),
            net_margin_pre_returns=("net_margin_pre_returns", "sum"),
            reverse_logistics_cost=("reverse_logistics_cost", "sum"),
            refurbishment_loss=("refurbishment_loss", "sum"),
            net_margin_post_returns=("net_margin_post_returns", "sum"),
        )
    )
    seller_agg = seller_agg.merge(seller_primary_cat, on="seller_id", how="left")

    on_time_pct = (seller_agg["on_time_orders"] / seller_agg["total_orders"]) * 100.0
    defect_return_pct = (
        seller_agg["defect_or_return_orders"] / seller_agg["total_orders"]
    ) * 100.0
    inverted_defect_return_pct = np.maximum(0.0, 100.0 - defect_return_pct)
    review_rating_scaled_100 = (seller_agg["avg_review_rating"] / 5.0) * 100.0

    seller_health_index = (
        WEIGHT_ON_TIME_DISPATCH * on_time_pct
        + WEIGHT_DEFECT_RETURN * inverted_defect_return_pct
        + WEIGHT_REVIEW_RATING * review_rating_scaled_100
    )

    seller_agg["on_time_dispatch_pct"] = np.round(on_time_pct, 2)
    seller_agg["defect_return_rate_pct"] = np.round(defect_return_pct, 2)
    seller_agg["inverted_defect_return_score"] = np.round(inverted_defect_return_pct, 2)
    seller_agg["avg_review_rating"] = np.round(seller_agg["avg_review_rating"], 2)
    seller_agg["review_rating_scaled_100"] = np.round(review_rating_scaled_100, 2)
    seller_agg["seller_health_index"] = np.round(seller_health_index, 2)
    seller_agg["buybox_status"] = seller_agg["seller_health_index"].apply(classify_buybox_status)

    total_cost_seller = (
        seller_agg["cogs_and_outbound"]
        + seller_agg["reverse_logistics_cost"]
        + seller_agg["refurbishment_loss"]
    )
    seller_agg["return_adjusted_roi_pct"] = np.round(
        np.where(
            total_cost_seller > 0,
            (seller_agg["net_margin_post_returns"] / total_cost_seller) * 100.0,
            0.0,
        ),
        2,
    )
    for col in [
        "gross_gmv",
        "cogs_and_outbound",
        "net_margin_pre_returns",
        "reverse_logistics_cost",
        "refurbishment_loss",
        "net_margin_post_returns",
    ]:
        seller_agg[col] = np.round(seller_agg[col], 2)

    dim_seller = seller_agg.sort_values("seller_id").reset_index(drop=True)

    # 3. DimBuyer & Category Peer Median Wardrobing Detection
    buyer_primary_cat = (
        df.groupby(["buyer_id", "category_id"])["order_id"]
        .count()
        .reset_index()
        .sort_values(["buyer_id", "order_id", "category_id"], ascending=[True, False, True])
        .drop_duplicates("buyer_id")
        .rename(columns={"category_id": "primary_category_id"})[
            ["buyer_id", "primary_category_id"]
        ]
    )

    buyer_agg = (
        df.groupby(["buyer_id", "buyer_region"], as_index=False)
        .agg(
            total_orders=("order_id", "count"),
            returned_orders=("is_returned", "sum"),
            post_event_returns=("is_post_event_return", "sum"),
            gross_gmv=("gross_gmv", "sum"),
            cogs_and_outbound=("cogs_and_outbound", "sum"),
            net_margin_pre_returns=("net_margin_pre_returns", "sum"),
            reverse_logistics_cost=("reverse_logistics_cost", "sum"),
            refurbishment_loss=("refurbishment_loss", "sum"),
            net_margin_post_returns=("net_margin_post_returns", "sum"),
        )
    )
    buyer_agg = buyer_agg.merge(buyer_primary_cat, on="buyer_id", how="left")
    buyer_agg["buyer_return_rate"] = buyer_agg["returned_orders"] / buyer_agg["total_orders"]
    buyer_agg["buyer_return_rate_pct"] = np.round(buyer_agg["buyer_return_rate"] * 100.0, 2)
    buyer_agg["post_event_return_share_pct"] = np.round(
        np.where(
            buyer_agg["returned_orders"] > 0,
            (buyer_agg["post_event_returns"] / buyer_agg["returned_orders"]) * 100.0,
            0.0,
        ),
        2,
    )

    # Category peer median return rate across eligible peer buyers
    peer_eligible = buyer_agg[buyer_agg["total_orders"] >= MIN_BUYER_ORDERS_FOR_PEER]
    if peer_eligible.empty:
        peer_eligible = buyer_agg
    cat_peer_median = (
        peer_eligible.groupby("primary_category_id")["buyer_return_rate"]
        .median()
        .reset_index()
        .rename(columns={"buyer_return_rate": "category_peer_median_return_rate"})
    )
    # Fallback if any category lacks peer-eligible buyers
    all_cat_ids = pd.DataFrame({"primary_category_id": sorted(df["category_id"].unique())})
    cat_peer_median = all_cat_ids.merge(cat_peer_median, on="primary_category_id", how="left")
    cat_peer_median["category_peer_median_return_rate"] = cat_peer_median[
        "category_peer_median_return_rate"
    ].fillna(buyer_agg["buyer_return_rate"].median())

    buyer_agg = buyer_agg.merge(cat_peer_median, on="primary_category_id", how="left")
    buyer_agg["wardrobing_peer_multiplier"] = np.round(
        np.where(
            buyer_agg["category_peer_median_return_rate"] > 0,
            buyer_agg["buyer_return_rate"] / buyer_agg["category_peer_median_return_rate"],
            0.0,
        ),
        2,
    )
    buyer_agg["category_peer_median_return_rate_pct"] = np.round(
        buyer_agg["category_peer_median_return_rate"] * 100.0, 2
    )
    buyer_agg["is_wardrobing_account"] = (
        (buyer_agg["category_peer_median_return_rate"] > 0)
        & (
            buyer_agg["buyer_return_rate"]
            > WARDROBING_PEER_MULTIPLIER * buyer_agg["category_peer_median_return_rate"]
        )
    ).astype(int)
    buyer_agg["total_return_loss"] = np.round(
        buyer_agg["reverse_logistics_cost"] + buyer_agg["refurbishment_loss"], 2
    )
    for col in [
        "gross_gmv",
        "cogs_and_outbound",
        "net_margin_pre_returns",
        "reverse_logistics_cost",
        "refurbishment_loss",
        "net_margin_post_returns",
    ]:
        buyer_agg[col] = np.round(buyer_agg[col], 2)

    dim_buyer = buyer_agg.sort_values("buyer_id").reset_index(drop=True)

    # 4. DimCategory
    cat_agg = (
        df.groupby(["category_id", "category_name"], as_index=False)
        .agg(
            total_orders=("order_id", "count"),
            returned_orders=("is_returned", "sum"),
            defective_orders=("is_defective", "sum"),
            post_event_returns=("is_post_event_return", "sum"),
            gross_gmv=("gross_gmv", "sum"),
            cogs_and_outbound=("cogs_and_outbound", "sum"),
            net_margin_pre_returns=("net_margin_pre_returns", "sum"),
            reverse_logistics_cost=("reverse_logistics_cost", "sum"),
            refurbishment_loss=("refurbishment_loss", "sum"),
            net_margin_post_returns=("net_margin_post_returns", "sum"),
        )
    )
    cat_agg = cat_agg.merge(
        cat_peer_median.rename(columns={"primary_category_id": "category_id"}),
        on="category_id",
        how="left",
    )
    ward_by_cat = (
        dim_buyer.groupby("primary_category_id")["is_wardrobing_account"]
        .sum()
        .reset_index()
        .rename(
            columns={
                "primary_category_id": "category_id",
                "is_wardrobing_account": "wardrobing_accounts_count",
            }
        )
    )
    cat_agg = cat_agg.merge(ward_by_cat, on="category_id", how="left")
    cat_agg["wardrobing_accounts_count"] = cat_agg["wardrobing_accounts_count"].fillna(0).astype(int)
    cat_agg["category_return_rate_pct"] = np.round(
        (cat_agg["returned_orders"] / cat_agg["total_orders"]) * 100.0, 2
    )
    cat_agg["category_peer_median_return_rate_pct"] = np.round(
        cat_agg["category_peer_median_return_rate"] * 100.0, 2
    )
    cat_agg["wardrobing_threshold_rate_pct"] = np.round(
        cat_agg["category_peer_median_return_rate"] * WARDROBING_PEER_MULTIPLIER * 100.0, 2
    )
    cat_agg["target_rev_log_cost"] = cat_agg["category_id"].map(
        lambda cid: CATEGORY_LOOKUP.get(cid, {}).get("rev_log_cost_per_return", 0.0)
    )
    total_cost_cat = (
        cat_agg["cogs_and_outbound"]
        + cat_agg["reverse_logistics_cost"]
        + cat_agg["refurbishment_loss"]
    )
    cat_agg["return_adjusted_roi_pct"] = np.round(
        np.where(
            total_cost_cat > 0,
            (cat_agg["net_margin_post_returns"] / total_cost_cat) * 100.0,
            0.0,
        ),
        2,
    )
    for col in [
        "gross_gmv",
        "cogs_and_outbound",
        "net_margin_pre_returns",
        "reverse_logistics_cost",
        "refurbishment_loss",
        "net_margin_post_returns",
    ]:
        cat_agg[col] = np.round(cat_agg[col], 2)

    dim_category = cat_agg.sort_values("category_id").reset_index(drop=True)

    # 5. FactMarketplaceOrders (lean star-schema fact table joined 1:* to dims)
    buyer_flags = dim_buyer[["buyer_id", "is_wardrobing_account"]]
    seller_flags = dim_seller[["seller_id", "buybox_status", "seller_health_index"]]

    fact_orders = df[
        [
            "order_id",
            "date_key",
            "order_date",
            "seller_id",
            "buyer_id",
            "category_id",
            "quantity",
            "unit_price",
            "gross_gmv",
            "cogs_and_outbound",
            "net_margin_pre_returns",
            "promised_dispatch_days",
            "actual_dispatch_days",
            "is_on_time_dispatch",
            "is_defective",
            "is_returned",
            "is_defect_or_return",
            "return_reason",
            "return_condition",
            "days_to_return",
            "is_post_event_return",
            "reverse_logistics_cost",
            "refurbishment_loss",
            "net_margin_post_returns",
            "verified_review_rating",
        ]
    ].copy()
    fact_orders = fact_orders.merge(buyer_flags, on="buyer_id", how="left")
    fact_orders = fact_orders.merge(seller_flags, on="seller_id", how="left")

    return MarketplaceStarSchema(
        fact_orders=fact_orders,
        dim_seller=dim_seller,
        dim_buyer=dim_buyer,
        dim_category=dim_category,
        dim_date=dim_date,
    )


def compute_readout_snapshot(schema: MarketplaceStarSchema, data_source: str) -> dict:
    """Compute verified JSON snapshot of all Marketplace Buy-Box and Wardrobing KPIs."""
    fact = schema.fact_orders
    sellers = schema.dim_seller
    buyers = schema.dim_buyer
    cats = schema.dim_category

    total_orders = int(len(fact))
    total_sellers = int(len(sellers))
    total_buyers = int(len(buyers))
    total_categories = int(len(cats))

    gross_gmv = round(float(fact["gross_gmv"].sum()), 2)
    returned_gmv = round(float(fact.loc[fact["is_returned"] == 1, "gross_gmv"].sum()), 2)
    cogs_and_outbound = round(float(fact["cogs_and_outbound"].sum()), 2)
    net_margin_pre = round(float(fact["net_margin_pre_returns"].sum()), 2)
    rev_log_cost = round(float(fact["reverse_logistics_cost"].sum()), 2)
    refurb_loss = round(float(fact["refurbishment_loss"].sum()), 2)
    total_return_drag = round(rev_log_cost + refurb_loss, 2)
    net_margin_post = round(float(fact["net_margin_post_returns"].sum()), 2)

    total_cost = cogs_and_outbound + total_return_drag
    return_adjusted_roi_pct = round((net_margin_post / total_cost) * 100.0, 2) if total_cost > 0 else 0.0
    pre_return_roi_pct = round((net_margin_pre / cogs_and_outbound) * 100.0, 2) if cogs_and_outbound > 0 else 0.0

    returned_orders = int(fact["is_returned"].sum())
    defective_orders = int(fact["is_defective"].sum())
    on_time_orders = int(fact["is_on_time_dispatch"].sum())
    post_event_returns = int(fact["is_post_event_return"].sum())

    overall_return_rate_pct = round((returned_orders / total_orders) * 100.0, 2)
    overall_defect_rate_pct = round((defective_orders / total_orders) * 100.0, 2)
    overall_otd_pct = round((on_time_orders / total_orders) * 100.0, 2)
    avg_review_rating = round(float(fact["verified_review_rating"].mean()), 2)

    # Buy-Box tiers
    status_counts = sellers["buybox_status"].value_counts().to_dict()
    eligible_sellers = int(status_counts.get("Eligible", 0))
    watchlist_sellers = int(status_counts.get("Watchlist", 0))
    suspended_sellers = int(status_counts.get("Buy-Box Suspended", 0))

    gmv_by_status = (
        sellers.groupby("buybox_status")["gross_gmv"].sum().round(2).to_dict()
    )
    avg_health_index = round(float(sellers["seller_health_index"].mean()), 2)

    # Wardrobing metrics
    ward_buyers = buyers[buyers["is_wardrobing_account"] == 1]
    ward_accounts_count = int(len(ward_buyers))
    ward_accounts_pct = round((ward_accounts_count / total_buyers) * 100.0, 2)
    ward_orders = fact[fact["is_wardrobing_account"] == 1]
    ward_orders_count = int(len(ward_orders))
    ward_returns_count = int(ward_orders["is_returned"].sum())
    ward_rev_log_loss = round(
        float(ward_orders["reverse_logistics_cost"].sum() + ward_orders["refurbishment_loss"].sum()),
        2,
    )
    ward_returned_gmv = round(
        float(ward_orders.loc[ward_orders["is_returned"] == 1, "gross_gmv"].sum()),
        2,
    )
    ward_net_margin_post = round(float(ward_orders["net_margin_post_returns"].sum()), 2)
    ward_avg_return_rate_pct = (
        round(float(ward_buyers["buyer_return_rate_pct"].mean()), 2) if ward_accounts_count > 0 else 0.0
    )
    normal_buyers = buyers[buyers["is_wardrobing_account"] == 0]
    normal_avg_return_rate_pct = (
        round(float(normal_buyers["buyer_return_rate_pct"].mean()), 2) if len(normal_buyers) > 0 else 0.0
    )

    category_breakdown = cats[
        [
            "category_id",
            "category_name",
            "total_orders",
            "returned_orders",
            "category_return_rate_pct",
            "category_peer_median_return_rate_pct",
            "wardrobing_threshold_rate_pct",
            "wardrobing_accounts_count",
            "gross_gmv",
            "net_margin_pre_returns",
            "reverse_logistics_cost",
            "refurbishment_loss",
            "net_margin_post_returns",
            "return_adjusted_roi_pct",
        ]
    ].to_dict(orient="records")

    return {
        "data_source": data_source,
        "dataset_scale": {
            "total_orders": total_orders,
            "total_sellers": total_sellers,
            "total_buyers": total_buyers,
            "total_categories": total_categories,
            "date_min": str(fact["order_date"].min().date()),
            "date_max": str(fact["order_date"].max().date()),
        },
        "unit_economics": {
            "gross_gmv": gross_gmv,
            "returned_gmv": returned_gmv,
            "cogs_and_outbound": cogs_and_outbound,
            "net_margin_pre_returns": net_margin_pre,
            "reverse_logistics_cost": rev_log_cost,
            "refurbishment_loss": refurb_loss,
            "total_return_drag": total_return_drag,
            "net_margin_post_returns": net_margin_post,
            "margin_erosion_pct": round((total_return_drag / net_margin_pre) * 100.0, 2)
            if net_margin_pre > 0
            else 0.0,
            "pre_return_roi_pct": pre_return_roi_pct,
            "return_adjusted_roi_pct": return_adjusted_roi_pct,
        },
        "operations_and_quality": {
            "returned_orders": returned_orders,
            "defective_orders": defective_orders,
            "on_time_orders": on_time_orders,
            "post_event_returns": post_event_returns,
            "overall_return_rate_pct": overall_return_rate_pct,
            "overall_defect_rate_pct": overall_defect_rate_pct,
            "overall_on_time_dispatch_pct": overall_otd_pct,
            "avg_review_rating": avg_review_rating,
        },
        "buybox_governance": {
            "avg_seller_health_index": avg_health_index,
            "eligible_sellers": eligible_sellers,
            "watchlist_sellers": watchlist_sellers,
            "suspended_sellers": suspended_sellers,
            "eligible_pct": round((eligible_sellers / total_sellers) * 100.0, 2),
            "watchlist_pct": round((watchlist_sellers / total_sellers) * 100.0, 2),
            "suspended_pct": round((suspended_sellers / total_sellers) * 100.0, 2),
            "eligible_gmv": round(float(gmv_by_status.get("Eligible", 0.0)), 2),
            "watchlist_gmv": round(float(gmv_by_status.get("Watchlist", 0.0)), 2),
            "suspended_gmv": round(float(gmv_by_status.get("Buy-Box Suspended", 0.0)), 2),
            "gmv_at_risk_watchlist_plus_suspended": round(
                float(gmv_by_status.get("Watchlist", 0.0))
                + float(gmv_by_status.get("Buy-Box Suspended", 0.0)),
                2,
            ),
        },
        "wardrobing_fraud": {
            "wardrobing_accounts_count": ward_accounts_count,
            "wardrobing_accounts_pct": ward_accounts_pct,
            "wardrobing_orders_count": ward_orders_count,
            "wardrobing_returns_count": ward_returns_count,
            "wardrobing_avg_return_rate_pct": ward_avg_return_rate_pct,
            "normal_avg_return_rate_pct": normal_avg_return_rate_pct,
            "wardrobing_returned_gmv": ward_returned_gmv,
            "wardrobing_reverse_logistics_and_refurb_loss": ward_rev_log_loss,
            "wardrobing_loss_share_pct": round((ward_rev_log_loss / total_return_drag) * 100.0, 2)
            if total_return_drag > 0
            else 0.0,
            "wardrobing_net_margin_post_returns": ward_net_margin_post,
        },
        "category_breakdown": category_breakdown,
    }
