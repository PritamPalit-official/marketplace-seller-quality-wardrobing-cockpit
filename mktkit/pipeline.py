"""End-to-end orchestration pipeline for Marketplace Seller Quality & Wardrobing Cockpit."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd

from mktkit.charts import render_all_charts
from mktkit.config import ASSETS_DIR, DATA_EXPORT_DIR, DATA_RAW_DIR, DOCS_DIR, IMAGES_DIR
from mktkit.generator import load_or_generate_orders
from mktkit.metrics import build_star_schema, compute_readout_snapshot


def run_pipeline(
    raw_dir: Path | None = None,
    export_dir: Path | None = None,
    assets_dir: Path | None = None,
    images_dir: Path | None = None,
    docs_dir: Path | None = None,
    render_charts: bool = True,
) -> dict:
    """Execute data load/generation, Star Schema build, CSV export, JSON snapshot, and charts."""
    out_export = export_dir if export_dir is not None else DATA_EXPORT_DIR
    out_assets = assets_dir if assets_dir is not None else ASSETS_DIR
    out_export.mkdir(parents=True, exist_ok=True)
    out_assets.mkdir(parents=True, exist_ok=True)

    raw_df, data_source = load_or_generate_orders(raw_dir=raw_dir if raw_dir is not None else DATA_RAW_DIR)
    schema = build_star_schema(raw_df)
    snapshot = compute_readout_snapshot(schema, data_source=data_source)

    # Export Star Schema & Governance Tables
    schema.fact_orders.to_csv(out_export / "fact_marketplace_orders.csv", index=False)
    schema.dim_seller.to_csv(out_export / "dim_seller.csv", index=False)
    schema.dim_buyer.to_csv(out_export / "dim_buyer.csv", index=False)
    schema.dim_category.to_csv(out_export / "dim_category.csv", index=False)
    schema.dim_date.to_csv(out_export / "dim_date.csv", index=False)

    # Focused governance extracts (<1MB) for quick BI / audit review
    wardrobing_watchlist = (
        schema.dim_buyer[schema.dim_buyer["is_wardrobing_account"] == 1]
        .sort_values("total_return_loss", ascending=False)
        .reset_index(drop=True)
    )
    wardrobing_watchlist.to_csv(out_export / "wardrobing_watchlist.csv", index=False)

    seller_scorecard = schema.dim_seller.sort_values(
        ["seller_health_index", "gross_gmv"], ascending=[True, False]
    ).reset_index(drop=True)
    seller_scorecard.to_csv(out_export / "seller_buybox_scorecard.csv", index=False)

    snapshot_path = out_assets / "readout_snapshot.json"
    with open(snapshot_path, "w", encoding="utf-8") as fh:
        json.dump(snapshot, fh, indent=2)

    if render_charts:
        render_all_charts(
            schema,
            snapshot,
            images_dir=images_dir if images_dir is not None else IMAGES_DIR,
            docs_dir=docs_dir if docs_dir is not None else DOCS_DIR,
        )

    return snapshot


def main() -> None:
    snapshot = run_pipeline()
    ds = snapshot["dataset_scale"]
    bb = snapshot["buybox_governance"]
    wf = snapshot["wardrobing_fraud"]
    ue = snapshot["unit_economics"]
    print("=== Marketplace Seller Quality & Wardrobing Cockpit ===")
    print(f"Source        : {snapshot['data_source']}")
    print(f"Scale         : {ds['total_orders']:,} orders | {ds['total_sellers']} sellers | {ds['total_buyers']:,} buyers | {ds['total_categories']} categories")
    print(f"Buy-Box Tiers : Eligible={bb['eligible_sellers']} | Watchlist={bb['watchlist_sellers']} | Suspended={bb['suspended_sellers']}")
    print(f"Wardrobing    : {wf['wardrobing_accounts_count']:,} accounts ({wf['wardrobing_accounts_pct']}%) | Leakage=${wf['wardrobing_reverse_logistics_and_refurb_loss']:,.2f}")
    print(f"Unit Economics: Gross GMV=${ue['gross_gmv']:,.2f} | Net Margin Post-Returns=${ue['net_margin_post_returns']:,.2f} | Return-Adj ROI={ue['return_adjusted_roi_pct']}%")


if __name__ == "__main__":
    main()
