"""Streamlit Executive Cockpit: Marketplace Seller Quality, Wardrobing & Buy-Box Governance."""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from mktkit.config import ASSETS_DIR, BUYBOX_ELIGIBLE_MIN, BUYBOX_WATCHLIST_MIN, DATA_EXPORT_DIR, DOCS_DIR, IMAGES_DIR
from mktkit.pipeline import run_pipeline

plt.rcParams["text.parse_math"] = False

st.set_page_config(
    page_title="Marketplace Buy-Box & Wardrobing Cockpit",
    page_icon="🛡️",
    layout="wide",
)


@st.cache_data(show_spinner="Loading Marketplace Star Schema...")
def load_cockpit_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    required_files = [
        DATA_EXPORT_DIR / "dim_seller.csv",
        DATA_EXPORT_DIR / "dim_buyer.csv",
        DATA_EXPORT_DIR / "dim_category.csv",
        DATA_EXPORT_DIR / "dim_date.csv",
        DATA_EXPORT_DIR / "fact_marketplace_orders.csv",
        ASSETS_DIR / "readout_snapshot.json",
    ]
    if not all(p.exists() for p in required_files):
        run_pipeline()

    dim_seller = pd.read_csv(DATA_EXPORT_DIR / "dim_seller.csv")
    dim_buyer = pd.read_csv(DATA_EXPORT_DIR / "dim_buyer.csv")
    dim_category = pd.read_csv(DATA_EXPORT_DIR / "dim_category.csv")
    dim_date = pd.read_csv(DATA_EXPORT_DIR / "dim_date.csv")
    with open(ASSETS_DIR / "readout_snapshot.json", encoding="utf-8") as fh:
        snapshot = json.load(fh)
    return dim_seller, dim_buyer, dim_category, dim_date, snapshot


def run_duckdb_governance_summary() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Execute live DuckDB queries against the exported Star Schema CSVs."""
    con = duckdb.connect(database=":memory:")
    fact_path = str((DATA_EXPORT_DIR / "fact_marketplace_orders.csv").resolve()).replace("\\", "/")
    seller_path = str((DATA_EXPORT_DIR / "dim_seller.csv").resolve()).replace("\\", "/")
    buyer_path = str((DATA_EXPORT_DIR / "dim_buyer.csv").resolve()).replace("\\", "/")
    cat_path = str((DATA_EXPORT_DIR / "dim_category.csv").resolve()).replace("\\", "/")
    date_path = str((DATA_EXPORT_DIR / "dim_date.csv").resolve()).replace("\\", "/")

    con.execute(f"CREATE VIEW fact_marketplace_orders AS SELECT * FROM read_csv_auto('{fact_path}');")
    con.execute(f"CREATE VIEW dim_seller AS SELECT * FROM read_csv_auto('{seller_path}');")
    con.execute(f"CREATE VIEW dim_buyer AS SELECT * FROM read_csv_auto('{buyer_path}');")
    con.execute(f"CREATE VIEW dim_category AS SELECT * FROM read_csv_auto('{cat_path}');")
    con.execute(f"CREATE VIEW dim_date AS SELECT * FROM read_csv_auto('{date_path}');")

    buybox_summary = con.execute(
        """
        SELECT
            buybox_status,
            COUNT(*) AS seller_count,
            ROUND(AVG(seller_health_index), 2) AS avg_health_index,
            ROUND(SUM(gross_gmv), 2) AS gross_gmv,
            ROUND(SUM(net_margin_post_returns), 2) AS net_margin_post_returns
        FROM dim_seller
        GROUP BY 1
        ORDER BY CASE buybox_status WHEN 'Eligible' THEN 1 WHEN 'Watchlist' THEN 2 ELSE 3 END
        """
    ).df()

    event_window = con.execute(
        """
        SELECT
            CASE WHEN d.is_thu_fri_event_window = 1 THEN 'Thu/Fri Event Window' ELSE 'Sat-Wed Standard' END AS window_type,
            CASE WHEN f.is_wardrobing_account = 1 THEN 'Flagged Wardrober (>3x)' ELSE 'Normal Buyer' END AS buyer_cohort,
            COUNT(*) AS orders,
            SUM(f.is_returned) AS returned_orders,
            ROUND(AVG(f.is_returned) * 100.0, 2) AS return_rate_pct,
            ROUND(SUM(f.reverse_logistics_cost + f.refurbishment_loss), 2) AS return_drag_usd
        FROM fact_marketplace_orders f
        JOIN dim_date d ON f.date_key = d.date_key
        GROUP BY 1, 2
        ORDER BY 1 DESC, 2 DESC
        """
    ).df()

    return_reasons = con.execute(
        """
        SELECT
            return_reason,
            return_condition,
            COUNT(*) AS return_count,
            ROUND(SUM(reverse_logistics_cost + refurbishment_loss), 2) AS total_return_loss
        FROM fact_marketplace_orders
        WHERE is_returned = 1
        GROUP BY 1, 2
        ORDER BY total_return_loss DESC
        LIMIT 12
        """
    ).df()
    con.close()
    return buybox_summary, event_window, return_reasons


def main() -> None:
    dim_seller, dim_buyer, dim_category, dim_date, snapshot = load_cockpit_data()

    st.title("Marketplace Seller Quality, Wardrobing Return-Fraud & Buy-Box Cockpit")
    st.caption(
        "PL-300 Star Schema Governance | 240,000 Orders · 500 Sellers · 28,000 Buyers · "
        "Composite Seller Health Index (40% OTD / 35% Inv. Defect-Return / 25% Rating) & 3x Peer-Median Wardrobing"
    )

    # Sidebar Controls & Field Parameter Metric Switcher
    with st.sidebar:
        st.header("Cockpit Controls")
        metric_choice = st.radio(
            "Field Parameter Metric Switcher",
            options=["Gross GMV", "Net Margin Post-Returns", "Return-Adjusted ROI"],
            index=0,
            help="Mirrors the Power BI Field Parameter ('Metric Switcher') across Seller & Category visuals.",
        )

        cat_map = dict(zip(dim_category["category_id"], dim_category["category_name"]))
        selected_cats = st.multiselect(
            "Primary Category",
            options=dim_category["category_id"].tolist(),
            default=dim_category["category_id"].tolist(),
            format_func=lambda cid: f"{cid} — {cat_map.get(cid, cid)}",
        )
        selected_regions = st.multiselect(
            "Seller Region",
            options=sorted(dim_seller["seller_region"].unique().tolist()),
            default=sorted(dim_seller["seller_region"].unique().tolist()),
        )
        selected_tiers = st.multiselect(
            "Buy-Box Status",
            options=["Eligible", "Watchlist", "Buy-Box Suspended"],
            default=["Eligible", "Watchlist", "Buy-Box Suspended"],
        )
        min_health = st.slider("Min Seller Health Index", min_value=0.0, max_value=100.0, value=0.0, step=1.0)

    filtered_sellers = dim_seller[
        dim_seller["primary_category_id"].isin(selected_cats)
        & dim_seller["seller_region"].isin(selected_regions)
        & dim_seller["buybox_status"].isin(selected_tiers)
        & (dim_seller["seller_health_index"] >= min_health)
    ].copy()

    filtered_buyers = dim_buyer[
        dim_buyer["primary_category_id"].isin(selected_cats)
        & dim_buyer["buyer_region"].isin(selected_regions)
    ].copy()

    filtered_cats = dim_category[dim_category["category_id"].isin(selected_cats)].copy()

    # Executive KPI Strip
    ue = snapshot["unit_economics"]
    bb = snapshot["buybox_governance"]
    wf = snapshot["wardrobing_fraud"]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Gross GMV", f"${ue['gross_gmv']:,.0f}", f"Returned: ${ue['returned_gmv']:,.0f}")
    c2.metric(
        "Net Margin Post-Returns",
        f"${ue['net_margin_post_returns']:,.0f}",
        f"-{ue['margin_erosion_pct']}% return drag",
        delta_color="inverse",
    )
    c3.metric(
        "Return-Adjusted ROI",
        f"{ue['return_adjusted_roi_pct']:.2f}%",
        f"Pre-Return: {ue['pre_return_roi_pct']:.2f}%",
    )
    c4.metric(
        "Buy-Box Suspended + Watchlist",
        f"{bb['suspended_sellers'] + bb['watchlist_sellers']} / {snapshot['dataset_scale']['total_sellers']}",
        f"GMV at Risk: ${bb['gmv_at_risk_watchlist_plus_suspended']:,.0f}",
        delta_color="inverse",
    )
    c5.metric(
        "Wardrobing Accounts (>3x)",
        f"{wf['wardrobing_accounts_count']:,} ({wf['wardrobing_accounts_pct']}%)",
        f"Leakage: ${wf['wardrobing_reverse_logistics_and_refurb_loss']:,.0f}",
        delta_color="inverse",
    )

    st.divider()

    tab_buybox, tab_wardrobe, tab_margin, tab_sql, tab_schema = st.tabs(
        [
            "Buy-Box & Seller Quality",
            "Wardrobing Forensics (3x Peer)",
            "Unit Economics & Margin Bridge",
            "Live DuckDB SQL Governance",
            "Star Schema & Visual Assets",
        ]
    )

    metric_col_map = {
        "Gross GMV": "gross_gmv",
        "Net Margin Post-Returns": "net_margin_post_returns",
        "Return-Adjusted ROI": "return_adjusted_roi_pct",
    }
    selected_col = metric_col_map[metric_choice]
    is_pct_metric = metric_choice == "Return-Adjusted ROI"

    with tab_buybox:
        st.subheader(f"Seller Buy-Box Governance — Switched Metric: {metric_choice}")
        col_left, col_right = st.columns([1.25, 1.0])

        with col_left:
            fig, ax = plt.subplots(figsize=(8.0, 4.6))
            tier_colors = {"Eligible": "#059669", "Watchlist": "#D97706", "Buy-Box Suspended": "#DC2626"}
            for tier in ["Eligible", "Watchlist", "Buy-Box Suspended"]:
                sub = filtered_sellers[filtered_sellers["buybox_status"] == tier]
                if not sub.empty:
                    ax.scatter(
                        sub["on_time_dispatch_pct"],
                        sub["defect_return_rate_pct"],
                        c=tier_colors[tier],
                        s=np.clip(sub["gross_gmv"] / 700.0, 20, 120),
                        alpha=0.75,
                        edgecolors="white",
                        linewidth=0.5,
                        label=f"{tier} ({len(sub)})",
                    )
            ax.set_xlabel("On-Time Dispatch (%)")
            ax.set_ylabel("Defect & Return Rate (%)")
            ax.set_title("Seller SLA vs Defect/Return Rate (Filtered Cohort)")
            ax.grid(True, linestyle="--", alpha=0.35)
            ax.legend(loc="upper right", frameon=True)
            st.pyplot(fig, use_container_width=True)
            plt.close(fig)

        with col_right:
            fig, ax = plt.subplots(figsize=(6.8, 4.6))
            tier_order = ["Eligible", "Watchlist", "Buy-Box Suspended"]
            agg_fn = "mean" if is_pct_metric else "sum"
            tier_vals = [
                float(filtered_sellers.loc[filtered_sellers["buybox_status"] == t, selected_col].agg(agg_fn))
                if not filtered_sellers[filtered_sellers["buybox_status"] == t].empty
                else 0.0
                for t in tier_order
            ]
            bars = ax.barh(tier_order, tier_vals, color=[tier_colors[t] for t in tier_order], height=0.5)
            ax.invert_yaxis()
            max_v = max(tier_vals) if tier_vals and max(tier_vals) > 0 else 1.0
            ax.set_xlim(0, max_v * 1.32)
            ax.set_title(f"{metric_choice} by Buy-Box Tier")
            ax.grid(True, axis="x", linestyle="--", alpha=0.35)
            for bar, v in zip(bars, tier_vals):
                lbl = f"{v:.2f}%" if is_pct_metric else f"${v:,.0f}"
                ax.text(v + max_v * 0.02, bar.get_y() + bar.get_height() / 2, lbl, va="center", fontsize=9.5, fontweight="bold")
            st.pyplot(fig, use_container_width=True)
            plt.close(fig)

        st.markdown("**Seller Remediation & Buy-Box Scorecard (Sorted by Lowest Health Index)**")
        display_cols = [
            "seller_id", "seller_name", "seller_region", "primary_category_id",
            "total_orders", "on_time_dispatch_pct", "defect_return_rate_pct",
            "avg_review_rating", "seller_health_index", "buybox_status",
            "gross_gmv", "net_margin_post_returns", "return_adjusted_roi_pct",
        ]
        st.dataframe(
            filtered_sellers[display_cols].sort_values("seller_health_index").head(100),
            use_container_width=True,
            hide_index=True,
        )

    with tab_wardrobe:
        st.subheader("Wardrobing & Serial-Returner Detection (>3x Category Peer Median)")
        col_a, col_b = st.columns(2)
        with col_a:
            fig, ax = plt.subplots(figsize=(7.2, 4.4))
            x = np.arange(len(filtered_cats))
            w = 0.35
            ax.bar(x - w / 2, filtered_cats["category_peer_median_return_rate_pct"], width=w, label="Peer Median (%)", color="#64748B")
            ax.bar(x + w / 2, filtered_cats["wardrobing_threshold_rate_pct"], width=w, label="3x Wardrobing Cutoff (%)", color="#DC2626")
            ax.set_xticks(x)
            ax.set_xticklabels(filtered_cats["category_name"], rotation=15, ha="right", fontsize=8.8)
            ax.set_ylabel("Return Rate (%)")
            ax.set_title("Category Peer Median vs 3x Wardrobing Threshold")
            ax.grid(True, axis="y", linestyle="--", alpha=0.35)
            ax.legend()
            st.pyplot(fig, use_container_width=True)
            plt.close(fig)

        with col_b:
            ward_sub = filtered_buyers[filtered_buyers["is_wardrobing_account"] == 1]
            cat_loss = (
                ward_sub.groupby("primary_category_id")["total_return_loss"]
                .sum()
                .reindex(filtered_cats["category_id"], fill_value=0.0)
            )
            fig, ax = plt.subplots(figsize=(7.2, 4.4))
            labels = [cat_map.get(c, c) for c in cat_loss.index]
            bars = ax.barh(labels, cat_loss.values, color="#B91C1C", height=0.52)
            ax.invert_yaxis()
            max_l = max(cat_loss.values) if len(cat_loss) and max(cat_loss.values) > 0 else 1.0
            ax.set_xlim(0, max_l * 1.28)
            ax.set_xlabel("Reverse-Logistics + Refurbishment Loss ($)")
            ax.set_title("Wardrobing Financial Leakage by Primary Category")
            ax.grid(True, axis="x", linestyle="--", alpha=0.35)
            for bar, val in zip(bars, cat_loss.values):
                ax.text(val + max_l * 0.02, bar.get_y() + bar.get_height() / 2, f"${val:,.0f}", va="center", fontsize=9.0, fontweight="bold")
            st.pyplot(fig, use_container_width=True)
            plt.close(fig)

        st.markdown("**Top Flagged Wardrobing Accounts (Sorted by Total Return Loss)**")
        ward_cols = [
            "buyer_id", "buyer_region", "primary_category_id", "total_orders",
            "returned_orders", "post_event_returns", "buyer_return_rate_pct",
            "category_peer_median_return_rate_pct", "wardrobing_peer_multiplier",
            "reverse_logistics_cost", "refurbishment_loss", "total_return_loss",
        ]
        st.dataframe(
            ward_sub[ward_cols].sort_values("total_return_loss", ascending=False).head(100),
            use_container_width=True,
            hide_index=True,
        )

    with tab_margin:
        st.subheader(f"Category Unit Economics & Margin Bridge — Switched Metric: {metric_choice}")
        fig, ax = plt.subplots(figsize=(10.5, 4.4))
        cats_sorted = filtered_cats.sort_values(selected_col, ascending=True)
        bars = ax.barh(cats_sorted["category_name"], cats_sorted[selected_col], color="#0284C7", height=0.52)
        max_c = float(cats_sorted[selected_col].max()) if not cats_sorted.empty else 1.0
        ax.set_xlim(0, max_c * 1.25)
        ax.set_title(f"{metric_choice} by Category")
        ax.grid(True, axis="x", linestyle="--", alpha=0.35)
        for bar, val in zip(bars, cats_sorted[selected_col]):
            txt = f"{val:.2f}%" if is_pct_metric else f"${val:,.0f}"
            ax.text(val + max_c * 0.015, bar.get_y() + bar.get_height() / 2, txt, va="center", fontweight="bold")
        st.pyplot(fig, use_container_width=True)
        plt.close(fig)

        st.dataframe(filtered_cats, use_container_width=True, hide_index=True)

    with tab_sql:
        st.subheader("Live DuckDB SQL Governance Verification")
        st.caption("Queries executed live in-memory via DuckDB against `data/export/*.csv` Star Schema tables.")
        buybox_sql, event_sql, reasons_sql = run_duckdb_governance_summary()
        c_sql1, c_sql2 = st.columns(2)
        with c_sql1:
            st.markdown("**Buy-Box Tier Exposure (DuckDB)**")
            st.dataframe(buybox_sql, use_container_width=True, hide_index=True)
        with c_sql2:
            st.markdown("**Thu/Fri Post-Event Window vs Standard Orders (DuckDB)**")
            st.dataframe(event_sql, use_container_width=True, hide_index=True)
        st.markdown("**Top Return Reason & Condition Drivers (DuckDB)**")
        st.dataframe(reasons_sql, use_container_width=True, hide_index=True)

    with tab_schema:
        st.subheader("PL-300 Star Schema & Publication Charts")
        diagram_path = DOCS_DIR / "star_schema_diagram.png"
        if diagram_path.exists():
            st.image(str(diagram_path), caption="Power BI PL-300 Star Schema (1:* Single-Direction)", use_container_width=True)
        chart_files = [
            ("buybox_governance_overview.png", "Buy-Box Governance Overview"),
            ("wardrobing_peer_median_analysis.png", "Wardrobing 3x Peer-Median Analysis"),
            ("reverse_logistics_margin_bridge.png", "Reverse-Logistics Margin Bridge & ROI"),
            ("seller_health_distribution.png", "Composite Seller Health Index Distribution"),
        ]
        cols = st.columns(2)
        for idx, (fname, cap) in enumerate(chart_files):
            fpath = IMAGES_DIR / fname
            if fpath.exists():
                cols[idx % 2].image(str(fpath), caption=cap, use_container_width=True)


if __name__ == "__main__":
    main()
