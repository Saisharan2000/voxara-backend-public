"""
Phase 16.4 cleanup invariant tests (T16.4-1 through T16.4-4).

These are static source-inspection tests that assert dead code and
deprecated patterns have been fully removed after the Phase 16.4
cleanup pass.  They run in under 1 s and require no external services.
"""

import inspect
from pathlib import Path

# Resolve workspace-relative paths once at module import time.
_BACKEND_ROOT = Path(__file__).parent.parent


def _src(rel_path: str) -> str:
    """Return the source text of a file relative to backend_v2/."""
    return (_BACKEND_ROOT / rel_path).read_text(encoding="utf-8")


# ─── T16.4-1: nova-3 in nova3_live_engine ────────────────────────────────────

def test_T16_4_1_nova3_model_string_in_live_engine():
    """nova3_live_engine.py must reference the 'nova-3' model string."""
    src = _src("core/stt/nova3_live_engine.py")
    assert "nova-3" in src, (
        "nova3_live_engine.py does not contain the 'nova-3' model string. "
        "Ensure LiveOptions(model='nova-3', ...) is present."
    )


# ─── T16.4-2: NamedTemporaryFile removed from dictation_service ──────────────

def test_T16_4_2_no_NamedTemporaryFile_in_dictation_service():
    """dictation_service.py must not use NamedTemporaryFile."""
    src = _src("api/billing/dictation_service.py")
    # Strip single-line comments before checking, so the note comment doesn't trigger.
    code_lines = [l for l in src.splitlines() if not l.lstrip().startswith("#")]
    src = "\n".join(code_lines)
    assert "NamedTemporaryFile" not in src, (
        "dictation_service.py still uses NamedTemporaryFile. "
        "Replace with tempfile.mkstemp() (see Phase 16.4 spec)."
    )


# ─── T16.4-3: accumulated_text absent from streaming/websocket.py ─────────────

def test_T16_4_3_no_accumulated_text_in_websocket():
    """streaming/websocket.py must not contain 'accumulated_text'."""
    src = _src("streaming/websocket.py")
    assert "accumulated_text" not in src, (
        "streaming/websocket.py still references 'accumulated_text'. "
        "This is dead code from the old buffer-accumulation architecture."
    )


# ─── T16.4-4: handle_dictation absent from websocket.py and adapters.py ──────

def test_T16_4_4_no_handle_dictation_in_websocket():
    """streaming/websocket.py must not reference handle_dictation."""
    src = _src("streaming/websocket.py")
    # Strip comments before checking so doc references don't trigger false positives.
    code_lines = [
        line for line in src.splitlines()
        if not line.lstrip().startswith("#")
    ]
    code_only = "\n".join(code_lines)
    assert "handle_dictation" not in code_only, (
        "streaming/websocket.py still references 'handle_dictation' in code "
        "(comments are allowed). Remove the import or call site."
    )


def test_T16_4_4b_no_handle_dictation_in_adapters():
    """streaming/adapters.py must not reference handle_dictation in code."""
    src = _src("streaming/adapters.py")
    code_lines = [
        line for line in src.splitlines()
        if not line.lstrip().startswith("#")
    ]
    code_only = "\n".join(code_lines)
    assert "handle_dictation" not in code_only, (
        "streaming/adapters.py still references 'handle_dictation' in code. "
        "The function was removed in Phase 16.2."
    )
