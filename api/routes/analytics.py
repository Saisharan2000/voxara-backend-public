"""
Analytics API Routes

Dashboard endpoints for founder analytics (Track 10 Phase 10.2).
All endpoints require founder or admin role.

Endpoints:
- GET /analytics/summary - KPI cards (latest metrics)
- GET /analytics/time-series - Chart data for trends
- GET /analytics/top-users - Most active users
- GET /analytics/system-health - Storage, errors, latency
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from typing import List, Literal, Optional
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync
from core.middleware.auth import require_founder
from api.models.analytics import (
    AnalyticsSummary,
    TimeSeriesResponse,
    TimeSeriesPoint,
    TopUser,
    SystemHealth,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
async def get_analytics_summary(
    current_user = Depends(require_founder)
):
    """
    Get KPI card summary (latest snapshot).
    
    Returns:
        AnalyticsSummary with latest platform metrics
        
    Requires:
        Founder or admin role
        
    Example:
        GET /analytics/summary
        
        Response:
        {
            "snapshot_date": "2026-02-13",
            "total_users": 292,
            "active_users_7d": 45,
            "active_users_30d": 128,
            "total_transcripts": 1523,
            "total_knowledge_nodes": 847
        }
    """
    try:
        db = get_supabase_client(use_service_role=True)
        
        # Query latest snapshot
        response = await run_sync(
            lambda: db.table("analytics_daily_snapshots").select("*").order(
                "snapshot_date", desc=True
            ).limit(1).execute()
        )
        
        if not response.data:
            raise HTTPException(
                status_code=404,
                detail="No analytics snapshots found. Run daily aggregation job first."
            )
        
        snapshot = response.data[0]
        
        return AnalyticsSummary(
            snapshot_date=snapshot["snapshot_date"],
            total_users=snapshot["total_users"],
            active_users_7d=snapshot["active_users_7d"],
            active_users_30d=snapshot["active_users_30d"],
            total_transcripts=snapshot["total_transcripts"],
            total_knowledge_nodes=snapshot["total_knowledge_nodes"],
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch summary: {str(e)}")


@router.get("/time-series", response_model=TimeSeriesResponse)
async def get_time_series(
    metric: Literal["active_users_7d", "active_users_30d", "total_transcripts", "total_knowledge_nodes"] = Query(
        ..., description="Metric to retrieve time-series data for"
    ),
    range: Literal["last_7_days", "last_30_days", "last_90_days"] = Query(
        "last_30_days", description="Date range for time-series"
    ),
    current_user = Depends(require_founder)
):
    """
    Get time-series data for charts.
    
    Args:
        metric: Which metric to retrieve (active_users_7d, active_users_30d, total_transcripts, total_knowledge_nodes)
        range: Date range (last_7_days, last_30_days, last_90_days)
        
    Returns:
        TimeSeriesResponse with data points for charting
        
    Requires:
        Founder or admin role
        
    Example:
        GET /analytics/time-series?metric=active_users_7d&range=last_30_days
        
        Response:
        {
            "metric": "active_users_7d",
            "range": "last_30_days",
            "data": [
                {"date": "2026-02-13", "value": 45},
                {"date": "2026-02-12", "value": 42},
                ...
            ]
        }
    """
    try:
        # Calculate date range
        range_days = {
            "last_7_days": 7,
            "last_30_days": 30,
            "last_90_days": 90,
        }
        days = range_days[range]
        start_date = date.today() - timedelta(days=days)
        
        db = get_supabase_client(use_service_role=True)
        
        # Query snapshots for date range
        _metric = metric
        _start = start_date.isoformat()
        response = await run_sync(
            lambda: db.table("analytics_daily_snapshots").select(
                f"snapshot_date, {_metric}"
            ).gte("snapshot_date", _start).order(
                "snapshot_date", desc=False
            ).execute()
        )
        
        if not response.data:
            raise HTTPException(
                status_code=404,
                detail=f"No data found for range {range}"
            )
        
        # Transform to time-series points
        data_points = [
            TimeSeriesPoint(
                date=row["snapshot_date"],
                value=row[metric]
            )
            for row in response.data
        ]
        
        return TimeSeriesResponse(
            metric=metric,
            range=range,
            data=data_points
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch time-series: {str(e)}")


@router.get("/top-users", response_model=List[TopUser])
async def get_top_users(
    limit: int = Query(10, le=50, ge=1, description="Number of top users to return"),
    metric: Literal["transcripts", "knowledge_nodes"] = Query(
        "transcripts", description="Metric to rank users by"
    ),
    current_user = Depends(require_founder)
):
    """
    Get top N users by transcript or knowledge node count.
    
    Args:
        limit: Number of top users to return (1-50, default: 10)
        metric: Rank by transcripts or knowledge_nodes
        
    Returns:
        List of TopUser objects with rankings
        
    Requires:
        Founder or admin role
        
    Example:
        GET /analytics/top-users?limit=10&metric=transcripts
        
        Response:
        [
            {
                "user_id": "uuid...",
                "email": "user@example.com",
                "transcript_count": 47,
                "knowledge_node_count": 23
            },
            ...
        ]
    """
    try:
        db = get_supabase_client(use_service_role=True)
        
        # Try optimized Postgres function first (Migration 025)
        _metric = metric
        _limit = limit
        try:
            if _metric == "transcripts":
                response = await run_sync(
                    lambda: db.rpc("get_top_users_by_transcripts", {"p_limit": _limit}).execute()
                )
            else:
                response = await run_sync(
                    lambda: db.rpc("get_top_users_by_knowledge_nodes", {"p_limit": _limit}).execute()
                )

            if response.data:
                # Transform function response
                return [
                    TopUser(
                        user_id=row["user_id"],
                        email=row["email"],
                        transcript_count=row["transcript_count"],
                        knowledge_node_count=row["knowledge_node_count"]
                    )
                    for row in response.data
                ]
        except Exception:
            pass  # Fall through to manual query if function doesn't exist

        # Fallback: Use simple query if Postgres function not available
        # Get all users with counts — run the whole loop in one thread to avoid
        # dispatching a thread per user (N+1 thread overhead).
        def _fallback_top_users():
            users_response = db.table("users").select("id, email").limit(_limit).execute()
            rows = []
            for user in users_response.data:
                transcript_count = db.table("transcripts").select(
                    "id", count="exact"
                ).eq("user_id", user["id"]).execute().count
                node_count = db.table("knowledge_nodes").select(
                    "id", count="exact"
                ).eq("user_id", user["id"]).execute().count
                rows.append((user, transcript_count, node_count))
            return rows

        fallback_rows = await run_sync(_fallback_top_users)

        top_users = []
        for user, transcript_count, node_count in fallback_rows:
            
            if metric == "transcripts" and transcript_count == 0:
                continue
            if metric == "knowledge_nodes" and node_count == 0:
                continue
            
            top_users.append(TopUser(
                user_id=user["id"],
                email=user["email"],
                transcript_count=transcript_count,
                knowledge_node_count=node_count
            ))
        
        # Sort by metric
        if metric == "transcripts":
            top_users.sort(key=lambda x: x.transcript_count, reverse=True)
        else:
            top_users.sort(key=lambda x: x.knowledge_node_count, reverse=True)
        
        return top_users[:limit]
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch top users: {str(e)}")


@router.get("/system-health", response_model=SystemHealth)
async def get_system_health(
    current_user = Depends(require_founder)
):
    """
    Get system health metrics.
    
    Returns:
        SystemHealth with storage, error rate, and latency metrics
        
    Requires:
        Founder or admin role
        
    Example:
        GET /analytics/system-health
        
        Response:
        {
            "total_storage_gb": 12.45,
            "api_error_rate_24h": 0.23,
            "avg_query_latency_ms": 45.67,
            "last_updated": "2026-02-13T12:00:00Z"
        }
    """
    try:
        db = get_supabase_client(use_service_role=True)
        
        # Query latest snapshot for system metrics
        response = await run_sync(
            lambda: db.table("analytics_daily_snapshots").select(
                "total_storage_gb, api_error_rate_24h, avg_query_latency_ms, created_at"
            ).order("snapshot_date", desc=True).limit(1).execute()
        )
        
        if not response.data:
            raise HTTPException(
                status_code=404,
                detail="No system health data found"
            )
        
        snapshot = response.data[0]
        
        return SystemHealth(
            total_storage_gb=float(snapshot["total_storage_gb"] or 0.0),
            api_error_rate_24h=float(snapshot["api_error_rate_24h"] or 0.0),
            avg_query_latency_ms=float(snapshot["avg_query_latency_ms"] or 0.0),
            last_updated=snapshot["created_at"]
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch system health: {str(e)}")


# ---------------------------------------------------------------------------
# Track 43 Phase 5: Cost Analytics — founder-only cost breakdown
# ---------------------------------------------------------------------------

founder_router = APIRouter(prefix="/founder", tags=["Founder"])


class ProviderCost(BaseModel):
    provider: str
    total_cost_usd: float
    total_units: float
    unit_type: str
    event_count: int


class CostSummaryResponse(BaseModel):
    period: str = Field(description="YYYY-MM period")
    total_cost_usd: float
    by_provider: list[ProviderCost]


@founder_router.get("/cost-summary", response_model=CostSummaryResponse)
async def get_cost_summary(
    period: Optional[str] = Query(
        None, description="YYYY-MM period (defaults to current month)"
    ),
    current_user=Depends(require_founder),
):
    """
    Track 43 Phase 5: Cost breakdown by provider for the given month.

    Returns aggregated cost_events grouped by provider.
    """
    if not period:
        period = datetime.now(timezone.utc).strftime("%Y-%m")

    start = f"{period}-01T00:00:00Z"
    # Next month start
    year, month = int(period[:4]), int(period[5:7])
    if month == 12:
        end = f"{year + 1}-01-01T00:00:00Z"
    else:
        end = f"{year}-{month + 1:02d}-01T00:00:00Z"

    try:
        db = get_supabase_client(use_service_role=True)

        response = await run_sync(
            lambda: db.table("cost_events")
            .select("provider, cost_usd, units, unit_type")
            .gte("created_at", start)
            .lt("created_at", end)
            .execute()
        )

        rows = response.data or []

        # Aggregate by provider
        agg: dict[str, dict] = {}
        for row in rows:
            p = row["provider"]
            if p not in agg:
                agg[p] = {"cost": 0.0, "units": 0.0, "unit_type": row.get("unit_type", "tokens"), "count": 0}
            agg[p]["cost"] += float(row.get("cost_usd", 0) or 0)
            agg[p]["units"] += float(row.get("units", 0) or 0)
            agg[p]["count"] += 1

        by_provider = [
            ProviderCost(
                provider=p,
                total_cost_usd=round(v["cost"], 6),
                total_units=round(v["units"], 2),
                unit_type=v["unit_type"],
                event_count=v["count"],
            )
            for p, v in sorted(agg.items())
        ]

        total = sum(pc.total_cost_usd for pc in by_provider)

        return CostSummaryResponse(
            period=period,
            total_cost_usd=round(total, 6),
            by_provider=by_provider,
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch cost summary: {str(e)}")
