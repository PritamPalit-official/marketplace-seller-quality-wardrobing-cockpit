"""Publication-grade governance & star-schema charts (zero math-mode overlaps)."""

from __future__ import annotations

from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np
import pandas as pd

from mktkit.config import BUYBOX_ELIGIBLE_MIN, BUYBOX_WATCHLIST_MIN, DOCS_DIR, IMAGES_DIR
from mktkit.metrics import MarketplaceStarSchema

# Prevent matplotlib from interpreting '$' as LaTeX math delimiters
plt.rcParams["text.parse_math"] = False
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Segoe UI"]
plt.rcParams["axes.edgecolor"] = "#CBD5E1"
plt.rcParams["axes.linewidth"] = 0.8

STATUS_COLORS = {
    "Eligible": "#059669",
    "Watchlist": "#D97706",
    "Buy-Box Suspended": "#DC2626",
}


def render_all_charts(
    schema: MarketplaceStarSchema,
    snapshot: dict,
    images_dir: Path | None = None,
    docs_dir: Path | None = None,
) -> list[Path]:
    """Generate all analytical charts and star schema diagram."""
    img_out = images_dir if images_dir is not None else IMAGES_DIR
    doc_out = docs_dir if docs_dir is not None else DOCS_DIR
    img_out.mkdir(parents=True, exist_ok=True)
    doc_out.mkdir(parents=True, exist_ok=True)

    paths = [
        _plot_buybox_governance(schema.dim_seller, snapshot, img_out / "buybox_governance_overview.png"),
        _plot_wardrobing_analysis(schema.dim_buyer, schema.dim_category, img_out / "wardrobing_peer_median_analysis.png"),
        _plot_margin_bridge(schema.dim_category, snapshot, img_out / "reverse_logistics_margin_bridge.png"),
        _plot_seller_health_distribution(schema.dim_seller, img_out / "seller_health_distribution.png"),
        _plot_star_schema_diagram(doc_out / "star_schema_diagram.png"),
    ]
    return paths


def _plot_buybox_governance(dim_seller: pd.DataFrame, snapshot: dict, out_path: Path) -> Path:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 6.0), gridspec_kw={"width_ratios": [1.35, 1.0]})
    fig.patch.set_facecolor("white")

    # Left: Scatter of On-Time Dispatch % vs Defect/Return Rate %
    for status in ["Eligible", "Watchlist", "Buy-Box Suspended"]:
        sub = dim_seller[dim_seller["buybox_status"] == status]
        ax1.scatter(
            sub["on_time_dispatch_pct"],
            sub["defect_return_rate_pct"],
            c=STATUS_COLORS[status],
            s=np.clip(sub["gross_gmv"] / 650.0, 22, 130),
            alpha=0.72,
            edgecolors="white",
            linewidth=0.5,
            label=f"{status} ({len(sub)})",
        )

    ax1.set_title("Seller SLA Performance vs Defect/Return Rate (500 Sellers)", fontsize=12.5, fontweight="bold", pad=12, color="#0F172A")
    ax1.set_xlabel("On-Time Dispatch (%)", fontsize=10.5, color="#334155")
    ax1.set_ylabel("Defect & Return Rate (%)", fontsize=10.5, color="#334155")
    ax1.set_xlim(30, 103)
    ax1.set_ylim(0, 62)
    ax1.grid(True, linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.legend(loc="upper right", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=9.5)

    # Right: GMV & Seller Share by Buy-Box Tier
    tiers = ["Eligible", "Watchlist", "Buy-Box Suspended"]
    counts = [int((dim_seller["buybox_status"] == t).sum()) for t in tiers]
    gmvs_m = [dim_seller.loc[dim_seller["buybox_status"] == t, "gross_gmv"].sum() / 1e6 for t in tiers]
    y_pos = np.arange(len(tiers))

    bars = ax2.barh(y_pos, gmvs_m, color=[STATUS_COLORS[t] for t in tiers], height=0.52, edgecolor="none")
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(tiers, fontsize=10.5, fontweight="bold", color="#1E293B")
    ax2.invert_yaxis()
    max_gmv = max(gmvs_m) if gmvs_m else 1.0
    ax2.set_xlim(0, max_gmv * 1.42)
    ax2.set_xlabel("Gross GMV ($ Millions)", fontsize=10.5, color="#334155")
    ax2.set_title("Gross GMV & Seller Exposure by Buy-Box Tier", fontsize=12.5, fontweight="bold", pad=12, color="#0F172A")
    ax2.grid(True, axis="x", linestyle="--", alpha=0.35, color="#94A3B8")

    total_gmv = sum(gmvs_m) if sum(gmvs_m) > 0 else 1.0
    for bar, gmv_val, cnt in zip(bars, gmvs_m, counts):
        pct = (gmv_val / total_gmv) * 100.0
        ax2.text(
            bar.get_width() + max_gmv * 0.025,
            bar.get_y() + bar.get_height() / 2.0,
            f"${gmv_val:.2f}M ({pct:.1f}%)\n{cnt} sellers",
            va="center",
            ha="left",
            fontsize=9.5,
            color="#0F172A",
            fontweight="semibold",
        )

    fig.suptitle(
        "Buy-Box Governance Cockpit: Seller Health Index & Revenue at Risk",
        fontsize=14.5,
        fontweight="bold",
        color="#0F172A",
        y=1.02,
    )
    plt.tight_layout(w_pad=3.2)
    fig.savefig(out_path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path


def _plot_wardrobing_analysis(
    dim_buyer: pd.DataFrame, dim_category: pd.DataFrame, out_path: Path
) -> Path:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 6.2))
    fig.patch.set_facecolor("white")

    cats = dim_category.sort_values("wardrobing_accounts_count", ascending=False)
    cat_names = cats["category_name"].tolist()
    short_names = [
        name.replace(" & ", "\n& ").replace("Personal Care", "Care") for name in cat_names
    ]
    x = np.arange(len(cats))

    # Left: Peer Median vs 3x Threshold vs Wardrobing Mean Return Rate
    peer_med = cats["category_peer_median_return_rate_pct"].to_numpy()
    thresh_3x = cats["wardrobing_threshold_rate_pct"].to_numpy()

    ward_means = []
    for cid in cats["category_id"]:
        sub = dim_buyer[(dim_buyer["primary_category_id"] == cid) & (dim_buyer["is_wardrobing_account"] == 1)]
        ward_means.append(float(sub["buyer_return_rate_pct"].mean()) if len(sub) > 0 else 0.0)

    w = 0.26
    b1 = ax1.bar(x - w, peer_med, width=w, label="Peer Median Return Rate", color="#64748B")
    b2 = ax1.bar(x, thresh_3x, width=w, label="3x Peer Median Cutoff", color="#F59E0B")
    b3 = ax1.bar(x + w, ward_means, width=w, label="Flagged Wardrobers Avg", color="#DC2626")

    for bars in [b1, b2, b3]:
        for bar in bars:
            val = bar.get_height()
            ax1.text(
                bar.get_x() + bar.get_width() / 2.0,
                val + 1.2,
                f"{val:.1f}%",
                ha="center",
                va="bottom",
                fontsize=8.2,
                color="#1E293B",
            )

    ax1.set_xticks(x)
    ax1.set_xticklabels(short_names, fontsize=9.2, color="#1E293B")
    ax1.set_ylim(0, max(ward_means + [45]) * 1.28)
    ax1.set_ylabel("Return Rate (%)", fontsize=10.5, color="#334155")
    ax1.set_title("Wardrobing Detection vs 3x Category Peer Median", fontsize=12.0, fontweight="bold", pad=12, color="#0F172A")
    ax1.grid(True, axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.legend(loc="upper center", ncol=3, frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=8.3)

    # Right: Total Return Loss ($) & Account Count by Category for Wardrobing Accounts
    ward_losses_k = []
    ward_counts = []
    for cid in cats["category_id"]:
        sub = dim_buyer[(dim_buyer["primary_category_id"] == cid) & (dim_buyer["is_wardrobing_account"] == 1)]
        ward_losses_k.append(float(sub["total_return_loss"].sum()) / 1e3)
        ward_counts.append(int(len(sub)))

    bars_loss = ax2.barh(x, ward_losses_k, color="#B91C1C", height=0.52)
    ax2.set_yticks(x)
    ax2.set_yticklabels(cat_names, fontsize=9.8, color="#1E293B")
    ax2.invert_yaxis()
    max_lk = max(ward_losses_k) if ward_losses_k else 1.0
    ax2.set_xlim(0, max_lk * 1.40)
    ax2.set_xlabel("Reverse-Logistics + Refurbishment Loss ($ Thousands)", fontsize=10.5, color="#334155")
    ax2.set_title("Wardrobing Financial Leakage by Primary Category", fontsize=12.0, fontweight="bold", pad=12, color="#0F172A")
    ax2.grid(True, axis="x", linestyle="--", alpha=0.35, color="#94A3B8")

    for bar, lk, cnt in zip(bars_loss, ward_losses_k, ward_counts):
        ax2.text(
            bar.get_width() + max_lk * 0.025,
            bar.get_y() + bar.get_height() / 2.0,
            f"${lk:,.1f}K ({cnt} accts)",
            va="center",
            ha="left",
            fontsize=9.2,
            fontweight="semibold",
            color="#0F172A",
        )

    fig.suptitle(
        "Wardrobing & Serial-Returner Forensics (28,000 Buyer Accounts)",
        fontsize=14.5,
        fontweight="bold",
        color="#0F172A",
        y=1.02,
    )
    plt.tight_layout(w_pad=3.2)
    fig.savefig(out_path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path


def _plot_margin_bridge(
    dim_category: pd.DataFrame, snapshot: dict, out_path: Path
) -> Path:
    ue = snapshot["unit_economics"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 6.2), gridspec_kw={"width_ratios": [1.25, 1.0]})
    fig.patch.set_facecolor("white")

    # Left: Waterfall from Gross GMV to Net Margin Post-Returns ($M)
    gmv_m = ue["gross_gmv"] / 1e6
    cogs_m = ue["cogs_and_outbound"] / 1e6
    pre_m = ue["net_margin_pre_returns"] / 1e6
    rev_m = ue["reverse_logistics_cost"] / 1e6
    ref_m = ue["refurbishment_loss"] / 1e6
    post_m = ue["net_margin_post_returns"] / 1e6

    labels = [
        "Gross\nGMV",
        "COGS &\nOutbound",
        "Net Margin\nPre-Ret.",
        "Reverse\nLogistics",
        "Refurb.\nLoss",
        "Net Margin\nPost-Ret.",
    ]
    heights = [gmv_m, cogs_m, pre_m, rev_m, ref_m, post_m]
    bottoms = [0.0, pre_m, 0.0, pre_m - rev_m, post_m, 0.0]
    colors = ["#1D4ED8", "#94A3B8", "#0284C7", "#F59E0B", "#DC2626", "#059669"]

    x = np.arange(len(labels))
    bars = ax1.bar(x, heights, bottom=bottoms, color=colors, width=0.58, edgecolor="none")

    for i, (bar, h, b) in enumerate(zip(bars, heights, bottoms)):
        top = b + h
        sign = "-" if i in (1, 3, 4) else ""
        ax1.text(
            bar.get_x() + bar.get_width() / 2.0,
            top + gmv_m * 0.02,
            f"{sign}${h:.2f}M",
            ha="center",
            va="bottom",
            fontsize=9.2,
            fontweight="bold",
            color="#0F172A",
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9.2, color="#1E293B")
    ax1.set_ylim(0, gmv_m * 1.15)
    ax1.set_ylabel("USD ($ Millions)", fontsize=10.5, color="#334155")
    ax1.set_title("Marketplace Unit Economics Bridge (Gross GMV to Post-Return Net Margin)", fontsize=11.5, fontweight="bold", pad=12, color="#0F172A")
    ax1.grid(True, axis="y", linestyle="--", alpha=0.35, color="#94A3B8")

    # Right: Category Pre-Return ROI vs Return-Adjusted ROI (%)
    cats = dim_category.sort_values("return_adjusted_roi_pct", ascending=True)
    y = np.arange(len(cats))
    pre_roi = ((cats["net_margin_pre_returns"] / cats["cogs_and_outbound"]) * 100.0).to_numpy()
    post_roi = cats["return_adjusted_roi_pct"].to_numpy()

    h_bar = 0.34
    b_pre = ax2.barh(y - h_bar / 2, pre_roi, height=h_bar, label="Pre-Return ROI (%)", color="#94A3B8")
    b_post = ax2.barh(y + h_bar / 2, post_roi, height=h_bar, label="Return-Adjusted ROI (%)", color="#059669")

    max_roi = max(pre_roi.max(), post_roi.max(), 10.0)
    ax2.set_xlim(0, max_roi * 1.24)
    ax2.set_yticks(y)
    ax2.set_yticklabels(cats["category_name"], fontsize=9.5, color="#1E293B")
    ax2.set_xlabel("ROI (%)", fontsize=10.5, color="#334155")
    ax2.set_title("Category ROI Compression After Return Losses", fontsize=11.5, fontweight="bold", pad=12, color="#0F172A")
    ax2.grid(True, axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax2.legend(loc="lower right", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=9.0)

    for bar, val in zip(b_pre, pre_roi):
        ax2.text(val + max_roi * 0.015, bar.get_y() + bar.get_height() / 2, f"{val:.1f}%", va="center", fontsize=8.4, color="#475569")
    for bar, val in zip(b_post, post_roi):
        ax2.text(val + max_roi * 0.015, bar.get_y() + bar.get_height() / 2, f"{val:.1f}%", va="center", fontsize=8.4, fontweight="bold", color="#065F46")

    fig.suptitle(
        "Reverse-Logistics Drag & Return-Adjusted ROI Performance",
        fontsize=14.5,
        fontweight="bold",
        color="#0F172A",
        y=1.02,
    )
    plt.tight_layout(w_pad=3.0)
    fig.savefig(out_path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path


def _plot_seller_health_distribution(dim_seller: pd.DataFrame, out_path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(11.5, 5.5))
    fig.patch.set_facecolor("white")

    scores = dim_seller["seller_health_index"]
    bins = np.linspace(30, 100, 36)

    # Background governance zones
    ax.axvspan(30, BUYBOX_WATCHLIST_MIN, color="#FEE2E2", alpha=0.45, label="Buy-Box Suspended (< 60)")
    ax.axvspan(BUYBOX_WATCHLIST_MIN, BUYBOX_ELIGIBLE_MIN, color="#FEF3C7", alpha=0.50, label="Watchlist (60 - 74.99)")
    ax.axvspan(BUYBOX_ELIGIBLE_MIN, 100, color="#D1FAE5", alpha=0.45, label="Buy-Box Eligible (>= 75)")

    ax.hist(scores, bins=bins, color="#1E40AF", edgecolor="white", linewidth=0.7, alpha=0.88)
    ax.axvline(BUYBOX_WATCHLIST_MIN, color="#DC2626", linestyle="--", linewidth=1.8)
    ax.axvline(BUYBOX_ELIGIBLE_MIN, color="#059669", linestyle="--", linewidth=1.8)

    y_max = ax.get_ylim()[1]
    ax.set_ylim(0, y_max * 1.18)
    ax.text(BUYBOX_WATCHLIST_MIN - 1.0, y_max * 1.06, "Suspend Cutoff\n(60.0)", ha="right", va="top", fontsize=9.5, fontweight="bold", color="#991B1B")
    ax.text(BUYBOX_ELIGIBLE_MIN + 1.0, y_max * 1.06, "Eligible Cutoff\n(75.0)", ha="left", va="top", fontsize=9.5, fontweight="bold", color="#065F46")

    ax.set_xlim(30, 100)
    ax.set_xlabel("Composite Seller Health Index (40% On-Time Dispatch + 35% Inverted Defect/Return + 25% Rating)", fontsize=10.2, color="#334155")
    ax.set_ylabel("Number of Sellers", fontsize=10.5, color="#334155")
    ax.set_title("Distribution of Composite Seller Health Index Across 500 Marketplace Sellers", fontsize=13.0, fontweight="bold", pad=12, color="#0F172A")
    ax.grid(True, axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
    ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=9.5)

    plt.tight_layout()
    fig.savefig(out_path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path


def _plot_star_schema_diagram(out_path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(13.5, 8.2))
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    def draw_table(x: float, y: float, w: float, h: float, title: str, header_color: str, fields: list[str]) -> None:
        # Card body
        rect = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.3,rounding_size=1.2",
            facecolor="#F8FAFC",
            edgecolor=header_color,
            linewidth=1.8,
        )
        ax.add_patch(rect)
        # Header band
        hdr_h = 6.2
        hdr = patches.FancyBboxPatch(
            (x, y + h - hdr_h), w, hdr_h,
            boxstyle="round,pad=0.3,rounding_size=1.0",
            facecolor=header_color,
            edgecolor=header_color,
            linewidth=1.0,
        )
        ax.add_patch(hdr)
        ax.text(x + w / 2, y + h - hdr_h / 2, title, ha="center", va="center", color="white", fontsize=10.8, fontweight="bold")
        # Fields
        line_y = y + h - hdr_h - 3.2
        step = (h - hdr_h - 3.5) / max(len(fields), 1)
        for f in fields:
            ax.text(x + 1.6, line_y, f, ha="left", va="center", color="#1E293B", fontsize=8.8, family="monospace")
            line_y -= step

    # Center Fact Table
    draw_table(
        33.0, 27.0, 34.0, 46.0,
        "FactMarketplaceOrders (240K Rows)",
        "#1E3A8A",
        [
            "PK  order_id",
            "FK  date_key -> DimDate",
            "FK  seller_id -> DimSeller",
            "FK  buyer_id -> DimBuyer",
            "FK  category_id -> DimCategory",
            "--- Metrics & Flags ---",
            "    gross_gmv / cogs_and_outbound",
            "    net_margin_pre_returns",
            "    reverse_logistics_cost",
            "    refurbishment_loss",
            "    net_margin_post_returns",
            "    is_on_time_dispatch / is_defective",
            "    is_returned / is_post_event_return",
            "    verified_review_rating (1-5)",
        ],
    )

    # Top-Left: DimSeller
    draw_table(
        3.0, 62.0, 25.0, 31.0,
        "DimSeller (500 Rows)",
        "#059669",
        [
            "PK  seller_id",
            "    seller_name / seller_region",
            "    primary_category_id",
            "    on_time_dispatch_pct",
            "    defect_return_rate_pct",
            "    avg_review_rating",
            "    seller_health_index (0-100)",
            "    buybox_status",
        ],
    )

    # Top-Right: DimBuyer
    draw_table(
        72.0, 62.0, 25.0, 31.0,
        "DimBuyer (28,000 Rows)",
        "#DC2626",
        [
            "PK  buyer_id",
            "    buyer_region",
            "    primary_category_id",
            "    total_orders / returned_orders",
            "    buyer_return_rate_pct",
            "    category_peer_median_rate",
            "    wardrobing_peer_multiplier",
            "    is_wardrobing_account (>3x)",
        ],
    )

    # Bottom-Left: DimCategory
    draw_table(
        3.0, 8.0, 25.0, 28.0,
        "DimCategory (5 Rows)",
        "#D97706",
        [
            "PK  category_id",
            "    category_name",
            "    category_peer_median_rate",
            "    wardrobing_threshold_rate",
            "    target_rev_log_cost",
            "    return_adjusted_roi_pct",
            "    wardrobing_accounts_count",
        ],
    )

    # Bottom-Right: DimDate
    draw_table(
        72.0, 8.0, 25.0, 28.0,
        "DimDate (546 Days)",
        "#7C3AED",
        [
            "PK  date_key (YYYYMMDD)",
            "    date / year / quarter",
            "    month / month_name",
            "    year_month",
            "    day_of_week",
            "    is_weekend",
            "    is_thu_fri_event_window",
        ],
    )

    # 1:* Cardinality Connectors
    arrows = [
        ((28.3, 74.0), (32.7, 63.0), "1 : *"),
        ((71.7, 74.0), (67.3, 63.0), "1 : *"),
        ((28.3, 24.0), (32.7, 36.0), "1 : *"),
        ((71.7, 24.0), (67.3, 36.0), "1 : *"),
    ]
    for (x1, y1), (x2, y2), label in arrows:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>", color="#475569", lw=1.8),
        )
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        ax.text(
            mx, my + 2.2, label,
            ha="center", va="center",
            fontsize=9.5, fontweight="bold", color="#0F172A",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="#CBD5E1"),
        )

    ax.text(
        50, 96.5,
        "Power BI PL-300 Star Schema: Marketplace Seller Quality & Wardrobing Governance",
        ha="center", va="center", fontsize=14.0, fontweight="bold", color="#0F172A",
    )

    plt.tight_layout()
    fig.savefig(out_path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path
