"""
Grievances Router — Track 26 Legal Compliance.

POST /api/grievances
  Accept a user grievance and store it in the `grievances` table.
  Auth: JWT required.
  Returns 201 with the grievance id and a confirmation message.
"""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.dependencies import get_current_user_id
from core.database.connection import get_supabase_client
from core.database.async_utils import run_sync

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/grievances", tags=["Grievances"])


# ============================================================================
# MODELS
# ============================================================================

class GrievanceRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=5000)


class GrievanceResponse(BaseModel):
    id: str
    status: str
    message: str


# ============================================================================
# ENDPOINT
# ============================================================================

@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=GrievanceResponse,
    summary="Submit a grievance",
    description=(
        "Stores a user grievance in the `grievances` table. "
        "Response is guaranteed within 30 days as required by Indian IT Rules 2021."
    ),
)
async def submit_grievance(
    body: GrievanceRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> GrievanceResponse:
    supabase = get_supabase_client()

    try:
        result = await run_sync(
            lambda: supabase.table("grievances")
            .insert(
                {
                    "user_id": str(user_id),
                    "subject": body.subject,
                    "description": body.description,
                    "status": "open",
                }
            )
            .execute()
        )
    except Exception as exc:
        logger.error(f"[grievances] Failed to insert grievance for user {user_id}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to record grievance. Please try again.",
        )

    if not result.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to record grievance. Please try again.",
        )

    row = result.data[0]
    logger.info(f"[grievances] Grievance {row['id']} created for user {user_id}")

    return GrievanceResponse(
        id=row["id"],
        status=row["status"],
        message="Grievance received. We will respond within 30 days.",
    )
