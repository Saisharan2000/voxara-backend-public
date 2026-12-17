"""
Unit tests for the Follow-up Engine (api/services/followup_engine.py).

Slice 2: standalone distill+decide service on the context-graph schema.

Everything runs fully offline — NO network, NO real DB, NO real LLM, NO real
embedding model. We:
  - inject a FakeSupabase (a tiny in-memory query-builder) into ThreadService,
  - inject a FakeEmbeddingService (deterministic cosine) into ThreadService,
  - patch followup_engine._resolve_internal_user_id (auth uid → internal id),
  - patch followup_engine._call_classify_llm + get_embedding_service for
    classify_turn tests.

Run: python -m pytest tests/api/test_followup_engine.py -q
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

# ---------------------------------------------------------------------------
# Path setup + heavy ML dependency mocks (before importing the module)
# ---------------------------------------------------------------------------
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

for _mod in [
    "sentence_transformers",
    "sentence_transformers.models",
    "sentence_transformers.util",
    "huggingface_hub",
    "huggingface_hub.utils",
    "transformers",
    "boto3",
    "botocore",
    "botocore.exceptions",
]:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

import pytest  # noqa: E402

from cryptography.fernet import Fernet  # noqa: E402

from core import context_crypto  # noqa: E402
from api.services import followup_engine as fe  # noqa: E402
from api.services.followup_engine import (  # noqa: E402
    Classification,
    ThreadService,
    classify_turn,
    INTENT_OPEN_SITUATION,
    INTENT_DECISION_PENDING,
    INTENT_HEAVY_EMOTIONAL,
    INTENT_RESOLVED,
    INTENT_FLEETING,
    INTENT_FACTUAL,
    STATUS_OPEN,
    STATUS_OPTED_OUT,
    STATUS_COMPLETE,
    STATUS_DORMANT,
    FOLLOW_UP_TURN_CAP,
    MERGE_RELATION,
    VALID_INTENTS,
)

INTERNAL_UID = "11111111-1111-1111-1111-111111111111"


# Context-layer encryption key for every test (v0.1: the engine encrypts content
# on write + decrypts on read; entity exact-match is via the keyed entity_hash).
# Without a key the crypto seam fail-closes (raises) — see TestContextCrypto.
@pytest.fixture(autouse=True)
def _context_enc_key(monkeypatch):
    monkeypatch.setenv(context_crypto.ENV_KEY_NAME, Fernet.generate_key().decode("ascii"))
    context_crypto.reset_cache()
    yield
    context_crypto.reset_cache()


# ===========================================================================
# Fakes
# ===========================================================================

class FakeQuery:
    """A chainable query builder over an in-memory table (list of dict rows).

    Supports the subset the service uses: select/insert/update, eq/in_/not_.is_/
    lt/limit, and execute(). Filters are applied lazily at execute().
    """

    def __init__(self, db, table_name):
        self._db = db
        self._table = table_name
        self._op = None
        self._payload = None
        self._filters = []          # list of (kind, *args)
        self._not = False

    # -- builders --
    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, row):
        self._op = "insert"
        self._payload = row
        return self

    def update(self, patch):
        self._op = "update"
        self._payload = patch
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, list(vals)))
        return self

    @property
    def not_(self):
        self._not = True
        return self

    def is_(self, col, val):
        # only "not_.is_(col, 'null')" is used → keep rows where col is not None
        kind = "not_is_null" if self._not else "is_null"
        self._not = False
        self._filters.append((kind, col, val))
        return self

    def lt(self, col, val):
        self._filters.append(("lt", col, val))
        return self

    def limit(self, _n):
        return self

    # -- matching --
    def _matches(self, row):
        for f in self._filters:
            kind = f[0]
            col = f[1]
            if kind == "eq" and row.get(col) != f[2]:
                return False
            if kind == "in" and row.get(col) not in f[2]:
                return False
            if kind == "not_is_null" and row.get(col) is None:
                return False
            if kind == "is_null" and row.get(col) is not None:
                return False
            if kind == "lt":
                if row.get(col) is None or not (str(row.get(col)) < str(f[2])):
                    return False
        return True

    # -- execute --
    def execute(self):
        rows = self._db.tables.setdefault(self._table, [])
        if self._op == "insert":
            new_row = dict(self._payload)
            new_row.setdefault("id", str(uuid4()))
            # mirror the schema default so status checks work post-insert
            if self._table == "context_nodes":
                new_row.setdefault("status", STATUS_OPEN)
                new_row.setdefault("updated_at", "2026-06-27T00:00:00+00:00")
            rows.append(new_row)
            self._db.log.append((self._table, "insert", new_row))
            return MagicMock(data=[dict(new_row)])

        if self._op == "update":
            matched = [r for r in rows if self._matches(r)]
            for r in matched:
                r.update(self._payload)
            self._db.log.append((self._table, "update", self._payload, len(matched)))
            return MagicMock(data=[dict(r) for r in matched])

        if self._op == "delete":
            matched = [r for r in rows if self._matches(r)]
            survivors = [r for r in rows if not self._matches(r)]
            self._db.tables[self._table] = survivors
            self._db.log.append((self._table, "delete", len(matched)))
            return MagicMock(data=[dict(r) for r in matched])

        # select
        matched = [dict(r) for r in rows if self._matches(r)]
        return MagicMock(data=matched)


class FakeSupabase:
    """In-memory stand-in for the supabase admin client."""

    def __init__(self):
        self.tables = {}     # name -> list[dict]
        self.log = []        # audit of writes for assertions

    def table(self, name):
        return FakeQuery(self, name)

    def seed(self, table, row):
        self.tables.setdefault(table, []).append(dict(row))
        return row


class FakeEmbeddingService:
    """Deterministic embedding/cosine — no model. Cosine via dot/norms."""

    def calculate_similarity(self, a, b):
        if not a or not b or len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na = sum(x * x for x in a) ** 0.5
        nb = sum(y * y for y in b) ** 0.5
        if na == 0 or nb == 0:
            return 0.0
        return max(0.0, min(1.0, dot / (na * nb)))

    def generate_embedding(self, text):
        # not used in ThreadService tests (we pass embeddings in classifications)
        return [0.0] * 384


def _make_service():
    db = FakeSupabase()
    svc = ThreadService(supabase_admin=db, embedding_service=FakeEmbeddingService())
    return svc, db


def _classification(**kw):
    base = dict(
        intent=INTENT_OPEN_SITUATION,
        open_gap="did they see a doctor?",
        topic_label="health: fever",
        entity="fever",
        embedding=[1.0, 0.0, 0.0],
    )
    base.update(kw)
    return Classification(**base)


# Auto-resolve auth uid → internal id for every test touching the DB.
@pytest.fixture(autouse=True)
def _patch_resolve():
    with patch.object(fe, "_resolve_internal_user_id", return_value=INTERNAL_UID):
        yield


# ===========================================================================
# classify_turn — JSON parse + malformed fallback
# ===========================================================================

class TestClassifyTurn:
    async def test_parses_well_formed_json(self):
        raw = (
            '{"intent": "open_situation", "open_gap": "did they see a doctor?", '
            '"topic_label": "health: fever", "entity": "fever"}'
        )
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value=raw)),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.1] * 384),
            ),
        ):
            c = await classify_turn("running a fever, want to see a doctor")

        assert c.intent == INTENT_OPEN_SITUATION
        assert c.open_gap == "did they see a doctor?"
        assert c.topic_label == "health: fever"
        assert c.entity == "fever"
        assert len(c.embedding) == 384  # 384-dim via the existing service

    async def test_malformed_json_falls_back_to_fleeting(self):
        with (
            patch.object(
                fe, "_call_classify_llm",
                new=AsyncMock(return_value="not json at all <<<"),
            ),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.2] * 384),
            ),
        ):
            c = await classify_turn("hello there")

        assert c.intent == INTENT_FLEETING
        assert c.open_gap is None
        # embedding still computed even when the LLM output is junk
        assert len(c.embedding) == 384

    async def test_unknown_intent_falls_back(self):
        with (
            patch.object(
                fe, "_call_classify_llm",
                new=AsyncMock(return_value='{"intent": "banana"}'),
            ),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.0] * 384),
            ),
        ):
            c = await classify_turn("x")
        assert c.intent == INTENT_FLEETING

    async def test_llm_exception_falls_back_no_raise(self):
        with (
            patch.object(
                fe, "_call_classify_llm",
                new=AsyncMock(side_effect=RuntimeError("groq down")),
            ),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.3] * 384),
            ),
        ):
            c = await classify_turn("something")
        assert c.intent == INTENT_FLEETING
        assert c.open_gap is None

    async def test_strips_markdown_fence(self):
        raw = '```json\n{"intent": "factual", "entity": "coffee"}\n```'
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value=raw)),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.0] * 384),
            ),
        ):
            c = await classify_turn("I drink coffee")
        assert c.intent == INTENT_FACTUAL
        assert c.entity == "coffee"

    async def test_gap_dropped_for_non_open_loop(self):
        # Model wrongly attaches a gap to a 'resolved' turn → we drop it.
        raw = '{"intent": "resolved", "open_gap": "stray gap"}'
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value=raw)),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.0] * 384),
            ),
        ):
            c = await classify_turn("yes, all good now")
        assert c.intent == INTENT_RESOLVED
        assert c.open_gap is None

    async def test_empty_text_safe_default_no_llm(self):
        called = AsyncMock()
        with patch.object(fe, "_call_classify_llm", new=called):
            c = await classify_turn("   ")
        assert c.intent == INTENT_FLEETING
        called.assert_not_called()  # never call the LLM for empty text

    async def test_parses_heavy_emotional_with_gentle_gap(self):
        # heavy_emotional is part of the canonical 6-intent taxonomy and carries a
        # gentle presence-check gap (NOT a probe). The classifier returns it; the
        # engine keeps it under a single-follow-up cap (see TestDecideFollowUp).
        raw = (
            '{"intent": "heavy_emotional", "open_gap": "how are you holding up?", '
            '"topic_label": "grief", "entity": "dad"}'
        )
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value=raw)),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.1] * 384),
            ),
        ):
            c = await classify_turn("I really miss my dad today, it's been so heavy")
        assert c.intent == INTENT_HEAVY_EMOTIONAL
        assert c.open_gap == "how are you holding up?"
        assert c.is_open_loop is True  # heavy_emotional CAN carry a (gentle) follow-up

    def test_taxonomy_has_exactly_the_six_canonical_intents(self):
        # Guards the spec §D taxonomy: exactly six, including heavy_emotional.
        assert VALID_INTENTS == frozenset({
            INTENT_OPEN_SITUATION,
            INTENT_DECISION_PENDING,
            INTENT_HEAVY_EMOTIONAL,
            INTENT_RESOLVED,
            INTENT_FLEETING,
            INTENT_FACTUAL,
        })


# ===========================================================================
# record_message — provenance anchor
# ===========================================================================

class TestRecordMessage:
    async def test_inserts_encrypted_text_and_returns_id(self):
        # v0.1: text is encrypted at rest (text_enc) and the deprecated plaintext
        # `text` column is NULL. The stored ciphertext round-trips back to "hi".
        svc, db = _make_service()
        mid = await svc.record_message(uuid4(), "user", "hi", source="voice")
        assert isinstance(mid, str)
        rows = db.tables["context_messages"]
        assert len(rows) == 1
        stored = rows[0]
        assert stored["text"] is None                       # plaintext NOT stored
        assert stored["text_enc"] is not None                # ciphertext present
        assert stored["text_enc"] != "hi"                    # actually encrypted
        assert context_crypto.decrypt(stored["text_enc"]) == "hi"  # round-trips
        assert stored["user_id"] == INTERNAL_UID
        assert stored["source"] == "voice"

    async def test_note_backed_turn_stores_no_text(self):
        # A note-backed turn references the encrypted note by id and stores NO text
        # (neither plaintext nor ciphertext) — S2 minimize/reference.
        svc, db = _make_service()
        kn_id = str(uuid4())
        await svc.record_message(
            uuid4(), "user", "should not be stored", source="voice",
            knowledge_node_id=kn_id,
        )
        stored = db.tables["context_messages"][0]
        assert stored["text"] is None
        assert stored["text_enc"] is None
        assert stored["knowledge_node_id"] == kn_id


# ===========================================================================
# attach_or_create — entity match / similarity match / new
# ===========================================================================

class TestAttachOrCreate:
    async def test_creates_new_node_when_no_match(self):
        svc, db = _make_service()
        c = _classification()
        node = await svc.attach_or_create(uuid4(), c, "msg-1")

        # Returned node is the DECRYPTED view — plaintext field names round-trip.
        assert node["status"] == STATUS_OPEN
        assert node["provenance"] == ["msg-1"]
        assert node["entity"] == "fever"
        assert node["topic_label"] == "health: fever"
        assert len(db.tables["context_nodes"]) == 1

        # v0.1 at-rest shape: plaintext content cols NULL, *_enc populated (and
        # actually encrypted), entity_hash stored for the lookup path.
        stored = db.tables["context_nodes"][0]
        assert stored["entity"] is None
        assert stored["topic_label"] is None
        assert stored["label"] is None
        assert stored["entity_enc"] is not None and stored["entity_enc"] != "fever"
        assert context_crypto.decrypt(stored["entity_enc"]) == "fever"
        assert context_crypto.decrypt(stored["topic_label_enc"]) == "health: fever"
        assert context_crypto.decrypt(stored["open_gap_enc"]) == "did they see a doctor?"
        assert stored["entity_hash"] == context_crypto.entity_hash("fever")

    async def test_attaches_on_exact_entity_match(self):
        # Exact-match is now via the keyed entity_hash (not plaintext entity), so
        # the seeded node carries the hash the engine will look up.
        svc, db = _make_service()
        db.seed("context_nodes", {
            "id": "node-A", "user_id": INTERNAL_UID, "status": STATUS_OPEN,
            "entity": None, "entity_enc": context_crypto.encrypt("fever"),
            "entity_hash": context_crypto.entity_hash("fever"),
            "provenance": ["old-msg"], "embedding": None,
        })
        c = _classification(entity="fever", embedding=[])
        node = await svc.attach_or_create(uuid4(), c, "msg-2")

        assert node["id"] == "node-A"
        assert "msg-2" in node["provenance"]
        assert "old-msg" in node["provenance"]
        # the decrypted view rehydrates the entity from entity_enc
        assert node["entity"] == "fever"
        # no new node created — attach, not create
        assert len(db.tables["context_nodes"]) == 1

    async def test_attaches_on_embedding_similarity(self):
        svc, db = _make_service()
        # No entity match (different entity) but high cosine similarity → attach.
        db.seed("context_nodes", {
            "id": "node-sim", "user_id": INTERNAL_UID, "status": STATUS_OPEN,
            "entity": "something-else", "provenance": ["old"],
            "embedding": [1.0, 0.0, 0.0],
        })
        c = _classification(entity=None, embedding=[1.0, 0.0, 0.0])
        node = await svc.attach_or_create(uuid4(), c, "msg-3")

        assert node["id"] == "node-sim"
        assert "msg-3" in node["provenance"]
        assert len(db.tables["context_nodes"]) == 1

    async def test_no_attach_when_similarity_below_threshold(self):
        svc, db = _make_service()
        db.seed("context_nodes", {
            "id": "node-far", "user_id": INTERNAL_UID, "status": STATUS_OPEN,
            "entity": "x", "provenance": ["old"], "embedding": [0.0, 1.0, 0.0],
        })
        # orthogonal vectors → cosine 0 → below threshold → create new
        c = _classification(entity=None, embedding=[1.0, 0.0, 0.0])
        node = await svc.attach_or_create(uuid4(), c, "msg-4")

        assert node["id"] != "node-far"
        assert len(db.tables["context_nodes"]) == 2


# ===========================================================================
# decide_follow_up — per intent + cap + status
# ===========================================================================

class TestDecideFollowUp:
    def _open_node(self, provenance=None):
        return {
            "id": "n", "status": STATUS_OPEN,
            "provenance": provenance or ["m1"],
        }

    def test_open_situation_with_gap_asks(self):
        svc, _ = _make_service()
        ask, q = svc.decide_follow_up(self._open_node(), _classification())
        assert ask is True
        assert q == "did they see a doctor?"

    def test_decision_pending_with_gap_asks(self):
        svc, _ = _make_service()
        c = _classification(intent=INTENT_DECISION_PENDING, open_gap="which job?")
        ask, q = svc.decide_follow_up(self._open_node(), c)
        assert ask is True
        assert q == "which job?"

    def test_heavy_emotional_with_gentle_gap_asks_once(self):
        # heavy_emotional → a gentle, optional check-in. The disposition asks (one
        # gentle presence question), and the gap returned is the gentle check-in —
        # never a probe / advice (that constraint lives in the classifier prompt).
        svc, _ = _make_service()
        c = _classification(
            intent=INTENT_HEAVY_EMOTIONAL, open_gap="how are you holding up?"
        )
        ask, q = svc.decide_follow_up(self._open_node(), c)
        assert ask is True
        assert q == "how are you holding up?"

    def test_heavy_emotional_without_gap_does_not_ask(self):
        # No gentle gap → no question (presence is the answer surface's job, not a probe).
        svc, _ = _make_service()
        c = _classification(intent=INTENT_HEAVY_EMOTIONAL, open_gap=None)
        assert svc.decide_follow_up(self._open_node(), c) == (False, None)

    def test_heavy_emotional_capped_to_single_follow_up(self):
        # decision_pending / heavy_emotional are offered AT MOST ONCE (cap=1):
        # provenance length-1 == 1 means one follow-up already asked → stop.
        svc, _ = _make_service()
        # 1 turn already asked (2 provenance msgs) → at the single cap → no second ask.
        node = self._open_node(provenance=["m1", "m2"])
        for intent, gap in (
            (INTENT_HEAVY_EMOTIONAL, "how are you holding up?"),
            (INTENT_DECISION_PENDING, "which way are you leaning?"),
        ):
            c = _classification(intent=intent, open_gap=gap)
            ask, _ = svc.decide_follow_up(node, c)
            assert ask is False, f"{intent} should be capped at one follow-up"

    def test_open_situation_still_multi_turn_under_cap(self):
        # By contrast, open_situation keeps the multi-turn caring loop (cap=3):
        # one follow-up asked (2 provenance) → it still asks.
        svc, _ = _make_service()
        node = self._open_node(provenance=["m1", "m2"])
        ask, _ = svc.decide_follow_up(node, _classification())  # open_situation default
        assert ask is True

    # ACTIVE BY DEFAULT (founder 2026-07-05): the engine ELICITS context — every
    # substantive turn on an open thread engages, whatever the intent label. These
    # replace the old "resolved/fleeting/factual never ask" tests: the 8b classifier's
    # 'fleeting' bucket proved over-greedy (a rich wedding note classified fleeting),
    # so the ask no longer depends on intent — intent only shapes tone, caps, and the
    # heavy_emotional exemption.
    def test_resolved_asks_with_topic_anchor(self):
        svc, _ = _make_service()
        c = _classification(intent=INTENT_RESOLVED, open_gap=None)
        ask, anchor = svc.decide_follow_up(self._open_node(), c)
        assert ask is True
        assert anchor == "health: fever"  # topic_label fallback anchor

    def test_fleeting_asks_active_default(self):
        svc, _ = _make_service()
        c = _classification(intent=INTENT_FLEETING, open_gap=None)
        ask, _ = svc.decide_follow_up(self._open_node(), c)
        assert ask is True

    def test_factual_asks_active_default(self):
        svc, _ = _make_service()
        c = _classification(intent=INTENT_FACTUAL, open_gap=None)
        ask, _ = svc.decide_follow_up(self._open_node(), c)
        assert ask is True

    def test_no_signal_at_all_still_asks_with_empty_anchor(self):
        # Even a turn with no gap/topic/entity engages (anchor "" → the endpoint
        # falls back to the bridge or the generic follow-up).
        svc, _ = _make_service()
        c = _classification(intent=INTENT_FLEETING, open_gap=None, topic_label=None, entity=None)
        ask, anchor = svc.decide_follow_up(self._open_node(), c)
        assert ask is True
        assert anchor == ""

    def test_open_loop_without_gap_asks_with_topic_anchor(self):
        # An open-loop intent worth engaging still EARNS a follow-up even when the
        # classifier named no gap — anchored on the topic (the caller phrases it into
        # a nudge). heavy_emotional stays exempt (see test above).
        svc, _ = _make_service()
        c = _classification(open_gap=None)  # default intent = open_situation
        ask, anchor = svc.decide_follow_up(self._open_node(), c)
        assert ask is True
        assert anchor == "health: fever"  # topic_label fallback anchor

    def test_related_prior_turn_bridges_even_when_not_open_loop(self):
        # The cross-transcript bridge: a turn that ATTACHED to an existing thread
        # (provenance > 1) earns a follow-up regardless of intent — even a resolved
        # "had a blast at the party" bridges back to the earlier plan.
        svc, _ = _make_service()
        node = self._open_node(provenance=["m1", "m2"])  # today attached → prior exists
        c = _classification(intent=INTENT_RESOLVED, open_gap=None)
        ask, anchor = svc.decide_follow_up(node, c)
        assert ask is True

    def test_heavy_emotional_gapless_is_the_only_silent_intent(self):
        # Under the active-by-default policy the ONLY intent-based silence left is
        # heavy_emotional without a gentle gap (presence, never a probe). Every other
        # intent engages on a fresh open thread.
        svc, _ = _make_service()
        c = _classification(intent=INTENT_HEAVY_EMOTIONAL, open_gap=None)
        assert svc.decide_follow_up(self._open_node(), c) == (False, None)

    def test_turn_cap_blocks_further_asks(self):
        svc, _ = _make_service()
        # provenance length - 1 == cap → at cap → no ask
        prov = ["m" + str(i) for i in range(FOLLOW_UP_TURN_CAP + 1)]
        node = self._open_node(provenance=prov)
        assert svc._turns_asked(node) >= FOLLOW_UP_TURN_CAP
        ask, _ = svc.decide_follow_up(node, _classification())
        assert ask is False

    def test_under_cap_still_asks(self):
        svc, _ = _make_service()
        node = self._open_node(provenance=["m1", "m2"])  # 1 turn asked
        ask, _ = svc.decide_follow_up(node, _classification())
        assert ask is True

    def test_opted_out_node_never_asks(self):
        svc, _ = _make_service()
        node = {"id": "n", "status": STATUS_OPTED_OUT, "provenance": ["m1"]}
        ask, q = svc.decide_follow_up(node, _classification())
        assert ask is False and q is None

    def test_dormant_node_never_asks(self):
        svc, _ = _make_service()
        node = {"id": "n", "status": STATUS_DORMANT, "provenance": ["m1"]}
        assert svc.decide_follow_up(node, _classification()) == (False, None)


# ===========================================================================
# opt_out_offerable — the "stop asking" chip eligibility (no new column)
# ===========================================================================

class TestOptOutOfferable:
    def test_not_offerable_on_first_mention(self):
        # A brand-new, single-message thread has NOT recurred → chip not offered.
        svc, _ = _make_service()
        node = {"id": "n", "status": STATUS_OPEN, "provenance": ["m1"]}
        assert svc.opt_out_offerable(node) is False

    def test_offerable_after_recurrence(self):
        # The topic recurred (the thread now spans >1 message) → chip MAY be offered.
        svc, _ = _make_service()
        node = {"id": "n", "status": STATUS_OPEN, "provenance": ["m1", "m2"]}
        assert svc.opt_out_offerable(node) is True

    def test_not_offerable_on_empty_or_missing_provenance(self):
        svc, _ = _make_service()
        assert svc.opt_out_offerable({"id": "n", "provenance": []}) is False
        assert svc.opt_out_offerable({"id": "n"}) is False


# ===========================================================================
# opt_out
# ===========================================================================

class TestOptOut:
    async def test_marks_opted_out(self):
        svc, db = _make_service()
        db.seed("context_nodes", {
            "id": "node-oo", "user_id": INTERNAL_UID, "status": STATUS_OPEN,
            "entity": "fever", "provenance": ["m1"],
        })
        updated = await svc.opt_out({"id": "node-oo", "status": STATUS_OPEN})
        assert updated["status"] == STATUS_OPTED_OUT
        assert db.tables["context_nodes"][0]["status"] == STATUS_OPTED_OUT


# ===========================================================================
# resume_or_merge — new open node + merged edge
# ===========================================================================

class TestResumeOrMerge:
    async def test_creates_new_node_and_merge_edge_to_old(self):
        svc, db = _make_service()
        # An old, opted-out node on the same entity (matched via entity_hash).
        db.seed("context_nodes", {
            "id": "old-node", "user_id": INTERNAL_UID, "status": STATUS_OPTED_OUT,
            "entity": None, "entity_enc": context_crypto.encrypt("fever"),
            "entity_hash": context_crypto.entity_hash("fever"),
            "provenance": ["old-m"], "embedding": None,
        })
        c = _classification(entity="fever", embedding=[])
        new_node = await svc.resume_or_merge(uuid4(), c, "msg-resume")

        # A brand-new OPEN node (not the old one), anchored to the new message.
        assert new_node["id"] != "old-node"
        assert new_node["status"] == STATUS_OPEN
        assert new_node["provenance"] == ["msg-resume"]

        # Old node history is NOT mutated (still opted_out).
        old = [r for r in db.tables["context_nodes"] if r["id"] == "old-node"][0]
        assert old["status"] == STATUS_OPTED_OUT

        # A merge edge new → old was created.
        edges = db.tables.get("context_edges", [])
        assert len(edges) == 1
        edge = edges[0]
        assert edge["type"] == MERGE_RELATION
        assert edge["from_node"] == new_node["id"]
        assert edge["to_node"] == "old-node"
        assert edge["provenance"] == ["msg-resume"]

    async def test_falls_back_to_attach_when_no_closed_match(self):
        svc, db = _make_service()
        c = _classification(entity="newthing", embedding=[])
        node = await svc.resume_or_merge(uuid4(), c, "msg-x")
        # Plain create — no merge edge.
        assert node["status"] == STATUS_OPEN
        assert db.tables.get("context_edges", []) == []
        assert len(db.tables["context_nodes"]) == 1

    async def test_resume_matches_complete_node_too(self):
        svc, db = _make_service()
        db.seed("context_nodes", {
            "id": "done-node", "user_id": INTERNAL_UID, "status": STATUS_COMPLETE,
            "entity": None, "entity_enc": context_crypto.encrypt("launch"),
            "entity_hash": context_crypto.entity_hash("launch"),
            "provenance": ["m0"], "embedding": None,
        })
        c = _classification(entity="launch", embedding=[])
        new_node = await svc.resume_or_merge(uuid4(), c, "msg-r2")
        assert new_node["id"] != "done-node"
        edges = db.tables["context_edges"]
        assert edges[0]["to_node"] == "done-node"


# ===========================================================================
# sweep_stale
# ===========================================================================

class TestSweepStale:
    async def test_idle_open_nodes_go_dormant(self):
        svc, db = _make_service()
        # One old open node (idle) + one fresh open node + one non-open node.
        db.seed("context_nodes", {
            "id": "stale", "user_id": INTERNAL_UID, "status": STATUS_OPEN,
            "provenance": ["m"], "updated_at": "2000-01-01T00:00:00+00:00",
        })
        db.seed("context_nodes", {
            "id": "fresh", "user_id": INTERNAL_UID, "status": STATUS_OPEN,
            "provenance": ["m"], "updated_at": "2999-01-01T00:00:00+00:00",
        })
        db.seed("context_nodes", {
            "id": "closed", "user_id": INTERNAL_UID, "status": STATUS_COMPLETE,
            "provenance": ["m"], "updated_at": "2000-01-01T00:00:00+00:00",
        })

        swept = await svc.sweep_stale(idle_days=14)
        assert swept == 1
        by_id = {r["id"]: r for r in db.tables["context_nodes"]}
        assert by_id["stale"]["status"] == STATUS_DORMANT
        assert by_id["fresh"]["status"] == STATUS_OPEN       # not idle
        assert by_id["closed"]["status"] == STATUS_COMPLETE  # not open → untouched


# ===========================================================================
# S3 — temporal grounding: classify extracts time_expression + event_modality
# ===========================================================================

from datetime import datetime, timezone  # noqa: E402


class TestClassifyTemporalFields:
    async def test_extracts_time_expression_and_modality(self):
        raw = (
            '{"intent": "open_situation", "open_gap": "did they go?", '
            '"topic_label": "errand", "entity": "groceries", '
            '"time_expression": "tomorrow", "event_modality": "planned"}'
        )
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value=raw)),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.1] * 384),
            ),
        ):
            c = await classify_turn("I'm going grocery shopping tomorrow")
        assert c.time_expression == "tomorrow"
        assert c.event_modality == "planned"

    async def test_invalid_modality_dropped(self):
        raw = '{"intent": "factual", "time_expression": null, "event_modality": "maybe"}'
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value=raw)),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.0] * 384),
            ),
        ):
            c = await classify_turn("I drink coffee")
        assert c.time_expression is None
        assert c.event_modality is None  # "maybe" is not a valid modality → dropped

    async def test_malformed_output_leaves_temporal_none(self):
        # The safe fallback (fleeting) carries no temporal claim.
        with (
            patch.object(fe, "_call_classify_llm", new=AsyncMock(return_value="<<<garbage")),
            patch.object(
                fe, "get_embedding_service",
                return_value=MagicMock(generate_embedding=lambda t: [0.0] * 384),
            ),
        ):
            c = await classify_turn("whatever")
        assert c.intent == INTENT_FLEETING
        assert c.time_expression is None and c.event_modality is None


# ===========================================================================
# S3 — temporal grounding: _create_node populates valid_from/valid_to/modality
# ===========================================================================

class TestTemporalPopulation:
    _ANCHOR = datetime(2026, 6, 24, 14, 30, tzinfo=timezone.utc)  # Wed

    async def test_create_node_populates_window_and_modality(self):
        svc, db = _make_service()
        c = _classification(
            entity="groceries", embedding=[],
            time_expression="tomorrow", event_modality="planned",
        )
        await svc.attach_or_create(uuid4(), c, "m1", anchor=self._ANCHOR)
        stored = db.tables["context_nodes"][0]
        # tomorrow of Wed 6/24 → 6/25, full-day window; modality from the turn.
        assert stored["valid_from"].startswith("2026-06-25")
        assert stored["valid_to"].startswith("2026-06-25")
        assert stored["modality"] == "planned"

    async def test_no_time_expression_leaves_columns_null(self):
        svc, db = _make_service()
        c = _classification(entity="x", embedding=[], time_expression=None)
        await svc.attach_or_create(uuid4(), c, "m1", anchor=self._ANCHOR)
        stored = db.tables["context_nodes"][0]
        # We never guess — no resolvable expression → columns simply not set.
        assert "valid_from" not in stored or stored.get("valid_from") is None
        assert "modality" not in stored or stored.get("modality") is None

    async def test_unresolvable_expression_leaves_columns_null(self):
        svc, db = _make_service()
        c = _classification(entity="x", embedding=[], time_expression="at some point")
        await svc.attach_or_create(uuid4(), c, "m1", anchor=self._ANCHOR)
        stored = db.tables["context_nodes"][0]
        assert stored.get("valid_from") is None

    async def test_append_refines_window_does_not_blank_it(self):
        # A node exists with a window; a follow-up turn with NO time must NOT blank it,
        # but a follow-up WITH a more specific time updates it.
        svc, db = _make_service()
        first = _classification(
            entity="trip", embedding=[],
            time_expression="next week", event_modality="planned",
        )
        node = await svc.attach_or_create(uuid4(), first, "m1", anchor=self._ANCHOR)
        original_from = db.tables["context_nodes"][0]["valid_from"]

        # Reply, same entity (attaches via entity_hash), no time → window preserved.
        reply_no_time = _classification(entity="trip", embedding=[], time_expression=None)
        await svc.attach_or_create(uuid4(), reply_no_time, "m2", anchor=self._ANCHOR)
        assert db.tables["context_nodes"][0]["valid_from"] == original_from

        # Reply with a concrete time + done modality → refines the window + modality.
        reply_done = _classification(
            entity="trip", embedding=[],
            time_expression="yesterday", event_modality="done",
        )
        await svc.attach_or_create(uuid4(), reply_done, "m3", anchor=self._ANCHOR)
        updated = db.tables["context_nodes"][0]
        assert updated["valid_from"].startswith("2026-06-23")  # yesterday of 6/24
        assert updated["modality"] == "done"


# ===========================================================================
# S4 — retention: purge_expired removes only old closed threads
# ===========================================================================

class TestPurgeExpired:
    async def test_purges_old_complete_and_dormant_keeps_open_and_recent(self):
        svc, db = _make_service()
        old = "2000-01-01T00:00:00+00:00"
        recent = "2999-01-01T00:00:00+00:00"
        # 4 nodes: old-complete (purge), old-dormant (purge), old-open (KEEP — open),
        # recent-complete (KEEP — not expired).
        db.seed("context_nodes", {"id": "n-oc", "user_id": INTERNAL_UID,
                 "status": STATUS_COMPLETE, "provenance": ["m-oc"], "updated_at": old})
        db.seed("context_nodes", {"id": "n-od", "user_id": INTERNAL_UID,
                 "status": STATUS_DORMANT, "provenance": ["m-od"], "updated_at": old})
        db.seed("context_nodes", {"id": "n-oo", "user_id": INTERNAL_UID,
                 "status": STATUS_OPEN, "provenance": ["m-oo"], "updated_at": old})
        db.seed("context_nodes", {"id": "n-rc", "user_id": INTERNAL_UID,
                 "status": STATUS_COMPLETE, "provenance": ["m-rc"], "updated_at": recent})
        # Messages for each, + an edge referencing the doomed complete node.
        for mid in ("m-oc", "m-od", "m-oo", "m-rc"):
            db.seed("context_messages", {"id": mid, "user_id": INTERNAL_UID})
        db.seed("context_edges", {"id": "e1", "user_id": INTERNAL_UID,
                 "from_node": "n-oc", "to_node": "n-od", "provenance": ["m-oc"]})

        purged = await svc.purge_expired(retention_days=90)

        assert purged == 2  # the two old closed nodes
        node_ids = {r["id"] for r in db.tables["context_nodes"]}
        assert node_ids == {"n-oo", "n-rc"}  # open + recent survive
        # The edge touching a purged node is gone.
        assert db.tables["context_edges"] == []
        # Orphaned messages of purged nodes are cleaned; surviving nodes' kept.
        msg_ids = {r["id"] for r in db.tables["context_messages"]}
        assert "m-oc" not in msg_ids and "m-od" not in msg_ids
        assert "m-oo" in msg_ids and "m-rc" in msg_ids

    async def test_orphan_message_still_referenced_is_kept(self):
        # A doomed node and a surviving node share a message → the message is NOT
        # an orphan and must be kept.
        svc, db = _make_service()
        old = "2000-01-01T00:00:00+00:00"
        recent = "2999-01-01T00:00:00+00:00"
        db.seed("context_nodes", {"id": "doomed", "user_id": INTERNAL_UID,
                 "status": STATUS_COMPLETE, "provenance": ["shared", "only-doomed"],
                 "updated_at": old})
        db.seed("context_nodes", {"id": "survivor", "user_id": INTERNAL_UID,
                 "status": STATUS_OPEN, "provenance": ["shared"], "updated_at": recent})
        db.seed("context_messages", {"id": "shared", "user_id": INTERNAL_UID})
        db.seed("context_messages", {"id": "only-doomed", "user_id": INTERNAL_UID})

        purged = await svc.purge_expired(retention_days=90)
        assert purged == 1
        msg_ids = {r["id"] for r in db.tables["context_messages"]}
        assert "shared" in msg_ids        # still referenced by survivor → kept
        assert "only-doomed" not in msg_ids  # only the doomed node → purged

    async def test_nothing_to_purge_returns_zero(self):
        svc, db = _make_service()
        db.seed("context_nodes", {"id": "n", "user_id": INTERNAL_UID,
                 "status": STATUS_OPEN, "provenance": ["m"],
                 "updated_at": "2999-01-01T00:00:00+00:00"})
        assert await svc.purge_expired(retention_days=90) == 0


# ===========================================================================
# context_crypto — the v0.1 encryption seam (S1)
# ===========================================================================

class TestContextCrypto:
    def test_round_trip_encrypt_decrypt(self):
        ct = context_crypto.encrypt("running a fever, want to see a doctor")
        assert ct is not None
        assert ct != "running a fever, want to see a doctor"  # actually encrypted
        assert context_crypto.decrypt(ct) == "running a fever, want to see a doctor"

    def test_none_passes_through(self):
        assert context_crypto.encrypt(None) is None
        assert context_crypto.decrypt(None) is None
        assert context_crypto.entity_hash(None) is None

    def test_empty_string_is_content_not_absent(self):
        # "" is content (round-trips), only None is "absent".
        ct = context_crypto.encrypt("")
        assert ct is not None
        assert context_crypto.decrypt(ct) == ""

    def test_encryption_is_nondeterministic(self):
        # Fernet uses a random IV → two encryptions of the same text differ,
        # yet both decrypt back to the same plaintext.
        a = context_crypto.encrypt("same text")
        b = context_crypto.encrypt("same text")
        assert a != b
        assert context_crypto.decrypt(a) == context_crypto.decrypt(b) == "same text"

    def test_entity_hash_is_deterministic(self):
        h1 = context_crypto.entity_hash("fever")
        h2 = context_crypto.entity_hash("fever")
        assert h1 == h2 and h1 is not None

    def test_entity_hash_normalizes_case_and_whitespace(self):
        assert context_crypto.entity_hash("Fever") == context_crypto.entity_hash("  fever ")

    def test_entity_hash_empty_after_strip_is_none(self):
        assert context_crypto.entity_hash("   ") is None

    def test_entity_hash_is_keyed(self, monkeypatch):
        # A different key → a different hash for the same input (keyed, not a plain
        # global digest). Reset cache between keys so the new key takes effect.
        h_key1 = context_crypto.entity_hash("fever")
        monkeypatch.setenv(context_crypto.ENV_KEY_NAME, Fernet.generate_key().decode("ascii"))
        context_crypto.reset_cache()
        h_key2 = context_crypto.entity_hash("fever")
        assert h_key1 != h_key2

    def test_fail_closed_when_key_missing(self, monkeypatch):
        # No key set → encrypt/decrypt/entity_hash RAISE (never silently plaintext).
        monkeypatch.delenv(context_crypto.ENV_KEY_NAME, raising=False)
        context_crypto.reset_cache()
        with pytest.raises(context_crypto.ContextCryptoNotConfigured):
            context_crypto.encrypt("secret")
        with pytest.raises(context_crypto.ContextCryptoNotConfigured):
            context_crypto.decrypt("anything")
        with pytest.raises(context_crypto.ContextCryptoNotConfigured):
            context_crypto.entity_hash("fever")

    def test_fail_closed_when_key_invalid(self, monkeypatch):
        monkeypatch.setenv(context_crypto.ENV_KEY_NAME, "not-a-valid-fernet-key")
        context_crypto.reset_cache()
        with pytest.raises(context_crypto.ContextCryptoNotConfigured):
            context_crypto.encrypt("secret")


# ===========================================================================
# Engine encryption integration — write encrypted, read decrypted, hash lookup
# ===========================================================================

class TestEngineEncryptionIntegration:
    async def test_entity_hash_lookup_matches_existing_thread(self):
        # The exact-match path resolves a thread by entity_hash (no plaintext
        # entity stored or queried). A node created by the engine for "fever" is
        # found again by a later turn on the same entity.
        svc, db = _make_service()
        first = await svc.attach_or_create(uuid4(), _classification(embedding=[]), "m1")
        # Second turn, same entity, no embedding → must attach via entity_hash.
        second = await svc.attach_or_create(uuid4(), _classification(embedding=[]), "m2")
        assert second["id"] == first["id"]            # same thread (hash matched)
        assert "m1" in second["provenance"] and "m2" in second["provenance"]
        assert len(db.tables["context_nodes"]) == 1   # attached, not duplicated

    async def test_written_node_has_null_plaintext_and_ciphertext(self):
        svc, db = _make_service()
        await svc.attach_or_create(uuid4(), _classification(embedding=[]), "m1")
        stored = db.tables["context_nodes"][0]
        # No plaintext content at rest.
        for plain in ("label", "value", "topic_label", "entity"):
            assert stored.get(plain) is None, f"{plain} must not be stored plaintext"
        # Ciphertext present + decryptable.
        assert context_crypto.decrypt(stored["entity_enc"]) == "fever"
        assert stored["entity_hash"] == context_crypto.entity_hash("fever")

    async def test_find_node_by_id_returns_decrypted(self):
        svc, db = _make_service()
        node = await svc.attach_or_create(uuid4(), _classification(embedding=[]), "m1")
        fetched = await svc._find_node_by_id(uuid4(), node["id"])
        assert fetched is not None
        assert fetched["entity"] == "fever"               # decrypted view
        assert fetched["topic_label"] == "health: fever"
