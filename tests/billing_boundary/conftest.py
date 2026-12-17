"""
Conftest for billing_boundary tests.

Ensures correct import resolution.
"""
import sys
from pathlib import Path

# Get backend_v2 root (3 levels up from this file)
test_file_path = Path(__file__).parent  # tests/api/billing_boundary
api_test_path = test_file_path.parent  # tests/api
tests_path = api_test_path.parent  # tests
backend_v2_root = tests_path.parent  # backend_v2

# Ensure backend_v2 root is first in path (higher priority than tests/)
path_str = str(backend_v2_root)
if path_str in sys.path:
    sys.path.remove(path_str)
sys.path.insert(0, path_str)
