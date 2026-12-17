"""
Analytics Pydantic Models

Response models for analytics API endpoints (Track 10 Phase 10.2).
"""

from pydantic import BaseModel, Field
from datetime import date as Date, datetime as DateTime
from typing import List, Literal


class AnalyticsSummary(BaseModel):
    """
    KPI card summary with latest platform metrics.
    
    Used by: GET /analytics/summary
    """
    snapshot_date: Date = Field(..., description="Date of the snapshot")
    total_users: int = Field(..., ge=0, description="Total registered users")
    active_users_7d: int = Field(..., ge=0, description="Users active in last 7 days")
    active_users_30d: int = Field(..., ge=0, description="Users active in last 30 days")
    total_transcripts: int = Field(..., ge=0, description="Total transcripts created")
    total_knowledge_nodes: int = Field(..., ge=0, description="Total knowledge nodes created")
    
    class Config:
        json_schema_extra = {
            "example": {
                "snapshot_date": "2026-02-13",
                "total_users": 292,
                "active_users_7d": 45,
                "active_users_30d": 128,
                "total_transcripts": 1523,
                "total_knowledge_nodes": 847
            }
        }


class TimeSeriesPoint(BaseModel):
    """
    Single data point in a time-series chart.
    """
    date: Date = Field(..., description="Date of the data point")
    value: int = Field(..., ge=0, description="Value at this date")
    
    class Config:
        json_schema_extra = {
            "example": {
                "date": "2026-02-13",
                "value": 45
            }
        }


class TimeSeriesResponse(BaseModel):
    """
    Time-series data for charting trends.
    
    Used by: GET /analytics/time-series
    """
    metric: Literal["active_users_7d", "active_users_30d", "total_transcripts", "total_knowledge_nodes"] = Field(
        ..., description="Metric name"
    )
    range: Literal["last_7_days", "last_30_days", "last_90_days"] = Field(
        ..., description="Date range"
    )
    data: List[TimeSeriesPoint] = Field(..., description="Time-series data points")
    
    class Config:
        json_schema_extra = {
            "example": {
                "metric": "active_users_7d",
                "range": "last_30_days",
                "data": [
                    {"date": "2026-02-13", "value": 45},
                    {"date": "2026-02-12", "value": 42},
                    {"date": "2026-02-11", "value": 38}
                ]
            }
        }


class TopUser(BaseModel):
    """
    User with activity counts for leaderboard.
    
    Used by: GET /analytics/top-users
    """
    user_id: str = Field(..., description="User UUID")
    email: str = Field(..., description="User email address")
    transcript_count: int = Field(..., ge=0, description="Number of transcripts created")
    knowledge_node_count: int = Field(..., ge=0, description="Number of knowledge nodes created")
    
    class Config:
        json_schema_extra = {
            "example": {
                "user_id": "cfff83b7-1680-4206-bebb-7de7fdeaf11d",
                "email": "user@example.com",
                "transcript_count": 47,
                "knowledge_node_count": 23
            }
        }


class SystemHealth(BaseModel):
    """
    System health metrics (storage, errors, latency).
    
    Used by: GET /analytics/system-health
    """
    total_storage_gb: float = Field(..., ge=0.0, description="Total S3 storage used (GB)")
    api_error_rate_24h: float = Field(..., ge=0.0, le=100.0, description="API error rate in last 24h (%)")
    avg_query_latency_ms: float = Field(..., ge=0.0, description="Average query latency (ms)")
    last_updated: DateTime = Field(..., description="When health data was last updated")
    
    class Config:
        json_schema_extra = {
            "example": {
                "total_storage_gb": 12.45,
                "api_error_rate_24h": 0.23,
                "avg_query_latency_ms": 45.67,
                "last_updated": "2026-02-13T12:00:00Z"
            }
        }
