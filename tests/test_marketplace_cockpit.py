"""Comprehensive test suite for Marketplace Seller Quality & Wardrobing Cockpit."""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

from mktkit.config import BUYBOX_ELIGIBLE_MIN, BUYBOX_WATCHLIST_MIN, CATEGORIES, WARDROBING_PEER_MULTIPLIER
from mktkit.generator import generate_marketplace_orders
from mktkit.metrics import build_star_schema, classify_buybox_status, compute_readout_snapshot
from mktkit.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parent.parent


def test_buybox_tier_classification_boundaries() -> None:
    assert classify_buybox_status(100.0) == "Eligible"
    assert classify_buybox_status(BUYBOX_ELIGIBLE_MIN) == "Eligible"
    assert classify_buybox_status(74.99) == "Watchlist"
    assert classify_buybox_status(BUYBOX_WATCHLIST_MIN) == "Watchlist"
    assert classify_buybox_status(59.99) == "Buy-Box Suspended"
    assert classify_buybox_status(0.0) == "Buy-Box Suspended"


def test_deterministic_generation_and_star_schema_integrity() -> None:
    df1 = generate_marketplace_orders(seed=42, n_orders=3000, n_sellers=30, n_buyers=300)
    df2 = generate_marketplace_orders(seed=42, n_orders=3000, n_sellers=30, n_buyers=300)
    pd.testing.assert_frame_equal(df1, df2)

    schema = build_star_schema(df1)
    assert len(schema.fact_orders) == 3000
    assert len(schema.dim_seller) == 30
    assert len(schema.dim_buyer) == 300
    assert len(schema.dim_category) == len(CATEGORIES)

    # 1:* Foreign key referential integrity
    assert set(schema.fact_orders["seller_id"]).issubset(set(schema.dim_seller["seller_id"]))
    assert set(schema.fact_orders["buyer_id"]).issubset(set(schema.dim_buyer["buyer_id"]))
    assert set(schema.fact_orders["category_id"]).issubset(set(schema.dim_category["category_id"]))
    assert set(schema.fact_orders["date_key"]).issubset(set(schema.dim_date["date_key"]))


def test_composite_seller_health_index_formula() -> None:
    df = generate_marketplace_orders(seed=42, n_orders=4000, n_sellers=40, n_buyers=400)
    schema = build_star_schema(df)
    sellers = schema.dim_seller

    expected_score = np.round(
        0.40 * ((sellers["on_time_orders"] / sellers["total_orders"]) * 100.0)
        + 0.35 * np.maximum(0.0, 100.0 - (sellers["defect_or_return_orders"] / sellers["total_orders"]) * 100.0)
        + 0.25 * ((sellers["avg_review_rating"] / 5.0) * 100.0),
        2,
    )
    # Allow <= 0.15 tolerance due to rounded avg_review_rating stored at 2 decimals in dim_seller
    assert np.allclose(sellers["seller_health_index"], expected_score, atol=0.15)
    assert (sellers["seller_health_index"] >= 0.0).all()
    assert (sellers["seller_health_index"] <= 100.0).all()


def test_wardrobing_3x_peer_median_and_margin_accounting() -> None:
    df = generate_marketplace_orders(seed=42, n_orders=6000, n_sellers=40, n_buyers=500)
    schema = build_star_schema(df)
    fact = schema.fact_orders
    buyers = schema.dim_buyer

    # Verify exact post-return net margin accounting identity
    recomputed_post = np.round(
        fact["net_margin_pre_returns"] - fact["reverse_logistics_cost"] - fact["refurbishment_loss"],
        2,
    )
    assert np.allclose(fact["net_margin_post_returns"], recomputed_post, atol=0.02)

    # Non-returned orders incur zero reverse-logistics & refurbishment loss
    non_ret = fact[fact["is_returned"] == 0]
    assert (non_ret["reverse_logistics_cost"] == 0.0).all()
    assert (non_ret["refurbishment_loss"] == 0.0).all()

    # Verify 3x category peer-median flag logic
    flagged = buyers[buyers["is_wardrobing_account"] == 1]
    assert len(flagged) > 0
    assert (
        flagged["buyer_return_rate"]
        > WARDROBING_PEER_MULTIPLIER * flagged["category_peer_median_return_rate"]
    ).all()


def test_pipeline_end_to_end_and_duckdb_sql_parity(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    export_dir = tmp_path / "export"
    assets_dir = tmp_path / "assets"
    images_dir = tmp_path / "images"
    docs_dir = tmp_path / "docs"
    raw_dir.mkdir(parents=True, exist_ok=True)

    sample_df = generate_marketplace_orders(seed=42, n_orders=4500, n_sellers=35, n_buyers=450)
    sample_df.to_csv(raw_dir / "sample_orders.csv", index=False)

    snapshot = run_pipeline(
        raw_dir=raw_dir,
        export_dir=export_dir,
        assets_dir=assets_dir,
        images_dir=images_dir,
        docs_dir=docs_dir,
        render_charts=True,
    )

    assert (assets_dir / "readout_snapshot.json").exists()
    assert (docs_dir / "star_schema_diagram.png").exists()
    assert (images_dir / "buybox_governance_overview.png").exists()
    assert (images_dir / "wardrobing_peer_median_analysis.png").exists()
    assert (images_dir / "reverse_logistics_margin_bridge.png").exists()
    assert (images_dir / "seller_health_distribution.png").exists()
    assert (export_dir / "wardrobing_watchlist.csv").exists()
    assert (export_dir / "seller_buybox_scorecard.csv").exists()

    # Validate DuckDB SQL governance file executes cleanly against exported Star Schema CSVs
    con = duckdb.connect(database=":memory:")
    for tbl, fname in [
        ("fact_marketplace_orders", "fact_marketplace_orders.csv"),
        ("dim_seller", "dim_seller.csv"),
        ("dim_buyer", "dim_buyer.csv"),
        ("dim_category", "dim_category.csv"),
        ("dim_date", "dim_date.csv"),
    ]:
        fpath = str((export_dir / fname).resolve()).replace("\\", "/")
        con.execute(f"CREATE TABLE {tbl} AS SELECT * FROM read_csv_auto('{fpath}');")

    sql_text = (ROOT / "sql" / "marketplace_governance.sql").read_text(encoding="utf-8")
    con.execute(sql_text)

    sql_tiers = con.execute("SELECT COUNT(*), SUM(gross_gmv) FROM vw_seller_buybox_governance").fetchone()
    assert sql_tiers[0] == snapshot["dataset_scale"]["total_sellers"]
    assert abs(float(sql_tiers[1]) - snapshot["unit_economics"]["gross_gmv"]) < 1.0

    sql_ward_count = con.execute(
        "SELECT SUM(computed_is_wardrobing_account) FROM vw_wardrobing_detection"
    ).fetchone()[0]
    assert int(sql_ward_count) == snapshot["wardrobing_fraud"]["wardrobing_accounts_count"]
    con.close()


def test_required_project_deliverables_present() -> None:
    expected_files = [
        "app.py",
        "requirements.txt",
        "pytest.ini",
        "sql/marketplace_governance.sql",
        "powerquery/etl_marketplace.m",
        "dax/measures_and_buybox.dax",
        "powerbi/marketplace_powerbi_spec.md",
        ".github/workflows/ci.yml",
    ]
    for rel in expected_files:
        assert (ROOT / rel).exists(), f"Missing required deliverable: {rel}"

    # Validate JSON snapshot schema if already generated in workspace
    snap_path = ROOT / "assets" / "readout_snapshot.json"
    if snap_path.exists():
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        assert snap["dataset_scale"]["total_orders"] == 240_000
        assert snap["dataset_scale"]["total_sellers"] == 500
        assert snap["dataset_scale"]["total_buyers"] == 28_000
