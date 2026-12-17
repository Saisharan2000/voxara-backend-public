"""
FastAPI server entry point for Voice-Notes-AI backend.

Usage:
    Development mode:
        python main.py
    
    Or with uvicorn directly:
        uvicorn api.app:app --reload --host 0.0.0.0 --port 8000

Server will be available at:
    - API: http://localhost:8000
    - Docs: http://localhost:8000/docs
    - Health: http://localhost:8000/health
"""

import uvicorn
import os
import sys
from pathlib import Path

# Add backend_v2 root to path
backend_root = Path(__file__).parent
sys.path.insert(0, str(backend_root))

from core.startup_validation import validate_env


def main():
    """Start the FastAPI server."""
    # Validate environment variables before starting
    validate_env()

    # Get configuration from environment
    host = os.getenv("SERVER_HOST", "0.0.0.0")
    port = int(os.getenv("SERVER_PORT", "8000"))
    reload = os.getenv("SERVER_RELOAD", "true").lower() == "true"
    log_level = os.getenv("LOG_LEVEL", "info").lower()
    
    print("=" * 70)
    print("  Voice-Notes-AI Backend Server")
    print("=" * 70)
    print(f"Starting server at http://{host}:{port}")
    print(f"Reload mode: {'enabled' if reload else 'disabled'}")
    print(f"Log level: {log_level}")
    print("\nEndpoints:")
    print(f"  - Health check: http://localhost:{port}/health")
    print(f"  - API docs: http://localhost:{port}/docs")
    print(f"  - OpenAPI schema: http://localhost:{port}/openapi.json")
    print("=" * 70)
    print()
    
    # Start uvicorn server
    uvicorn.run(
        "api.app:app",
        host=host,
        port=port,
        reload=reload,
        log_level=log_level,
        access_log=True
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Server stopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
