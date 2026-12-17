"""
Async utility: run_sync wraps synchronous blocking calls in the thread pool.

Use this in every `async def` route handler that calls sync Supabase `.execute()`
so the event loop is never blocked during I/O.

Usage:
    result = await run_sync(lambda: supabase.table("t").select("*").execute())
    plan  = await run_sync(_get_user_plan_id, client, user_id)
"""
import asyncio
from typing import Any, Callable, TypeVar

T = TypeVar("T")


async def run_sync(fn: Callable[..., T], *args: Any) -> T:
    """Run a blocking callable in the default thread-pool executor."""
    return await asyncio.to_thread(fn, *args)
