"""Quick test script for analytics job scheduler."""

import asyncio
from core.jobs.scheduler import init_scheduler, list_jobs, shutdown_scheduler

async def test_scheduler():
    print("🚀 Testing analytics job scheduler...")
    
    # Initialize scheduler
    scheduler = init_scheduler()
    print("✅ Scheduler initialized")
    
    # List registered jobs
    jobs = list_jobs()
    print(f"\n📋 Registered {len(jobs)} job(s):")
    for job in jobs:
        print(f"  - {job['name']}")
        print(f"    Trigger: {job['trigger']}")
        print(f"    Next run: {job['next_run_time']}")
    
    # Give scheduler a moment
    await asyncio.sleep(1)
    
    # Shutdown
    shutdown_scheduler()
    print("\n✅ Scheduler shutdown successfully")
    print("\n🎉 All tests passed!")

# Run with asyncio
asyncio.run(test_scheduler())
