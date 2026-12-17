import subprocess
import sys

result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/test_search.py", "-v", "--tb=no"],
    capture_output=True,
    text=True,
    cwd=r"c:\Users\<user>\Desktop\voice-notes-ai\backend_v2"
)

print(result.stdout)
print(result.stderr)
print(f"\n Exit code: {result.returncode}")
