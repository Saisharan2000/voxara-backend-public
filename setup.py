"""
Minimal setup.py to make backend_v2 discoverable by pytest.
This allows pytest to import modules without path hacks.
"""
from setuptools import setup, find_packages

setup(
    name="backend_v2",
    version="0.1.0",
    packages=find_packages(where="."),
    python_requires=">=3.11",
)
