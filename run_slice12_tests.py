"""
Test Runner for Slice 12

Runs all tests with proper PYTHONPATH configuration.
"""
import sys
import os

# Add backend_v2 to path BEFORE importing anything
backend_path = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, backend_path)

# Set environment for subprocess
os.environ['PYTHONPATH'] = backend_path

# Now import pytest
import pytest

# Run tests
result = pytest.main([
    'tests/billing_boundary/',
    '-v',
    '--tb=short'
])

sys.exit(result)
