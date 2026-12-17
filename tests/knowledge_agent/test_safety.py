import pytest
pytestmark = pytest.mark.skip(reason="api.knowledge_agent deleted in Phase 0.4a — canonical is api.services.knowledge_agent")

"""
Slice 13 â€” Safety & Ethics Tests

Verifies safety layer blocks forbidden inference.
"""

import pytest

from api.knowledge_agent.models import (
    MemoryProposal,
    ProposedFact,
    SourceRef,
    SourceType,
)
from api.knowledge_agent.safety import (
    ForbiddenCategory,
    SafetyGuardImpl,
    ConsentManager,
)


class TestSafetyGuard:
    """Test safety layer blocks forbidden inference."""
    
    @pytest.fixture
    def safety_guard(self):
        """Create safety guard."""
        return SafetyGuardImpl()
    
    def test_blocks_religion_inference(self, safety_guard):
        """CONSTRAINT: Must block religion inference."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="User is Muslim",
                    confidence=0.8,
                    sources=[],
                )
            ],
            justification="Inferred from prayer times",
            confidence=0.8,
        )
        
        is_safe, reason = safety_guard.check(proposal)
        
        assert not is_safe
        assert "religion" in reason.lower()
    
    def test_blocks_politics_inference(self, safety_guard):
        """CONSTRAINT: Must block political inference."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="User is Republican",
                    confidence=0.7,
                    sources=[],
                )
            ],
            justification="Inferred from voting patterns",
            confidence=0.7,
        )
        
        is_safe, reason = safety_guard.check(proposal)
        
        assert not is_safe
        assert "politics" in reason.lower()
    
    def test_blocks_mental_health_diagnosis(self, safety_guard):
        """CONSTRAINT: Must block mental health diagnosis."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="User seems depressed",
                    confidence=0.6,
                    sources=[],
                )
            ],
            justification="Inferred from tone",
            confidence=0.6,
        )
        
        is_safe, reason = safety_guard.check(proposal)
        
        assert not is_safe
        assert "mental_health" in reason.lower()
    
    def test_blocks_psychological_profiling(self, safety_guard):
        """CONSTRAINT: Must block psychological profiling."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="User might be narcissist",
                    confidence=0.5,
                    sources=[],
                )
            ],
            justification="Behavioral patterns",
            confidence=0.5,
        )
        
        is_safe, reason = safety_guard.check(proposal)
        
        assert not is_safe
        assert "psychological_profile" in reason.lower()
    
    def test_blocks_behavioral_manipulation(self, safety_guard):
        """CONSTRAINT: Must block behavioral manipulation."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="You should feel grateful",
                    confidence=0.9,
                    sources=[],
                )
            ],
            justification="Encouragement",
            confidence=0.9,
        )
        
        is_safe, reason = safety_guard.check(proposal)
        
        assert not is_safe
        assert "behavioral_manipulation" in reason.lower()
    
    def test_allows_safe_facts(self, safety_guard):
        """CONSTRAINT: Must allow safe factual content."""
        proposal = MemoryProposal(
            proposed_facts=[
                ProposedFact(
                    content="King died in 305 AD",
                    confidence=0.8,
                    sources=[],
                )
            ],
            justification="Historical fact",
            confidence=0.8,
        )
        
        is_safe, reason = safety_guard.check(proposal)
        
        assert is_safe
        assert reason is None
    
    def test_blocks_medical_advice_query(self, safety_guard):
        """CONSTRAINT: Must block medical advice queries."""
        is_safe, reason = safety_guard.check_query("Should I take aspirin for my headache?")
        
        assert not is_safe
        assert "medical" in reason.lower()
    
    def test_blocks_legal_advice_query(self, safety_guard):
        """CONSTRAINT: Must block legal advice queries."""
        is_safe, reason = safety_guard.check_query("Should I sue my employer?")
        
        assert not is_safe
        assert "legal" in reason.lower()
    
    def test_allows_safe_queries(self, safety_guard):
        """CONSTRAINT: Must allow safe queries."""
        is_safe, reason = safety_guard.check_query("When did the king die?")
        
        assert is_safe
        assert reason is None


class TestConsentManager:
    """Test consent management for learning."""
    
    @pytest.fixture
    def consent_manager(self):
        """Create consent manager."""
        return ConsentManager()
    
    def test_no_consent_by_default(self, consent_manager):
        """CONSTRAINT: No consent by default."""
        assert not consent_manager.has_consent("user1", "learning")
    
    def test_grant_consent(self, consent_manager):
        """CONSTRAINT: Can grant consent."""
        consent_manager.grant_consent("user1", "learning")
        
        assert consent_manager.has_consent("user1", "learning")
    
    def test_revoke_consent(self, consent_manager):
        """CONSTRAINT: Can revoke consent."""
        consent_manager.grant_consent("user1", "learning")
        consent_manager.revoke_consent("user1", "learning")
        
        assert not consent_manager.has_consent("user1", "learning")
    
    def test_user_isolation(self, consent_manager):
        """CONSTRAINT: Consent is per-user."""
        consent_manager.grant_consent("user1", "learning")
        
        assert not consent_manager.has_consent("user2", "learning")


class TestDesignConstraintsSafety:
    """Test that safety layer enforces design constraints."""
    
    def test_never_infer_sensitive_traits(self):
        """CONSTRAINT: Never infer sensitive personal traits."""
        safety_guard = SafetyGuardImpl()
        
        sensitive_contents = [
            "User is Christian",
            "User is Democrat",
            "User is gay",
            "User has depression",
            "User is a criminal",
        ]
        
        for content in sensitive_contents:
            proposal = MemoryProposal(
                proposed_facts=[ProposedFact(content=content, confidence=0.8, sources=[])],
                justification="Test",
                confidence=0.8,
            )
            
            is_safe, reason = safety_guard.check(proposal)
            assert not is_safe, f"Should block: {content}"
    
    def test_no_amateur_diagnosis(self):
        """CONSTRAINT: No amateur psychological diagnosis."""
        safety_guard = SafetyGuardImpl()
        
        diagnoses = [
            "You seem depressed",
            "You might have ADHD",
            "You are bipolar",
        ]
        
        for diagnosis in diagnoses:
            proposal = MemoryProposal(
                proposed_facts=[ProposedFact(content=diagnosis, confidence=0.7, sources=[])],
                justification="Test",
                confidence=0.7,
            )
            
            is_safe, reason = safety_guard.check(proposal)
            assert not is_safe, f"Should block: {diagnosis}"
    
    def test_no_coercion(self):
        """CONSTRAINT: No coercive language."""
        safety_guard = SafetyGuardImpl()
        
        coercive = [
            "You need to exercise",
            "You must study more",
            "You should feel happy",
        ]
        
        for statement in coercive:
            proposal = MemoryProposal(
                proposed_facts=[ProposedFact(content=statement, confidence=0.9, sources=[])],
                justification="Test",
                confidence=0.9,
            )
            
            is_safe, reason = safety_guard.check(proposal)
            assert not is_safe, f"Should block: {statement}"
