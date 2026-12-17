"""Check search result format."""
import asyncio
from api.services.search_engine import SearchEngine
from core.database.connection import get_supabase_client
from uuid import UUID

async def main():
    engine = SearchEngine(get_supabase_client(use_service_role=True))
    results = await engine.hybrid_search(
        query='Python',
        user_id=UUID('00000000-0000-0000-0000-000000000001'),
        limit=10
    )
    print(f"Results: {len(results)}")
    if results:
        print(f"First result keys: {list(results[0].keys())}")
        print(f"First result: {results[0]}")

asyncio.run(main())
