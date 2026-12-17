"""
Re-embed all knowledge nodes with the current embedding model.

Run this after changing the embedding model to ensure all nodes are in the
same vector space. Safe to run multiple times (idempotent).

Usage:
    cd backend_v2
    python scripts/reembed_knowledge_nodes.py
"""

import logging
import sys
import os

# Add parent dir to path so imports work
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.services.embedding_service import get_embedding_service
from core.database.connection import get_supabase_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger(__name__)


def reembed_all():
    """Re-embed all knowledge nodes using the current model."""
    supabase = get_supabase_client(use_service_role=True)
    embedding_service = get_embedding_service()

    # Fetch all nodes with content
    result = supabase.table("knowledge_nodes").select("id, content, title").execute()
    nodes = result.data or []
    logger.info("Found %d knowledge nodes to re-embed", len(nodes))

    updated = 0
    errors = 0
    for node in nodes:
        node_id = node["id"]
        text = node.get("content") or node.get("title") or ""
        if not text.strip():
            logger.warning("Node %s has no content, skipping", node_id)
            continue

        try:
            embedding = embedding_service.generate_embedding(text)
            supabase.table("knowledge_nodes").update(
                {"embedding": embedding}
            ).eq("id", node_id).execute()
            updated += 1
        except Exception as exc:
            logger.error("Failed to re-embed node %s: %s", node_id, exc)
            errors += 1

    logger.info("Done. Updated: %d, Errors: %d, Total: %d", updated, errors, len(nodes))


if __name__ == "__main__":
    reembed_all()
