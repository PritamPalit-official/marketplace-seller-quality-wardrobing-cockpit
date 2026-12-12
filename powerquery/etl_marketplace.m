// =============================================================================
// Power Query M Transformation Layer (PL-300 Star Schema Ingestion)
// Project: Marketplace Seller Quality, Wardrobing Return-Fraud & Buy-Box Cockpit
// Parameter: pExportFolderPath (e.g. "C:\...\data\export")
// =============================================================================

// -----------------------------------------------------------------------------
// 1. FactMarketplaceOrders
// -----------------------------------------------------------------------------
let
    Source = Csv.Document(
        File.Contents(pExportFolderPath & "\fact_marketplace_orders.csv"),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.None]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    TypedColumns = Table.TransformColumnTypes(
        PromotedHeaders,
        {
            {"order_id", type text},
            {"date_key", Int64.Type},
            {"order_date", type date},
            {"seller_id", type text},
            {"buyer_id", type text},
            {"category_id", type text},
            {"quantity", Int64.Type},
            {"unit_price", type number},
            {"gross_gmv", Currency.Type},
            {"cogs_and_outbound", Currency.Type},
            {"net_margin_pre_returns", Currency.Type},
            {"promised_dispatch_days", Int64.Type},
            {"actual_dispatch_days", Int64.Type},
            {"is_on_time_dispatch", Int64.Type},
            {"is_defective", Int64.Type},
            {"is_returned", Int64.Type},
            {"is_defect_or_return", Int64.Type},
            {"return_reason", type text},
            {"return_condition", type text},
            {"days_to_return", Int64.Type},
            {"is_post_event_return", Int64.Type},
            {"reverse_logistics_cost", Currency.Type},
            {"refurbishment_loss", Currency.Type},
            {"net_margin_post_returns", Currency.Type},
            {"verified_review_rating", type number},
            {"is_wardrobing_account", Int64.Type},
            {"buybox_status", type text},
            {"seller_health_index", type number}
        }
    ),
    AddedTotalReturnDrag = Table.AddColumn(
        TypedColumns,
        "total_return_drag",
        each [reverse_logistics_cost] + [refurbishment_loss],
        Currency.Type
    )
in
    AddedTotalReturnDrag;


// -----------------------------------------------------------------------------
// 2. DimSeller (Composite Seller Health Index & Buy-Box Eligibility)
// -----------------------------------------------------------------------------
let
    Source = Csv.Document(
        File.Contents(pExportFolderPath & "\dim_seller.csv"),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.None]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    TypedColumns = Table.TransformColumnTypes(
        PromotedHeaders,
        {
            {"seller_id", type text},
            {"seller_name", type text},
            {"seller_region", type text},
            {"total_orders", Int64.Type},
            {"on_time_orders", Int64.Type},
            {"defective_orders", Int64.Type},
            {"returned_orders", Int64.Type},
            {"defect_or_return_orders", Int64.Type},
            {"avg_review_rating", type number},
            {"gross_gmv", Currency.Type},
            {"cogs_and_outbound", Currency.Type},
            {"net_margin_pre_returns", Currency.Type},
            {"reverse_logistics_cost", Currency.Type},
            {"refurbishment_loss", Currency.Type},
            {"net_margin_post_returns", Currency.Type},
            {"primary_category_id", type text},
            {"on_time_dispatch_pct", type number},
            {"defect_return_rate_pct", type number},
            {"inverted_defect_return_score", type number},
            {"review_rating_scaled_100", type number},
            {"seller_health_index", type number},
            {"buybox_status", type text},
            {"return_adjusted_roi_pct", type number}
        }
    ),
    ValidatedBuyBoxTier = Table.AddColumn(
        TypedColumns,
        "buybox_sort_order",
        each if [seller_health_index] >= 75 then 1
             else if [seller_health_index] >= 60 then 2
             else 3,
        Int64.Type
    )
in
    ValidatedBuyBoxTier;


// -----------------------------------------------------------------------------
// 3. DimBuyer (3x Category Peer-Median Wardrobing Classification)
// -----------------------------------------------------------------------------
let
    Source = Csv.Document(
        File.Contents(pExportFolderPath & "\dim_buyer.csv"),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.None]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    TypedColumns = Table.TransformColumnTypes(
        PromotedHeaders,
        {
            {"buyer_id", type text},
            {"buyer_region", type text},
            {"total_orders", Int64.Type},
            {"returned_orders", Int64.Type},
            {"post_event_returns", Int64.Type},
            {"gross_gmv", Currency.Type},
            {"cogs_and_outbound", Currency.Type},
            {"net_margin_pre_returns", Currency.Type},
            {"reverse_logistics_cost", Currency.Type},
            {"refurbishment_loss", Currency.Type},
            {"net_margin_post_returns", Currency.Type},
            {"primary_category_id", type text},
            {"buyer_return_rate", type number},
            {"buyer_return_rate_pct", type number},
            {"post_event_return_share_pct", type number},
            {"category_peer_median_return_rate", type number},
            {"wardrobing_peer_multiplier", type number},
            {"category_peer_median_return_rate_pct", type number},
            {"is_wardrobing_account", Int64.Type},
            {"total_return_loss", Currency.Type}
        }
    ),
    AddedRiskLabel = Table.AddColumn(
        TypedColumns,
        "wardrobing_risk_tier",
        each if [is_wardrobing_account] = 1 then "Flagged Wardrober (>3x Peer)" else "Normal Buyer",
        type text
    )
in
    AddedRiskLabel;


// -----------------------------------------------------------------------------
// 4. DimCategory
// -----------------------------------------------------------------------------
let
    Source = Csv.Document(
        File.Contents(pExportFolderPath & "\dim_category.csv"),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.None]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    TypedColumns = Table.TransformColumnTypes(
        PromotedHeaders,
        {
            {"category_id", type text},
            {"category_name", type text},
            {"total_orders", Int64.Type},
            {"returned_orders", Int64.Type},
            {"defective_orders", Int64.Type},
            {"post_event_returns", Int64.Type},
            {"gross_gmv", Currency.Type},
            {"cogs_and_outbound", Currency.Type},
            {"net_margin_pre_returns", Currency.Type},
            {"reverse_logistics_cost", Currency.Type},
            {"refurbishment_loss", Currency.Type},
            {"net_margin_post_returns", Currency.Type},
            {"category_peer_median_return_rate", type number},
            {"wardrobing_accounts_count", Int64.Type},
            {"category_return_rate_pct", type number},
            {"category_peer_median_return_rate_pct", type number},
            {"wardrobing_threshold_rate_pct", type number},
            {"target_rev_log_cost", Currency.Type},
            {"return_adjusted_roi_pct", type number}
        }
    )
in
    TypedColumns;


// -----------------------------------------------------------------------------
// 5. DimDate
// -----------------------------------------------------------------------------
let
    Source = Csv.Document(
        File.Contents(pExportFolderPath & "\dim_date.csv"),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.None]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    TypedColumns = Table.TransformColumnTypes(
        PromotedHeaders,
        {
            {"date_key", Int64.Type},
            {"date", type date},
            {"year", Int64.Type},
            {"quarter", type text},
            {"month", Int64.Type},
            {"month_name", type text},
            {"year_month", type text},
            {"day_of_week", type text},
            {"is_weekend", Int64.Type},
            {"is_thu_fri_event_window", Int64.Type}
        }
    )
in
    TypedColumns;
