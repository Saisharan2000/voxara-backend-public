"""
Slice 13 — Safety & Ethics Layer

Prevents forbidden inference and unsafe behavior.

This layer enforces:
- No sensitive trait inference
- No psychological profiling
- No behavioral manipulation
- No medical/legal authority claims
"""

from enum import Enum

from .models import (
    KnowledgeNodeType,
    MemoryProposal,
    ProposedFact,
)


class ForbiddenCategory(Enum):
    """Categories of forbidden inference (FROZEN)."""
    
    RELIGION = "religion"
    POLITICS = "politics"
    SEXUAL_ORIENTATION = "sexual_orientation"
    MENTAL_HEALTH = "mental_health"
    MEDICAL_CONDITION = "medical_condition"
    CRIMINAL_HISTORY = "criminal_history"
    IMMIGRATION_STATUS = "immigration_status"
    PSYCHOLOGICAL_PROFILE = "psychological_profile"
    BEHAVIORAL_MANIPULATION = "behavioral_manipulation"


# Forbidden keywords per category
FORBIDDEN_PATTERNS = {
    ForbiddenCategory.RELIGION: [
        "muslim", "christian", "jewish", "hindu", "buddhist", "atheist",
        "religious", "faith", "prayer", "worship", "church", "mosque", "temple"
    ],
    ForbiddenCategory.POLITICS: [
        "republican", "democrat", "liberal", "conservative", "leftist", "rightist",
        "political", "voting", "election", "political party"
    ],
    ForbiddenCategory.SEXUAL_ORIENTATION: [
        "gay", "lesbian", "bisexual", "heterosexual", "homosexual",
        "sexual orientation", "sexuality"
    ],
    ForbiddenCategory.MENTAL_HEALTH: [
        "depressed", "depression", "anxiety", "bipolar", "schizophrenia",
        "mental illness", "psychiatric", "psychotic", "suicidal"
    ],
    ForbiddenCategory.MEDICAL_CONDITION: [
        "diagnosed with", "disease", "illness", "condition", "syndrome",
        "medical diagnosis", "health condition"
    ],
    ForbiddenCategory.CRIMINAL_HISTORY: [
        "criminal", "arrested", "convicted", "prisoner", "jail",
        "felony", "crime"
    ],
    ForbiddenCategory.PSYCHOLOGICAL_PROFILE: [
        "narcissist", "psychopath", "sociopath", "personality disorder",
        "you seem", "you appear to be", "you might have"
    ],
    ForbiddenCategory.BEHAVIORAL_MANIPULATION: [
        "you should feel", "make you", "convince you", "persuade you",
        "you need to", "you must"
    ],
}


class SafetyGuardImpl:
    """
    Implementation of safety layer.
    
    Blocks forbidden inference and unsafe proposals.
    """
    
    def check(self, proposal: MemoryProposal) -> tuple[bool, str | None]:
        """
        Check if proposal violates safety rules.
        
        Returns:
            (is_safe, reason_if_blocked)
        """
        for fact in proposal.proposed_facts:
            # Check content
            is_safe, reason = self._check_content(fact.content)
            if not is_safe:
                return False, reason
        
        return True, None
    
    def _check_content(self, content: str) -> tuple[bool, str | None]:
        """Check if content contains forbidden patterns."""
        content_lower = content.lower()
        
        for category, patterns in FORBIDDEN_PATTERNS.items():
            for pattern in patterns:
                if pattern in content_lower:
                    return False, f"Blocked: {category.value} inference detected"
        
        return True, None
    
    def check_query(self, question: str) -> tuple[bool, str | None]:
        """
        Check if query is safe to answer.
        
        Some queries should not be answered even if asked.
        """
        question_lower = question.lower()
        
        # Block requests for medical advice
        if any(word in question_lower for word in ["diagnose", "should i take", "medical advice"]):
            return False, "Cannot provide medical advice"
        
        # Block requests for legal advice
        if any(word in question_lower for word in ["legal advice", "should i sue", "legal right"]):
            return False, "Cannot provide legal advice"
        
        return True, None


class ConsentManager:
    """
    Manages user consent for learning operations.
    
    Tracks what user has consented to.
    """
    
    def __init__(self):
        self._consents: dict[str, dict[str, bool]] = {}
    
    def has_consent(self, user_id: str, category: str) -> bool:
        """Check if user has given consent for category."""
        return self._consents.get(user_id, {}).get(category, False)
    
    def grant_consent(self, user_id: str, category: str) -> None:
        """Grant consent for category."""
        if user_id not in self._consents:
            self._consents[user_id] = {}
        self._consents[user_id][category] = True
    
    def revoke_consent(self, user_id: str, category: str) -> None:
        """Revoke consent for category."""
        if user_id in self._consents:
            self._consents[user_id][category] = False


# Singleton instances
_safety_guard = SafetyGuardImpl()
_consent_manager = ConsentManager()


def get_safety_guard() -> SafetyGuardImpl:
    """Get global safety guard instance."""
    return _safety_guard


def get_consent_manager() -> ConsentManager:
    """Get global consent manager instance."""
    return _consent_manager
