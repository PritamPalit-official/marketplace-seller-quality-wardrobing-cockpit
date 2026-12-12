-- =============================================================================
-- Marketplace Seller Quality, Wardrobing Return-Fraud & Buy-Box Cockpit
-- DuckDB Analytical SQL Governance Layer
-- Expects Star Schema tables/views:
--   fact_marketplace_orders, dim_seller, dim_buyer, dim_category, dim_date
-- =============================================================================

-- 1. Buy-Box Eligibility Scorecard (Composite Seller Health Index: 0-100)
--    Formula: 40% On-Time Dispatch + 35% Inverted Defect/Return Rate + 25% Rating
CREATE OR REPLACE VIEW vw_seller_buybox_governance AS
WITH seller_kpis AS (
    SELECT
        f.seller_id,
        s.seller_name,
        s.seller_region,
        s.primary_category_id,
        COUNT(*) AS total_orders,
        ROUND(AVG(f.is_on_time_dispatch) * 100.0, 2) AS on_time_dispatch_pct,
        ROUND(AVG(f.is_defect_or_return) * 100.0, 2) AS defect_return_rate_pct,
        ROUND(GREATEST(0.0, 100.0 - AVG(f.is_defect_or_return) * 100.0), 2) AS inverted_defect_return_score,
        ROUND(AVG(f.verified_review_rating), 2) AS avg_review_rating,
        ROUND((AVG(f.verified_review_rating) / 5.0) * 100.0, 2) AS review_rating_scaled_100,
        ROUND(SUM(f.gross_gmv), 2) AS gross_gmv,
        ROUND(SUM(f.cogs_and_outbound), 2) AS cogs_and_outbound,
        ROUND(SUM(f.net_margin_pre_returns), 2) AS net_margin_pre_returns,
        ROUND(SUM(f.reverse_logistics_cost), 2) AS reverse_logistics_cost,
        ROUND(SUM(f.refurbishment_loss), 2) AS refurbishment_loss,
        ROUND(SUM(f.net_margin_post_returns), 2) AS net_margin_post_returns
    FROM fact_marketplace_orders f
    JOIN dim_seller s ON f.seller_id = s.seller_id
    GROUP BY 1, 2, 3, 4
),
scored AS (
    SELECT
        *,
        ROUND(
            0.40 * on_time_dispatch_pct
            + 0.35 * inverted_defect_return_score
            + 0.25 * review_rating_scaled_100,
            2
        ) AS computed_health_index
    FROM seller_kpis
)
SELECT
    *,
    CASE
        WHEN computed_health_index >= 75.0 THEN 'Eligible'
        WHEN computed_health_index >= 60.0 THEN 'Watchlist'
        ELSE 'Buy-Box Suspended'
    END AS computed_buybox_status,
    ROUND(
        CASE
            WHEN (cogs_and_outbound + reverse_logistics_cost + refurbishment_loss) > 0
            THEN (net_margin_post_returns / (cogs_and_outbound + reverse_logistics_cost + refurbishment_loss)) * 100.0
            ELSE 0.0
        END,
        2
    ) AS return_adjusted_roi_pct
FROM scored;


-- 2. Buy-Box Tier Summary (GMV & Seller Concentration)
SELECT
    computed_buybox_status AS buybox_status,
    COUNT(*) AS seller_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS seller_share_pct,
    ROUND(AVG(computed_health_index), 2) AS avg_health_index,
    ROUND(SUM(gross_gmv), 2) AS gross_gmv,
    ROUND(SUM(net_margin_post_returns), 2) AS net_margin_post_returns,
    ROUND(SUM(reverse_logistics_cost + refurbishment_loss), 2) AS total_return_drag
FROM vw_seller_buybox_governance
GROUP BY 1
ORDER BY
    CASE computed_buybox_status
        WHEN 'Eligible' THEN 1
        WHEN 'Watchlist' THEN 2
        ELSE 3
    END;


-- 3. Wardrobing & Serial-Returner Forensics (3x Category Peer Median Cutoff)
CREATE OR REPLACE VIEW vw_wardrobing_detection AS
WITH buyer_primary_cat AS (
    SELECT
        buyer_id,
        category_id AS primary_category_id,
        ROW_NUMBER() OVER (
            PARTITION BY buyer_id
            ORDER BY COUNT(*) DESC, category_id ASC
        ) AS rn
    FROM fact_marketplace_orders
    GROUP BY buyer_id, category_id
),
buyer_stats AS (
    SELECT
        f.buyer_id,
        b.buyer_region,
        p.primary_category_id,
        COUNT(*) AS total_orders,
        SUM(f.is_returned) AS returned_orders,
        SUM(f.is_post_event_return) AS post_event_returns,
        CAST(SUM(f.is_returned) AS DOUBLE) / COUNT(*) AS buyer_return_rate,
        ROUND(SUM(f.gross_gmv), 2) AS gross_gmv,
        ROUND(SUM(f.reverse_logistics_cost), 2) AS reverse_logistics_cost,
        ROUND(SUM(f.refurbishment_loss), 2) AS refurbishment_loss,
        ROUND(SUM(f.reverse_logistics_cost + f.refurbishment_loss), 2) AS total_return_loss,
        ROUND(SUM(f.net_margin_post_returns), 2) AS net_margin_post_returns
    FROM fact_marketplace_orders f
    JOIN dim_buyer b ON f.buyer_id = b.buyer_id
    JOIN buyer_primary_cat p ON f.buyer_id = p.buyer_id AND p.rn = 1
    GROUP BY 1, 2, 3
),
category_peer_baseline AS (
    SELECT
        primary_category_id,
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY buyer_return_rate) AS category_peer_median_return_rate
    FROM buyer_stats
    WHERE total_orders >= 3
    GROUP BY 1
)
SELECT
    bs.*,
    cpb.category_peer_median_return_rate,
    ROUND(cpb.category_peer_median_return_rate * 100.0, 2) AS category_peer_median_pct,
    ROUND(bs.buyer_return_rate * 100.0, 2) AS buyer_return_rate_pct,
    ROUND(
        CASE
            WHEN cpb.category_peer_median_return_rate > 0
            THEN bs.buyer_return_rate / cpb.category_peer_median_return_rate
            ELSE 0.0
        END,
        2
    ) AS wardrobing_peer_multiplier,
    CASE
        WHEN cpb.category_peer_median_return_rate > 0
             AND bs.buyer_return_rate > 3.0 * cpb.category_peer_median_return_rate
        THEN 1
        ELSE 0
    END AS computed_is_wardrobing_account
FROM buyer_stats bs
JOIN category_peer_baseline cpb
  ON bs.primary_category_id = cpb.primary_category_id;


-- 4. Category Unit Economics, Margin Erosion & Wardrobing Leakage
SELECT
    c.category_id,
    c.category_name,
    COUNT(*) AS total_orders,
    SUM(f.is_returned) AS returned_orders,
    ROUND(AVG(f.is_returned) * 100.0, 2) AS return_rate_pct,
    ROUND(SUM(f.gross_gmv), 2) AS gross_gmv,
    ROUND(SUM(f.net_margin_pre_returns), 2) AS net_margin_pre_returns,
    ROUND(SUM(f.reverse_logistics_cost), 2) AS reverse_logistics_cost,
    ROUND(SUM(f.refurbishment_loss), 2) AS refurbishment_loss,
    ROUND(SUM(f.net_margin_post_returns), 2) AS net_margin_post_returns,
    ROUND(
        (SUM(f.net_margin_post_returns)
         / NULLIF(SUM(f.cogs_and_outbound + f.reverse_logistics_cost + f.refurbishment_loss), 0)) * 100.0,
        2
    ) AS return_adjusted_roi_pct
FROM fact_marketplace_orders f
JOIN dim_category c ON f.category_id = c.category_id
GROUP BY 1, 2
ORDER BY net_margin_post_returns DESC;


-- 5. Thursday/Friday Event-Window Wardrobing Surge Check
SELECT
    d.is_thu_fri_event_window,
    f.is_wardrobing_account,
    COUNT(*) AS order_count,
    SUM(f.is_returned) AS returned_orders,
    SUM(f.is_post_event_return) AS post_event_returns,
    ROUND(AVG(f.is_returned) * 100.0, 2) AS return_rate_pct,
    ROUND(SUM(f.reverse_logistics_cost + f.refurbishment_loss), 2) AS return_drag_usd
FROM fact_marketplace_orders f
JOIN dim_date d ON f.date_key = d.date_key
GROUP BY 1, 2
ORDER BY 1 DESC, 2 DESC;
