"""
Tests for POST /knowledge/nodes/quick — P1-A1-031 Share Extension backend prep

P1-QA-006: includes column-allowlist guard test to prevent inserting keys that
don't exist in the knowledge_nodes table (root cause of the metadata 500).
"""

import pytest
import inspect
import ast
from api.routers.knowledge import QuickNodeCreate


class TestQuickNodeCreateModel:
    """Test the Pydantic request model."""

    def test_defaults(self):
        node = QuickNodeCreate(content="Hello world")
        assert node.source_type == "share"
        assert node.title is None
        assert node.encrypted_content is None

    def test_source_types(self):
        for st in ("share", "clipboard", "url"):
            node = QuickNodeCreate(content="test", source_type=st)
            assert node.source_type == st

    def test_invalid_source_type(self):
        with pytest.raises(Exception):
            QuickNodeCreate(content="test", source_type="invalid")

    def test_title_optional(self):
        node = QuickNodeCreate(content="test content", title="My Title")
        assert node.title == "My Title"

    def test_content_max_length(self):
        node = QuickNodeCreate(content="a" * 10000)
        assert len(node.content) == 10000

    def test_content_too_long(self):
        with pytest.raises(Exception):
            QuickNodeCreate(content="a" * 10001)

    def test_encryption_fields(self):
        node = QuickNodeCreate(
            content="test",
            encrypted_content="enc_data",
            encryption_iv="iv_data",
            encryption_auth_tag="tag_data",
        )
        assert node.encrypted_content == "enc_data"


# P1-QA-006 — column-allowlist guard: every key in the insert dict must be a
# real column on knowledge_nodes. Catches the "metadata column 500" class of bug
# without requiring a live DB connection.
KNOWLEDGE_NODES_COLUMNS = {
    "id", "user_id", "title", "content", "node_type",
    "source_transcript_id", "source_highlight_start", "source_highlight_end",
    "embedding", "is_deleted", "created_at", "updated_at",
    "encrypted_content", "encryption_iv", "encryption_auth_tag",
    "encryption_key_fingerprint",
}


class TestQuickNodeInsertKeys:
    """Guard: insert dict keys in create_quick_node must be real columns."""

    def _extract_node_data_keys(self):
        """Parse create_quick_node source to find all possible keys in node_data dict."""
        from api.routers.knowledge import create_quick_node
        source = inspect.getsource(create_quick_node)
        tree = ast.parse(source)
        keys = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "node_data":
                        if isinstance(node.value, ast.Dict):
                            for k in node.value.keys:
                                if k is not None and isinstance(k, ast.Constant):
                                    keys.add(k.value)
        return keys

    def test_all_insert_keys_are_real_columns(self):
        keys = self._extract_node_data_keys()
        assert len(keys) > 0, "Could not extract node_data keys from create_quick_node"
        unknown = keys - KNOWLEDGE_NODES_COLUMNS
        assert unknown == set(), (
            f"create_quick_node inserts key(s) not in knowledge_nodes: {unknown}. "
            f"If you added a column, update KNOWLEDGE_NODES_COLUMNS in this test."
        )

    def test_regular_create_node_keys_are_real_columns(self):
        from api.routers.knowledge import create_knowledge_node
        source = inspect.getsource(create_knowledge_node)
        tree = ast.parse(source)
        keys = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "node_data":
                        if isinstance(node.value, ast.Dict):
                            for k in node.value.keys:
                                if k is not None and isinstance(k, ast.Constant):
                                    keys.add(k.value)
        assert len(keys) > 0, "Could not extract node_data keys from create_knowledge_node"
        unknown = keys - KNOWLEDGE_NODES_COLUMNS
        assert unknown == set(), (
            f"create_knowledge_node inserts key(s) not in knowledge_nodes: {unknown}. "
            f"If you added a column, update KNOWLEDGE_NODES_COLUMNS in this test."
        )
